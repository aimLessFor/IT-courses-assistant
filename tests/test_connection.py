from unittest.mock import AsyncMock, patch

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramNetworkError, TelegramUnauthorizedError
from aiogram.methods import GetMe

from bot.config import load_settings
from bot.connection import ConnectionFailed, connect, create_session
from bot.main import main, run


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for key in ("TELEGRAM_PROXY", "DATABASE_PATH", "UPLOADS_DIR", "LOG_PATH"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("BOT_TOKEN", "123456:test")
    monkeypatch.setenv("ADMIN_IDS", "77")
    return load_settings(tmp_path)


@pytest.mark.asyncio
async def test_network_retry(caplog):
    bot = AsyncMock()
    error = TelegramNetworkError(method=GetMe(), message="secret")
    bot.me.side_effect = [error, TimeoutError(), True]
    with patch("bot.connection.asyncio.sleep", new_callable=AsyncMock) as sleep:
        await connect(bot)
    assert bot.me.await_count == 3
    assert bot.session.close.await_count == 2
    assert [call.args[0] for call in sleep.await_args_list] == [3, 6]
    assert "secret" not in caplog.text


@pytest.mark.asyncio
async def test_unauthorized():
    bot = AsyncMock()
    bot.me.side_effect = TelegramUnauthorizedError(method=GetMe(), message="secret")
    with pytest.raises(SystemExit, match="BOT_TOKEN") as error:
        await connect(bot)
    assert "secret" not in str(error.value)
    bot.me.assert_awaited_once()


@pytest.mark.asyncio
async def test_no_mailing_when_offline(settings):
    with patch.object(Bot, "me", side_effect=TelegramNetworkError(GetMe(), "timeout")):
        with patch("bot.main.restore_queue") as restore, patch("bot.main.AsyncIOScheduler") as scheduler:
            with pytest.raises(ConnectionFailed):
                await main(settings, attempts=1)
    restore.assert_not_called()
    scheduler.assert_not_called()


def test_windows_fallback(settings):
    task = AsyncMock(side_effect=[ConnectionFailed(), None])
    with patch("bot.main.load_settings", return_value=settings), patch("bot.main.main", task):
        with patch("bot.main.sys") as system:
            system.platform = "win32"
            run()
    assert [item.kwargs["attempts"] for item in task.await_args_list] == [1, 2]


def test_proxy_settings(tmp_path, monkeypatch, settings):
    assert create_session(settings).proxy is None
    monkeypatch.setenv("TELEGRAM_PROXY", "http://secret:test@localhost:8080")
    configured = load_settings(tmp_path)
    assert "secret" not in repr(configured)
    with patch("bot.connection.AiohttpSession") as session:
        create_session(configured)
        session.assert_called_once_with(proxy="http://secret:test@localhost:8080")
    monkeypatch.setenv("TELEGRAM_PROXY", "invalid")
    with pytest.raises(SystemExit, match="TELEGRAM_PROXY"):
        create_session(load_settings(tmp_path))
