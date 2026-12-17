"""Локальная проверка без Telegram: конфиг, БД, заказы, Stars-оплата, админка, клавиатуры."""

from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import GetMe

from bot.config import Settings, load_settings
from bot.constants import (
    CURRENCY_XTR,
    EVENT_CREATED,
    EVENT_DONE,
    EVENT_PAID,
    PAID_STATUSES,
    PAYLOAD_PREFIX,
    STATUS_DONE,
    STATUS_PAID,
    STATUS_PENDING,
)
from bot.db import Database
from bot.handlers.admin import _filter_statuses, _parse_order_callback
from bot.handlers.screens import subscription_alert
from bot.keyboards import (
    admin_list_kb,
    admin_order_kb,
    admin_panel_kb,
    gate_kb,
    main_menu_kb,
    product_kb,
)
from bot.services import (
    check_subscription,
    complete_order,
    confirm_stars_payment,
    notify_admins,
    payment_mismatch_text,
)
from bot.texts import (
    admin_list_line,
    admin_order_card,
    admin_panel_text,
    invoice_description,
    invoice_label,
    invoice_title,
    main_menu_text,
    payment_success_text,
    product_card_text,
    support_text,
    t,
)

BASE_DIR = Path(__file__).resolve().parent


class FakeBot:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.invoices: list[dict] = []
        self.member: object = SimpleNamespace(status=ChatMemberStatus.MEMBER)
        self.member_error: Exception | None = None
        self.member_calls: list[tuple[object, int]] = []
        self.fail_user_ids: set[int] = set()

    async def send_message(self, chat_id: int, text: str, reply_markup=None):
        if chat_id in self.fail_user_ids:
            raise RuntimeError("пользователь заблокировал бота")
        self.sent.append({"chat_id": chat_id, "text": text, "reply_markup": reply_markup})
        return None

    async def send_invoice(
        self,
        *,
        chat_id: int,
        title: str,
        description: str,
        payload: str,
        provider_token: str | None,
        currency: str,
        prices: list,
        **kwargs,
    ):
        self.invoices.append(
            {
                "chat_id": chat_id,
                "title": title,
                "description": description,
                "payload": payload,
                "provider_token": provider_token,
                "currency": currency,
                "prices": prices,
            }
        )
        return None

    async def get_chat_member(self, chat_id, user_id: int):
        self.member_calls.append((chat_id, user_id))
        if self.member_error is not None:
            raise self.member_error
        return self.member


def make_settings(db_path: Path, **overrides) -> Settings:
    params = dict(
        bot_token="test-token",
        admin_ids=(100,),
        channel_id="@test_channel",
        channel_url="https://t.me/test_channel",
        product_title="Активация кошелька ТГ",
        product_description="",
        product_price_stars=50,
        support_contact="@test_support",
        db_path=db_path,
        log_dir=db_path.parent / "logs",
    )
    params.update(overrides)
    return Settings(**params)


def callbacks(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row if b.callback_data]


def urls(markup) -> list[str]:
    return [b.url for row in markup.inline_keyboard for b in row if b.url]


