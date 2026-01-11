import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.types import BotCommand, MenuButtonCommands

from config import load_settings
from bot.db.base import Base
from bot.db.seed import seed_demo_data
from bot.db.session import create_engine_and_sessionmaker
from bot.handlers.router import router as root_router
from bot.middlewares.db import DbSessionMiddleware
from bot.scheduler.runner import SchedulerRunner


async def _create_db_schema(engine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def main() -> None:
    settings = load_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    engine, sessionmaker = create_engine_and_sessionmaker(settings.database_url)
    await _create_db_schema(engine)

    if settings.seed_demo and settings.seed_user_id:
        await seed_demo_data(sessionmaker, settings.seed_user_id)

    bot = Bot(token=settings.bot_token, parse_mode=ParseMode.HTML)
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Старт и приветствие"),
            BotCommand(command="menu", description="Показать меню"),
            BotCommand(command="add", description="Добавить подписку"),
            BotCommand(command="list", description="Мои подписки"),
            BotCommand(command="categories", description="Категории"),
            BotCommand(command="stats", description="Статистика"),
            BotCommand(command="settings", description="Настройки"),
        ]
    )
    await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    dp = Dispatcher()
    dp.update.middleware(DbSessionMiddleware(sessionmaker))
    dp.include_router(root_router)

    scheduler = SchedulerRunner(bot=bot, sessionmaker=sessionmaker)
    await scheduler.start()
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await scheduler.stop()
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
