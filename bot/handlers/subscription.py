from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from bot.config import Settings
from bot.db import Database
from bot.handlers.helpers import safe_edit
from bot.keyboards import main_menu_kb
from bot.services import check_subscription
from bot.texts import main_menu_text, t

router = Router(name="subscription")


@router.callback_query(F.data == "sub:check")
async def sub_check(
    callback: CallbackQuery, bot: Bot, db: Database, settings: Settings
) -> None:
    user = callback.from_user
    await db.upsert_user(user.id, user.username or "", user.first_name or "")
    subscribed = await check_subscription(bot, settings, user.id)
    if subscribed is None:
        await callback.answer(t("sub_error_alert"), show_alert=True)
        return
    if not subscribed:
        await callback.answer(t("sub_not_yet_alert"), show_alert=True)
        return

    is_admin = user.id in settings.admin_ids
    await safe_edit(
        callback.message,
        main_menu_text(user.first_name or "", settings, is_admin=is_admin),
        main_menu_kb(settings, is_admin=is_admin),
    )
    await callback.answer(t("sub_ok_alert"))
