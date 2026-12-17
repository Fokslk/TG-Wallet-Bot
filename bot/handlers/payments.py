from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.types import Message, PreCheckoutQuery

from bot.config import Settings
from bot.constants import CURRENCY_XTR, STATUS_PENDING
from bot.db import Database
from bot.services import (
    confirm_stars_payment,
    notify_admins,
    payment_mismatch_text,
)
from bot.texts import t
from bot.utils import esc

logger = logging.getLogger(__name__)
router = Router(name="payments")


def _buyer_ref(user_id: int, username: str | None) -> str:
    if username:
        return f"@{esc(username)} (ID <code>{user_id}</code>)"
    return f"ID <code>{user_id}</code>"


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery, db: Database) -> None:
    order = await db.get_order_by_payload(query.invoice_payload)
    ok = bool(
        order
        and int(order["user_id"]) == query.from_user.id
        and order["status"] == STATUS_PENDING
        and query.currency == CURRENCY_XTR
        and int(query.total_amount) == int(order["amount"])
    )
    if ok:
        await query.answer(ok=True)
        return

    logger.warning(
        "pre_checkout отклонён: user=%s payload=%s amount=%s %s",
        query.from_user.id,
        query.invoice_payload,
        query.total_amount,
        query.currency,
    )
    await query.answer(ok=False, error_message=t("precheckout_error"))


@router.message(F.successful_payment)
async def successful_payment(
    message: Message, bot: Bot, db: Database, settings: Settings
) -> None:
    payment = message.successful_payment
    user = message.from_user
    if payment is None or user is None:
        return

    await db.upsert_user(user.id, user.username or "", user.first_name or "")
    buyer = _buyer_ref(user.id, user.username)

    order = await db.get_order_by_payload(payment.invoice_payload)
    if order is None:
        logger.error(
            "Оплата без заказа: user=%s payload=%s amount=%s %s charge=%s",
            user.id,
            payment.invoice_payload,
            payment.total_amount,
            payment.currency,
            payment.telegram_payment_charge_id,
        )
        await notify_admins(
            bot,
            settings.admin_ids,
            t(
                "admin_payment_orphan",
                payload=esc(payment.invoice_payload),
                amount=int(payment.total_amount),
                currency=esc(payment.currency),
                buyer=buyer,
            ),
        )
        await message.answer(t("payment_error_support"))
        return

    if (
        int(order["user_id"]) != user.id
        or payment.currency != CURRENCY_XTR
        or int(payment.total_amount) != int(order["amount"])
    ):
        logger.error(
            "Оплата не совпала с заказом №%s: user=%s payload=%s amount=%s %s",
            order["id"],
            user.id,
            payment.invoice_payload,
            payment.total_amount,
            payment.currency,
        )
        await notify_admins(
            bot,
            settings.admin_ids,
            payment_mismatch_text(
                order,
                amount=int(payment.total_amount),
                currency=payment.currency,
                buyer=buyer,
            ),
        )
        await message.answer(t("payment_error_support"))
        return

    ok, fresh = await confirm_stars_payment(
        bot,
        db,
        settings,
        order,
        payment.telegram_payment_charge_id,
        payment.provider_payment_charge_id or "",
    )
    if not ok:
        logger.warning(
            "Подтверждение оплаты не применено: заказ №%s, статус=%s, charge=%s",
            order["id"],
            fresh["status"] if fresh else "—",
            payment.telegram_payment_charge_id,
        )