def check_config() -> None:
    keys = (
        "BOT_TOKEN",
        "ADMIN_IDS",
        "CHANNEL_ID",
        "CHANNEL_URL",
        "PRODUCT_TITLE",
        "PRODUCT_DESCRIPTION",
        "PRODUCT_PRICE_STARS",
        "SUPPORT_CONTACT",
        "DB_PATH",
        "LOG_DIR",
    )
    saved = {key: os.environ.get(key) for key in keys}
    try:
        os.environ.update(
            {
                "BOT_TOKEN": "123:abc",
                "ADMIN_IDS": "10, 20;30",
                "CHANNEL_ID": "@my_channel",
                "CHANNEL_URL": "https://t.me/my_channel",
                "PRODUCT_TITLE": "Тестовый товар",
                "PRODUCT_DESCRIPTION": "",
                "PRODUCT_PRICE_STARS": "75",
                "SUPPORT_CONTACT": "@help",
                "DB_PATH": "data/test.db",
                "LOG_DIR": "logs",
            }
        )
        settings = load_settings()
        assert settings.admin_ids == (10, 20, 30)
        assert settings.channel_id == "@my_channel"
        assert settings.product_title == "Тестовый товар"
        assert settings.product_description == ""
        assert settings.product_price_stars == 75
        assert settings.support_contact == "@help"

        os.environ["CHANNEL_ID"] = "-1001234567890"
        assert load_settings().channel_id == -1001234567890

        os.environ["PRODUCT_PRICE_STARS"] = "0"
        try:
            load_settings()
            raise AssertionError("ожидалась ошибка о цене")
        except RuntimeError as exc:
            assert "PRODUCT_PRICE_STARS" in str(exc)

        os.environ["PRODUCT_PRICE_STARS"] = "50"
        os.environ["CHANNEL_ID"] = "@chan"
        os.environ["CHANNEL_URL"] = "t.me/chan"
        try:
            load_settings()
            raise AssertionError("ожидалась ошибка о ссылке")
        except RuntimeError as exc:
            assert "CHANNEL_URL" in str(exc)
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


