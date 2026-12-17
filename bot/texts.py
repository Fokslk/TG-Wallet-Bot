from __future__ import annotations

from typing import Any

from bot.config import Settings
from bot.constants import STATUS_LABELS
from bot.utils import esc, format_dt

# ============================================================================
#  ✏️  ВСЕ ТЕКСТЫ И НАДПИСИ КНОПОК БОТА — МЕНЯЙТЕ ЗДЕСЬ
#
#  Плейсхолдеры в {фигурных_скобках} подставляются автоматически.
#  HTML-теги (<b>, <a href=...>, <code>) можно использовать.
#  Цена, название товара и контакт поддержки задаются в .env
# ============================================================================

TEMPLATES: dict[str, str] = {
    # ------------------------------------------------------------ пользователь
    "welcome": (
        "👋 <b>Здравствуйте, {name}!</b>\n\n"
        "Здесь вы можете приобрести товар «{product}».\n"
        "Оплата проходит звёздами Telegram ⭐."
    ),
    "welcome_admin_hint": "\n\n🛠 Вы администратор. Панель управления — /admin.",
    "sub_gate": (
        "🔒 <b>Для доступа к боту подпишитесь на наш канал.</b>\n\n"
        "Нажмите «Подписаться», затем «Я подписался»."
    ),
    "sub_not_yet_alert": (
        "Подписка пока не найдена. Подпишитесь на канал и нажмите «Я подписался» ещё раз."
    ),
    "sub_ok_alert": "Подписка подтверждена ✅",
    "sub_error_alert": "Не удалось проверить подписку. Попробуйте чуть позже.",
    "product_card_title": "🛍 <b>{title}</b>",
    "product_card_price": "Цена: <b>{price} ⭐</b>",
    "invoice_description_fallback": (
        "Оплата товара «{title}» звёздами Telegram. "
        "После оплаты администратор вручную отправит вам 0.1 GRAM."
    ),
    "invoice_error": "Не удалось выставить счёт. Попробуйте ещё раз чуть позже.",
    "precheckout_error": "Заказ устарел или сумма не совпадает. Вернитесь в меню и попробуйте снова.",
    "payment_success": (
        "✅ <b>Оплата получена!</b>\n\n"
        "Заказ №{order_id} на «{product}» оплачен.\n"
        "Администратор вручную отправит вам 0.1 GRAM и отметит заказ выполненным — "
        "мы пришлём уведомление."
    ),
    "payment_error_support": (
        "⚠️ Не удалось автоматически сопоставить оплату с заказом. "
        "Администратор уже уведомлён — напишите в поддержку."
    ),
    "order_done_user": (
        "🎁 <b>Заказ №{order_id} выполнен!</b>\n\n"
        "0.1 GRAM отправлен. Спасибо за покупку!"
    ),
    "support": "🆘 <b>Поддержка</b>\n\nПо всем вопросам пишите: {support_contact}",
    "help": (
        "ℹ️ <b>Помощь</b>\n\n"
        "🛒 <b>Купить</b> — оформить заказ и оплатить звёздами Telegram.\n"
        "🆘 <b>Поддержка</b> — связаться с администратором.\n\n"
        "Команды: /start — меню, /help — помощь."
    ),
    "unknown_command": "Неизвестная команда. Доступны: /start — меню, /help — помощь.",
    "fallback_text": "Я понимаю только кнопки 🙂 Выберите действие в меню ниже или откройте /help.",
    "fallback_callback": "Кнопка устарела или недоступна. Откройте меню /start.",
    "admin_only": "Команда /admin доступна только администратору.",
    # ------------------------------------------------------------ администратор
    "admin_panel": (
        "⚙️ <b>Админ-панель</b>\n\n"
        "👥 Пользователей: {users}\n"
        "🧾 Оплачено заказов: {total}\n"
        "📥 Ждут выдачи: {awaiting}\n"
        "✅ Выполнено: {done}\n"
        "⭐ Получено звёзд: {stars}"
    ),
    "admin_new_payment": "💰 <b>Новый оплаченный заказ №{order_id}!</b>\n\n{card}",
    "admin_order_card": (
        "🧾 <b>Заказ №{order_id}</b>\n"
        "Статус: {status}\n"
        "Создан: {created_at}\n"
        "Оплачен: {paid_at}\n"
        "Выполнен: {done_at}\n\n"
        "🛍 Товар: {product_title}\n"
        "💰 Сумма: {amount} ⭐\n"
        "🔖 Charge ID: <code>{charge_id}</code>\n\n"
        "👤 <b>Профиль покупателя</b>\n"
        "Имя: {buyer_name}\n"
        "Username: {buyer_username}\n"
        "ID: {buyer_id}"
    ),
    "admin_buyer_no_username": "нет username",
    "admin_buyer_anonymous": "без имени",
    "admin_list_header": "{title} · стр. {page}/{pages}",
    "admin_list_empty": "Заказов в этой категории нет.",
    "admin_list_hint": "Нажмите на заказ, чтобы открыть карточку.",
    "admin_list_line": (
        "№{order_id} от {created_at} — {amount} ⭐\n"
        "   {status} · {buyer}"
    ),
    "admin_done_alert": "Заказ №{order_id} отмечен выполненным ✅",
    "admin_done_notify_failed_alert": (
        "Заказ №{order_id} отмечен выполненным, но уведомление покупателю не доставлено."
    ),
    "admin_done_unavailable": "Заказ уже выполнен или недоступен. Обновите карточку.",
    "admin_order_not_found": "Заказ не найден.",
    "admin_payment_orphan": (
        "⚠️ <b>Получена оплата, но заказ не найден!</b>\n\n"
        "Payload: <code>{payload}</code>\n"
        "Сумма: {amount} {currency}\n"
        "Покупатель: {buyer}"
    ),
    "admin_payment_mismatch": (
        "⚠️ <b>Оплата не совпала с заказом №{order_id}</b>\n\n"
        "Ожидалось: {expected} ⭐\n"
        "Получено: {amount} {currency}\n"
        "Покупатель: {buyer}"
    ),
}

