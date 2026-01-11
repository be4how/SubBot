from __future__ import annotations

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import BillingPeriod, RemindType
from bot.db.repositories.categories import CategoriesRepo
from bot.db.repositories.notifications import NotificationsRepo
from bot.db.repositories.subscriptions import SubscriptionsRepo
from bot.services.notifications import ensure_notifications_for_subscription
from bot.services.users import ensure_user
from bot.utils.datetime_parse import parse_date_time_ru
from bot.utils.money import format_cents, parse_price_to_cents
from bot.utils.time import now_utc_naive, user_to_utc_naive, utc_naive_to_user
from bot.keyboards.common import menu_button_kb
from bot.utils.delta import format_time_left

router = Router()

PAGE_SIZE = 6


class EditSubFSM(StatesGroup):
    field = State()
    title = State()
    price = State()
    next_payment = State()
    category = State()


def _list_kb(page: int, items: list[tuple[int, str]], has_next: bool, cat: str) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="🗂 Фильтр", callback_data=f"sub:filter:{cat}"),
            InlineKeyboardButton(text="🏠 Меню", callback_data="nav:menu"),
        ]
    ]
    rows += [[InlineKeyboardButton(text=title, callback_data=f"sub:open:{sid}")] for sid, title in items]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"sub:list:{page-1}:{cat}"))
    nav.append(InlineKeyboardButton(text=f"Стр. {page+1}", callback_data="noop"))
    if has_next:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"sub:list:{page+1}:{cat}"))
    rows.append(nav)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _card_kb(subscription_id: int, is_active: bool) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="✏️ Изменить", callback_data=f"sub:edit:{subscription_id}"),
            InlineKeyboardButton(text="🔔 Напоминания", callback_data=f"sub:rem:{subscription_id}"),
        ],
        [
            InlineKeyboardButton(
                text=("⏸ Пауза" if is_active else "▶️ Возобновить"),
                callback_data=f"sub:toggle:{subscription_id}",
            ),
            InlineKeyboardButton(text="🗑 Удалить", callback_data=f"sub:del:{subscription_id}"),
        ],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="sub:list:0:all")],
        menu_button_kb().inline_keyboard[0],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _edit_fields_kb(subscription_id: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="Название", callback_data=f"sub:editf:{subscription_id}:title")],
        [InlineKeyboardButton(text="Цена", callback_data=f"sub:editf:{subscription_id}:price")],
        [InlineKeyboardButton(text="Следующая оплата", callback_data=f"sub:editf:{subscription_id}:next_payment")],
        [InlineKeyboardButton(text="Категория", callback_data=f"sub:editf:{subscription_id}:category")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"sub:open:{subscription_id}")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def render_card_text(session: AsyncSession, user_id: int, subscription_id: int, tz: str) -> str | None:
    sub = await SubscriptionsRepo(session).get(user_id, subscription_id)
    if not sub:
        return None
    await session.refresh(sub, attribute_names=["category"])
    when_local = utc_naive_to_user(sub.next_payment_at, tz)
    left = format_time_left(sub.next_payment_at, now_utc_naive())
    return (
        f"<b>{sub.title}</b>\n"
        f"Сумма: <b>{format_cents(sub.price_cents, sub.currency)}</b>\n"
        f"Период: <b>{sub.billing_period.value}</b>\n"
        f"Следующая оплата: <b>{when_local:%d.%m.%Y %H:%M}</b>\n"
        f"До списания: <b>{left}</b>\n"
        f"Категория: <b>{sub.category.name if sub.category else 'Без категории'}</b>\n"
        f"Напоминания: 3д={'ON' if sub.remind_3d else 'OFF'}, 24ч={'ON' if sub.remind_24h else 'OFF'}, 1ч={'ON' if sub.remind_1h else 'OFF'}\n"
        f"Статус: <b>{'Активна' if sub.is_active else 'Пауза'}</b>"
    )


