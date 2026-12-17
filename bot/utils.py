from __future__ import annotations

import html
from datetime import datetime


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def format_dt(iso_value: str | None) -> str:
    if not iso_value:
        return "—"
    try:
        return datetime.fromisoformat(iso_value).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return iso_value


def esc(value: object) -> str:
    return html.escape(str(value), quote=False)
