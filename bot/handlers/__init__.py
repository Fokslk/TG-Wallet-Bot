from __future__ import annotations

from aiogram import Dispatcher

from bot.handlers import admin, common, payments, shop, start, subscription


def setup_routers(dp: Dispatcher) -> None:
    """Порядок важен: платёжные и админские роутеры раньше fallback-обработчиков."""
    dp.include_router(payments.router)
    dp.include_router(admin.router)
    dp.include_router(start.router)
    dp.include_router(subscription.router)
    dp.include_router(shop.router)
    dp.include_router(common.router)
