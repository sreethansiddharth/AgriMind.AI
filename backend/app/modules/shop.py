"""Buy inputs: approved sellers list seeds, fertiliser, organic inputs, tools and irrigation parts; farmers order them.

Payment is cash on delivery only: AgriMind never takes or holds money. Pesticides are not sold (they need a dealer licence).
"""
import re
import uuid

from fastapi import APIRouter, Depends, File, Header, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field as PField
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.deps import AuthContext, get_auth, require_mfa_set_up, require_platform, require_verified
from app.core.errors import AppError, bad_request, not_found
from app.core.ratelimit import limiter
from app.models import Product, ProductReport, ProductReview, Seller, ShopOrder, ShopOrderItem, User
from app.modules.notifications import notify
from app.providers import storage

router = APIRouter(tags=["shop"])

CATEGORIES = {"seeds": "Seeds and saplings", "fertiliser": "Fertilisers", "organic": "Organic inputs and compost",
              "tools": "Tools and equipment", "irrigation": "Irrigation parts"}
# Names that mark a crop-protection chemical. A filter, not a guarantee: admins can also remove any listing.
PESTICIDE = re.compile(
    r"pesticid|insecticid|fungicid|herbicid|weedicid|weed ?killer|rodenticid|nematicid|acaricid|bactericid|miticid|rat poison|"
    r"glyphosate|mancozeb|chlorpyrifos|imidacloprid|paraquat|2,4-d\b|carbendazim|monocrotophos|endosulfan|acephate|cypermethrin|"
    r"deltamethrin|atrazine|thiamethoxam|fipronil|profenofos|cyhalothrin|emamectin|hexaconazole|propiconazole|tebuconazole|"
    r"metalaxyl|pendimethalin|dimethoate|quinalphos|acetamiprid|chlorantraniliprole|azoxystrobin", re.I)
NEXT_BY_SELLER = {"placed": {"accepted", "rejected"}, "accepted": {"shipped", "cancelled"}, "shipped": {"delivered", "cancelled"}}
BUYER_CAN_CANCEL = {"placed", "accepted"}
RETURNS_STOCK = {"cancelled", "rejected"}
PHONE = r"^\+?[0-9][0-9 \-]{7,17}$"


# ---------- output ----------

def seller_public(s: Seller) -> dict:
    return {"id": s.id, "business_name": s.business_name, "state": s.state, "district": s.district}


def seller_private(s: Seller) -> dict:
    return {**seller_public(s), "phone": s.phone, "address": s.address, "licence_no": s.licence_no, "gst_no": s.gst_no,
            "status": s.status, "review_note": s.review_note}


def _ratings(db, product_ids: list) -> dict:
    if not product_ids:
        return {}
    rows = db.execute(select(ProductReview.product_id, func.avg(ProductReview.rating), func.count())
                      .where(ProductReview.product_id.in_(product_ids)).group_by(ProductReview.product_id)).all()
    return {pid: (round(avg, 1), n) for pid, avg, n in rows}


def product_out(p: Product, s: Seller, rating=None) -> dict:
    return {"id": p.id, "title": p.title, "category": p.category, "category_label": CATEGORIES.get(p.category, p.category),
            "description": p.description, "unit": p.unit, "price_paise": p.price_paise, "stock": p.stock, "active": p.active,
            "removed_reason": p.removed_reason, "seller": seller_public(s), "rating": rating[0] if rating else None,
            "reviews": rating[1] if rating else 0,
            "photo_url": f"/api/v1/shop/products/{p.id}/photo?v={p.photo_key.rsplit('/', 1)[-1][:8]}" if p.photo_key else None}


