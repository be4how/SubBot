import enum
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from bot.db.base import Base


def utcnow() -> datetime:
    return datetime.utcnow()


class BillingPeriod(str, enum.Enum):
    weekly = "weekly"
    monthly = "monthly"
    quarterly = "quarterly"
    yearly = "yearly"
    custom_days = "custom_days"


class RemindType(str, enum.Enum):
    d3 = "3d"
    h24 = "24h"
    h1 = "1h"


class NotificationStatus(str, enum.Enum):
    scheduled = "scheduled"
    sent = "sent"
    failed = "failed"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC+03:00")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    categories: Mapped[list["Category"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    subscriptions: Mapped[list["Subscription"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_categories_user_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="categories")
    subscriptions: Mapped[list["Subscription"]] = relationship(back_populates="category")


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )

    title: Mapped[str] = mapped_column(String(128), nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="RUB", nullable=False)

    billing_period: Mapped[BillingPeriod] = mapped_column(Enum(BillingPeriod), nullable=False)
    custom_days: Mapped[int | None] = mapped_column(Integer, nullable=True)

    next_payment_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)  # UTC naive

    remind_3d: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    remind_24h: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    remind_1h: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="subscriptions")
    category: Mapped["Category"] = relationship(back_populates="subscriptions")
    notifications: Mapped[list["NotificationLog"]] = relationship(back_populates="subscription", cascade="all, delete-orphan")


class NotificationLog(Base):
    __tablename__ = "notification_logs"
    __table_args__ = (UniqueConstraint("subscription_id", "remind_type", "scheduled_for", name="uq_notif_unique"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    subscription_id: Mapped[int] = mapped_column(Integer, ForeignKey("subscriptions.id", ondelete="CASCADE"), index=True)

    remind_type: Mapped[RemindType] = mapped_column(Enum(RemindType), nullable=False)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)  # UTC naive

    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[NotificationStatus] = mapped_column(
        Enum(NotificationStatus), default=NotificationStatus.scheduled, nullable=False
    )

    subscription: Mapped["Subscription"] = relationship(back_populates="notifications")
