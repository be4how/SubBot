from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import NotificationLog, NotificationStatus, RemindType


class NotificationsRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_scheduled(self, subscription_id: int, remind_type: RemindType, scheduled_for_utc: datetime) -> NotificationLog:
        row = NotificationLog(subscription_id=subscription_id, remind_type=remind_type, scheduled_for=scheduled_for_utc)
        self.session.add(row)
        await self.session.flush()
        return row

    async def list_due(self, now_utc: datetime, limit: int = 100) -> list[NotificationLog]:
        stmt = (
            select(NotificationLog)
            .where(NotificationLog.status == NotificationStatus.scheduled, NotificationLog.scheduled_for <= now_utc)
            .order_by(NotificationLog.scheduled_for.asc(), NotificationLog.id.asc())
            .limit(limit)
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def mark_sent(self, notification_id: int, sent_at_utc: datetime) -> None:
        await self.session.execute(
            update(NotificationLog)
            .where(NotificationLog.id == notification_id)
            .values(status=NotificationStatus.sent, sent_at=sent_at_utc)
        )

    async def mark_failed(self, notification_id: int) -> None:
        await self.session.execute(
            update(NotificationLog).where(NotificationLog.id == notification_id).values(status=NotificationStatus.failed)
        )

    async def mark_pending_for_subscription_failed(self, subscription_id: int, before_utc: datetime) -> None:
        await self.session.execute(
            update(NotificationLog)
            .where(
                NotificationLog.subscription_id == subscription_id,
                NotificationLog.status == NotificationStatus.scheduled,
                NotificationLog.scheduled_for <= before_utc,
            )
            .values(status=NotificationStatus.failed)
        )

    async def mark_scheduled_for_type_failed(self, subscription_id: int, remind_type: RemindType, from_utc: datetime) -> None:
        await self.session.execute(
            update(NotificationLog)
            .where(
                NotificationLog.subscription_id == subscription_id,
                NotificationLog.remind_type == remind_type,
                NotificationLog.status == NotificationStatus.scheduled,
                NotificationLog.scheduled_for >= from_utc,
            )
            .values(status=NotificationStatus.failed)
        )

    async def mark_all_scheduled_failed(self, subscription_id: int, from_utc: datetime) -> None:
        await self.session.execute(
            update(NotificationLog)
            .where(
                NotificationLog.subscription_id == subscription_id,
                NotificationLog.status == NotificationStatus.scheduled,
                NotificationLog.scheduled_for >= from_utc,
            )
            .values(status=NotificationStatus.failed)
        )