async def main() -> None:
    check_config()

    tmp_dir = Path(tempfile.mkdtemp(prefix="wallet_selftest_"))
    db = Database(tmp_dir / "test.db")
    await db.connect()
    settings = make_settings(tmp_dir / "test.db")
    bot = FakeBot()

    # --- пользователи
    await db.upsert_user(1, "buyer", "Иван")
    await db.upsert_user(1, "buyer_new", "Иван Петров")
    user = await db.get_user(1)
    assert user and user["username"] == "buyer_new" and user["first_name"] == "Иван Петров"
    await db.upsert_user(1, "buyer", "Иван")

    # --- создание заказа (pending)
    order = await db.create_order(
        user_id=1,
        username="buyer",
        first_name="Иван",
        product_title=settings.product_title,
        amount=settings.product_price_stars,
    )
    order_id = int(order["id"])
    payload = f"{PAYLOAD_PREFIX}{order['payload_uuid']}"
    assert order["status"] == STATUS_PENDING
    assert order["amount"] == 50 and order["currency"] == CURRENCY_XTR
    assert order["charge_id"] is None and order["paid_at"] is None
    assert len(payload) <= 128
    assert (await db.get_order_by_payload(payload) or {}).get("id") == order_id
    assert await db.get_order_by_payload("order:unknown") is None
    assert await db.get_order_by_payload("bad") is None
    assert await db.count_orders(statuses=PAID_STATUSES) == 0
    stats_pending = await db.get_stats()
    assert stats_pending["pending"] == 1 and stats_pending["total"] == 0 and stats_pending["stars"] == 0

    # клавиатуры до оплаты
    kb_product = product_kb(settings)
    assert callbacks(kb_product) == ["pay:create", "menu:main"]
    assert any(b.text == "Оплатить 50 ⭐" for row in kb_product.inline_keyboard for b in row)

    # --- успешная оплата Stars
    ok, fresh = await confirm_stars_payment(bot, db, settings, order, "charge-1", "provider-1")
    assert ok and fresh and fresh["status"] == STATUS_PAID
    assert fresh["charge_id"] == "charge-1" and fresh["provider_charge_id"] == "provider-1"
    assert fresh["paid_at"]
    buyer_msgs = [m for m in bot.sent if m["chat_id"] == 1]
    admin_msgs = [m for m in bot.sent if m["chat_id"] == 100]
    assert len(buyer_msgs) == 1 and "Оплата получена" in buyer_msgs[0]["text"]
    assert "Заказ №1" in buyer_msgs[0]["text"] and "Активация кошелька ТГ" in buyer_msgs[0]["text"]
    assert len(admin_msgs) == 1
    admin_text = admin_msgs[0]["text"]
    assert "Новый оплаченный заказ №1" in admin_text
    assert "@buyer" in admin_text and "Иван" in admin_text and "50 ⭐" in admin_text
    assert "charge-1" in admin_text and 'href="tg://user?id=1"' in admin_text
    admin_kb = admin_msgs[0]["reply_markup"]
    assert "adm:done:1:new:0" in callbacks(admin_kb)
    assert "https://t.me/buyer" in urls(admin_kb)

    events = await db.list_order_events(order_id)
    assert [e["event"] for e in events] == [EVENT_CREATED, EVENT_PAID]

    # повторное подтверждение того же заказа и повтор charge_id
    ok_again, _ = await confirm_stars_payment(bot, db, settings, order, "charge-1")
    assert not ok_again
    await db.upsert_user(2, "", "Пётр")
    order2 = await db.create_order(
        user_id=2,
        username="",
        first_name="Пётр",
        product_title=settings.product_title,
        amount=settings.product_price_stars,
    )
    order2_id = int(order2["id"])
    ok_dup, still_pending = await confirm_stars_payment(bot, db, settings, order2, "charge-1")
    assert not ok_dup and still_pending and still_pending["status"] == STATUS_PENDING
    ok2, paid2 = await confirm_stars_payment(bot, db, settings, order2, "charge-2")
    assert ok2 and paid2 and paid2["status"] == STATUS_PAID
    admin_msgs = [m for m in bot.sent if m["chat_id"] == 100]
    assert len(admin_msgs) == 2
    assert "tg://user?id=2" in urls(admin_msgs[1]["reply_markup"])
    assert 'href="tg://user?id=2"' in admin_msgs[1]["text"]

    # --- админ-панель и списки
    stats = await db.get_stats()
    assert stats["total"] == 2 and stats["awaiting"] == 2 and stats["done"] == 0
    assert stats["stars"] == 100 and stats["users"] == 2
    panel_text = admin_panel_text(stats)
    assert "Оплачено заказов: 2" in panel_text and "⭐ Получено звёзд: 100" in panel_text
    panel_kb = admin_panel_kb(stats)
    assert callbacks(panel_kb) == [
        "adm:list:new:0",
        "adm:list:done:0",
        "adm:list:all:0",
        "menu:main",
    ]

    new_statuses, new_title = _filter_statuses("new")
    assert new_statuses == (STATUS_PAID,) and "Ждут выдачи" in new_title
    done_statuses, _ = _filter_statuses("done")
    assert done_statuses == (STATUS_DONE,)
    all_statuses, _ = _filter_statuses("all")
    assert all_statuses == PAID_STATUSES
    assert _parse_order_callback("adm:done:5:new:1") == (5, "new", 1)
    assert _parse_order_callback("adm:order:7:weird:x") == (7, "all", 0)
    assert _parse_order_callback("adm:order:abc:new:0") == (None, "all", 0)
    assert _parse_order_callback(None) == (None, "all", 0)

    # --- завершение заказа админом
    ok_done, done_order, notified = await complete_order(bot, db, fresh, 100)
    assert ok_done and done_order and done_order["status"] == STATUS_DONE and notified
    assert done_order["done_at"] and done_order["done_by"] == 100
    done_msgs = [m for m in bot.sent if m["chat_id"] == 1 and "Заказ №1 выполнен!" in m["text"]]
    assert len(done_msgs) == 1
    events = await db.list_order_events(order_id)
    assert [e["event"] for e in events] == [EVENT_CREATED, EVENT_PAID, EVENT_DONE]
    assert events[-1]["actor_id"] == 100

    again_done, _fresh, notified_again = await complete_order(bot, db, done_order, 100)
    assert not again_done and not notified_again

    done_kb = admin_order_kb(done_order, status_filter="new", page=0)
    assert "adm:done:1:new:0" not in callbacks(done_kb)
    assert "adm:order:1:new:0" in callbacks(done_kb) and "adm:list:new:0" in callbacks(done_kb)
    assert "adm:done:2:new:0" in callbacks(admin_order_kb(paid2, status_filter="new", page=0))

    list_kb = admin_list_kb(
        [paid2, done_order], status_filter="all", page=0, pages=1
    )
    assert callbacks(list_kb) == [
        "adm:order:2:all:0",
        "adm:order:1:all:0",
        "adm:panel",
        "menu:main",
    ]

    stats = await db.get_stats()
    assert stats["total"] == 2 and stats["awaiting"] == 1 and stats["done"] == 1
    assert stats["stars"] == 100
    assert await db.count_orders(statuses=(STATUS_PAID,)) == 1
    assert await db.count_orders(statuses=(STATUS_DONE,)) == 1
    listed = await db.list_orders(statuses=PAID_STATUSES, limit=10)
    assert [o["id"] for o in listed] == [order2_id, order_id]

    # --- уведомление покупателю не доставлено (заблокировал бота)
    order3 = await db.create_order(
        user_id=3,
        username="buyer3",
        first_name="Анна",
        product_title=settings.product_title,
        amount=settings.product_price_stars,
    )
    ok3, paid3 = await confirm_stars_payment(bot, db, settings, order3, "charge-3")
    assert ok3 and paid3
    bot.fail_user_ids.add(3)
    ok_done3, done3, notified3 = await complete_order(bot, db, paid3, 100)
    assert ok_done3 and done3 and done3["status"] == STATUS_DONE and not notified3
    bot.fail_user_ids.clear()

    # --- тексты
    admin_menu_text = main_menu_text("Иван", settings, is_admin=True)
    user_menu_text = main_menu_text("Иван", settings, is_admin=False)
    assert "/admin" in admin_menu_text and "/admin" not in user_menu_text
    assert "Активация кошелька ТГ" in user_menu_text
    assert "&lt;script&gt;" in main_menu_text("<script>", settings, is_admin=False)

    assert product_card_text(settings) == (
        "🛍 <b>Активация кошелька ТГ</b>\n\nЦена: <b>50 ⭐</b>"
    )
    with_desc = make_settings(tmp_path := tmp_dir / "db2.db", product_description="Описание товара")
    assert "Описание товара" in product_card_text(with_desc)
    with_desc.db_path.parent.mkdir(parents=True, exist_ok=True)

    assert len(invoice_title(settings)) <= 32 and invoice_title(settings) == "Активация кошелька ТГ"
    assert len(invoice_label(settings)) <= 32
    fallback = invoice_description(settings)
    assert 1 <= len(fallback) <= 255 and "0.1 GRAM" in fallback
    assert invoice_description(with_desc) == "Описание товара"
    long_title = make_settings(tmp_dir / "db3.db", product_title="Очень длинное название товара " * 5)
    assert len(invoice_title(long_title)) == 32 and len(invoice_label(long_title)) == 32
    assert len(invoice_description(make_settings(tmp_dir / "db4.db", product_description="x" * 400))) == 255

    assert "@test_support" in support_text(settings)
    done_card = admin_order_card(done_order)
    assert "Заказ №1" in done_card and "✅ Выполнен" in done_card and "charge-1" in done_card
    assert "@buyer" in done_card
    paid_card = admin_order_card(paid3)
    assert "Оплачен — ждёт выдачи" in paid_card and "Выполнен: —" in paid_card
    line = admin_list_line(done_order)
    assert "№1" in line and "50 ⭐" in line and "@buyer" in line and "✅ Выполнен" in line
    assert payment_success_text(order) and "№1" in payment_success_text(order)

    mismatch = payment_mismatch_text(order, amount=10, currency="XTR", buyer="ID 1")
    assert "Ожидалось: 50 ⭐" in mismatch and "Получено: 10 XTR" in mismatch
    assert t("admin_payment_orphan", payload="order:x", amount=5, currency="XTR", buyer="ID 1")

    # --- клавиатуры пользователя
    gate = gate_kb(settings.channel_url)
    assert "https://t.me/test_channel" in urls(gate)
    assert "sub:check" in callbacks(gate) and "support:show" in callbacks(gate)
    user_kb = main_menu_kb(settings, is_admin=False)
    assert callbacks(user_kb) == ["shop:buy", "support:show"]
    admin_kb = main_menu_kb(settings, is_admin=True)
    assert callbacks(admin_kb) == ["shop:buy", "support:show", "adm:panel"]
    assert any("Активация кошелька ТГ" in b.text for row in user_kb.inline_keyboard for b in row)
    assert subscription_alert(False) == t("sub_not_yet_alert")
    assert subscription_alert(None) == t("sub_error_alert")

    # --- проверка подписки
    bot.member_calls.clear()
    assert await check_subscription(bot, settings, 100) is True  # админ — без запроса
    assert bot.member_calls == []
    assert await check_subscription(bot, settings, 1) is True
    assert bot.member_calls == [("@test_channel", 1)]
    for status in (ChatMemberStatus.CREATOR, ChatMemberStatus.ADMINISTRATOR):
        bot.member = SimpleNamespace(status=status)
        assert await check_subscription(bot, settings, 1) is True
    for status in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED):
        bot.member = SimpleNamespace(status=status)
        assert await check_subscription(bot, settings, 1) is False
    bot.member = SimpleNamespace(status=ChatMemberStatus.RESTRICTED, is_member=True)
    assert await check_subscription(bot, settings, 1) is True
    bot.member = SimpleNamespace(status=ChatMemberStatus.RESTRICTED, is_member=False)
    assert await check_subscription(bot, settings, 1) is False
    bot.member = SimpleNamespace(status=ChatMemberStatus.MEMBER)
    bot.member_error = TelegramBadRequest(method=GetMe(), message="chat not found")
    assert await check_subscription(bot, settings, 1) is None
    bot.member_error = None

    # --- рассылка администраторам
    bot.sent.clear()
    bot.fail_user_ids.add(200)
    delivered = await notify_admins(bot, (100, 200), "тест")
    assert delivered == 1 and len(bot.sent) == 1 and bot.sent[0]["chat_id"] == 100
    bot.fail_user_ids.clear()

    await db.close()

    # --- сценарии обработчиков (с подменой отправки сообщений)
    await check_handlers(tmp_dir)
    print("selftest OK: конфиг, БД, заказы, Stars-оплата, подписка, уведомления, админка, клавиатуры")


