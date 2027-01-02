from io import BytesIO
from types import SimpleNamespace

import pytest_asyncio
from aiogram import Bot
from aiogram.types import Message, Update
from sqlalchemy.ext.asyncio import async_sessionmaker

from bot.config import load_settings
from bot.db.database import create_engine, create_tables
from bot.main import create_dispatcher


@pytest_asyncio.fixture
async def sessions(tmp_path):
    engine = create_engine(tmp_path / "data/bot.sqlite3")
    try:
        await create_tables(engine)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def send(sessions, tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123456:test")
    monkeypatch.setenv("ADMIN_IDS", "77")
    monkeypatch.setenv("DEFAULT_COURSE", "PY")
    monkeypatch.setenv("PANEL_URL", "")
    monkeypatch.setenv("UPLOADS_DIR", "uploads")
    monkeypatch.setenv("TIMEZONE", "Europe/Moscow")
    monkeypatch.setenv("DIRECT_HOSTS", "files.example.org")
    dp = create_dispatcher(load_settings(tmp_path))
    dp["sessions"] = sessions
    calls = []

    async def request(bot, method, timeout=None):
        calls.append(method)
        if method.__api_method__ == "getMe":
            return SimpleNamespace(username="TestCoursesBot")
        if method.__api_method__ == "sendMessage":
            return Message.model_validate({
                "message_id": 25, "date": 1798600000,
                "chat": {"id": method.chat_id, "type": "private"}, "text": method.text,
            }, context={"bot": bot})
        return True

    async with Bot("123456:test") as bot:
        bot.session.make_request = request

        async def send_update(text=None, user=42, button=None, panel=25, document=None,
                              timestamp=1798600000, mime=None):
            calls.clear()
            person = {"id": user, "is_bot": False, "first_name": "Иван"}
            message = {
                "message_id": panel, "date": timestamp, "from": person,
                "chat": {"id": user, "type": "private"}, "text": text,
            }
            if document:
                async def download(file, destination=None):
                    if destination is None:
                        destination = BytesIO()
                    destination.write(document.read_bytes())
                    destination.seek(0)
                    return destination

                bot.download = download
                message["document"] = {
                    "file_name": document.name, "file_id": "id", "file_unique_id": "uid",
                    "file_size": document.stat().st_size, "mime_type": mime,
                }
            if button:
                payload = {"callback_query": {
                    "id": "test", "from": person, "chat_instance": "chat",
                    "message": message, "data": button,
                }}
            else:
                payload = {"message": message}
            await dp.feed_update(bot, Update.model_validate({"update_id": 1, **payload}))
            assert not any("Ошибка бота" in (getattr(item, "text", "") or "") for item in calls)
            return calls[-1] if calls else None

        yield send_update
