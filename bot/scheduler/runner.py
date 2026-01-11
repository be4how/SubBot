from __future__ import annotations

import logging
from datetime import datetime

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import joinedload

from bot.db.models import NotificationLog, NotificationStatus, Subscription
from bot.db.repositories.notifications import NotificationsRepo
from bot.services.subscriptions import advance_due_subscriptions
from bot.utils.delta import format_time_left
from bot.utils.money import format_cents
from bot.utils.time import now_utc_naive, utc_naive_to_user

logger = logging.getLogger(__name__)


class SchedulerRunner:
    def __init__(self, bot: Bot, sessionmaker: async_sessionmaker[AsyncSession]):
        self.bot = bot
        self.sessionmaker = sessionmaker
        self.scheduler = AsyncIOScheduler(timezone="UTC")

    async def start(self) -> None:
        self.scheduler.add_job(self._tick, "interval", seconds=30, max_instances=1, coalesce=True)
        self.scheduler.start()

    async def stop(self) -> None:
        self.scheduler.shutdown(wait=False)

    async def _tick(self) -> None:
        now_utc = now_utc_naive()
        async with self.sessionmaker() as session:
            try:
                await advance_due_subscriptions(session, now_utc=now_utc)
                await self._send_due_notifications(session, now_utc=now_utc)
                await session.commit()
            except Exception:
                logger.exception("Scheduler tick failed")
                await session.rollback()

    async def _send_due_notifications(self, session: AsyncSession, now_utc: datetime) -> None:
        stmt = (
            select(NotificationLog)
            .options(
                joinedload(NotificationLog.subscription).joinedload(Subscription.user),
                joinedload(NotificationLog.subscription).joinedload(Subscription.category),
            )
            .where(NotificationLog.status == NotificationStatus.scheduled, NotificationLog.scheduled_for <= now_utc)
            .order_by(NotificationLog.scheduled_for.asc(), NotificationLog.id.asc())
            .limit(200)
        )
        res = await session.execute(stmt)
        notifs = list(res.scalars().all())
        if not notifs:
            return

        notif_repo = NotificationsRepo(session)

        for notif in notifs:
            sub = notif.subscription
            if not sub or not sub.user:
                await notif_repo.mark_failed(notif.id)
                continue
            if not sub.is_active:
                await notif_repo.mark_failed(notif.id)
                continue

            user = sub.user
            when_local = utc_naive_to_user(sub.next_payment_at, user.timezone)
            left = format_time_left(sub.next_payment_at, now_utc)

            text = (
                f"🔔 <b>Напоминание</b>\n"
                f"Подписка: <b>{sub.title}</b>\n"
                f"Списание: <b>{when_local:%d.%m.%Y %H:%M}</b>\n"
                f"До списания: <b>{left}</b>\n"
                f"Сумма: <b>{format_cents(sub.price_cents, sub.currency)}</b>\n"
            )
            if sub.category:
                text += f"Категория: <b>{sub.category.name}</b>\n"
            text += f"Тип: <b>{notif.remind_type.value}</b>"

            try:
                await self.bot.send_message(chat_id=user.id, text=text, disable_web_page_preview=True)
                await notif_repo.mark_sent(notif.id, sent_at_utc=now_utc)
            except Exception:
                logger.exception("Failed to send notification notif_id=%s", notif.id)
                await notif_repo.mark_failed(notif.id)
