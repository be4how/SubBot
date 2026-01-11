from __future__ import annotations

from dataclasses import asdict, dataclass

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import BillingPeriod
from bot.db.repositories.categories import CategoriesRepo
from bot.db.repositories.subscriptions import SubscriptionsRepo
from bot.services.billing import compute_next_payment_at
from bot.services.notifications import ensure_notifications_for_subscription
from bot.services.users import ensure_user
from bot.utils.datetime_parse import parse_date_time_ru
from bot.utils.money import format_cents, parse_price_to_cents
from bot.utils.time import now_utc_naive, user_to_utc_naive, utc_naive_to_user

router = Router()


class AddSubFSM(StatesGroup):
    title = State()
    price = State()
    currency = State()
    period = State()
    custom_days = State()
    next_payment = State()
    shift_past = State()
    category = State()
    category_new = State()
    reminders = State()
    confirm = State()


@dataclass(slots=True)
class DraftSub:
    title: str | None = None
    price_cents: int | None = None
    currency: str = "RUB"
    billing_period: str | None = None
    custom_days: int | None = None
    next_payment_local_text: str | None = None
    category_id: int | None = None
    remind_3d: bool = True
    remind_24h: bool = True
    remind_1h: bool = True


async def _get_draft(state: FSMContext) -> DraftSub:
    data = await state.get_data()
    return DraftSub(**data.get("draft", {}))


async def _set_draft(state: FSMContext, draft: DraftSub) -> None:
    await state.update_data(draft=asdict(draft))


def _nav_row(back: bool) -> list[InlineKeyboardButton]:
    row: list[InlineKeyboardButton] = []
    if back:
        row.append(InlineKeyboardButton(text="⬅️ Назад", callback_data="addsub:nav:back"))
    row.append(InlineKeyboardButton(text="❌ Отмена", callback_data="addsub:nav:cancel"))
    row.append(InlineKeyboardButton(text="🏠 Меню", callback_data="nav:menu"))
    return row


def _nav_kb(back: bool) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[_nav_row(back)])


