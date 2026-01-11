from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import Subscription
from bot.db.repositories.categories import CategoriesRepo
from bot.db.repositories.notifications import NotificationsRepo
from bot.db.repositories.subscriptions import SubscriptionsRepo
from bot.keyboards.common import menu_button_kb
from bot.services.notifications import ensure_notifications_for_subscription
from bot.services.users import ensure_user
from bot.utils.delta import format_time_left
from bot.utils.money import format_cents
from bot.utils.time import now_utc_naive, utc_naive_to_user

router = Router()


class CategoriesFSM(StatesGroup):
    creating = State()
    renaming = State()


def _cats_kb(items: list[tuple[int, str]]) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=name, callback_data=f"cat:open:{cid}")] for cid, name in items]
    rows.append([InlineKeyboardButton(text="➕ Создать", callback_data="cat:new")])
    rows.append(menu_button_kb().inline_keyboard[0])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _cat_card_kb(category_id: int, has_subs: bool, any_active: bool, any_reminders: bool) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if has_subs:
        rows.append([InlineKeyboardButton(text="📋 Подписки", callback_data=f"sub:list:0:{category_id}")])
        rows.append(
            [
                InlineKeyboardButton(
                    text=("⏸ Пауза категории" if any_active else "▶️ Возобновить категорию"),
                    callback_data=f"cat:toggle_active:{category_id}",
                ),
                InlineKeyboardButton(
                    text=("🔕 Выключить уведомления" if any_reminders else "🔔 Включить уведомления"),
                    callback_data=f"cat:toggle_notif:{category_id}",
                ),
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(text="✏️ Переименовать", callback_data=f"cat:ren:{category_id}"),
            InlineKeyboardButton(text="🗑 Удалить", callback_data=f"cat:del:{category_id}"),
        ]
    )
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="cat:list")])
    rows.append(menu_button_kb().inline_keyboard[0])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_categories_list(message: Message, session: AsyncSession, edit: bool) -> None:
    user_id = message.chat.id
    rows = await CategoriesRepo(session).list_with_counts(user_id)
    items = [(c.id, f"{c.name} ({cnt})") for c, cnt in rows]
    text = "🗂 <b>Категории</b>"
    if edit:
        await message.edit_text(text, reply_markup=_cats_kb(items))
    else:
        await message.answer(text, reply_markup=_cats_kb(items))


@router.message(Command("categories"))
async def cmd_categories(message: Message, session: AsyncSession) -> None:
    await ensure_user(session, message.from_user.id)
    await send_categories_list(message, session, edit=False)


@router.callback_query(F.data == "cat:list")
async def cb_list(call: CallbackQuery, session: AsyncSession) -> None:
    await ensure_user(session, call.from_user.id)
    await send_categories_list(call.message, session, edit=True)
    await call.answer()


