from __future__ import annotations

from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, User

from bot.config import Settings
from bot.db import Database
from bot.keyboards import gate_kb, main_menu_kb
from bot.services import check_subscription
from bot.texts import main_menu_text, t


async def main_screen(
    bot: Bot, db: Database, settings: Settings, user: User
) -> tuple[str, InlineKeyboardMarkup]:
    """Главное меню, если подписка есть; иначе — экран обязательной подписки на канал."""
    await db.upsert_user(user.id, user.username or "", user.first_name or "")
    is_admin = user.id in settings.admin_ids
    subscribed = await check_subscription(bot, settings, user.id)
    if subscribed:
        return (
            main_menu_text(user.first_name or "", settings, is_admin=is_admin),
            main_menu_kb(settings, is_admin=is_admin),
        )
    return t("sub_gate"), gate_kb(settings.channel_url)


def subscription_alert(subscribed: bool | None) -> str:
    """Текст всплывающего уведомления, если подписка не подтверждена."""
    return t("sub_error_alert") if subscribed is None else t("sub_not_yet_alert")
