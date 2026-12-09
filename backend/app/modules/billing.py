"""Plans, entitlements, usage metering, subscriptions, payments and invoices."""
import json
import uuid
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.core.audit import audit
from app.core.config import get_settings
from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, get_auth, get_org_for, require_verified
from app.core.errors import AppError, bad_request, not_found
from app.models import Invoice, OrganisationMember, Payment, Plan, Subscription, UsageRecord, User, WebhookEvent
from app.modules.notifications import notify
from app.providers.payments import get_provider

router = APIRouter(tags=["billing"])

FREE_PLAN = "free"
LIVE_STATUSES = ("active", "trialing", "past_due")


# ---------- entitlement service (used by every module; never hardcode plan checks elsewhere) ----------

def _period() -> str:
    return utcnow().strftime("%Y-%m")


def current_subscription(db, owner_type: str, owner_id) -> Subscription | None:
    now = utcnow()
    subs = db.scalars(select(Subscription).where(Subscription.owner_type == owner_type, Subscription.owner_id == owner_id,
                                                 Subscription.status.in_(LIVE_STATUSES)).order_by(Subscription.created_at.desc()))
    for sub in subs:
        if sub.status == "past_due":
            if sub.grace_until and sub.grace_until > now:
                return sub
            sub.status = "expired"
            continue
        if sub.current_period_end and sub.current_period_end < now:
            sub.status = "expired"  # renewal would have arrived via webhook; lazily expire
            continue
        return sub
    return None


def _plan_by_code(db, code: str) -> Plan:
    plan = db.scalar(select(Plan).where(Plan.code == code))
    if not plan:
        raise AppError(500, "plan_missing", f"Plan {code} is not configured")
    return plan


def owner_plan(db, owner_type: str, owner_id) -> tuple[Plan, Subscription | None]:
    sub = current_subscription(db, owner_type, owner_id)
    if sub:
        return db.get(Plan, sub.plan_id), sub
    return _plan_by_code(db, FREE_PLAN), None


def _merge_limit(a, b):
    if a is None or b is None:
        return None  # None = unlimited
    return max(a, b)


def entitlements(db, user: User) -> dict:
    """Personal plan, combined with plans of organisations the user actively belongs to (best limit wins)."""
    plan, sub = owner_plan(db, "user", user.id)
    features = set(plan.features)
    limits = dict(plan.limits)
    sources = [{"owner_type": "user", "plan": plan.code}]
    org_ids = db.scalars(select(OrganisationMember.organisation_id).where(
        OrganisationMember.user_id == user.id, OrganisationMember.status == "active"))
    for org_id in org_ids:
        org_sub = current_subscription(db, "organisation", org_id)
        if org_sub:
            org_plan = db.get(Plan, org_sub.plan_id)
            features |= set(org_plan.features)
            for k, v in org_plan.limits.items():
                limits[k] = _merge_limit(limits.get(k, 0), v)
            sources.append({"owner_type": "organisation", "owner_id": str(org_id), "plan": org_plan.code})
    # Plan & billing commented out for now: everyone gets every feature of every plan, with no limits (None = unlimited).
    for p in db.scalars(select(Plan)):
        features |= set(p.features)
        for k in p.limits:
            limits[k] = None
    return {"plan": plan, "subscription": sub, "features": features, "limits": limits, "sources": sources}


def require_feature(db, user: User, feature: str) -> None:
    # Plan & billing commented out for now: every feature is available.
    # if feature not in entitlements(db, user)["features"]:
    #     raise AppError(402, "upgrade_required", "This feature is not included in your current plan", {"feature": feature})
    return


def check_count_limit(db, user: User, limit_key: str, current: int) -> None:
    # Plan & billing commented out for now: no plan-based count limits.
    # limit = entitlements(db, user)["limits"].get(limit_key, 0)
    # if limit is not None and current >= limit:
    #     raise AppError(402, "limit_reached", f"Your plan allows {limit} for this item. Upgrade to add more.",
    #                    {"limit": limit_key, "allowed": limit})
    return


def usage_this_period(db, user: User, metric: str) -> int:
    return db.scalar(select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
        UsageRecord.owner_type == "user", UsageRecord.owner_id == user.id,
        UsageRecord.metric == metric, UsageRecord.period == _period())) or 0


def consume_usage(db, user: User, metric: str, limit_key: str, ref_id=None) -> None:
    """Records one unit of usage. Caller commits."""
    # Plan & billing commented out for now: no monthly limit check.
    # limit = entitlements(db, user)["limits"].get(limit_key, 0)
    # used = usage_this_period(db, user, metric)
    # if limit is not None and used >= limit:
    #     raise AppError(402, "limit_reached", f"You have used all {limit} included this month. Upgrade or wait until next month.",
    #                    {"metric": metric, "used": used, "allowed": limit})
    db.add(UsageRecord(owner_type="user", owner_id=user.id, user_id=user.id, metric=metric, period=_period(),
                       ref_id=str(ref_id) if ref_id else None))


