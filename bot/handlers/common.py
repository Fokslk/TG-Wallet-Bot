from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, Message

from bot.config import Settings
from bot.db import Database
from bot.handlers.screens import main_screen
from bot.texts import t

router = Router(name="common")


@router.message(F.text)
async def fallback_text(
    message: Message, bot: Bot, db: Database, settings: Settings
) -> None:
    text = (message.text or "").strip()
    if text.startswith("/"):
        command = text.split()[0].split("@")[0].lower()
        key = "admin_only" if command == "/admin" else "unknown_command"
        await message.answer(t(key))
        return

    screen_text, markup = await main_screen(bot, db, settings, message.from_user)
    await message.answer(t("fallback_text") + "\n\n" + screen_text, reply_markup=markup)


@router.message()
async def fallback_other(
    message: Message, bot: Bot, db: Database, settings: Settings
) -> None:
    screen_text, markup = await main_screen(bot, db, settings, message.from_user)
    await message.answer(t("fallback_text") + "\n\n" + screen_text, reply_markup=markup)


@router.callback_query()
async def fallback_callback(callback: CallbackQuery) -> None:
    await callback.answer(t("fallback_callback"), show_alert=True)
