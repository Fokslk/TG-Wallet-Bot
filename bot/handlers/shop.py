from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, LabeledPrice

from bot.config import Settings
from bot.constants import CURRENCY_XTR, PAYLOAD_PREFIX
from bot.db import Database
from bot.handlers.helpers import safe_edit
from bot.handlers.screens import subscription_alert
from bot.keyboards import gate_kb, product_kb
from bot.services import check_subscription
from bot.texts import invoice_description, invoice_label, invoice_title, product_card_text, t

logger = logging.getLogger(__name__)
router = Router(name="shop")


@router.callback_query(F.data == "shop:buy")
async def shop_buy(callback: CallbackQuery, bot: Bot, settings: Settings) -> None:
    subscribed = await check_subscription(bot, settings, callback.from_user.id)
    if subscribed is not True:
        await safe_edit(callback.message, t("sub_gate"), gate_kb(settings.channel_url))
        await callback.answer(subscription_alert(subscribed), show_alert=True)
        return
    await safe_edit(callback.message, product_card_text(settings), product_kb(settings))
    await callback.answer()


@router.callback_query(F.data == "pay:create")
async def pay_create(
    callback: CallbackQuery, bot: Bot, db: Database, settings: Settings
) -> None:
    user = callback.from_user
    subscribed = await check_subscription(bot, settings, user.id)
    if subscribed is not True:
        await safe_edit(callback.message, t("sub_gate"), gate_kb(settings.channel_url))
        await callback.answer(subscription_alert(subscribed), show_alert=True)
        return

    await db.upsert_user(user.id, user.username or "", user.first_name or "")
    order = await db.create_order(
        user_id=user.id,
        username=user.username or "",
        first_name=user.first_name or "",
        product_title=settings.product_title,
        amount=settings.product_price_stars,
    )

    try:
        await bot.send_invoice(
            chat_id=user.id,
            title=invoice_title(settings),
            description=invoice_description(settings),
            payload=f"{PAYLOAD_PREFIX}{order['payload_uuid']}",
            provider_token="",
            currency=CURRENCY_XTR,
            prices=[
                LabeledPrice(
                    label=invoice_label(settings),
                    amount=int(order["amount"]),
                )
            ],
        )
    except TelegramAPIError:
        logger.exception("Не удалось выставить счёт пользователю %s", user.id)
        await callback.answer(t("invoice_error"), show_alert=True)
        return

    await callback.answer()