# ---------- serialisers ----------

def plan_out(p: Plan) -> dict:
    return {
        "id": p.id, "code": p.code, "name": p.name, "audience": p.audience, "description": p.description,
        "price_inr": p.price_paise / 100, "price_paise": p.price_paise, "currency": p.currency, "interval": p.interval,
        "trial_days": p.trial_days, "features": p.features, "limits": p.limits, "contact_sales": p.contact_sales,
        "is_public": p.is_public, "active": p.active,
    }


def sub_out(s: Subscription | None) -> dict | None:
    if not s:
        return None
    return {
        "id": s.id, "owner_type": s.owner_type, "owner_id": s.owner_id, "plan_id": s.plan_id, "status": s.status,
        "current_period_start": s.current_period_start.isoformat() if s.current_period_start else None,
        "current_period_end": s.current_period_end.isoformat() if s.current_period_end else None,
        "cancel_at_period_end": s.cancel_at_period_end,
        "grace_until": s.grace_until.isoformat() if s.grace_until else None,
    }


def invoice_out(i: Invoice) -> dict:
    return {
        "id": i.id, "number": i.number, "total_inr": i.total_paise / 100, "taxable_inr": i.taxable_paise / 100,
        "tax_inr": i.tax_paise / 100, "tax_rate": i.tax_rate, "currency": i.currency, "line_items": i.line_items,
        "issued_at": i.issued_at.isoformat(), "owner_type": i.owner_type,
    }


def payment_out(p: Payment) -> dict:
    return {"id": p.id, "status": p.status, "amount_inr": p.amount_paise / 100, "provider": p.provider,
            "provider_order_id": p.provider_order_id, "refunded_inr": p.refunded_paise / 100,
            "created_at": p.created_at.isoformat(), "failure_reason": p.failure_reason}


# ---------- endpoints ----------

@router.get("/subscriptions/plans")
def list_plans(db: DbSession = Depends(get_db)):
    plans = db.scalars(select(Plan).where(Plan.active.is_(True), Plan.is_public.is_(True)).order_by(Plan.sort_order))
    return {"items": [plan_out(p) for p in plans], "tax_note": f"Prices include GST at {int(get_settings().gst_rate * 100)}%."}


def _owner_for(db, ctx: AuthContext, organisation_id: uuid.UUID | None) -> tuple[str, uuid.UUID]:
    if organisation_id:
        get_org_for(db, ctx.user, organisation_id, "subscription.manage")
        if not ctx.session.mfa_verified_at:
            raise AppError(403, "mfa_required", "Organisation billing requires two-factor authentication")
        return "organisation", organisation_id
    return "user", ctx.user.id


