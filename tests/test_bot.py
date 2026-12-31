from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from aiogram import Bot
from aiogram.types import Update

from bot.config import load_settings
from bot.main import create_dispatcher


@pytest_asyncio.fixture
async def chat(tmp_path, monkeypatch, sessions):
    # Telegram заменяем локальным сбором ответов, обработчики работают как при запуске.
    monkeypatch.setenv("BOT_TOKEN", "123456:test")
    monkeypatch.setenv("ADMIN_IDS", "77")
    settings = load_settings(tmp_path)
    dp = create_dispatcher(settings)
    dp["sessions"] = sessions

    async with Bot(settings.token.get_secret_value()) as bot:
        bot.session.make_request = AsyncMock(return_value=True)

        async def send(text, user_id=42, chat_type="private"):
            update = Update.model_validate({
                "update_id": 1,
                "message": {
                    "message_id": 1,
                    "date": 1798600000,
                    "from": {"id": user_id, "is_bot": False, "first_name": "Иван"},
                    "chat": {"id": user_id, "type": chat_type},
                    "text": text,
                },
            })
            bot.session.make_request.reset_mock()
            await dp.feed_update(bot, update)
            return [call.args[1] for call in bot.session.make_request.await_args_list]

        yield send


@pytest.mark.asyncio
async def test_common_commands(chat):
    assert "/help" in (await chat("/start"))[0].text
    assert "/id" in (await chat("/help"))[0].text
    assert "42" in (await chat("/id"))[0].text


@pytest.mark.asyncio
async def test_group_chat_is_ignored(chat):
    assert await chat("/id", chat_type="group") == []


@pytest.mark.asyncio
async def test_student_cannot_use_admin_commands(chat):
    assert "студент" in (await chat("/start"))[0].text
    assert "/admin" not in (await chat("/help"))[0].text
    assert "только преподавателю" in (await chat("/admin"))[0].text


@pytest.mark.asyncio
async def test_admin_access(chat):
    assert "преподаватель" in (await chat("/start", user_id=77))[0].text
    assert "/admin" in (await chat("/help", user_id=77))[0].text
    assert "Доступ подтверждён" in (await chat("/admin", user_id=77))[0].text
    assert await chat("/admin", user_id=77, chat_type="group") == []
