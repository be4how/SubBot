from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def main_menu_kb() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="➕ Добавить подписку", callback_data="menu:add")],
        [InlineKeyboardButton(text="📋 Мои подписки", callback_data="menu:list")],
        [InlineKeyboardButton(text="🗂 Категории", callback_data="menu:categories")],
        [InlineKeyboardButton(text="📊 Статистика", callback_data="menu:stats")],
        [InlineKeyboardButton(text="⚙️ Настройки", callback_data="menu:settings")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)

