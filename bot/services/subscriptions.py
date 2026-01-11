from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import Subscription
from bot.db.repositories.notifications import NotificationsRepo
from bot.services.billing import compute_next_payment_at
from bot.services.notifications import ensure_notifications_for_subscription


async def advance_due_subscriptions(session: AsyncSession, now_utc: datetime, limit: int = 200) -> int:
    stmt = (
        select(Subscription)
        .where(Subscription.is_active == True, Subscription.next_payment_at <= now_utc)  # noqa: E712
        .order_by(Subscription.next_payment_at.asc())
        .limit(limit)
    )
    res = await session.execute(stmt)
    subs = list(res.scalars().all())
    if not subs:
        return 0

    notif_repo = NotificationsRepo(session)
    advanced = 0
    for sub in subs:
        await notif_repo.mark_pending_for_subscription_failed(sub.id, before_utc=now_utc)

        next_at = sub.next_payment_at
        while next_at <= now_utc:
            next_at = compute_next_payment_at(next_at, sub.billing_period, sub.custom_days)
        sub.next_payment_at = next_at
        advanced += 1

        await ensure_notifications_for_subscription(session, sub, now_utc=now_utc)

    return advanced