@router.get("/subscriptions/me")
def my_subscription(organisation_id: uuid.UUID | None = None, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    if organisation_id:
        get_org_for(db, ctx.user, organisation_id, "organisation.read")
        plan, sub = owner_plan(db, "organisation", organisation_id)
        owner = ("organisation", organisation_id)
        ent = {"features": set(plan.features), "limits": plan.limits, "sources": []}
    else:
        ent = entitlements(db, ctx.user)
        plan, sub = ent["plan"], ent["subscription"]
        owner = ("user", ctx.user.id)
    db.commit()  # persist any lazy expiry
    usage = {}
    if owner[0] == "user":
        usage = {"crop_scans": usage_this_period(db, ctx.user, "crop_scans")}
    invoices = db.scalars(select(Invoice).where(Invoice.owner_type == owner[0], Invoice.owner_id == owner[1])
                          .order_by(Invoice.issued_at.desc()).limit(50))
    pending = db.scalars(select(Payment).where(Payment.owner_type == owner[0], Payment.owner_id == owner[1])
                         .order_by(Payment.created_at.desc()).limit(10))
    return {
        "plan": plan_out(plan), "subscription": sub_out(sub), "features": sorted(ent["features"]),
        "limits": ent["limits"], "usage": usage, "period": _period(), "sources": ent["sources"],
        "invoices": [invoice_out(i) for i in invoices], "payments": [payment_out(p) for p in pending],
    }


class CheckoutIn(BaseModel):
    plan_code: str
    organisation_id: uuid.UUID | None = None


@router.post("/subscriptions/checkout")
def checkout(body: CheckoutIn, request: Request, idempotency_key: str | None = Header(default=None),
             ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    owner_type, owner_id = _owner_for(db, ctx, body.organisation_id)
    if idempotency_key:
        existing = db.scalar(select(Payment).where(Payment.idempotency_key == f"{ctx.user.id}:{idempotency_key}"))
        if existing:
            return {"payment": payment_out(existing), "checkout": {"mode": existing.provider}}
    plan = db.scalar(select(Plan).where(Plan.code == body.plan_code, Plan.active.is_(True)))
    if not plan or plan.contact_sales or plan.price_paise <= 0:
        raise bad_request("This plan cannot be purchased online", "plan_not_purchasable")
    expected = "organisation" if owner_type == "organisation" else "individual"
    if plan.audience != expected:
        raise bad_request(f"This plan is for {plan.audience} accounts", "plan_audience_mismatch")
    provider = get_provider()
    sub = Subscription(owner_type=owner_type, owner_id=owner_id, plan_id=plan.id, status="pending_payment", created_by=ctx.user.id)
    db.add(sub)
    db.flush()
    order = provider.create_order(plan.price_paise, plan.currency, receipt=str(sub.id))
    payment = Payment(subscription_id=sub.id, owner_type=owner_type, owner_id=owner_id, provider=provider.name,
                      provider_order_id=order["order_id"], amount_paise=plan.price_paise, currency=plan.currency,
                      idempotency_key=f"{ctx.user.id}:{idempotency_key}" if idempotency_key else None)
    db.add(payment)
    audit(db, "billing.checkout_started", actor=ctx.user, target_type="payment", target_id=payment.id,
          organisation_id=owner_id if owner_type == "organisation" else None, details={"plan": plan.code}, request=request)
    db.commit()
    return {"payment": payment_out(payment), "checkout": order["checkout"], "plan": plan_out(plan)}


class CancelIn(BaseModel):
    organisation_id: uuid.UUID | None = None
    resume: bool = False


@router.post("/subscriptions/cancel")
def cancel_subscription(body: CancelIn, request: Request, ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    owner_type, owner_id = _owner_for(db, ctx, body.organisation_id)
    sub = current_subscription(db, owner_type, owner_id)
    if not sub:
        raise bad_request("There is no paid subscription to change", "no_subscription")
    sub.cancel_at_period_end = not body.resume
    sub.canceled_at = None if body.resume else utcnow()
    audit(db, "billing.subscription_resumed" if body.resume else "billing.subscription_canceled", actor=ctx.user,
          target_type="subscription", target_id=sub.id, request=request)
    db.commit()
    return {"subscription": sub_out(sub)}


@router.get("/payments/invoices/{invoice_id}")
def get_invoice(invoice_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise not_found("Invoice")
    if inv.owner_type == "user" and inv.owner_id != ctx.user.id:
        raise not_found("Invoice")
    if inv.owner_type == "organisation":
        try:
            get_org_for(db, ctx.user, inv.owner_id, "subscription.manage")
        except AppError:
            raise not_found("Invoice")
    return invoice_out(inv)


# ---------- webhook processing (the only path that activates paid plans) ----------

def _issue_invoice(db, payment: Payment, plan: Plan) -> Invoice:
    rate = get_settings().gst_rate
    taxable = round(payment.amount_paise / (1 + rate))
    count = db.scalar(select(func.count()).select_from(Invoice)) or 0
    inv = Invoice(
        number=f"AM-{utcnow():%Y%m}-{count + 1:05d}", payment_id=payment.id, owner_type=payment.owner_type,
        owner_id=payment.owner_id, total_paise=payment.amount_paise, taxable_paise=taxable,
        tax_paise=payment.amount_paise - taxable, tax_rate=rate, currency=payment.currency,
        line_items=[{"description": f"{plan.name} plan — 1 {plan.interval}", "amount_inr": payment.amount_paise / 100}],
    )
    db.add(inv)
    return inv


def _owner_users(db, payment: Payment) -> list[uuid.UUID]:
    if payment.owner_type == "user":
        return [payment.owner_id]
    return list(db.scalars(select(OrganisationMember.user_id).where(
        OrganisationMember.organisation_id == payment.owner_id, OrganisationMember.role == "org_admin",
        OrganisationMember.status == "active")))


def apply_payment_event(db, event: dict) -> str:
    payment = db.scalar(select(Payment).where(Payment.provider_order_id == event.get("order_id")))
    if not payment:
        return "ignored:unknown_order"
    sub = db.get(Subscription, payment.subscription_id) if payment.subscription_id else None
    now = utcnow()
    etype = event.get("type")
    if etype == "payment.captured":
        if payment.status == "captured":
            return "noop:already_captured"
        if event.get("amount") is not None and int(event["amount"]) != payment.amount_paise:
            payment.status = "failed"
            payment.failure_reason = "amount_mismatch"
            return "rejected:amount_mismatch"
        payment.status = "captured"
        payment.provider_payment_id = event.get("payment_id")
        plan = db.get(Plan, sub.plan_id)
        # Replace any other live subscription for this owner (upgrade/downgrade takes effect now).
        for other in db.scalars(select(Subscription).where(Subscription.owner_type == sub.owner_type, Subscription.owner_id == sub.owner_id,
                                                           Subscription.status.in_(LIVE_STATUSES), Subscription.id != sub.id)):
            other.status = "canceled"
            other.canceled_at = now
        start = now
        if sub.status in ("active", "past_due") and sub.current_period_end and sub.current_period_end > now:
            start = sub.current_period_end  # renewal extends the current period
        sub.status = "active"
        sub.current_period_start = start
        sub.current_period_end = start + timedelta(days=365 if plan.interval == "year" else 30)
        sub.grace_until = None
        sub.cancel_at_period_end = False
        inv = _issue_invoice(db, payment, plan)
        for uid in _owner_users(db, payment):
            notify(db, uid, "billing", "Payment received", f"Your {plan.name} plan is active. Invoice {inv.number}.",
                   link="/billing", email=True)
        return "captured"
    if etype == "payment.failed":
        if payment.status == "captured":
            return "noop:already_captured"
        payment.status = "failed"
        payment.failure_reason = event.get("reason") or "payment_failed"
        if sub and sub.status == "pending_payment":
            sub.status = "expired"
        elif sub and sub.status == "active":
            sub.status = "past_due"
            sub.grace_until = now + timedelta(days=get_settings().grace_period_days)
        for uid in _owner_users(db, payment):
            notify(db, uid, "billing", "Payment failed", "Your payment did not go through. No money was taken for a plan change; please try again.",
                   link="/billing", email=True)
        return "failed"
    if etype == "refund.processed":
        amount = int(event.get("amount") or payment.amount_paise)
        payment.refunded_paise = min(payment.amount_paise, payment.refunded_paise + amount)
        payment.status = "refunded" if payment.refunded_paise >= payment.amount_paise else "partially_refunded"
        return "refunded"
    return f"ignored:{etype}"


def process_webhook(db, provider_name: str, raw_body: bytes, headers: dict) -> dict:
    provider = get_provider(provider_name)
    if not provider.verify_signature(raw_body, headers.get(provider.signature_header)):
        raise AppError(400, "invalid_signature", "Webhook signature verification failed")
    try:
        payload = json.loads(raw_body)
    except ValueError:
        raise bad_request("Invalid JSON")
    event_id = headers.get(provider.event_id_header) or payload.get("id")
    if not event_id:
        raise bad_request("Missing event id")
    event = provider.parse_event(payload)
    record = WebhookEvent(provider=provider.name, event_id=str(event_id), event_type=str(event.get("type")), payload=payload)
    db.add(record)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"status": "duplicate"}
    record.result = apply_payment_event(db, event)
    record.processed_at = utcnow()
    audit(db, "billing.webhook_processed", target_type="webhook", target_id=record.id,
          details={"provider": provider.name, "type": record.event_type, "result": record.result})
    db.commit()
    return {"status": "processed", "result": record.result}


@router.post("/payments/webhook/{provider_name}")
async def payment_webhook(provider_name: str, request: Request, db: DbSession = Depends(get_db)):
    raw = await request.body()
    return process_webhook(db, provider_name, raw, {k.lower(): v for k, v in request.headers.items()})


class SimulateIn(BaseModel):
    payment_id: uuid.UUID
    outcome: Literal["success", "failure"]


@router.post("/payments/dev/simulate")
def simulate_payment(body: SimulateIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """Development only: plays the role of the gateway by sending a signed webhook through the real verification path."""
    if not get_settings().is_dev or get_settings().payment_provider != "dev":
        raise not_found()
    payment = db.get(Payment, body.payment_id)
    if not payment or (payment.owner_type == "user" and payment.owner_id != ctx.user.id):
        raise not_found("Payment")
    provider = get_provider("dev")
    event = {"id": f"evt_{uuid.uuid4().hex[:16]}", "order_id": payment.provider_order_id, "amount": payment.amount_paise,
             "payment_id": f"dev_pay_{uuid.uuid4().hex[:12]}",
             "type": "payment.captured" if body.outcome == "success" else "payment.failed",
             "reason": None if body.outcome == "success" else "Simulated card decline"}
    raw = json.dumps(event).encode()
    return process_webhook(db, "dev", raw, {provider.signature_header: provider.sign(raw)})
