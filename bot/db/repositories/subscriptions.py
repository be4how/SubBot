from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import BillingPeriod, Subscription


class SubscriptionsRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(self, user_id: int, subscription_id: int) -> Subscription | None:
        stmt = select(Subscription).where(Subscription.user_id == user_id, Subscription.id == subscription_id)
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_page(
        self,
        user_id: int,
        offset: int,
        limit: int,
        category_id: int | None = None,
        only_without_category: bool = False,
    ) -> list[Subscription]:
        stmt = select(Subscription).where(Subscription.user_id == user_id)
        if only_without_category:
            stmt = stmt.where(Subscription.category_id.is_(None))
        elif category_id is not None:
            stmt = stmt.where(Subscription.category_id == category_id)
        stmt = stmt.order_by(Subscription.next_payment_at.asc(), Subscription.id.asc()).offset(offset).limit(limit)
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def create(
        self,
        user_id: int,
        title: str,
        price_cents: int,
        currency: str,
        billing_period: BillingPeriod,
        custom_days: int | None,
        next_payment_at_utc: datetime,
        category_id: int | None,
        remind_3d: bool,
        remind_24h: bool,
        remind_1h: bool,
        notes: str | None = None,
    ) -> Subscription:
        sub = Subscription(
            user_id=user_id,
            category_id=category_id,
            title=title.strip(),
            price_cents=price_cents,
            currency=currency.strip().upper(),
            billing_period=billing_period,
            custom_days=custom_days,
            next_payment_at=next_payment_at_utc,
            remind_3d=remind_3d,
            remind_24h=remind_24h,
            remind_1h=remind_1h,
            notes=notes,
        )
        self.session.add(sub)
        await self.session.flush()
        return sub

    async def update_fields(self, user_id: int, subscription_id: int, **fields) -> bool:
        allowed = {
            "title",
            "price_cents",
            "currency",
            "billing_period",
            "custom_days",
            "next_payment_at",
            "category_id",
            "remind_3d",
            "remind_24h",
            "remind_1h",
            "is_active",
            "notes",
        }
        fields = {k: v for k, v in fields.items() if k in allowed}
        if not fields:
            return False
        stmt = (
            update(Subscription)
            .where(Subscription.user_id == user_id, Subscription.id == subscription_id)
            .values(**fields)
        )
        res = await self.session.execute(stmt)
        return res.rowcount > 0

    async def delete(self, user_id: int, subscription_id: int) -> None:
        await self.session.execute(
            delete(Subscription).where(Subscription.user_id == user_id, Subscription.id == subscription_id)
        )
