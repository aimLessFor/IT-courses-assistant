from unittest.mock import patch

from aiogram import Bot, Dispatcher
from sqlalchemy import select

from bot.config import load_settings
from bot.db.models import Group
from bot.main import run


def test_startup(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123456:test")
    monkeypatch.setenv("ADMIN_IDS", "77")
    for key in ("DATABASE_PATH", "UPLOADS_DIR", "LOG_PATH"):
        monkeypatch.delenv(key, raising=False)

    settings = load_settings(tmp_path)

    async def offline_polling(dp, bot, **kwargs):
        assert dp["settings"].admin_ids == {77}
        assert settings.uploads_dir.is_dir()
        assert settings.log_path.is_file()
        assert settings.database_path.is_file()
        async with dp["sessions"]() as session:
            assert await session.scalar(select(Group.id)) is None

    with patch("bot.main.load_settings", return_value=settings):
        with patch.object(Bot, "me", return_value=True) as me:
            with patch.object(Dispatcher, "start_polling", offline_polling):
                run()
            me.assert_awaited_once()
