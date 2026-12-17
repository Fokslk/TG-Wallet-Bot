from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, ErrorEvent

from bot.config import Settings, load_settings
from bot.db import Database
from bot.handlers import setup_routers
from bot.logging_setup import setup_logging
from bot.services import notify_admins
from bot.utils import esc

logger = logging.getLogger("bot")


async def main() -> None:
    try:
        settings: Settings = load_settings()
    except RuntimeError as exc:
        print(f"Ошибка конфигурации: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    setup_logging(settings.log_dir)

    db = Database(settings.db_path)
    await db.connect()

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp["settings"] = settings
    dp["db"] = db
    setup_routers(dp)

    @dp.errors()
    async def on_error(event: ErrorEvent) -> bool:
        logger.exception("Необработанная ошибка: %s", event.exception, exc_info=event.exception)
        await notify_admins(
            bot,
            settings.admin_ids,
            f"⚠️ <b>Ошибка бота</b>\n<code>{esc(event.exception)}</code>",
        )
        return True

    try:
        await bot.set_my_commands(
            [
                BotCommand(command="start", description="Запустить бота"),
                BotCommand(command="help", description="Помощь"),
            ]
        )
        await bot.delete_webhook(drop_pending_updates=True)

        try:
            chat = await bot.get_chat(settings.channel_id)
            logger.info("Канал для проверки подписки: %s (%s)", chat.title, settings.channel_id)
        except Exception as exc:  # noqa: BLE001 - не блокируем запуск из-за настроек канала
            logger.warning(
                "Не удалось получить данные канала %s: %s. "
                "Убедитесь, что CHANNEL_ID указан верно и бот назначен администратором канала.",
                settings.channel_id,
                exc,
            )

        logger.info(
            "Бот запущен. Товар: %s — %s ⭐. Администраторы: %s",
            settings.product_title,
            settings.product_price_stars,
            settings.admin_ids,
        )
        await dp.start_polling(bot)
    except TelegramUnauthorizedError as exc:
        logger.error("Telegram отклонил BOT_TOKEN: %s", exc)
        print(
            "Ошибка: Telegram отклонил токен бота. Проверьте BOT_TOKEN в .env.",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc
    finally:
        await db.close()
        await bot.session.close()
        logger.info("Бот остановлен.")


def run() -> None:
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