async def check_handlers(tmp_dir: Path) -> None:
    """Проверяет обработчики бота напрямую, с подменой методов Telegram API."""
    from datetime import datetime, timezone
    from unittest.mock import patch

    from aiogram.types import (
        CallbackQuery,
        Chat,
        LabeledPrice,
        Message,
        PreCheckoutQuery,
        SuccessfulPayment,
        User,
    )

    from bot.handlers import admin as admin_h
    from bot.handlers import common as common_h
    from bot.handlers import payments as payments_h
    from bot.handlers import shop as shop_h
    from bot.handlers import start as start_h
    from bot.handlers import subscription as sub_h
    from bot.texts import admin_order_card, support_text

    answers: list[dict] = []
    edits: list[dict] = []
    cb_answers: list[dict] = []
    precheckout_answers: list[dict] = []

    async def fake_answer(self, text, reply_markup=None, **kwargs):
        answers.append(
            {"chat_id": self.chat.id, "text": text, "reply_markup": reply_markup}
        )

    async def fake_edit(self, text, reply_markup=None, **kwargs):
        edits.append({"chat_id": self.chat.id, "text": text, "reply_markup": reply_markup})
        return True

    async def fake_cb_answer(self, text=None, show_alert=None, **kwargs):
        cb_answers.append({"text": text, "show_alert": bool(show_alert)})

    async def fake_pc_answer(self, ok, error_message=None, **kwargs):
        precheckout_answers.append({"ok": ok, "error_message": error_message})

    now = datetime.now(timezone.utc)

    def msg(user, text="/start", **extra):
        return Message(
            message_id=100,
            date=now,
            chat=Chat(id=user.id, type="private"),
            from_user=user,
            text=text,
            **extra,
        )

    def cb(user, data, text="экран"):
        return CallbackQuery(
            id="cb-1",
            from_user=user,
            chat_instance="chat-instance",
            data=data,
            message=msg(user, text=text),
        )

    buyer = User(id=1, is_bot=False, first_name="Иван", username="buyer")
    other = User(id=2, is_bot=False, first_name="Другой")
    admin = User(id=100, is_bot=False, first_name="Админ", username="admin")

    db = Database(tmp_dir / "handlers.db")
    await db.connect()
    settings = make_settings(tmp_dir / "handlers.db")
    bot = FakeBot()

    with (
        patch.object(Message, "answer", fake_answer),
        patch.object(Message, "edit_text", fake_edit),
        patch.object(CallbackQuery, "answer", fake_cb_answer),
        patch.object(PreCheckoutQuery, "answer", fake_pc_answer),
    ):
        # /start без подписки → экран подписки
        bot.member = SimpleNamespace(status=ChatMemberStatus.LEFT)
        await start_h.cmd_start(msg(buyer), bot, db, settings)
        assert answers[-1]["text"] == t("sub_gate")
        assert "sub:check" in callbacks(answers[-1]["reply_markup"])
        assert "https://t.me/test_channel" in urls(answers[-1]["reply_markup"])

        # команды и fallback
        await common_h.fallback_text(msg(buyer, "/unknown"), bot, db, settings)
        assert answers[-1]["text"] == t("unknown_command")
        await common_h.fallback_text(msg(buyer, "/admin"), bot, db, settings)
        assert answers[-1]["text"] == t("admin_only")

        # проверка подписки: не подписан → ошибка API → подписан
        await sub_h.sub_check(cb(buyer, "sub:check"), bot, db, settings)
        assert cb_answers[-1] == {"text": t("sub_not_yet_alert"), "show_alert": True}
        bot.member_error = TelegramBadRequest(method=GetMe(), message="boom")
        await sub_h.sub_check(cb(buyer, "sub:check"), bot, db, settings)
        assert cb_answers[-1] == {"text": t("sub_error_alert"), "show_alert": True}
        bot.member_error = None

        bot.member = SimpleNamespace(status=ChatMemberStatus.MEMBER)
        await sub_h.sub_check(cb(buyer, "sub:check"), bot, db, settings)
        assert cb_answers[-1] == {"text": t("sub_ok_alert"), "show_alert": False}
        assert edits[-1]["text"] == main_menu_text("Иван", settings, is_admin=False)
        assert callbacks(edits[-1]["reply_markup"]) == ["shop:buy", "support:show"]

        # карточка товара
        await shop_h.shop_buy(cb(buyer, "shop:buy"), bot, settings)
        assert edits[-1]["text"] == product_card_text(settings)
        assert callbacks(edits[-1]["reply_markup"]) == ["pay:create", "menu:main"]

        # без подписки нельзя создать счёт
        bot.member = SimpleNamespace(status=ChatMemberStatus.LEFT)
        await shop_h.shop_buy(cb(buyer, "shop:buy"), bot, settings)
        assert edits[-1]["text"] == t("sub_gate")
        assert cb_answers[-1] == {"text": t("sub_not_yet_alert"), "show_alert": True}
        await shop_h.pay_create(cb(buyer, "pay:create"), bot, db, settings)
        assert bot.invoices == [] and cb_answers[-1]["show_alert"] is True
        bot.member = SimpleNamespace(status=ChatMemberStatus.MEMBER)

        # создание заказа и счёт Stars
        await shop_h.pay_create(cb(buyer, "pay:create"), bot, db, settings)
        assert len(bot.invoices) == 1
        invoice = bot.invoices[0]
        assert invoice["chat_id"] == 1 and invoice["currency"] == "XTR"
        assert invoice["provider_token"] == ""
        assert invoice["title"] == "Активация кошелька ТГ"
        assert 1 <= len(invoice["description"]) <= 255
        assert len(invoice["prices"]) == 1
        assert isinstance(invoice["prices"][0], LabeledPrice) and invoice["prices"][0].amount == 50
        order = await db.get_order_by_payload(invoice["payload"])
        assert order and order["status"] == STATUS_PENDING and order["user_id"] == 1
        order_id = int(order["id"])

        # pre_checkout_query
        def pc(payload, amount=50, currency="XTR", user=buyer):
            return PreCheckoutQuery(
                id="pc-1",
                from_user=user,
                currency=currency,
                total_amount=amount,
                invoice_payload=payload,
            )

        await payments_h.pre_checkout(pc(invoice["payload"]), db)
        assert precheckout_answers[-1] == {"ok": True, "error_message": None}
        for bad in (
            pc("order:bad"),
            pc(invoice["payload"], amount=1),
            pc(invoice["payload"], currency="USD"),
            pc(invoice["payload"], user=other),
        ):
            await payments_h.pre_checkout(bad, db)
            assert precheckout_answers[-1] == {
                "ok": False,
                "error_message": t("precheckout_error"),
            }

        # successful_payment: оплата, профиль покупателя админу
        def pay_msg(payload, amount=50, currency="XTR", user=buyer, charge="chg-1"):
            return Message(
                message_id=101,
                date=now,
                chat=Chat(id=user.id, type="private"),
                from_user=user,
                successful_payment=SuccessfulPayment(
                    currency=currency,
                    total_amount=amount,
                    invoice_payload=payload,
                    telegram_payment_charge_id=charge,
                    provider_payment_charge_id="prv-1",
                ),
            )

        bot.sent.clear()
        await payments_h.successful_payment(pay_msg(invoice["payload"]), bot, db, settings)
        paid = await db.get_order(order_id)
        assert paid and paid["status"] == STATUS_PAID and paid["charge_id"] == "chg-1"
        assert [m["chat_id"] for m in bot.sent] == [1, 100]
        assert "Оплата получена" in bot.sent[0]["text"]
        assert "Новый оплаченный заказ" in bot.sent[1]["text"]
        assert "@buyer" in bot.sent[1]["text"] and "https://t.me/buyer" in urls(bot.sent[1]["reply_markup"])

        # оплата без заказа → уведомление админу и сообщение покупателю
        bot.sent.clear()
        await payments_h.successful_payment(
            pay_msg("order:missing", charge="chg-orphan"), bot, db, settings
        )
        assert len(bot.sent) == 1 and bot.sent[0]["chat_id"] == 100
        assert "не найден" in bot.sent[0]["text"]
        assert answers[-1]["text"] == t("payment_error_support")

        # оплата с несовпадением суммы → заказ остаётся pending
        second = await db.create_order(
            user_id=2,
            username="",
            first_name="Другой",
            product_title=settings.product_title,
            amount=50,
        )
        bot.sent.clear()
        await payments_h.successful_payment(
            pay_msg(f"{PAYLOAD_PREFIX}{second['payload_uuid']}", amount=49, user=other, charge="chg-2"),
            bot,
            db,
            settings,
        )
        assert (await db.get_order(int(second["id"])))["status"] == STATUS_PENDING
        assert len(bot.sent) == 1 and "не совпала" in bot.sent[0]["text"]
        assert answers[-1]["text"] == t("payment_error_support")

        # админ-панель и списки
        answers.clear()
        await admin_h.admin_panel(msg(admin, "/admin"), db, settings)
        stats = await db.get_stats()
        assert answers[-1]["text"] == admin_panel_text(stats)
        assert callbacks(answers[-1]["reply_markup"]) == [
            "adm:list:new:0",
            "adm:list:done:0",
            "adm:list:all:0",
            "menu:main",
        ]
        await admin_h.admin_list(cb(admin, "adm:list:new:0"), db)
        assert "Ждут выдачи" in edits[-1]["text"] and f"№{order_id}" in edits[-1]["text"]
        assert f"adm:order:{order_id}:new:0" in callbacks(edits[-1]["reply_markup"])
        await admin_h.admin_list(cb(admin, "adm:list:done:0"), db)
        assert "Заказов в этой категории нет" in edits[-1]["text"]
        await admin_h.admin_panel_cb(cb(admin, "adm:panel"), db)
        assert edits[-1]["text"] == admin_panel_text(stats)

        # карточка заказа и кнопка «Выполнено»
        await admin_h.admin_order(cb(admin, f"adm:order:{order_id}:new:0"), db)
        assert edits[-1]["text"] == admin_order_card(paid)
        assert f"adm:done:{order_id}:new:0" in callbacks(edits[-1]["reply_markup"])
        assert "https://t.me/buyer" in urls(edits[-1]["reply_markup"])

        bot.sent.clear()
        await admin_h.admin_done(cb(admin, f"adm:done:{order_id}:new:0"), db, bot)
        done = await db.get_order(order_id)
        assert done and done["status"] == STATUS_DONE and done["done_by"] == 100
        assert cb_answers[-1] == {"text": t("admin_done_alert", order_id=order_id), "show_alert": False}
        assert edits[-1]["text"] == admin_order_card(done)
        assert f"adm:done:{order_id}:new:0" not in callbacks(edits[-1]["reply_markup"])
        assert len(bot.sent) == 1 and bot.sent[0]["chat_id"] == 1
        assert "выполнен!" in bot.sent[0]["text"]

        # повторное нажатие и несуществующий заказ
        await admin_h.admin_done(cb(admin, f"adm:done:{order_id}:new:0"), db, bot)
        assert cb_answers[-1] == {"text": t("admin_done_unavailable"), "show_alert": True}
        await admin_h.admin_order(cb(admin, "adm:order:9999:all:0"), db)
        assert cb_answers[-1] == {"text": t("admin_order_not_found"), "show_alert": True}
        await admin_h.admin_done(cb(admin, "adm:done:9999:all:0"), db, bot)
        assert cb_answers[-1] == {"text": t("admin_order_not_found"), "show_alert": True}

        # сервисные экраны
        await start_h.support_show(cb(buyer, "support:show"), settings)
        assert edits[-1]["text"] == support_text(settings)
        await start_h.help_show(cb(buyer, "help:show"))
        assert edits[-1]["text"] == t("help")
        await start_h.cmd_help(msg(buyer, "/help"))
        assert answers[-1]["text"] == t("help")
        await start_h.menu_main(cb(buyer, "menu:main"), bot, db, settings)
        assert edits[-1]["text"] == main_menu_text("Иван", settings, is_admin=False)

        # админ проходит без подписки
        bot.member = SimpleNamespace(status=ChatMemberStatus.LEFT)
        await start_h.cmd_start(msg(admin), bot, db, settings)
        assert answers[-1]["text"] == main_menu_text("Админ", settings, is_admin=True)
        assert "adm:panel" in callbacks(answers[-1]["reply_markup"])

        # fallback для подписанного пользователя
        bot.member = SimpleNamespace(status=ChatMemberStatus.MEMBER)
        await common_h.fallback_text(msg(buyer, "привет"), bot, db, settings)
        assert answers[-1]["text"].startswith(t("fallback_text"))
        assert "shop:buy" in callbacks(answers[-1]["reply_markup"])
        await common_h.fallback_other(msg(buyer, None), bot, db, settings)
        assert answers[-1]["text"].startswith(t("fallback_text"))
        await common_h.fallback_callback(cb(buyer, "old:button"))
        assert cb_answers[-1] == {"text": t("fallback_callback"), "show_alert": True}

    await db.close()


if __name__ == "__main__":
    import os as _os
    import traceback as _traceback

    try:
        asyncio.run(main())
    except Exception:
        _traceback.print_exc()
        _os._exit(1)  # чтобы поток aiosqlite не держал процесс при ошибке теста
