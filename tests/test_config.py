import pytest

from bot.config import load_settings, read_admin_ids


def test_settings(tmp_path, monkeypatch):
    for name in ("ADMIN_IDS", "BOT_TOKEN", "TIMEZONE", "DATABASE_PATH", "UPLOADS_DIR", "LOG_PATH"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValueError, match="BOT_TOKEN"):
        load_settings(tmp_path)

    (tmp_path / ".env").write_text("BOT_TOKEN=example\nADMIN_IDS=42, 77\n", encoding="utf-8")
    settings = load_settings(tmp_path)
    assert settings.admin_ids == {42, 77}
    assert settings.database_path == tmp_path / "data/bot.sqlite3"
    assert settings.timezone.key == "Europe/Moscow"
    assert "example" not in repr(settings)

    monkeypatch.setenv("ADMIN_IDS", "100")
    assert load_settings(tmp_path).admin_ids == {100}


def test_empty_admin_list():
    assert read_admin_ids("") == set()


@pytest.mark.parametrize("value", ["abc", "-1", "0", "11,,12"])
def test_invalid_admin_id(value):
    with pytest.raises(ValueError, match="ADMIN_IDS"):
        read_admin_ids(value)


def test_course_code(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "test")
    monkeypatch.setenv("DEFAULT_COURSE", "db")
    assert load_settings(tmp_path).default_course == "DB"
    monkeypatch.setenv("DEFAULT_COURSE", "../db")
    with pytest.raises(ValueError, match="DEFAULT_COURSE"):
        load_settings(tmp_path)
