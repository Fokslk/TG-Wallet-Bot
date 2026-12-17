from __future__ import annotations

CURRENCY_XTR = "XTR"
PAYLOAD_PREFIX = "order:"

STATUS_PENDING = "pending"
STATUS_PAID = "paid"
STATUS_DONE = "done"

STATUS_LABELS: dict[str, str] = {
    STATUS_PENDING: "🕐 Ожидает оплаты",
    STATUS_PAID: "💰 Оплачен — ждёт выдачи",
    STATUS_DONE: "✅ Выполнен",
}

# Заказы, которые видит администратор: оплаченные и выполненные.
PAID_STATUSES = (STATUS_PAID, STATUS_DONE)

EVENT_CREATED = "created"
EVENT_PAID = "paid"
EVENT_DONE = "done"
