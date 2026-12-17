from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message

from bot.config import Settings
from bot.db import Database
from bot.handlers.helpers import safe_edit
from bot.handlers.screens import main_screen
from bot.keyboards import back_to_menu_kb
from bot.texts import support_text, t

router = Router(name="start")


@router.message(CommandStart())
async def cmd_start(message: Message, bot: Bot, db: Database, settings: Settings) -> None:
    text, markup = await main_screen(bot, db, settings, message.from_user)
    await message.answer(text, reply_markup=markup)


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(t("help"), reply_markup=back_to_menu_kb())


@router.callback_query(F.data == "menu:main")
async def menu_main(
    callback: CallbackQuery, bot: Bot, db: Database, settings: Settings
) -> None:
    text, markup = await main_screen(bot, db, settings, callback.from_user)
    await safe_edit(callback.message, text, markup)
    await callback.answer()


@router.callback_query(F.data == "help:show")
async def help_show(callback: CallbackQuery) -> None:
    await safe_edit(callback.message, t("help"), back_to_menu_kb())
    await callback.answer()


@router.callback_query(F.data == "support:show")
async def support_show(callback: CallbackQuery, settings: Settings) -> None:
    await safe_edit(callback.message, support_text(settings), back_to_menu_kb())
    await callback.answer()