def order_out(db, o: ShopOrder, viewer: str) -> dict:
    """viewer: buyer | seller | admin. Delivery details go only to the buyer and the seller of this order."""
    s = db.get(Seller, o.seller_id)
    items = list(db.scalars(select(ShopOrderItem).where(ShopOrderItem.order_id == o.id)))
    reviewed = set(db.scalars(select(ProductReview.product_id).where(ProductReview.order_id == o.id)))
    out = {"id": o.id, "number": str(o.id)[:8].upper(), "status": o.status, "status_note": o.status_note, "total_paise": o.total_paise,
           "payment": "cash_on_delivery", "created_at": o.created_at.isoformat(), "updated_at": o.updated_at.isoformat(),
           "seller": {**seller_public(s), "phone": s.phone},
           "items": [{"product_id": i.product_id, "title": i.title, "unit": i.unit, "price_paise": i.price_paise, "quantity": i.quantity,
                      "reviewed": i.product_id in reviewed} for i in items]}
    if viewer in ("buyer", "seller"):
        out["delivery"] = {"name": o.ship_name, "phone": o.ship_phone, "address": o.ship_address, "pincode": o.ship_pincode}
    return out


# ---------- helpers ----------

def _own_seller(db, user_id, approved: bool = True) -> Seller:
    s = db.scalar(select(Seller).where(Seller.user_id == user_id))
    if not s:
        raise AppError(404, "not_a_seller", "You have not applied to sell yet.")
    if approved and s.status != "approved":
        raise AppError(403, "seller_not_approved", "Your seller account is not approved yet." if s.status == "pending"
                       else "Your seller account cannot sell at the moment.")
    if s.status == "approved":  # every route of an approved seller, including the read-only ones, needs 2-step verification
        require_mfa_set_up(db.get(User, user_id))
    return s


def _on_sale():
    """Listings a buyer may see: active, not removed, from an approved seller whose account is active."""
    return (select(Product, Seller).join(Seller, Seller.id == Product.seller_id).join(User, User.id == Seller.user_id)
            .where(Product.active.is_(True), Product.removed_reason.is_(None), Seller.status == "approved", User.status == "active"))


def _check_not_pesticide(*texts: str) -> None:
    if any(PESTICIDE.search(t or "") for t in texts):
        raise bad_request("Pesticides and other crop-protection chemicals cannot be sold on AgriMind.", "pesticide_not_allowed")


# ---------- browsing ----------

