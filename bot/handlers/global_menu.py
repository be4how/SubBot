from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.keyboards.menu import main_menu_kb
from bot.keyboards.reply_menu import main_menu_reply_kb
from bot.services.users import ensure_user

router = Router()


async def _show_menus(message: Message) -> None:
    await message.answer("Меню:", reply_markup=main_menu_reply_kb())


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await ensure_user(session, message.from_user.id)
    await state.clear()
    await _show_menus(message)


@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await ensure_user(session, message.from_user.id)
    await state.clear()
    await message.answer(
        "Привет! Я бот для учета подписок. Добавляй подписки, я посчитаю расходы и напомню о списаниях.",
        reply_markup=main_menu_reply_kb(),
    )


@router.message(F.text == "➕ Добавить подписку")
@router.message(F.text == "📋 Мои подписки")
@router.message(F.text == "🗂 Категории")
@router.message(F.text == "📊 Статистика")
@router.message(F.text == "⚙️ Настройки")
@router.message(F.text == "🏠 Меню")
async def reply_menu_buttons(message: Message, state: FSMContext, session: AsyncSession) -> None:
    text = (message.text or "").strip()
    await ensure_user(session, message.from_user.id)
    await state.clear()

    if text == "➕ Добавить подписку":
        from bot.handlers.subscriptions_add import start_add_flow

        await start_add_flow(message, state, session, user_id=message.from_user.id)
        return
    if text == "📋 Мои подписки":
        from bot.handlers.subscriptions_list import send_list

        await send_list(message, session, page=0, edit=False, cat="all")
        return
    if text == "🗂 Категории":
        from bot.handlers.categories import send_categories_list

        await send_categories_list(message, session, edit=False)
        return
    if text == "📊 Статистика":
        from bot.handlers.stats import send_stats

        await send_stats(message, session, user_id=message.from_user.id)
        return
    if text == "⚙️ Настройки":
        from bot.handlers.settings import send_settings

        await send_settings(message, session, user_id=message.from_user.id)
        return
    if text == "🏠 Меню":
        await _show_menus(message)
