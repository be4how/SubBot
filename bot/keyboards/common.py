from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def menu_button_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🏠 Меню", callback_data="nav:menu")]])

