from __future__ import annotations

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.db.models import BillingPeriod
from bot.db.repositories.categories import CategoriesRepo
from bot.db.repositories.subscriptions import SubscriptionsRepo
from bot.services.notifications import ensure_notifications_for_subscription
from bot.services.users import ensure_user
from bot.utils.time import now_utc_naive


async def seed_demo_data(sessionmaker: async_sessionmaker[AsyncSession], user_id: int) -> None:
    async with sessionmaker() as session:
        await ensure_user(session, user_id)
        cats = await CategoriesRepo(session).list(user_id)
        if not cats:
            media = await CategoriesRepo(session).create(user_id, "Медиа")
            dev = await CategoriesRepo(session).create(user_id, "Разработка")
        else:
            media = cats[0]
            dev = cats[-1]

        now = now_utc_naive()
        repo = SubscriptionsRepo(session)
        s1 = await repo.create(
            user_id=user_id,
            title="YouTube Premium",
            price_cents=19900,
            currency="RUB",
            billing_period=BillingPeriod.monthly,
            custom_days=None,
            next_payment_at_utc=now + timedelta(days=4),
            category_id=media.id,
            remind_3d=True,
            remind_24h=True,
            remind_1h=True,
        )
        s2 = await repo.create(
            user_id=user_id,
            title="GitHub Copilot",
            price_cents=1000,
            currency="USD",
            billing_period=BillingPeriod.monthly,
            custom_days=None,
            next_payment_at_utc=now + timedelta(days=2),
            category_id=dev.id,
            remind_3d=True,
            remind_24h=True,
            remind_1h=False,
        )
        await ensure_notifications_for_subscription(session, s1, now_utc=now)
        await ensure_notifications_for_subscription(session, s2, now_utc=now)
        await session.commit()

