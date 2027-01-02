import os
import re
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import dotenv_values
from pydantic import BaseModel, SecretStr

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseModel):
    token: SecretStr
    telegram_proxy: SecretStr | None = None
    admin_ids: set[int]
    database_path: Path
    uploads_dir: Path
    log_path: Path
    timezone: ZoneInfo
    panel_url: str = ""
    reminders: bool = True
    default_course: str = "PY"
    direct_hosts: frozenset[str] = frozenset()


def read_admin_ids(value: str) -> set[int]:
    if not value.strip():
        return set()

    ids = set()
    for part in value.split(","):
        number = part.strip()
        if not number.isdecimal() or int(number) < 1:
            raise ValueError("В ADMIN_IDS укажите числовые ID через запятую.")
        ids.add(int(number))
    return ids


def load_settings(folder: Path = ROOT) -> Settings:
    # Переменные окружения имеют приоритет над .env.
    values = {**dotenv_values(folder / ".env", encoding="utf-8-sig"), **os.environ}
    token = (values.get("BOT_TOKEN") or "").strip()
    if not token:
        raise ValueError("Укажите BOT_TOKEN в файле .env.")

    try:
        timezone = ZoneInfo(values.get("TIMEZONE") or "Europe/Moscow")
    except (ValueError, ZoneInfoNotFoundError) as error:
        raise ValueError("Проверьте TIMEZONE в файле .env.") from error

    course = (values.get("DEFAULT_COURSE") or "PY").strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9]{0,11}", course):
        raise ValueError("Проверьте DEFAULT_COURSE. Пример шифра курса — PY.")

    hosts = (values.get("DIRECT_HOSTS") or "").split(",")
    proxy = (values.get("TELEGRAM_PROXY") or "").strip()
    panel_url = (values.get("PANEL_URL") or "").strip().rstrip("/")
    if panel_url:
        url = urlsplit(panel_url)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.path or url.query or url.fragment or url.port not in (443, None)):
            raise ValueError("Для PANEL_URL нужен HTTPS-адрес без пути, например https://panel.example.org.")

    return Settings(
        panel_url=panel_url,
        reminders=values.get("REMINDERS", "1") not in {"0", "false", "off"},
        telegram_proxy=SecretStr(proxy) if proxy else None,
        token=SecretStr(token),
        admin_ids=read_admin_ids(values.get("ADMIN_IDS") or ""),
        database_path=folder / (values.get("DATABASE_PATH") or "data/bot.sqlite3"),
        uploads_dir=folder / (values.get("UPLOADS_DIR") or "uploads"),
        log_path=folder / (values.get("LOG_PATH") or "logs/bot.log"),
        timezone=timezone,
        default_course=course,
        direct_hosts=frozenset(host.strip().lower() for host in hosts if host.strip()),
    )
