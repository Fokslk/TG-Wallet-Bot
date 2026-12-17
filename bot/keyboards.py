from __future__ import annotations

from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.config import Settings
from bot.constants import STATUS_DONE, STATUS_PAID, STATUS_PENDING
from bot.texts import b, buyer_chat_url

ADMIN_PAGE_SIZE = 6

ADMIN_FILTER_TITLES: dict[str, str] = {
    "new": "📥 Ждут выдачи",
    "done": "✅ Выполненные",
    "all": "📋 Все заказы",
}

STATUS_SHORT: dict[str, str] = {
    STATUS_PENDING: "🕐",
    STATUS_PAID: "💰",
    STATUS_DONE: "✅",
}


def btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def kb(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[row for row in rows if row])


# ------------------------------------------------------------------ пользователь


def gate_kb(channel_url: str) -> InlineKeyboardMarkup:
    return kb(
        [InlineKeyboardButton(text=b("subscribe"), url=channel_url)],
        [btn(b("check_sub"), "sub:check")],
        [btn(b("support"), "support:show")],
    )


def main_menu_kb(settings: Settings, *, is_admin: bool = False) -> InlineKeyboardMarkup:
    rows = [[btn(b("buy", product=settings.product_title), "shop:buy")]]
    second_row = [btn(b("support"), "support:show")]
    if is_admin:
        second_row.append(btn(b("admin"), "adm:panel"))
    rows.append(second_row)
    return kb(*rows)


def product_kb(settings: Settings) -> InlineKeyboardMarkup:
    return kb(
        [btn(b("pay", price=settings.product_price_stars), "pay:create")],
        [btn(b("back_to_menu"), "menu:main")],
    )


def back_to_menu_kb() -> InlineKeyboardMarkup:
    return kb([btn(b("back_to_menu"), "menu:main")])


# ------------------------------------------------------------------ администратор


def admin_panel_kb(stats: dict[str, Any]) -> InlineKeyboardMarkup:
    return kb(
        [btn(b("admin_awaiting", count=stats.get("awaiting", 0)), "adm:list:new:0")],
        [
            btn(b("admin_done", count=stats.get("done", 0)), "adm:list:done:0"),
            btn(b("admin_all", count=stats.get("total", 0)), "adm:list:all:0"),
        ],
        [btn(b("back_to_menu"), "menu:main")],
    )


def admin_list_kb(
    orders: list[dict[str, Any]],
    *,
    status_filter: str,
    page: int,
    pages: int,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for order in orders:
        buyer = (
            f"@{order['username']}"
            if order.get("username")
            else (order.get("first_name") or "—")
        )
        short = STATUS_SHORT.get(order["status"], "•")
        label = b(
            "admin_list_item",
            order_id=order["id"],
            mark=short,
            amount=int(order["amount"]),
            buyer=buyer[:16],
        )
        rows.append([btn(label, f"adm:order:{order['id']}:{status_filter}:{page}")])

    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(btn(b("prev"), f"adm:list:{status_filter}:{page - 1}"))
    if page + 1 < pages:
        nav.append(btn(b("next"), f"adm:list:{status_filter}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([btn(b("admin_back_to_panel"), "adm:panel"), btn(b("back_to_menu"), "menu:main")])
    return kb(*rows)


def admin_order_kb(
    order: dict[str, Any], *, status_filter: str = "new", page: int = 0
) -> InlineKeyboardMarkup:
    order_id = int(order["id"])
    ctx = f"{status_filter}:{page}"
    rows: list[list[InlineKeyboardButton]] = []
    if order["status"] == STATUS_PAID:
        rows.append([btn(b("admin_order_done"), f"adm:done:{order_id}:{ctx}")])
    rows.append([InlineKeyboardButton(text=b("admin_open_chat"), url=buyer_chat_url(order))])
    rows.append(
        [
            btn(b("refresh"), f"adm:order:{order_id}:{ctx}"),
            btn(b("admin_back_to_list"), f"adm:list:{ctx}"),
        ]
    )
    return kb(*rows)
