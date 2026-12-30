import logging
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.types import Message

from bot.config import load_settings
from bot.middlewares.logging import EventLog


@pytest.mark.asyncio
async def test_failure_notifies_admin(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("BOT_TOKEN", "123456:test")
    monkeypatch.setenv("ADMIN_IDS", "77")
    settings = load_settings(tmp_path)
    caplog.set_level(logging.INFO)

    async with Bot(settings.token.get_secret_value()) as bot:
        bot.session.make_request = AsyncMock(return_value=True)
        message = Message.model_validate({
            "message_id": 1,
            "date": 1798600000,
            "from": {"id": 42, "first_name": "Иван", "is_bot": False},
            "chat": {"id": 42, "type": "private"},
            "text": "личное сообщение",
        }, context={"bot": bot})

        handler = AsyncMock(side_effect=RuntimeError("закрытые данные"))
        await EventLog()(handler, message, {"settings": settings, "bot": bot})
        requests = [call.args[1] for call in bot.session.make_request.await_args_list]
        assert [request.chat_id for request in requests] == [77, 42]
        assert "RuntimeError" in requests[0].text
        assert "Попробуйте" in requests[1].text
        assert "личное сообщение" not in caplog.text
        assert "закрытые данные" not in caplog.text
