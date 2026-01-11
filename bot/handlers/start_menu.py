from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.keyboards.menu import main_menu_kb
from bot.services.users import ensure_user

router = Router()


@router.callback_query(F.data.startswith("menu:"))
async def menu_callback(call: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    action = call.data.split(":", 1)[1]
    await ensure_user(session, call.from_user.id)

    if action == "add":
        from bot.handlers.subscriptions_add import start_add_flow

        await start_add_flow(call.message, state, session, user_id=call.from_user.id)
    elif action == "list":
        from bot.handlers.subscriptions_list import send_list

        await send_list(call.message, session, page=0, edit=False, cat="all")
    elif action == "categories":
        from bot.handlers.categories import send_categories_list

        await send_categories_list(call.message, session, edit=False)
    elif action == "stats":
        from bot.handlers.stats import send_stats

        await send_stats(call.message, session, user_id=call.from_user.id)
    elif action == "settings":
        from bot.handlers.settings import send_settings

        await send_settings(call.message, session, user_id=call.from_user.id)

    await call.answer()


@router.callback_query(F.data == "nav:menu")
async def nav_menu(call: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    await ensure_user(session, call.from_user.id)
    await state.clear()
    await call.message.answer("Меню:", reply_markup=main_menu_kb())
    await call.answer()
