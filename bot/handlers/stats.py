from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.services.stats import compute_monthly_stats
from bot.services.users import ensure_user
from bot.utils.money import format_cents
from bot.keyboards.common import menu_button_kb

router = Router()


async def send_stats(message: Message, session: AsyncSession, user_id: int) -> None:
    stats = await compute_monthly_stats(session, user_id)
    if not stats:
        await message.answer("Пока нечего считать. Добавь подписки: /add", reply_markup=menu_button_kb())
        return

    lines = ["📊 <b>Расходы в месяц (эквивалент)</b>"]
    for cur, payload in stats.items():
        total_cents = int(round(payload["total_cents_f"]))
        lines.append(f"\n<b>{cur}</b>: {format_cents(total_cents, cur)}")
        for name, cents_f in payload["top5"]:
            lines.append(f"  • {name}: {format_cents(int(round(cents_f)), cur)}")
    await message.answer("\n".join(lines), reply_markup=menu_button_kb())


@router.message(Command("stats"))
async def cmd_stats(message: Message, session: AsyncSession) -> None:
    await ensure_user(session, message.from_user.id)
    await send_stats(message, session, user_id=message.from_user.id)
