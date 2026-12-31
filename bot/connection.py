"""Подключение к Telegram до запуска опроса и очереди рассылок."""
import asyncio
import logging
from urllib.parse import urlsplit

from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import (
    TelegramAPIError, TelegramNetworkError, TelegramRetryAfter,
    TelegramServerError, TelegramUnauthorizedError,
)


class ConnectionFailed(Exception):
    """Соединение с Telegram не установлено."""


def create_session(settings):
    if not settings.telegram_proxy:
        return AiohttpSession()
    proxy = settings.telegram_proxy.get_secret_value()
    try:
        parts = urlsplit(proxy)
        if parts.scheme not in ("http", "socks5") or not parts.hostname or not parts.port:
            raise ValueError
        return AiohttpSession(proxy=proxy)
    except (ImportError, RuntimeError):
        raise SystemExit(
            "Для TELEGRAM_PROXY установите aiohttp-socks в .venv или очистите поле."
        ) from None
    except (TypeError, ValueError, KeyError):
        raise SystemExit("Проверьте TELEGRAM_PROXY в .env. Нужен адрес HTTP или SOCKS5 с портом.") from None


async def connect(bot, attempts=3):
    for attempt in range(attempts):
        try:
            # me() сохраняет ответ в памяти. При старте polling aiogram использует его повторно.
            async with asyncio.timeout(12):
                await bot.me()
            logging.info("Связь с Telegram установлена.")
            return
        except TelegramUnauthorizedError:
            raise SystemExit("Telegram отклонил токен. Проверьте BOT_TOKEN в .env.") from None
        except TelegramRetryAfter as error:
            raise SystemExit(f"Telegram попросил повторить запуск через {error.retry_after} с.") from None
        except (TelegramNetworkError, TelegramServerError, OSError):
            if attempt + 1 == attempts:
                raise ConnectionFailed from None
            delay = 3 * (attempt + 1)
            logging.warning("Нет ответа от Telegram. Следующая попытка через %s с.", delay)
            await bot.session.close()
            await asyncio.sleep(delay)
        except TelegramAPIError as error:
            raise SystemExit(f"Telegram вернул ошибку {type(error).__name__}.") from None