@router.callback_query(F.data == "cat:new")
async def cb_new(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(CategoriesFSM.creating)
    await call.message.answer("Введи название новой категории:")
    await call.answer()


@router.message(CategoriesFSM.creating)
async def create_cat(message: Message, state: FSMContext, session: AsyncSession) -> None:
    user_id = message.from_user.id
    name = (message.text or "").strip()
    if len(name) < 2:
        await message.answer("Слишком коротко. Введи ещё раз.")
        return
    try:
        await CategoriesRepo(session).create(user_id, name)
    except IntegrityError:
        await session.rollback()
        await message.answer("Такая категория уже есть. Введи другое имя.")
        return
    await state.clear()
    await message.answer("✅ Создал. /categories")


async def _render_category(session: AsyncSession, user_id: int, category_id: int) -> tuple[str, bool, bool, bool]:
    tz = await ensure_user(session, user_id)
    cat = await CategoriesRepo(session).get(user_id, category_id)
    if not cat:
        return "Категория не найдена.", False, False, False

    agg_stmt = (
        select(
            func.count(Subscription.id),
            func.sum(case((Subscription.is_active == True, 1), else_=0)),  # noqa: E712
            func.sum(
                case(
                    (
                        or_(Subscription.remind_3d == True, Subscription.remind_24h == True, Subscription.remind_1h == True),  # noqa: E712
                        1,
                    ),
                    else_=0,
                )
            ),
        )
        .where(Subscription.user_id == user_id, Subscription.category_id == category_id)
    )
    total, active_cnt, remind_cnt = (await session.execute(agg_stmt)).one()
    total = int(total or 0)
    active_cnt = int(active_cnt or 0)
    remind_cnt = int(remind_cnt or 0)

    has_subs = total > 0
    any_active = active_cnt > 0
    any_reminders = remind_cnt > 0

    preview = await SubscriptionsRepo(session).list_page(user_id, offset=0, limit=10, category_id=category_id)
    now_utc = now_utc_naive()

    lines = [f"🗂 <b>{cat.name}</b>"]
    if has_subs:
        lines.append(f"Подписок: <b>{total}</b> · активных: <b>{active_cnt}</b> · с уведомлениями: <b>{remind_cnt}</b>")
        lines.append("")
        lines.append("<b>Подписки (превью):</b>")
        for s in preview:
            when_local = utc_naive_to_user(s.next_payment_at, tz)
            left = format_time_left(s.next_payment_at, now_utc)
            lines.append(f"• {s.title} — {format_cents(s.price_cents, s.currency)} — {when_local:%d.%m %H:%M} · {left}")
        if total > len(preview):
            lines.append("…")
    else:
        lines.append("")
        lines.append("Пока нет подписок в этой категории.")

    return "\n".join(lines), has_subs, any_active, any_reminders


@router.callback_query(F.data.startswith("cat:open:"))
async def cb_open(call: CallbackQuery, session: AsyncSession) -> None:
    user_id = call.from_user.id
    cid = int(call.data.split(":")[2])
    text, has_subs, any_active, any_reminders = await _render_category(session, user_id, cid)
    await call.message.edit_text(text, reply_markup=_cat_card_kb(cid, has_subs, any_active, any_reminders))
    await call.answer()


@router.callback_query(F.data.startswith("cat:toggle_active:"))
async def cb_toggle_active(call: CallbackQuery, session: AsyncSession) -> None:
    user_id = call.from_user.id
    cid = int(call.data.split(":")[2])
    await ensure_user(session, user_id)

    stmt = select(func.sum(case((Subscription.is_active == True, 1), else_=0))).where(  # noqa: E712
        Subscription.user_id == user_id, Subscription.category_id == cid
    )
    active_cnt = int((await session.execute(stmt)).scalar() or 0)
    new_active = active_cnt == 0

    await session.execute(
        update(Subscription)
        .where(Subscription.user_id == user_id, Subscription.category_id == cid)
        .values(is_active=new_active)
    )

    now_utc = now_utc_naive()
    notif_repo = NotificationsRepo(session)
    subs = (await session.execute(select(Subscription).where(Subscription.user_id == user_id, Subscription.category_id == cid))).scalars().all()
    if not new_active:
        for s in subs:
            await notif_repo.mark_all_scheduled_failed(s.id, from_utc=now_utc)
    else:
        for s in subs:
            if s.remind_3d or s.remind_24h or s.remind_1h:
                await ensure_notifications_for_subscription(session, s, now_utc=now_utc)

    text, has_subs, any_active, any_reminders = await _render_category(session, user_id, cid)
    await call.message.edit_text(text, reply_markup=_cat_card_kb(cid, has_subs, any_active, any_reminders))
    await call.answer("Ок")


@router.callback_query(F.data.startswith("cat:toggle_notif:"))
async def cb_toggle_notif(call: CallbackQuery, session: AsyncSession) -> None:
    user_id = call.from_user.id
    cid = int(call.data.split(":")[2])
    await ensure_user(session, user_id)

    stmt = select(
        func.sum(
            case(
                (
                    or_(Subscription.remind_3d == True, Subscription.remind_24h == True, Subscription.remind_1h == True),  # noqa: E712
                    1,
                ),
                else_=0,
            )
        )
    ).where(Subscription.user_id == user_id, Subscription.category_id == cid)
    remind_cnt = int((await session.execute(stmt)).scalar() or 0)
    new_on = remind_cnt == 0

    await session.execute(
        update(Subscription)
        .where(Subscription.user_id == user_id, Subscription.category_id == cid)
        .values(remind_3d=new_on, remind_24h=new_on, remind_1h=new_on)
    )

    now_utc = now_utc_naive()
    notif_repo = NotificationsRepo(session)
    subs = (await session.execute(select(Subscription).where(Subscription.user_id == user_id, Subscription.category_id == cid))).scalars().all()
    if not new_on:
        for s in subs:
            await notif_repo.mark_all_scheduled_failed(s.id, from_utc=now_utc)
    else:
        for s in subs:
            if s.is_active:
                await ensure_notifications_for_subscription(session, s, now_utc=now_utc)

    text, has_subs, any_active, any_reminders = await _render_category(session, user_id, cid)
    await call.message.edit_text(text, reply_markup=_cat_card_kb(cid, has_subs, any_active, any_reminders))
    await call.answer("Ок")


@router.callback_query(F.data.startswith("cat:ren:"))
async def cb_ren(call: CallbackQuery, state: FSMContext) -> None:
    cid = int(call.data.split(":")[2])
    await state.set_state(CategoriesFSM.renaming)
    await state.update_data(category_id=cid)
    await call.message.answer("Введи новое название категории:")
    await call.answer()


@router.message(CategoriesFSM.renaming)
async def ren_cat(message: Message, state: FSMContext, session: AsyncSession) -> None:
    user_id = message.from_user.id
    data = await state.get_data()
    cid = int(data["category_id"])
    name = (message.text or "").strip()
    if len(name) < 2:
        await message.answer("Слишком коротко. Введи ещё раз.")
        return
    try:
        ok = await CategoriesRepo(session).rename(user_id, cid, name)
    except IntegrityError:
        await session.rollback()
        await message.answer("Такое имя уже есть. Введи другое.")
        return
    await state.clear()
    await message.answer("✅ Переименовал." if ok else "Не найдено.")


@router.callback_query(F.data.startswith("cat:del:"))
async def cb_del(call: CallbackQuery) -> None:
    cid = int(call.data.split(":")[2])
    rows = [
        [
            InlineKeyboardButton(text="✅ Удалить", callback_data=f"cat:del2:{cid}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data=f"cat:open:{cid}"),
        ],
        menu_button_kb().inline_keyboard[0],
    ]
    await call.message.edit_text(
        "Удалить категорию? Подписки будут перенесены в «Без категории».",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )
    await call.answer()


@router.callback_query(F.data.startswith("cat:del2:"))
async def cb_del2(call: CallbackQuery, session: AsyncSession) -> None:
    user_id = call.from_user.id
    cid = int(call.data.split(":")[2])
    await CategoriesRepo(session).delete_and_detach_subscriptions(user_id, cid)
    await call.message.edit_text("Удалил. /categories", reply_markup=menu_button_kb())
    await call.answer()

