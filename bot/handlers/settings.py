from __future__ import annotations

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.services.users import ensure_user, set_user_timezone
from bot.keyboards.common import menu_button_kb
from bot.utils.time import now_utc_naive
from bot.utils.time import utc_naive_to_user

router = Router()


class SettingsFSM(StatesGroup):
    timezone = State()


def _settings_kb() -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="🌍 Изменить таймзону", callback_data="set:tz")]]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_settings(message: Message, session: AsyncSession, user_id: int) -> None:
    tz = await ensure_user(session, user_id)
    now_local = utc_naive_to_user(now_utc_naive(), tz)
    kb = _settings_kb()
    kb.inline_keyboard.append(menu_button_kb().inline_keyboard[0])
    await message.answer(
        f"⚙️ <b>Настройки</b>\n"
        f"Таймзона: <b>{tz}</b>\n"
        f"По вашим данным, у вас сейчас: <b>{now_local:%d.%m.%Y %H:%M}</b>\n\n"
        "Введите смещение по UTC: <b>+3</b>, <b>-5</b>, <b>+03:30</b>.\n"
        "Можно и IANA-таймзону (будет сохранено как текущий UTC-сдвиг): <b>Europe/Moscow</b>.",
        reply_markup=kb,
    )


@router.message(Command("settings"))
async def cmd_settings(message: Message, session: AsyncSession) -> None:
    await send_settings(message, session, user_id=message.from_user.id)


@router.callback_query(F.data == "set:tz")
async def cb_tz(call: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    tz = await ensure_user(session, call.from_user.id)
    await state.set_state(SettingsFSM.timezone)
    await call.message.answer(
        f"Текущая таймзона: <b>{tz}</b>\n"
        "Введи новую:\n"
        "- смещение по UTC: <b>+3</b> / <b>-5</b> / <b>+03:30</b>\n"
        "- или IANA: <b>Europe/Berlin</b> (сохраню как текущий UTC-сдвиг)"
    )
    await call.answer()


@router.message(SettingsFSM.timezone)
async def set_tz_message(message: Message, state: FSMContext, session: AsyncSession) -> None:
    text = (message.text or "").strip()
    try:
        await set_user_timezone(session, message.from_user.id, text)
    except Exception:
        await message.answer("Не похоже на валидную таймзону. Пример: Europe/Moscow")
        return
    await state.clear()
    await message.answer(f"✅ Таймзона сохранена: <b>{text}</b>")