BUTTONS: dict[str, str] = {
    "subscribe": "📢 Подписаться",
    "check_sub": "✅ Я подписался",
    "buy": "🛒 Купить · {product}",
    "support": "🆘 Поддержка",
    "admin": "⚙️ Админ-панель",
    "pay": "Оплатить {price} ⭐",
    "back_to_menu": "🏠 Меню",
    "refresh": "🔄 Обновить",
    "admin_awaiting": "📥 Ждут выдачи ({count})",
    "admin_done": "✅ Выполненные ({count})",
    "admin_all": "📋 Все ({count})",
    "admin_order_done": "✅ Выполнено (0.1 GRAM отправлен)",
    "admin_back_to_list": "⬅️ К списку",
    "admin_back_to_panel": "⬅️ В админ-панель",
    "admin_open_chat": "💬 Написать покупателю",
    "admin_list_item": "№{order_id} {mark} {amount} ⭐ · {buyer}",
    "prev": "⬅️ Назад",
    "next": "Вперёд ➡️",
}


def t(key: str, **kwargs: Any) -> str:
    """Текст из TEMPLATES с подстановкой плейсхолдеров."""
    template = TEMPLATES[key]
    return template.format(**kwargs) if kwargs else template


def b(key: str, **kwargs: Any) -> str:
    """Надпись кнопки из BUTTONS с подстановкой плейсхолдеров."""
    template = BUTTONS[key]
    return template.format(**kwargs) if kwargs else template


# ------------------------------------------------------------------ сборка экранов


def main_menu_text(first_name: str, settings: Settings, *, is_admin: bool) -> str:
    text = t(
        "welcome",
        name=esc(first_name or "друг"),
        product=esc(settings.product_title),
    )
    if is_admin:
        text += t("welcome_admin_hint")
    return text


def product_card_text(settings: Settings) -> str:
    parts = [t("product_card_title", title=esc(settings.product_title))]
    if settings.product_description:
        parts.append(esc(settings.product_description))
    parts.append(t("product_card_price", price=settings.product_price_stars))
    return "\n\n".join(parts)


def invoice_title(settings: Settings) -> str:
    """Заголовок счёта Telegram (не длиннее 32 символов)."""
    return settings.product_title[:32]


def invoice_label(settings: Settings) -> str:
    """Подпись позиции в счёте (не длиннее 32 символов)."""
    return settings.product_title[:32]


def invoice_description(settings: Settings) -> str:
    """Описание счёта Telegram (1–255 символов); если описание товара пустое — шаблон."""
    raw = settings.product_description or t(
        "invoice_description_fallback", title=settings.product_title
    )
    return raw[:255]


def payment_success_text(order: dict[str, Any]) -> str:
    return t(
        "payment_success",
        order_id=order["id"],
        product=esc(order["product_title"]),
    )


def order_done_user_text(order: dict[str, Any]) -> str:
    return t("order_done_user", order_id=order["id"])


def support_text(settings: Settings) -> str:
    return t("support", support_contact=esc(settings.support_contact))


def _buyer_username_html(order: dict[str, Any]) -> str:
    username = (order.get("username") or "").strip()
    if not username:
        return t("admin_buyer_no_username")
    safe = esc(username)
    return f'<a href="https://t.me/{safe}">@{safe}</a>'


def buyer_chat_url(order: dict[str, Any]) -> str:
    """Ссылка на чат с покупателем: по username, иначе по user ID."""
    username = (order.get("username") or "").strip()
    if username:
        return f"https://t.me/{username}"
    return f"tg://user?id={int(order['user_id'])}"


def admin_order_card(order: dict[str, Any]) -> str:
    user_id = int(order["user_id"])
    return t(
        "admin_order_card",
        order_id=order["id"],
        status=STATUS_LABELS.get(order["status"], order["status"]),
        created_at=format_dt(order["created_at"]),
        paid_at=format_dt(order["paid_at"]),
        done_at=format_dt(order["done_at"]),
        product_title=esc(order["product_title"]),
        amount=int(order["amount"]),
        charge_id=esc(order["charge_id"] or "—"),
        buyer_name=esc(order["first_name"] or t("admin_buyer_anonymous")),
        buyer_username=_buyer_username_html(order),
        buyer_id=f'<a href="tg://user?id={user_id}">{user_id}</a>',
    )


def admin_list_line(order: dict[str, Any]) -> str:
    buyer = (
        f"@{order['username']}"
        if order.get("username")
        else (order.get("first_name") or t("admin_buyer_anonymous"))
    )
    return t(
        "admin_list_line",
        order_id=order["id"],
        created_at=format_dt(order["created_at"]),
        amount=int(order["amount"]),
        status=STATUS_LABELS.get(order["status"], order["status"]),
        buyer=esc(buyer),
    )


def admin_panel_text(stats: dict[str, Any]) -> str:
    return t(
        "admin_panel",
        users=stats.get("users", 0),
        total=stats.get("total", 0),
        awaiting=stats.get("awaiting", 0),
        done=stats.get("done", 0),
        stars=stats.get("stars", 0),
    )
