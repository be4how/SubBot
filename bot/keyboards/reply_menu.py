from aiogram.types import KeyboardButton, ReplyKeyboardMarkup


def main_menu_reply_kb() -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="➕ Добавить подписку")],
        [KeyboardButton(text="📋 Мои подписки"), KeyboardButton(text="📊 Статистика")],
        [KeyboardButton(text="🗂 Категории"), KeyboardButton(text="⚙️ Настройки")],
        [KeyboardButton(text="🏠 Меню")],
    ]
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True)

