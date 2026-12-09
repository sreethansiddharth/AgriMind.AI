"""Mandi prices, the input shop and saved translations."""
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin, UTCDateTime, utcnow


# ---------- Market (mandi) prices ----------

class MandiPrice(IdMixin, Base):
    __tablename__ = "mandi_prices"
    __table_args__ = (UniqueConstraint("state", "district", "market", "commodity", "variety", "grade", "arrival_date"),)

    state: Mapped[str] = mapped_column(String(80), index=True)
    district: Mapped[str] = mapped_column(String(80), index=True)
    market: Mapped[str] = mapped_column(String(120))
    commodity: Mapped[str] = mapped_column(String(120), index=True)
    variety: Mapped[str] = mapped_column(String(120), default="")
    grade: Mapped[str] = mapped_column(String(60), default="")
    arrival_date: Mapped[date] = mapped_column(Date, index=True)
    min_price: Mapped[float | None] = mapped_column(Float)  # INR per quintal, as published
    max_price: Mapped[float | None] = mapped_column(Float)
    modal_price: Mapped[float] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class MarketSync(IdMixin, Base):
    __tablename__ = "market_syncs"

    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running|ok|partial|failed
    rows: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str | None] = mapped_column(String(300))


class PriceWatch(IdMixin, TimestampMixin, Base):
    __tablename__ = "price_watches"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    commodity: Mapped[str] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(80))
    district: Mapped[str | None] = mapped_column(String(80))
    direction: Mapped[str] = mapped_column(String(10))  # above|below
    target_price: Mapped[float] = mapped_column(Float)
    last_alert_date: Mapped[date | None] = mapped_column(Date)


# ---------- Input shop ----------

class Seller(IdMixin, TimestampMixin, Base):
    __tablename__ = "sellers"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    business_name: Mapped[str] = mapped_column(String(160))
    phone: Mapped[str] = mapped_column(String(20))
    address: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(80))
    district: Mapped[str] = mapped_column(String(80))
    licence_no: Mapped[str | None] = mapped_column(String(60))  # seed / fertiliser dealer licence, checked by the admin
    gst_no: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending|approved|rejected|suspended
    review_note: Mapped[str | None] = mapped_column(String(500))


class Product(IdMixin, TimestampMixin, Base):
    __tablename__ = "products"

    seller_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sellers.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(30), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    unit: Mapped[str] = mapped_column(String(40))  # "5 kg bag", "1 piece"
    price_paise: Mapped[int] = mapped_column(Integer)
    stock: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    removed_reason: Mapped[str | None] = mapped_column(String(500))  # set by an admin; the seller cannot relist it
    photo_key: Mapped[str | None] = mapped_column(String(200))


class ShopOrder(IdMixin, TimestampMixin, Base):
    __tablename__ = "shop_orders"
    __table_args__ = (UniqueConstraint("buyer_id", "checkout_key", "seller_id"),)

    buyer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    seller_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sellers.id"), index=True)
    checkout_key: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="placed", index=True)  # placed|accepted|shipped|delivered|cancelled|rejected
    total_paise: Mapped[int] = mapped_column(Integer)
    ship_name: Mapped[str] = mapped_column(String(120))
    ship_phone: Mapped[str] = mapped_column(String(20))
    ship_address: Mapped[str] = mapped_column(Text)
    ship_pincode: Mapped[str] = mapped_column(String(12))
    status_note: Mapped[str | None] = mapped_column(String(500))


class ShopOrderItem(IdMixin, Base):
    __tablename__ = "shop_order_items"

    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shop_orders.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id"))
    title: Mapped[str] = mapped_column(String(160))  # copied at order time: a later edit must not change past orders
    unit: Mapped[str] = mapped_column(String(40))
    price_paise: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)


class ProductReview(IdMixin, Base):
    __tablename__ = "product_reviews"
    __table_args__ = (UniqueConstraint("order_id", "product_id"),)

    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shop_orders.id", ondelete="CASCADE"))
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    buyer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(String(600))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ProductReport(IdMixin, Base):
    __tablename__ = "product_reports"

    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    reporter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    comment: Mapped[str] = mapped_column(String(600))
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------- Saved translations ----------

class Translation(IdMixin, Base):
    __tablename__ = "translations"
    __table_args__ = (UniqueConstraint("lang", "key"),)

    lang: Mapped[str] = mapped_column(String(12), index=True)
    key: Mapped[str] = mapped_column(String(64))  # sha256 of the English text
    source: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