async def send_list(message: Message, session: AsyncSession, page: int, edit: bool, cat: str = "all") -> None:
    user_id = message.chat.id
    repo = SubscriptionsRepo(session)
    category_id: int | None = None
    only_without_category = False
    if cat == "all":
        category_id = None
    elif cat == "none":
        only_without_category = True
    else:
        category_id = int(cat)

    items = await repo.list_page(
        user_id,
        offset=page * PAGE_SIZE,
        limit=PAGE_SIZE + 1,
        category_id=category_id,
        only_without_category=only_without_category,
    )
    if not items and page != 0:
        page = 0
        items = await repo.list_page(
            user_id, offset=0, limit=PAGE_SIZE + 1, category_id=category_id, only_without_category=only_without_category
        )
    if not items:
        await message.answer("Пока нет подписок в этом фильтре. Добавь: /add")
        return

    has_next = len(items) > PAGE_SIZE
    items = items[:PAGE_SIZE]
    now_utc = now_utc_naive()
    kb_items = [(s.id, f"{s.title} — {format_cents(s.price_cents, s.currency)} · {format_time_left(s.next_payment_at, now_utc)}") for s in items]
    text = "📋 <b>Мои подписки</b>\nНажми на подписку, чтобы открыть карточку."
    if edit:
        await message.edit_text(text, reply_markup=_list_kb(page, kb_items, has_next=has_next, cat=cat))
    else:
        await message.answer(text, reply_markup=_list_kb(page, kb_items, has_next=has_next, cat=cat))


@router.message(Command("list"))
async def cmd_list(message: Message, session: AsyncSession) -> None:
    await ensure_user(session, message.from_user.id)
    await send_list(message, session, page=0, edit=False, cat="all")


@router.callback_query(F.data.startswith("sub:list:"))
async def cb_list(call: CallbackQuery, session: AsyncSession) -> None:
    await ensure_user(session, call.from_user.id)
    parts = call.data.split(":")
    page = int(parts[2])
    cat = parts[3] if len(parts) > 3 else "all"
    await send_list(call.message, session, page=page, edit=True, cat=cat)
    await call.answer()


