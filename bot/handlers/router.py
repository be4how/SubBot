from aiogram import Router

from bot.handlers.global_menu import router as global_menu_router
from bot.handlers.start_menu import router as start_router
from bot.handlers.subscriptions_add import router as add_router
from bot.handlers.subscriptions_list import router as list_router
from bot.handlers.categories import router as categories_router
from bot.handlers.stats import router as stats_router
from bot.handlers.settings import router as settings_router

router = Router()
router.include_router(global_menu_router)
router.include_router(start_router)
router.include_router(add_router)
router.include_router(list_router)
router.include_router(categories_router)
router.include_router(stats_router)
router.include_router(settings_router)
