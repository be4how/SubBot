from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import NotificationLog, RemindType, Subscription
from bot.db.repositories.notifications import NotificationsRepo


def iter_reminders(subscription: Subscription) -> list[tuple[RemindType, datetime]]:
    out: list[tuple[RemindType, datetime]] = []
    if subscription.remind_3d:
        out.append((RemindType.d3, subscription.next_payment_at - timedelta(days=3)))
    if subscription.remind_24h:
        out.append((RemindType.h24, subscription.next_payment_at - timedelta(hours=24)))
    if subscription.remind_1h:
        out.append((RemindType.h1, subscription.next_payment_at - timedelta(hours=1)))
    return out


async def ensure_notifications_for_subscription(
    session: AsyncSession, subscription: Subscription, now_utc: datetime
) -> list[NotificationLog]:
    repo = NotificationsRepo(session)
    created: list[NotificationLog] = []
    for remind_type, scheduled_for in iter_reminders(subscription):
        if scheduled_for <= now_utc:
            # reminder window already missed for this billing cycle
            continue
        if scheduled_for >= subscription.next_payment_at:
            continue
        try:
            async with session.begin_nested():
                created.append(await repo.create_scheduled(subscription.id, remind_type, scheduled_for))
        except IntegrityError:
            # duplicate (uq_notif_unique) – ignore
            pass
    return created
