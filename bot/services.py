from __future__ import annotations

import logging
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardMarkup

from bot.config import Settings
from bot.db import Database
from bot.keyboards import admin_order_kb
from bot.texts import admin_order_card, order_done_user_text, payment_success_text, t
from bot.utils import esc

logger = logging.getLogger(__name__)


async def check_subscription(bot: Bot, settings: Settings, user_id: int) -> bool | None:
    """Проверяет подписку на канал.

    True — подписан (или администратор бота), False — не подписан,
    None — не удалось проверить (ошибка Telegram API).
    """
    if user_id in settings.admin_ids:
        return True
    try:
        member = await bot.get_chat_member(settings.channel_id, user_id)
    except TelegramAPIError as exc:
        logger.warning("Не удалось проверить подписку пользователя %s: %s", user_id, exc)
        return None
    status = getattr(member, "status", "")
    status_value = getattr(status, "value", status)
    if status_value in ("creator", "administrator", "member"):
        return True
    if status_value == "restricted":
        return bool(getattr(member, "is_member", False))
    return False


async def notify_admins(
    bot: Bot,
    admin_ids: tuple[int, ...] | list[int],
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    *,
    exclude: set[int] | None = None,
) -> int:
    """Отправляет уведомление каждому администратору. Возвращает число доставленных."""
    delivered = 0
    for admin_id in admin_ids:
        if exclude and admin_id in exclude:
            continue
        try:
            await bot.send_message(admin_id, text, reply_markup=reply_markup)
            delivered += 1
        except Exception:  # noqa: BLE001 - один недоступный админ не должен ломать сценарий
            logger.exception("Не удалось отправить уведомление администратору %s", admin_id)
    return delivered


async def notify_new_paid_order(bot: Bot, settings: Settings, order: dict[str, Any]) -> int:
    """Уведомляет администраторов о новом оплаченном заказе с профилем покупателя."""
    text = t(
        "admin_new_payment",
        order_id=order["id"],
        card=admin_order_card(order),
    )
    markup = admin_order_kb(order, status_filter="new", page=0)
    return await notify_admins(bot, settings.admin_ids, text, markup)


async def confirm_stars_payment(
    bot: Bot,
    db: Database,
    settings: Settings,
    order: dict[str, Any],
    charge_id: str,
    provider_charge_id: str = "",
) -> tuple[bool, dict[str, Any] | None]:
    """Переводит заказ в paid, уведомляет покупателя и администраторов.

    Возвращает (успех, актуальный заказ). При повторном/чужом charge_id — (False, заказ).
    """
    ok = await db.mark_order_paid(order["id"], charge_id, provider_charge_id)
    if not ok:
        return False, await db.get_order(order["id"])

    fresh = await db.get_order(order["id"])
    assert fresh is not None

    try:
        await bot.send_message(int(fresh["user_id"]), payment_success_text(fresh))
    except Exception:  # noqa: BLE001
        logger.exception("Не удалось уведомить покупателя заказа %s", fresh["id"])

    await notify_new_paid_order(bot, settings, fresh)
    return True, fresh


async def complete_order(
    bot: Bot,
    db: Database,
    order: dict[str, Any],
    actor_id: int,
) -> tuple[bool, dict[str, Any] | None, bool]:
    """Отмечает заказ выполненным и уведомляет покупателя.

    Возвращает (успех, актуальный заказ, уведомлён ли покупатель).
    """
    if not await db.mark_order_done(order["id"], actor_id):
        return False, await db.get_order(order["id"]), False

    fresh = await db.get_order(order["id"])
    assert fresh is not None

    notified = False
    try:
        await bot.send_message(int(fresh["user_id"]), order_done_user_text(fresh))
        notified = True
    except Exception:  # noqa: BLE001
        logger.exception("Не удалось уведомить покупателя заказа %s", fresh["id"])
    return True, fresh, notified


def payment_mismatch_text(order: dict[str, Any], *, amount: int, currency: str, buyer: str) -> str:
    return t(
        "admin_payment_mismatch",
        order_id=order["id"],
        expected=int(order["amount"]),
        amount=amount,
        currency=esc(currency),
        buyer=buyer,
    )