def _currency_kb() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="RUB", callback_data="addsub:cur:RUB"),
            InlineKeyboardButton(text="USD", callback_data="addsub:cur:USD"),
            InlineKeyboardButton(text="EUR", callback_data="addsub:cur:EUR"),
        ],
        [InlineKeyboardButton(text="Другая (ввести)", callback_data="addsub:cur:OTHER")],
        _nav_row(back=True),
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _period_kb() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="Неделя", callback_data="addsub:per:weekly"),
            InlineKeyboardButton(text="Месяц", callback_data="addsub:per:monthly"),
        ],
        [
            InlineKeyboardButton(text="Квартал", callback_data="addsub:per:quarterly"),
            InlineKeyboardButton(text="Год", callback_data="addsub:per:yearly"),
        ],
        [InlineKeyboardButton(text="Свой (в днях)", callback_data="addsub:per:custom_days")],
        _nav_row(back=True),
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _reminders_kb(draft: DraftSub) -> InlineKeyboardMarkup:
    def t(on: bool) -> str:
        return "✅" if on else "❌"

    rows = [
        [
            InlineKeyboardButton(text=f"{t(draft.remind_3d)} 3 дня", callback_data="addsub:rem:3d"),
            InlineKeyboardButton(text=f"{t(draft.remind_24h)} 24 часа", callback_data="addsub:rem:24h"),
            InlineKeyboardButton(text=f"{t(draft.remind_1h)} 1 час", callback_data="addsub:rem:1h"),
        ],
        [InlineKeyboardButton(text="Далее ➡️", callback_data="addsub:rem:next")],
        _nav_row(back=True),
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _confirm_kb() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="✅ Сохранить", callback_data="addsub:ok"),
            InlineKeyboardButton(text="✏️ Изменить", callback_data="addsub:edit"),
        ],
        [
            InlineKeyboardButton(text="⬅️ Назад", callback_data="addsub:nav:back"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="addsub:cancel"),
        ],
        [InlineKeyboardButton(text="🏠 Меню", callback_data="nav:menu")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _shift_kb() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="✅ Перенести", callback_data="addsub:shift:yes"),
            InlineKeyboardButton(text="❌ Ввести заново", callback_data="addsub:shift:no"),
        ],
        _nav_row(back=True),
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _send_category_step(message: Message, session: AsyncSession, user_id: int) -> None:
    cats = await CategoriesRepo(session).list(user_id)
    rows: list[list[InlineKeyboardButton]] = [[InlineKeyboardButton(text="Без категории", callback_data="addsub:cat:none")]]
    for c in cats[:10]:
        rows.append([InlineKeyboardButton(text=c.name, callback_data=f"addsub:cat:{c.id}")])
    rows.append([InlineKeyboardButton(text="➕ Создать новую", callback_data="addsub:cat:new")])
    rows.append(_nav_row(back=True))
    await message.answer("Шаг 7/8. Выбери категорию:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


async def _render_summary(session: AsyncSession, user_id: int, tz: str, draft: DraftSub) -> str:
    category_name = "Без категории"
    if draft.category_id:
        cat = await CategoriesRepo(session).get(user_id, draft.category_id)
        category_name = cat.name if cat else "Без категории"

    next_local = parse_date_time_ru(draft.next_payment_local_text or "")
    next_utc = user_to_utc_naive(next_local, tz)
    next_local_norm = utc_naive_to_user(next_utc, tz)

    period = draft.billing_period or "—"
    if period == "custom_days":
        period = f"custom_days ({draft.custom_days}d)"

    return (
        "<b>Проверь подписку</b>\n"
        f"Название: <b>{draft.title}</b>\n"
        f"Цена: <b>{format_cents(draft.price_cents or 0, draft.currency)}</b>\n"
        f"Период: <b>{period}</b>\n"
        f"Следующая оплата: <b>{next_local_norm:%d.%m.%Y %H:%M}</b>\n"
        f"Категория: <b>{category_name}</b>\n"
        f"Напоминания: 3д={'ON' if draft.remind_3d else 'OFF'}, 24ч={'ON' if draft.remind_24h else 'OFF'}, 1ч={'ON' if draft.remind_1h else 'OFF'}"
    )


async def start_add_flow(message: Message, state: FSMContext, session: AsyncSession, user_id: int) -> None:
    tz = await ensure_user(session, user_id)
    await state.clear()
    await _set_draft(state, DraftSub())
    await state.set_state(AddSubFSM.title)
    await message.answer(f"Шаг 1/8. Введи название подписки.\nТаймзона: <b>{tz}</b>", reply_markup=_nav_kb(back=False))


@router.message(Command("add"))
async def cmd_add(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await start_add_flow(message, state, session, user_id=message.from_user.id)


@router.message(AddSubFSM.title)
async def add_title(message: Message, state: FSMContext) -> None:
    title = (message.text or "").strip()
    if len(title) < 2:
        await message.answer("Название слишком короткое. Введи ещё раз.", reply_markup=_nav_kb(back=False))
        return
    draft = await _get_draft(state)
    draft.title = title
    await _set_draft(state, draft)
    await state.set_state(AddSubFSM.price)
    await message.answer("Шаг 2/8. Введи цену (например: 199 или 199.90).", reply_markup=_nav_kb(back=True))


@router.message(AddSubFSM.price)
async def add_price(message: Message, state: FSMContext) -> None:
    try:
        cents = parse_price_to_cents(message.text or "")
    except ValueError:
        await message.answer("Не понимаю цену. Пример: 199.90", reply_markup=_nav_kb(back=True))
        return
    draft = await _get_draft(state)
    draft.price_cents = cents
    await _set_draft(state, draft)
    await state.set_state(AddSubFSM.currency)
    await message.answer("Шаг 3/8. Выбери валюту:", reply_markup=_currency_kb())


@router.callback_query(AddSubFSM.currency, F.data.startswith("addsub:cur:"))
async def pick_currency(call: CallbackQuery, state: FSMContext) -> None:
    cur = call.data.split(":")[2]
    draft = await _get_draft(state)
    if cur == "OTHER":
        await call.message.answer("Введи валюту (например: GBP).", reply_markup=_nav_kb(back=True))
        await call.answer()
        return
    draft.currency = cur
    await _set_draft(state, draft)
    await state.set_state(AddSubFSM.period)
    await call.message.answer("Шаг 4/8. Период списания:", reply_markup=_period_kb())
    await call.answer()


@router.message(AddSubFSM.currency)
async def currency_text(message: Message, state: FSMContext) -> None:
    cur = (message.text or "").strip().upper()
    if not (1 <= len(cur) <= 8) or not cur.isalnum():
        await message.answer("Неверная валюта. Пример: USD", reply_markup=_nav_kb(back=True))
        return
    draft = await _get_draft(state)
    draft.currency = cur
    await _set_draft(state, draft)
    await state.set_state(AddSubFSM.period)
    await message.answer("Шаг 4/8. Период списания:", reply_markup=_period_kb())


@router.callback_query(AddSubFSM.period, F.data.startswith("addsub:per:"))
async def pick_period(call: CallbackQuery, state: FSMContext) -> None:
    period = call.data.split(":")[2]
    draft = await _get_draft(state)
    draft.billing_period = period
    await _set_draft(state, draft)
    await call.answer()
    if period == "custom_days":
        await state.set_state(AddSubFSM.custom_days)
        await call.message.answer("Шаг 5/8. Введи период в днях (например: 10).", reply_markup=_nav_kb(back=True))
        return
    await state.set_state(AddSubFSM.next_payment)
    await call.message.answer(
        "Шаг 5/8. Следующая дата оплаты: ДД.ММ.ГГГГ ЧЧ:ММ (время можно опустить, будет 10:00).",
        reply_markup=_nav_kb(back=True),
    )


@router.message(AddSubFSM.custom_days)
async def custom_days(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    try:
        days = int(raw)
    except ValueError:
        await message.answer("Нужно число дней, например 10.", reply_markup=_nav_kb(back=True))
        return
    if days < 1 or days > 3650:
        await message.answer("Введи число от 1 до 3650.", reply_markup=_nav_kb(back=True))
        return
    draft = await _get_draft(state)
    draft.custom_days = days
    await _set_draft(state, draft)
    await state.set_state(AddSubFSM.next_payment)
    await message.answer(
        "Шаг 6/8. Следующая дата оплаты: ДД.ММ.ГГГГ ЧЧ:ММ (время можно опустить, будет 10:00).",
        reply_markup=_nav_kb(back=True),
    )


@router.message(AddSubFSM.next_payment)
async def next_payment(message: Message, state: FSMContext, session: AsyncSession) -> None:
    user_id = message.from_user.id
    tz = await ensure_user(session, user_id)
    try:
        local = parse_date_time_ru(message.text or "")
    except ValueError:
        await message.answer("Не понимаю дату. Пример: 25.12.2026 10:00", reply_markup=_nav_kb(back=True))
        return

    next_utc = user_to_utc_naive(local, tz)
    now_utc = now_utc_naive()
    if next_utc <= now_utc:
        draft = await _get_draft(state)
        if not draft.billing_period:
            await message.answer("Дата в прошлом. Введи будущую дату.", reply_markup=_nav_kb(back=True))
            return
        period = BillingPeriod(draft.billing_period)
        custom_days_value = draft.custom_days if period == BillingPeriod.custom_days else None
        shifted = next_utc
        while shifted <= now_utc:
            shifted = compute_next_payment_at(shifted, period, custom_days_value)
        shifted_local = utc_naive_to_user(shifted, tz)
        await state.set_state(AddSubFSM.shift_past)
        await state.update_data(shifted_next_payment_utc=shifted.isoformat())
        await message.answer(
            f"Дата в прошлом.\nПеренести на ближайшую будущую: <b>{shifted_local:%d.%m.%Y %H:%M}</b>?",
            reply_markup=_shift_kb(),
        )
        return

    draft = await _get_draft(state)
    draft.next_payment_local_text = (message.text or "").strip()
    await _set_draft(state, draft)
    await state.set_state(AddSubFSM.category)
    await _send_category_step(message, session, user_id=user_id)


@router.callback_query(AddSubFSM.shift_past, F.data.startswith("addsub:shift:"))
async def shift_past(call: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    decision = call.data.split(":")[2]
    if decision == "no":
        await state.set_state(AddSubFSM.next_payment)
        await call.message.answer("Ок. Введи новую дату оплаты: ДД.ММ.ГГГГ ЧЧ:ММ", reply_markup=_nav_kb(back=True))
        await call.answer()
        return

    data = await state.get_data()
    shifted = data.get("shifted_next_payment_utc")
    if not shifted:
        await state.set_state(AddSubFSM.next_payment)
        await call.message.answer("Не смог восстановить дату. Введи дату ещё раз.", reply_markup=_nav_kb(back=True))
        await call.answer()
        return

    from datetime import datetime as _dt

    shifted_utc = _dt.fromisoformat(shifted)
    user_id = call.from_user.id
    tz = await ensure_user(session, user_id)
    shifted_local = utc_naive_to_user(shifted_utc, tz)

    draft = await _get_draft(state)
    draft.next_payment_local_text = shifted_local.strftime("%d.%m.%Y %H:%M")
    await _set_draft(state, draft)
    await state.set_state(AddSubFSM.category)
    await _send_category_step(call.message, session, user_id=user_id)
    await call.answer()


@router.callback_query(AddSubFSM.category, F.data.startswith("addsub:cat:"))
async def pick_category(call: CallbackQuery, state: FSMContext) -> None:
    arg = call.data.split(":")[2]
    if arg == "new":
        await state.set_state(AddSubFSM.category_new)
        await call.message.answer("Введи название новой категории:", reply_markup=_nav_kb(back=True))
        await call.answer()
        return

    draft = await _get_draft(state)
    draft.category_id = None if arg == "none" else int(arg)
    await _set_draft(state, draft)
    await state.set_state(AddSubFSM.reminders)
    await call.message.answer("Шаг 8/8. Настройки напоминаний:", reply_markup=_reminders_kb(draft))
    await call.answer()


@router.message(AddSubFSM.category_new)
async def new_category_text(message: Message, state: FSMContext, session: AsyncSession) -> None:
    name = (message.text or "").strip()
    if len(name) < 2:
        await message.answer("Слишком коротко. Введи название категории ещё раз.", reply_markup=_nav_kb(back=True))
        return
    user_id = message.from_user.id
    cat = await CategoriesRepo(session).create(user_id, name)
    draft = await _get_draft(state)
    draft.category_id = cat.id
    await _set_draft(state, draft)
    await state.set_state(AddSubFSM.reminders)
    await message.answer("Шаг 8/8. Настройки напоминаний:", reply_markup=_reminders_kb(draft))


@router.callback_query(AddSubFSM.reminders, F.data.startswith("addsub:rem:"))
async def toggle_reminders(call: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    part = call.data.split(":")[2]
    draft = await _get_draft(state)
    if part == "3d":
        draft.remind_3d = not draft.remind_3d
        await _set_draft(state, draft)
        await call.message.edit_reply_markup(reply_markup=_reminders_kb(draft))
        await call.answer()
        return
    if part == "24h":
        draft.remind_24h = not draft.remind_24h
        await _set_draft(state, draft)
        await call.message.edit_reply_markup(reply_markup=_reminders_kb(draft))
        await call.answer()
        return
    if part == "1h":
        draft.remind_1h = not draft.remind_1h
        await _set_draft(state, draft)
        await call.message.edit_reply_markup(reply_markup=_reminders_kb(draft))
        await call.answer()
        return

    if part == "next":
        user_id = call.from_user.id
        tz = await ensure_user(session, user_id)
        await state.set_state(AddSubFSM.confirm)
        text = await _render_summary(session, user_id, tz, draft)
        await call.message.answer(text, reply_markup=_confirm_kb())
        await call.answer()


@router.callback_query(AddSubFSM.confirm, F.data == "addsub:cancel")
async def confirm_cancel(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.message.answer("Ок, отменил.")
    await call.answer()


@router.callback_query(AddSubFSM.confirm, F.data == "addsub:edit")
async def confirm_edit(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AddSubFSM.title)
    await call.message.answer("Ок. Введи название заново:", reply_markup=_nav_kb(back=False))
    await call.answer()


@router.callback_query(AddSubFSM.confirm, F.data == "addsub:ok")
async def confirm_save(call: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    user_id = call.from_user.id
    tz = await ensure_user(session, user_id)
    draft = await _get_draft(state)

    if not (draft.title and draft.price_cents and draft.billing_period and draft.next_payment_local_text):
        await call.message.answer("Черновик неполный, начни заново: /add")
        await call.answer()
        return

    local = parse_date_time_ru(draft.next_payment_local_text)
    next_utc = user_to_utc_naive(local, tz)
    if next_utc <= now_utc_naive():
        await call.message.answer("Дата уже в прошлом. Начни заново: /add")
        await call.answer()
        return

    period = BillingPeriod(draft.billing_period)
    custom_days_value = draft.custom_days if period == BillingPeriod.custom_days else None

    sub = await SubscriptionsRepo(session).create(
        user_id=user_id,
        title=draft.title,
        price_cents=draft.price_cents,
        currency=draft.currency,
        billing_period=period,
        custom_days=custom_days_value,
        next_payment_at_utc=next_utc,
        category_id=draft.category_id,
        remind_3d=draft.remind_3d,
        remind_24h=draft.remind_24h,
        remind_1h=draft.remind_1h,
    )
    await ensure_notifications_for_subscription(session, sub, now_utc=now_utc_naive())
    await state.clear()
    await call.message.answer("✅ Сохранил. Посмотреть список: /list")
    await call.answer()


@router.callback_query(F.data == "addsub:nav:cancel")
async def nav_cancel(call: CallbackQuery, state: FSMContext) -> None:
    cur = await state.get_state()
    if cur and cur.startswith("AddSubFSM:"):
        await state.clear()
        await call.message.answer("Отменено.")
    await call.answer()


@router.callback_query(F.data == "addsub:nav:back")
async def nav_back(call: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    cur = await state.get_state()
    if not cur or not cur.startswith("AddSubFSM:"):
        await call.answer()
        return

    user_id = call.from_user.id

    if cur.endswith(":title"):
        await call.answer()
        return
    if cur.endswith(":price"):
        await state.set_state(AddSubFSM.title)
        await call.message.answer("Шаг 1/8. Введи название подписки.", reply_markup=_nav_kb(back=False))
    elif cur.endswith(":currency"):
        await state.set_state(AddSubFSM.price)
        await call.message.answer("Шаг 2/8. Введи цену (например: 199.90).", reply_markup=_nav_kb(back=True))
    elif cur.endswith(":period"):
        await state.set_state(AddSubFSM.currency)
        await call.message.answer("Шаг 3/8. Выбери валюту:", reply_markup=_currency_kb())
    elif cur.endswith(":custom_days"):
        await state.set_state(AddSubFSM.period)
        await call.message.answer("Шаг 4/8. Период списания:", reply_markup=_period_kb())
    elif cur.endswith(":next_payment") or cur.endswith(":shift_past"):
        data = await state.get_data()
        draft = DraftSub(**data.get("draft", {}))
        if draft.billing_period == "custom_days":
            await state.set_state(AddSubFSM.custom_days)
            await call.message.answer("Шаг 5/8. Введи период в днях.", reply_markup=_nav_kb(back=True))
        else:
            await state.set_state(AddSubFSM.period)
            await call.message.answer("Шаг 4/8. Период списания:", reply_markup=_period_kb())
    elif cur.endswith(":category") or cur.endswith(":category_new"):
        await state.set_state(AddSubFSM.next_payment)
        await call.message.answer("Шаг 6/8. Следующая дата оплаты: ДД.ММ.ГГГГ ЧЧ:ММ", reply_markup=_nav_kb(back=True))
    elif cur.endswith(":reminders"):
        await state.set_state(AddSubFSM.category)
        await _send_category_step(call.message, session, user_id=user_id)
    elif cur.endswith(":confirm"):
        data = await state.get_data()
        draft = DraftSub(**data.get("draft", {}))
        await state.set_state(AddSubFSM.reminders)
        await call.message.answer("Шаг 8/8. Настройки напоминаний:", reply_markup=_reminders_kb(draft))

    await call.answer()