@router.get("/shop/products")
def list_products(q: str | None = Query(default=None, max_length=80), category: str | None = None,
                  state: str | None = Query(default=None, max_length=80), district: str | None = Query(default=None, max_length=80),
                  sort: str = Query(default="newest", pattern="^(newest|price_low|price_high)$"),
                  page: int = Query(default=1, ge=1, le=500), _: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    query = _on_sale()
    if q:
        like = f"%{q.lower().replace('%', '').replace('_', '')}%"
        query = query.where(or_(func.lower(Product.title).like(like), func.lower(Product.description).like(like),
                                func.lower(Seller.business_name).like(like)))
    if category:
        query = query.where(Product.category == category)
    if state:
        query = query.where(func.lower(Seller.state) == state.lower())
    if district:
        query = query.where(func.lower(Seller.district) == district.lower())
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    order = {"newest": Product.created_at.desc(), "price_low": Product.price_paise.asc(), "price_high": Product.price_paise.desc()}[sort]
    rows = db.execute(query.order_by(order, Product.id).offset((page - 1) * 24).limit(24)).all()
    ratings = _ratings(db, [p.id for p, _ in rows])
    return {"items": [product_out(p, s, ratings.get(p.id)) for p, s in rows], "total": total, "page": page, "page_size": 24,
            "categories": CATEGORIES}


@router.get("/shop/products/{product_id}")
def get_product(product_id: uuid.UUID, _: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    row = db.execute(_on_sale().where(Product.id == product_id)).first()
    if not row:
        raise not_found("Product")
    p, s = row
    reviews = db.scalars(select(ProductReview).where(ProductReview.product_id == p.id).order_by(ProductReview.created_at.desc()).limit(20))
    return {**product_out(p, s, _ratings(db, [p.id]).get(p.id)),
            "review_list": [{"rating": r.rating, "comment": r.comment, "date": r.created_at.date().isoformat()} for r in reviews]}


@router.get("/shop/products/{product_id}/photo")
def product_photo(product_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    p = db.get(Product, product_id)
    if not p or not p.photo_key:
        raise not_found("Photo")
    s = db.get(Seller, p.seller_id)
    if s.user_id != ctx.user.id and not ctx.has("platform.directory_admin") and not db.execute(_on_sale().where(Product.id == p.id)).first():
        raise not_found("Photo")
    return Response(storage.get(p.photo_key), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


class ReportIn(BaseModel):
    comment: str = PField(min_length=3, max_length=600)


@router.post("/shop/products/{product_id}/report", status_code=201)
def report_product(product_id: uuid.UUID, body: ReportIn, ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    if not db.execute(_on_sale().where(Product.id == product_id)).first():
        raise not_found("Product")
    limiter.hit(f"shop-report:{ctx.user.id}", 10, 3600)
    db.add(ProductReport(product_id=product_id, reporter_id=ctx.user.id, comment=body.comment))
    db.commit()
    return {"message": "Thank you. An admin will check this listing."}


# ---------- ordering ----------

class LineIn(BaseModel):
    product_id: uuid.UUID
    quantity: int = PField(ge=1, le=1000)
    price_paise: int = PField(ge=1)  # what the buyer saw; a changed price must be confirmed again


class CheckoutIn(BaseModel):
    items: list[LineIn] = PField(min_length=1, max_length=30)
    name: str = PField(min_length=2, max_length=120)
    phone: str = PField(pattern=PHONE)
    address: str = PField(min_length=8, max_length=600)
    pincode: str = PField(pattern=r"^[A-Za-z0-9 \-]{3,12}$")


def _checkout_result(db, orders) -> dict:
    return {"orders": [order_out(db, o, "buyer") for o in orders]}


@router.post("/shop/orders", status_code=201)
def place_order(body: CheckoutIn, idempotency_key: str = Header(min_length=8, max_length=64),
                ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    existing = list(db.scalars(select(ShopOrder).where(ShopOrder.buyer_id == ctx.user.id, ShopOrder.checkout_key == idempotency_key)))
    if existing:  # the same request sent twice (double tap, retry on a weak network)
        return _checkout_result(db, existing)
    limiter.hit(f"shop-order:{ctx.user.id}", 20, 3600)
    wanted: dict[uuid.UUID, LineIn] = {}
    for line in body.items:
        if line.product_id in wanted:
            raise bad_request("Each product may appear only once in the cart.", "duplicate_line")
        wanted[line.product_id] = line
    by_seller: dict[uuid.UUID, list[tuple[Product, Seller, LineIn]]] = {}
    for pid, line in wanted.items():
        row = db.execute(_on_sale().where(Product.id == pid)).first()
        if not row:
            raise AppError(409, "unavailable", "A product in your cart is no longer for sale.", {"product_id": str(pid)})
        p, s = row
        if s.user_id == ctx.user.id:
            raise bad_request("You cannot order your own product.", "own_product")
        if p.price_paise != line.price_paise:
            raise AppError(409, "price_changed", f"The price of {p.title} has changed. Please check your cart.",
                           {"product_id": str(pid), "price_paise": p.price_paise})
        by_seller.setdefault(s.id, []).append((p, s, line))

    orders = []
    try:
        for seller_id, lines in by_seller.items():
            for p, _, line in lines:
                # one statement, so two buyers can never both take the last bag
                taken = db.execute(update(Product).where(Product.id == p.id, Product.stock >= line.quantity)
                                   .values(stock=Product.stock - line.quantity))
                if taken.rowcount != 1:
                    left = db.scalar(select(Product.stock).where(Product.id == p.id))
                    raise AppError(409, "out_of_stock", f"Only {left} left of {p.title}.", {"product_id": str(p.id), "stock": left})
            o = ShopOrder(buyer_id=ctx.user.id, seller_id=seller_id, checkout_key=idempotency_key,
                          total_paise=sum(p.price_paise * line.quantity for p, _, line in lines),
                          ship_name=body.name, ship_phone=body.phone, ship_address=body.address, ship_pincode=body.pincode)
            db.add(o)
            db.flush()
            for p, _, line in lines:
                db.add(ShopOrderItem(order_id=o.id, product_id=p.id, title=p.title, unit=p.unit, price_paise=p.price_paise,
                                     quantity=line.quantity))
            notify(db, lines[0][1].user_id, "order", "New order",
                   f"Order {str(o.id)[:8].upper()} for ₹{o.total_paise / 100:,.2f}, cash on delivery.", link="/shop?tab=selling")
            orders.append(o)
        db.commit()
    except AppError:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        existing = list(db.scalars(select(ShopOrder).where(ShopOrder.buyer_id == ctx.user.id, ShopOrder.checkout_key == idempotency_key)))
        if existing:
            return _checkout_result(db, existing)
        raise
    return _checkout_result(db, orders)


@router.get("/shop/orders")
def my_orders(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(ShopOrder).where(ShopOrder.buyer_id == ctx.user.id).order_by(ShopOrder.created_at.desc()).limit(100))
    return {"items": [order_out(db, o, "buyer") for o in rows]}


def _move(db, order: ShopOrder, new: str, note: str | None) -> None:
    """Changes the status only if nobody else changed it first, and returns stock when the order will not be fulfilled."""
    done = db.execute(update(ShopOrder).where(ShopOrder.id == order.id, ShopOrder.status == order.status).values(status=new, status_note=note))
    if done.rowcount != 1:
        db.rollback()
        raise AppError(409, "order_changed", "This order was just updated. Reload and try again.")
    if new in RETURNS_STOCK:
        for item in db.scalars(select(ShopOrderItem).where(ShopOrderItem.order_id == order.id)):
            db.execute(update(Product).where(Product.id == item.product_id).values(stock=Product.stock + item.quantity))
    db.refresh(order)


class StatusIn(BaseModel):
    status: str = PField(pattern="^(accepted|rejected|shipped|delivered|cancelled)$")
    note: str | None = PField(default=None, max_length=500)


@router.post("/shop/orders/{order_id}/cancel")
def cancel_order(order_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    o = db.get(ShopOrder, order_id)
    if not o or o.buyer_id != ctx.user.id:
        raise not_found("Order")
    if o.status not in BUYER_CAN_CANCEL:
        raise AppError(409, "cannot_cancel", "This order can no longer be cancelled. Please call the seller.")
    _move(db, o, "cancelled", "Cancelled by the buyer")
    notify(db, db.get(Seller, o.seller_id).user_id, "order", "Order cancelled",
           f"Order {str(o.id)[:8].upper()} was cancelled by the buyer.", link="/shop?tab=selling")
    db.commit()
    return order_out(db, o, "buyer")


class ReviewIn(BaseModel):
    product_id: uuid.UUID
    rating: int = PField(ge=1, le=5)
    comment: str | None = PField(default=None, max_length=600)


@router.post("/shop/orders/{order_id}/review", status_code=201)
def review(order_id: uuid.UUID, body: ReviewIn, ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    o = db.get(ShopOrder, order_id)
    if not o or o.buyer_id != ctx.user.id:
        raise not_found("Order")
    if o.status != "delivered":
        raise AppError(409, "not_delivered", "You can review after the order is delivered.")
    if not db.scalar(select(ShopOrderItem.id).where(ShopOrderItem.order_id == o.id, ShopOrderItem.product_id == body.product_id)):
        raise not_found("Product in this order")
    db.add(ProductReview(order_id=o.id, buyer_id=ctx.user.id, **body.model_dump()))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "already_reviewed", "You have already reviewed this product for this order.")
    return {"ok": True}


# ---------- selling ----------

class SellerIn(BaseModel):
    business_name: str = PField(min_length=3, max_length=160)
    phone: str = PField(pattern=PHONE)
    address: str = PField(min_length=8, max_length=600)
    state: str = PField(min_length=2, max_length=80)
    district: str = PField(min_length=2, max_length=80)
    licence_no: str | None = PField(default=None, max_length=60)
    gst_no: str | None = PField(default=None, max_length=20)


@router.get("/shop/seller")
def my_seller(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    s = db.scalar(select(Seller).where(Seller.user_id == ctx.user.id))
    return {"seller": seller_private(s) if s else None, "categories": CATEGORIES}


@router.put("/shop/seller")
def apply_to_sell(body: SellerIn, ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    """Apply, or change the details. Changed details are checked again, except by a suspended seller, who stays suspended."""
    s = db.scalar(select(Seller).where(Seller.user_id == ctx.user.id))
    if s is None:
        s = Seller(user_id=ctx.user.id, **body.model_dump())
        db.add(s)
    else:
        changed = any(getattr(s, k) != v for k, v in body.model_dump().items())
        for k, v in body.model_dump().items():
            setattr(s, k, v)
        if changed and s.status != "suspended":
            s.status, s.review_note = "pending", None
    db.commit()
    return {"seller": seller_private(s)}


class ProductIn(BaseModel):
    title: str = PField(min_length=3, max_length=160)
    category: str
    description: str = PField(default="", max_length=2000)
    unit: str = PField(min_length=1, max_length=40)
    price_paise: int = PField(ge=100, le=100_000_000)
    stock: int = PField(ge=0, le=1_000_000)
    active: bool = True


def _own_product(db, product_id, seller: Seller) -> Product:
    p = db.get(Product, product_id)
    if not p or p.seller_id != seller.id:
        raise not_found("Product")
    return p


def _check_product(body: ProductIn) -> None:
    if body.category not in CATEGORIES:
        raise bad_request("Unknown category", "unknown_category")
    _check_not_pesticide(body.title, body.description, body.unit)


@router.get("/shop/seller/products")
def my_products(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    s = _own_seller(db, ctx.user.id, approved=False)
    rows = list(db.scalars(select(Product).where(Product.seller_id == s.id).order_by(Product.created_at.desc())))
    ratings = _ratings(db, [p.id for p in rows])
    return {"items": [product_out(p, s, ratings.get(p.id)) for p in rows]}


@router.post("/shop/seller/products", status_code=201)
def add_product(body: ProductIn, ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    s = _own_seller(db, ctx.user.id)
    _check_product(body)
    p = Product(seller_id=s.id, **body.model_dump())
    db.add(p)
    db.commit()
    return product_out(p, s)


@router.put("/shop/seller/products/{product_id}")
def edit_product(product_id: uuid.UUID, body: ProductIn, ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    s = _own_seller(db, ctx.user.id)
    p = _own_product(db, product_id, s)
    if p.removed_reason:
        raise AppError(409, "listing_removed", "An admin removed this listing, so it cannot be changed.")
    _check_product(body)
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    db.commit()
    return product_out(p, s)


@router.post("/shop/seller/products/{product_id}/photo")
async def upload_photo(product_id: uuid.UUID, file: UploadFile = File(...), ctx: AuthContext = Depends(require_verified),
                       db: DbSession = Depends(get_db)):
    s = _own_seller(db, ctx.user.id)
    p = _own_product(db, product_id, s)
    limiter.hit(f"shop-photo:{ctx.user.id}", 60, 3600)
    meta = storage.process_image_upload(await file.read(), f"products/{p.id}")
    old, p.photo_key = p.photo_key, meta["storage_key"]
    db.commit()
    if old:
        storage.delete(old)
    return product_out(p, s)


@router.get("/shop/seller/orders")
def seller_orders(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    s = _own_seller(db, ctx.user.id, approved=False)
    rows = db.scalars(select(ShopOrder).where(ShopOrder.seller_id == s.id).order_by(ShopOrder.created_at.desc()).limit(200))
    return {"items": [order_out(db, o, "seller") for o in rows]}


@router.post("/shop/seller/orders/{order_id}/status")
def set_status(order_id: uuid.UUID, body: StatusIn, ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    # A suspended seller must still be able to finish or cancel orders already placed.
    s = _own_seller(db, ctx.user.id, approved=False)
    o = db.get(ShopOrder, order_id)
    if not o or o.seller_id != s.id:
        raise not_found("Order")
    if body.status not in NEXT_BY_SELLER.get(o.status, set()):
        raise AppError(409, "invalid_transition", f"An order that is {o.status} cannot become {body.status}.")
    if body.status == "accepted" and s.status != "approved":
        raise AppError(403, "seller_not_approved", "Your seller account cannot accept orders at the moment.")
    if body.status in RETURNS_STOCK and not (body.note or "").strip():
        raise bad_request("Tell the buyer why.", "reason_required")
    _move(db, o, body.status, body.note)
    notify(db, o.buyer_id, "order", f"Your order is {body.status}",
           f"Order {str(o.id)[:8].upper()} from {s.business_name} is {body.status}." + (f" {body.note}" if body.note else ""),
           link="/shop?tab=orders")
    db.commit()
    return order_out(db, o, "seller")


# ---------- moderation ----------

admin_only = require_platform("platform.directory_admin")


class DecisionIn(BaseModel):
    status: str = PField(pattern="^(approved|rejected|suspended)$")
    reason: str = PField(min_length=3, max_length=500)


@router.get("/admin/shop")
def admin_shop(ctx: AuthContext = Depends(admin_only), db: DbSession = Depends(get_db)):
    sellers = db.scalars(select(Seller).order_by(Seller.status != "pending", Seller.created_at.desc()).limit(300))
    reports = db.execute(select(ProductReport, Product).join(Product, Product.id == ProductReport.product_id)
                         .where(ProductReport.status == "open").order_by(ProductReport.created_at).limit(100)).all()
    products = db.execute(select(Product, Seller).join(Seller, Seller.id == Product.seller_id).order_by(Product.created_at.desc()).limit(200)).all()
    return {"sellers": [seller_private(s) for s in sellers],
            "reports": [{"id": r.id, "product_id": p.id, "title": p.title, "comment": r.comment, "date": r.created_at.date().isoformat()}
                        for r, p in reports],
            "products": [product_out(p, s) for p, s in products]}


@router.post("/admin/shop/sellers/{seller_id}")
def decide_seller(seller_id: uuid.UUID, body: DecisionIn, request: Request, ctx: AuthContext = Depends(admin_only),
                  db: DbSession = Depends(get_db)):
    s = db.get(Seller, seller_id)
    if not s:
        raise not_found("Seller")
    s.status, s.review_note = body.status, body.reason
    audit(db, f"shop.seller_{body.status}", actor=ctx.user, target_type="seller", target_id=s.id, reason=body.reason, request=request)
    notify(db, s.user_id, "order", f"Seller account {body.status}", body.reason, link="/shop?tab=selling")
    db.commit()
    return seller_private(s)


class RemoveIn(BaseModel):
    reason: str = PField(min_length=3, max_length=500)


@router.post("/admin/shop/products/{product_id}/remove")
def remove_listing(product_id: uuid.UUID, body: RemoveIn, request: Request, ctx: AuthContext = Depends(admin_only),
                   db: DbSession = Depends(get_db)):
    p = db.get(Product, product_id)
    if not p:
        raise not_found("Product")
    p.removed_reason, p.active = body.reason, False
    db.execute(update(ProductReport).where(ProductReport.product_id == p.id).values(status="closed"))
    audit(db, "shop.listing_removed", actor=ctx.user, target_type="product", target_id=p.id, reason=body.reason, request=request)
    notify(db, db.get(Seller, p.seller_id).user_id, "order", "A listing was removed", f"{p.title}: {body.reason}", link="/shop?tab=selling")
    db.commit()
    return {"ok": True}


@router.post("/admin/shop/reports/{report_id}/dismiss")
def dismiss_report(report_id: uuid.UUID, body: RemoveIn, request: Request, ctx: AuthContext = Depends(admin_only),
                   db: DbSession = Depends(get_db)):
    r = db.get(ProductReport, report_id)
    if not r:
        raise not_found("Report")
    r.status = "closed"
    audit(db, "shop.report_dismissed", actor=ctx.user, target_type="product_report", target_id=r.id, reason=body.reason, request=request)
    db.commit()
    return {"ok": True}
