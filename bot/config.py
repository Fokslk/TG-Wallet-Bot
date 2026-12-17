from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)

DEFAULT_PRODUCT_TITLE = "Активация кошелька ТГ"
DEFAULT_SUPPORT_CONTACT = "@your_username"


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(
            f"Не задана переменная {name}. Скопируйте .env.example в .env и заполните его."
        )
    return value


def _parse_admin_ids(raw: str) -> tuple[int, ...]:
    ids: list[int] = []
    for chunk in raw.replace(";", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            ids.append(int(chunk))
        except ValueError as exc:
            raise RuntimeError(f"ADMIN_IDS: «{chunk}» не является числом.") from exc
    if not ids:
        raise RuntimeError("ADMIN_IDS пуст. Укажите хотя бы один Telegram user ID.")
    return tuple(dict.fromkeys(ids))


def _parse_channel_id(raw: str) -> int | str:
    value = raw.strip()
    if not value:
        raise RuntimeError("CHANNEL_ID пуст. Укажите @username канала или числовой ID (-100...).")
    if value.startswith("@"):
        if len(value) < 2:
            raise RuntimeError("CHANNEL_ID: укажите @username канала.")
        return value
    try:
        return int(value)
    except ValueError as exc:
        raise RuntimeError(
            f"CHANNEL_ID: «{value}» не похоже на @username или числовой ID (-100...)."
        ) from exc


def _validate_url(name: str, value: str) -> str:
    if not (value.startswith("https://") or value.startswith("http://")):
        raise RuntimeError(f"{name} должен быть ссылкой, начинающейся с https:// или http://")
    return value


def _resolve_path(raw: str, default: str) -> Path:
    path = Path(raw.strip() or default)
    if not path.is_absolute():
        path = BASE_DIR / path
    return path


def _int_env(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} должен быть целым числом.") from exc
    if value < minimum:
        raise RuntimeError(f"{name} не может быть меньше {minimum}.")
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    admin_ids: tuple[int, ...]
    channel_id: int | str
    channel_url: str
    product_title: str
    product_description: str
    product_price_stars: int
    support_contact: str
    db_path: Path
    log_dir: Path


def load_settings() -> Settings:
    settings = Settings(
        bot_token=_required("BOT_TOKEN"),
        admin_ids=_parse_admin_ids(_required("ADMIN_IDS")),
        channel_id=_parse_channel_id(_required("CHANNEL_ID")),
        channel_url=_validate_url("CHANNEL_URL", _required("CHANNEL_URL")),
        product_title=os.getenv("PRODUCT_TITLE", DEFAULT_PRODUCT_TITLE).strip()
        or DEFAULT_PRODUCT_TITLE,
        product_description=os.getenv("PRODUCT_DESCRIPTION", "").strip(),
        product_price_stars=_int_env("PRODUCT_PRICE_STARS", 50, minimum=1),
        support_contact=os.getenv("SUPPORT_CONTACT", "").strip() or DEFAULT_SUPPORT_CONTACT,
        db_path=_resolve_path(os.getenv("DB_PATH", ""), "data/bot.db"),
        log_dir=_resolve_path(os.getenv("LOG_DIR", ""), "logs"),
    )

    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    return settings
