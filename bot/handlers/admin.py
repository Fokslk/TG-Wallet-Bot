from __future__ import annotations

import math

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.config import Settings
from bot.constants import PAID_STATUSES, STATUS_DONE, STATUS_PAID
from bot.db import Database
from bot.filters import IsAdmin
from bot.handlers.helpers import safe_edit, split_callback
from bot.keyboards import (
    ADMIN_FILTER_TITLES,
    ADMIN_PAGE_SIZE,
    admin_list_kb,
    admin_order_kb,
    admin_panel_kb,
)
from bot.services import complete_order
from bot.texts import admin_list_line, admin_order_card, admin_panel_text, t

router = Router(name="admin")
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


def _filter_statuses(status_filter: str) -> tuple[tuple[str, ...], str]:
    if status_filter == "new":
        return (STATUS_PAID,), ADMIN_FILTER_TITLES["new"]
    if status_filter == "done":
        return (STATUS_DONE,), ADMIN_FILTER_TITLES["done"]
    return PAID_STATUSES, ADMIN_FILTER_TITLES["all"]


async def _render_list(
    message: Message, db: Database, status_filter: str, page: int
) -> None:
    statuses, title = _filter_statuses(status_filter)
    total = await db.count_orders(statuses=statuses)
    pages = max(1, math.ceil(total / ADMIN_PAGE_SIZE))
    page = max(0, min(page, pages - 1))
    orders = await db.list_orders(
        statuses=statuses, limit=ADMIN_PAGE_SIZE, offset=page * ADMIN_PAGE_SIZE
    )
    lines = [t("admin_list_header", title=title, page=page + 1, pages=pages), ""]
    if not orders:
        lines.append(t("admin_list_empty"))
    else:
        for order in orders:
            lines.append(admin_list_line(order))
        lines.extend(["", t("admin_list_hint")])
    await safe_edit(
        message,
        "\n".join(lines),
        admin_list_kb(orders, status_filter=status_filter, page=page, pages=pages),
    )


def _parse_order_callback(data: str | None) -> tuple[int | None, str, int]:
    """adm:{order|done}:{id}:{filter}:{page} → (id, filter, page)."""
    parts = split_callback(data)
    if len(parts) < 5:
        return None, "all", 0
    try:
        order_id = int(parts[2])
    except ValueError:
        return None, "all", 0
    status_filter = parts[3] if parts[3] in ADMIN_FILTER_TITLES else "all"
    page = int(parts[4]) if parts[4].isdigit() else 0
    return order_id, status_filter, page


@router.message(Command("admin"))
async def admin_panel(
    message: Message, db: Database, settings: Settings
) -> None:
    await db.upsert_user(
        message.from_user.id,
        message.from_user.username or "",
        message.from_user.first_name or "",
    )
    stats = await db.get_stats()
    await message.answer(admin_panel_text(stats), reply_markup=admin_panel_kb(stats))


@router.callback_query(F.data == "adm:panel")
async def admin_panel_cb(callback: CallbackQuery, db: Database) -> None:
    stats = await db.get_stats()
    await safe_edit(callback.message, admin_panel_text(stats), admin_panel_kb(stats))
    await callback.answer()


@router.callback_query(F.data.startswith("adm:list:"))
async def admin_list(callback: CallbackQuery, db: Database) -> None:
    parts = split_callback(callback.data)
    status_filter = parts[2] if len(parts) > 2 and parts[2] in ADMIN_FILTER_TITLES else "all"
    page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
    await _render_list(callback.message, db, status_filter, page)
    await callback.answer()


@router.callback_query(F.data.startswith("adm:order:"))
async def admin_order(callback: CallbackQuery, db: Database) -> None:
    order_id, status_filter, page = _parse_order_callback(callback.data)
    order = await db.get_order(order_id) if order_id is not None else None
    if not order:
        await callback.answer(t("admin_order_not_found"), show_alert=True)
        return
    await safe_edit(
        callback.message,
        admin_order_card(order),
        admin_order_kb(order, status_filter=status_filter, page=page),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm:done:"))
async def admin_done(callback: CallbackQuery, db: Database, bot: Bot) -> None:
    order_id, status_filter, page = _parse_order_callback(callback.data)
    order = await db.get_order(order_id) if order_id is not None else None
    if not order:
        await callback.answer(t("admin_order_not_found"), show_alert=True)
        return

    ok, fresh, notified = await complete_order(bot, db, order, callback.from_user.id)
    if not ok or fresh is None:
        if fresh is not None:
            await safe_edit(
                callback.message,
                admin_order_card(fresh),
                admin_order_kb(fresh, status_filter=status_filter, page=page),
            )
        await callback.answer(t("admin_done_unavailable"), show_alert=True)
        return

    await safe_edit(
        callback.message,
        admin_order_card(fresh),
        admin_order_kb(fresh, status_filter=status_filter, page=page),
    )
    if notified:
        await callback.answer(t("admin_done_alert", order_id=fresh["id"]))
    else:
        await callback.answer(
            t("admin_done_notify_failed_alert", order_id=fresh["id"]), show_alert=True
        )
