from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

import aiosqlite

from bot.constants import (
    CURRENCY_XTR,
    EVENT_CREATED,
    EVENT_DONE,
    EVENT_PAID,
    PAYLOAD_PREFIX,
    PAID_STATUSES,
    STATUS_DONE,
    STATUS_PAID,
    STATUS_PENDING,
)
from bot.utils import now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT NOT NULL DEFAULT '',
    first_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    first_name TEXT NOT NULL DEFAULT '',
    product_title TEXT NOT NULL,
    amount INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'XTR',
    status TEXT NOT NULL DEFAULT 'pending',
    payload_uuid TEXT NOT NULL UNIQUE,
    charge_id TEXT UNIQUE,
    provider_charge_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    paid_at TEXT,
    done_at TEXT,
    done_by INTEGER
);

CREATE TABLE IF NOT EXISTS order_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    event TEXT NOT NULL,
    actor_id INTEGER,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_payload ON orders(payload_uuid);
CREATE INDEX IF NOT EXISTS idx_order_events_order ON order_events(order_id);
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._conn: aiosqlite.Connection | None = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("База данных не подключена. Вызовите connect().")
        return self._conn

    async def connect(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA foreign_keys = ON")
        await self._conn.executescript(SCHEMA)
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @staticmethod
    def _rows(rows: list[aiosqlite.Row]) -> list[dict[str, Any]]:
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------ пользователи

    async def upsert_user(self, user_id: int, username: str, first_name: str) -> None:
        now = now_iso()
        await self.conn.execute(
            """
            INSERT INTO users (user_id, username, first_name, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name,
                updated_at = excluded.updated_at
            """,
            (int(user_id), username or "", first_name or "", now, now),
        )
        await self.conn.commit()

    async def get_user(self, user_id: int) -> dict[str, Any] | None:
        cursor = await self.conn.execute("SELECT * FROM users WHERE user_id = ?", (int(user_id),))
        row = await cursor.fetchone()
        return dict(row) if row else None

    # ------------------------------------------------------------------ заказы

    async def create_order(
        self,
        *,
        user_id: int,
        username: str,
        first_name: str,
        product_title: str,
        amount: int,
    ) -> dict[str, Any]:
        """Создаёт заказ в статусе pending и возвращает его запись."""
        conn = self.conn
        payload_uuid = uuid4().hex
        now = now_iso()
        cursor = await conn.execute(
            """
            INSERT INTO orders (
                user_id, username, first_name, product_title, amount,
                currency, status, payload_uuid, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(user_id),
                username or "",
                first_name or "",
                product_title,
                int(amount),
                CURRENCY_XTR,
                STATUS_PENDING,
                payload_uuid,
                now,
            ),
        )
        order_id = int(cursor.lastrowid)
        await conn.execute(
            "INSERT INTO order_events (order_id, event, actor_id, details, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (order_id, EVENT_CREATED, int(user_id), "", now),
        )
        await conn.commit()
        order = await self.get_order(order_id)
        assert order is not None
        return order

    async def get_order(self, order_id: int) -> dict[str, Any] | None:
        cursor = await self.conn.execute("SELECT * FROM orders WHERE id = ?", (int(order_id),))
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def get_order_by_payload(self, payload: str | None) -> dict[str, Any] | None:
        if not payload or not payload.startswith(PAYLOAD_PREFIX):
            return None
        payload_uuid = payload[len(PAYLOAD_PREFIX):].strip()
        if not payload_uuid:
            return None
        cursor = await self.conn.execute(
            "SELECT * FROM orders WHERE payload_uuid = ?", (payload_uuid,)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def mark_order_paid(
        self, order_id: int, charge_id: str, provider_charge_id: str = ""
    ) -> bool:
        """Атомарно переводит pending → paid. False, если заказ уже не pending или charge_id занят."""
        if not charge_id:
            return False
        conn = self.conn
        now = now_iso()
        try:
            await conn.execute("BEGIN IMMEDIATE")
            cursor = await conn.execute(
                """
                UPDATE orders
                SET status = ?, charge_id = ?, provider_charge_id = ?, paid_at = ?
                WHERE id = ? AND status = ?
                """,
                (STATUS_PAID, charge_id, provider_charge_id or "", now, int(order_id), STATUS_PENDING),
            )
            if cursor.rowcount == 0:
                await conn.rollback()
                return False
            await conn.execute(
                "INSERT INTO order_events (order_id, event, actor_id, details, created_at) "
                "VALUES (?, ?, NULL, ?, ?)",
                (int(order_id), EVENT_PAID, charge_id, now),
            )
            await conn.commit()
            return True
        except aiosqlite.IntegrityError:
            await conn.rollback()
            return False

    async def mark_order_done(self, order_id: int, actor_id: int) -> bool:
        """Атомарно переводит paid → done. False, если заказ уже не paid."""
        conn = self.conn
        now = now_iso()
        try:
            await conn.execute("BEGIN IMMEDIATE")
            cursor = await conn.execute(
                """
                UPDATE orders
                SET status = ?, done_at = ?, done_by = ?
                WHERE id = ? AND status = ?
                """,
                (STATUS_DONE, now, int(actor_id), int(order_id), STATUS_PAID),
            )
            if cursor.rowcount == 0:
                await conn.rollback()
                return False
            await conn.execute(
                "INSERT INTO order_events (order_id, event, actor_id, details, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (int(order_id), EVENT_DONE, int(actor_id), "", now),
            )
            await conn.commit()
            return True
        except Exception:
            await conn.rollback()
            raise

    async def list_orders(
        self,
        *,
        statuses: tuple[str, ...] | list[str] | None = None,
        limit: int = 10,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            where.append(f"status IN ({placeholders})")
            params.extend(statuses)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        params.extend([int(limit), int(offset)])
        cursor = await self.conn.execute(
            f"SELECT * FROM orders {clause} ORDER BY id DESC LIMIT ? OFFSET ?", params
        )
        return self._rows(await cursor.fetchall())

    async def count_orders(
        self, *, statuses: tuple[str, ...] | list[str] | None = None
    ) -> int:
        where: list[str] = []
        params: list[Any] = []
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            where.append(f"status IN ({placeholders})")
            params.extend(statuses)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        cursor = await self.conn.execute(f"SELECT COUNT(*) AS cnt FROM orders {clause}", params)
        row = await cursor.fetchone()
        return int(row["cnt"])

    async def list_order_events(self, order_id: int) -> list[dict[str, Any]]:
        cursor = await self.conn.execute(
            "SELECT * FROM order_events WHERE order_id = ? ORDER BY id", (int(order_id),)
        )
        return self._rows(await cursor.fetchall())

    async def get_stats(self) -> dict[str, Any]:
        cursor = await self.conn.execute(
            "SELECT status, COUNT(*) AS cnt FROM orders GROUP BY status"
        )
        by_status = {row["status"]: int(row["cnt"]) for row in await cursor.fetchall()}
        awaiting = by_status.get(STATUS_PAID, 0)
        done = by_status.get(STATUS_DONE, 0)
        placeholders = ",".join("?" for _ in PAID_STATUSES)
        cursor = await self.conn.execute(
            f"SELECT COALESCE(SUM(amount), 0) AS stars FROM orders WHERE status IN ({placeholders})",
            PAID_STATUSES,
        )
        stars = int((await cursor.fetchone())["stars"])
        cursor = await self.conn.execute("SELECT COUNT(*) AS cnt FROM users")
        users = int((await cursor.fetchone())["cnt"])
        return {
            "users": users,
            "total": awaiting + done,
            "awaiting": awaiting,
            "done": done,
            "stars": stars,
            "pending": by_status.get(STATUS_PENDING, 0),
        }