@router.callback_query(F.data.startswith("sub:filter:"))
async def cb_filter(call: CallbackQuery, session: AsyncSession) -> None:
    user_id = call.from_user.id
    await ensure_user(session, user_id)
    current = call.data.split(":")[2]
    cats = await CategoriesRepo(session).list(user_id)
    rows = [
        [InlineKeyboardButton(text=("✅ Все" if current == "all" else "Все"), callback_data="sub:list:0:all")],
        [InlineKeyboardButton(text=("✅ Без категории" if current == "none" else "Без категории"), callback_data="sub:list:0:none")],
    ]
    for c in cats[:20]:
        mark = "✅ " if current == str(c.id) else ""
        rows.append([InlineKeyboardButton(text=f"{mark}{c.name}", callback_data=f"sub:list:0:{c.id}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"sub:list:0:{current}")])
    rows.append(menu_button_kb().inline_keyboard[0])
    await call.message.edit_text("Выбери фильтр:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await call.answer()


@router.callback_query(F.data.startswith("sub:open:"))
async def cb_open(call: CallbackQuery, session: AsyncSession) -> None:
    user_id = call.from_user.id
    tz = await ensure_user(session, user_id)
    sid = int(call.data.split(":")[2])
    text = await render_card_text(session, user_id, sid, tz)
    if not text:
        await call.answer("Не найдено")
        return
    sub = await SubscriptionsRepo(session).get(user_id, sid)
    await call.message.edit_text(text, reply_markup=_card_kb(sid, sub.is_active))
    await call.answer()


@router.callback_query(F.data.startswith("sub:toggle:"))
async def cb_toggle(call: CallbackQuery, session: AsyncSession) -> None:
    user_id = call.from_user.id
    sid = int(call.data.split(":")[2])
    sub = await SubscriptionsRepo(session).get(user_id, sid)
    if not sub:
        await call.answer("Не найдено")
        return
    sub.is_active = not sub.is_active
    now_utc = now_utc_naive()
    notif_repo = NotificationsRepo(session)
    if not sub.is_active:
        await notif_repo.mark_all_scheduled_failed(sub.id, from_utc=now_utc)
    else:
        await ensure_notifications_for_subscription(session, sub, now_utc=now_utc)
    await call.answer("Ок")
    tz = await ensure_user(session, user_id)
    text = await render_card_text(session, user_id, sid, tz)
    await call.message.edit_text(text, reply_markup=_card_kb(sid, sub.is_active))


@router.callback_query(F.data.startswith("sub:del:"))
async def cb_delete(call: CallbackQuery) -> None:
    sid = int(call.data.split(":")[2])
    rows = [
        [
            InlineKeyboardButton(text="✅ Да, удалить", callback_data=f"sub:del2:{sid}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data=f"sub:open:{sid}"),
        ]
    ]
    await call.message.edit_text("Точно удалить подписку?", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await call.answer()


@router.callback_query(F.data.startswith("sub:del2:"))
async def cb_delete2(call: CallbackQuery, session: AsyncSession) -> None:
    user_id = call.from_user.id
    sid = int(call.data.split(":")[2])
    await SubscriptionsRepo(session).delete(user_id, sid)
    await call.message.edit_text("Удалил. /list")
    await call.answer()


@router.callback_query(F.data.startswith("sub:rem:"))
async def cb_reminders(call: CallbackQuery, session: AsyncSession) -> None:
    user_id = call.from_user.id
    sid = int(call.data.split(":")[2])
    sub = await SubscriptionsRepo(session).get(user_id, sid)
    if not sub:
        await call.answer("Не найдено")
        return

    def t(on: bool) -> str:
        return "✅" if on else "❌"

    rows = [
        [
            InlineKeyboardButton(text=f"{t(sub.remind_3d)} 3 дня", callback_data=f"sub:remset:{sid}:3d"),
            InlineKeyboardButton(text=f"{t(sub.remind_24h)} 24 часа", callback_data=f"sub:remset:{sid}:24h"),
            InlineKeyboardButton(text=f"{t(sub.remind_1h)} 1 час", callback_data=f"sub:remset:{sid}:1h"),
        ],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"sub:open:{sid}")],
    ]
    await call.message.edit_text("🔔 Напоминания:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await call.answer()


@router.callback_query(F.data.startswith("sub:remset:"))
async def cb_remset(call: CallbackQuery, session: AsyncSession) -> None:
    user_id = call.from_user.id
    _, _, sid_s, kind = call.data.split(":")
    sid = int(sid_s)
    sub = await SubscriptionsRepo(session).get(user_id, sid)
    if not sub:
        await call.answer("Не найдено")
        return

    notif_repo = NotificationsRepo(session)
    now_utc = now_utc_naive()

    if kind == "3d":
        sub.remind_3d = not sub.remind_3d
        if not sub.remind_3d:
            await notif_repo.mark_scheduled_for_type_failed(sub.id, RemindType.d3, from_utc=now_utc)
    elif kind == "24h":
        sub.remind_24h = not sub.remind_24h
        if not sub.remind_24h:
            await notif_repo.mark_scheduled_for_type_failed(sub.id, RemindType.h24, from_utc=now_utc)
    elif kind == "1h":
        sub.remind_1h = not sub.remind_1h
        if not sub.remind_1h:
            await notif_repo.mark_scheduled_for_type_failed(sub.id, RemindType.h1, from_utc=now_utc)

    if sub.remind_3d or sub.remind_24h or sub.remind_1h:
        await ensure_notifications_for_subscription(session, sub, now_utc=now_utc)

    await call.answer("Ок")
    await cb_reminders(call, session=session)


@router.callback_query(F.data.startswith("sub:edit:"))
async def cb_edit(call: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    user_id = call.from_user.id
    sid = int(call.data.split(":")[2])
    sub = await SubscriptionsRepo(session).get(user_id, sid)
    if not sub:
        await call.answer("Не найдено")
        return
    await state.clear()
    await state.set_state(EditSubFSM.field)
    await state.update_data(subscription_id=sid)
    await call.message.edit_text("Что изменить?", reply_markup=_edit_fields_kb(sid))
    await call.answer()


@router.callback_query(EditSubFSM.field, F.data.startswith("sub:editf:"))
async def cb_edit_field(call: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    user_id = call.from_user.id
    _, _, sid_s, field = call.data.split(":")
    sid = int(sid_s)
    if not await SubscriptionsRepo(session).get(user_id, sid):
        await call.answer("Не найдено")
        return
    await state.update_data(subscription_id=sid, field=field)
    if field == "title":
        await state.set_state(EditSubFSM.title)
        await call.message.answer("Введи новое название:")
    elif field == "price":
        await state.set_state(EditSubFSM.price)
        await call.message.answer("Введи новую цену (например 199.90):")
    elif field == "next_payment":
        await state.set_state(EditSubFSM.next_payment)
        await call.message.answer("Введи новую дату: ДД.ММ.ГГГГ ЧЧ:ММ (время можно опустить, будет 10:00).")
    elif field == "category":
        await state.set_state(EditSubFSM.category)
        cats = await CategoriesRepo(session).list(user_id)
        rows = [[InlineKeyboardButton(text="Без категории", callback_data="sub:cat:none")]]
        for c in cats[:10]:
            rows.append([InlineKeyboardButton(text=c.name, callback_data=f"sub:cat:{c.id}")])
        await call.message.answer("Выбери категорию:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await call.answer()


@router.message(EditSubFSM.title)
async def edit_title(message: Message, state: FSMContext, session: AsyncSession) -> None:
    user_id = message.from_user.id
    title = (message.text or "").strip()
    if len(title) < 2:
        await message.answer("Слишком коротко. Введи ещё раз.")
        return
    data = await state.get_data()
    sid = int(data["subscription_id"])
    await SubscriptionsRepo(session).update_fields(user_id, sid, title=title)
    await state.clear()
    await message.answer("✅ Обновил. /list")


@router.message(EditSubFSM.price)
async def edit_price(message: Message, state: FSMContext, session: AsyncSession) -> None:
    user_id = message.from_user.id
    try:
        cents = parse_price_to_cents(message.text or "")
    except ValueError:
        await message.answer("Не понимаю цену. Пример: 199.90")
        return
    data = await state.get_data()
    sid = int(data["subscription_id"])
    await SubscriptionsRepo(session).update_fields(user_id, sid, price_cents=cents)
    await state.clear()
    await message.answer("✅ Обновил. /list")


@router.message(EditSubFSM.next_payment)
async def edit_next_payment(message: Message, state: FSMContext, session: AsyncSession) -> None:
    user_id = message.from_user.id
    tz = await ensure_user(session, user_id)
    try:
        local = parse_date_time_ru(message.text or "")
    except ValueError:
        await message.answer("Не понимаю дату. Пример: 25.12.2026 10:00")
        return
    next_utc = user_to_utc_naive(local, tz)
    if next_utc <= now_utc_naive():
        await message.answer("Дата в прошлом. Введи будущую дату.")
        return
    data = await state.get_data()
    sid = int(data["subscription_id"])
    await SubscriptionsRepo(session).update_fields(user_id, sid, next_payment_at=next_utc)
    sub = await SubscriptionsRepo(session).get(user_id, sid)
    if sub:
        await NotificationsRepo(session).mark_all_scheduled_failed(sub.id, from_utc=now_utc_naive())
        await ensure_notifications_for_subscription(session, sub, now_utc=now_utc_naive())
    await state.clear()
    await message.answer("✅ Обновил. /list")


@router.callback_query(EditSubFSM.category, F.data.startswith("sub:cat:"))
async def edit_category(call: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    user_id = call.from_user.id
    arg = call.data.split(":")[2]
    data = await state.get_data()
    sid = int(data["subscription_id"])
    category_id = None if arg == "none" else int(arg)
    await SubscriptionsRepo(session).update_fields(user_id, sid, category_id=category_id)
    await state.clear()
    await call.message.answer("✅ Обновил. /list")
    await call.answer()


@router.callback_query(F.data == "noop")
async def cb_noop(call: CallbackQuery) -> None:
    await call.answer()
