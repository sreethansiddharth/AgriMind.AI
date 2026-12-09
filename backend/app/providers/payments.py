"""Payment gateway adapters.

Payment success is never inferred from the browser. Subscriptions are activated only
by `billing.service.process_webhook`, after the provider's signature is verified.
"""
import hashlib
import hmac
import uuid

import httpx

from app.core.config import get_settings
from app.core.errors import AppError


class DevPaymentProvider:
    """Local simulator. Creates fake orders; the dev-only simulate endpoint sends a signed webhook."""
    name = "dev"
    signature_header = "x-agrimind-signature"
    event_id_header = "x-agrimind-event-id"

    def create_order(self, amount_paise: int, currency: str, receipt: str) -> dict:
        return {"order_id": f"dev_order_{uuid.uuid4().hex[:16]}", "checkout": {"mode": "dev_simulator"}}

    def refund(self, provider_payment_id: str, amount_paise: int) -> dict:
        return {"refund_id": f"dev_refund_{uuid.uuid4().hex[:12]}", "status": "processed"}

    def sign(self, body: bytes) -> str:
        return hmac.new(get_settings().payment_webhook_secret.encode(), body, hashlib.sha256).hexdigest()

    def verify_signature(self, body: bytes, signature: str | None) -> bool:
        return bool(signature) and hmac.compare_digest(self.sign(body), signature)

    def parse_event(self, payload: dict) -> dict:
        # {"id", "type": payment.captured|payment.failed|refund.processed, "order_id", "payment_id", "amount", "reason"}
        return payload


class RazorpayProvider(DevPaymentProvider):
    name = "razorpay"
    signature_header = "x-razorpay-signature"
    event_id_header = "x-razorpay-event-id"

    def _auth(self):
        s = get_settings()
        if not (s.razorpay_key_id and s.razorpay_key_secret):
            raise AppError(503, "payments_unavailable", "Payments are not configured")
        return (s.razorpay_key_id, s.razorpay_key_secret)

    def create_order(self, amount_paise: int, currency: str, receipt: str) -> dict:
        r = httpx.post("https://api.razorpay.com/v1/orders", auth=self._auth(), timeout=10,
                       json={"amount": amount_paise, "currency": currency, "receipt": receipt})
        if r.status_code >= 300:
            raise AppError(502, "payment_provider_error", "Could not start the payment. Please try again.")
        return {"order_id": r.json()["id"], "checkout": {"mode": "razorpay", "key_id": get_settings().razorpay_key_id}}

    def refund(self, provider_payment_id: str, amount_paise: int) -> dict:
        r = httpx.post(f"https://api.razorpay.com/v1/payments/{provider_payment_id}/refund",
                       auth=self._auth(), json={"amount": amount_paise}, timeout=10)
        if r.status_code >= 300:
            raise AppError(502, "payment_provider_error", "Refund failed at the payment provider")
        return {"refund_id": r.json()["id"], "status": r.json().get("status")}

    def parse_event(self, payload: dict) -> dict:
        event = payload.get("event", "")
        entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
        mapped = {"payment.captured": "payment.captured", "payment.failed": "payment.failed", "refund.processed": "refund.processed"}
        return {
            "type": mapped.get(event, event),
            "order_id": entity.get("order_id"),
            "payment_id": entity.get("id"),
            "amount": entity.get("amount"),
            "reason": entity.get("error_description"),
        }


def get_provider(name: str | None = None):
    name = name or get_settings().payment_provider
    if name == "dev":
        if not get_settings().is_dev:
            raise AppError(503, "payments_unavailable", "Payments are not configured")
        return DevPaymentProvider()
    if name == "razorpay":
        return RazorpayProvider()
    raise AppError(404, "not_found", "Unknown payment provider")
