from datetime import datetime
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendMessage
from sqlalchemy import select

from bot.config import load_settings
from bot.db.models import Broadcast, Delivery
from bot.services.mailing import restore_queue, send_due
from scripts.create_examples import create_examples


@pytest_asyncio.fixture
async def admin(send, tmp_path):
    create_examples(tmp_path)
    await send("/students", user=77)
    await send(user=77, document=tmp_path / "students.xlsx")
    for user, group, name in [(42, "09-615", "Иванов Иван Иванович"),
                              (43, "09-616", "Орлова Мария Петровна")]:
        await send("/register", user=user)
        await send(group, user=user)
        await send(name, user=user)

    async def teacher(text=None, **kwargs):
        return await send(text, user=77, **kwargs)

    return teacher


@pytest.mark.asyncio
async def test_admin_only(send):
    assert "преподавателю" in (await send("/broadcast")).text
    assert (await send(button="mail:confirm")).show_alert


@pytest.mark.asyncio
async def test_cancel(admin, sessions):
    await admin("/broadcast")
    await admin(button="mail:group:1")
    await admin("Лекция")
    await admin("Списки")
    await admin(button="mail:skip")
    await admin(button="mail:now")
    assert "отменена" in (await admin(button="mail:cancel")).text
    async with sessions() as session:
        assert await session.scalar(select(Broadcast.id)) is None


@pytest.mark.asyncio
async def test_single_group_and_repeated_confirmation(admin, sessions, tmp_path):
    await admin("/broadcast")
    assert "получателей 1" in (await admin(button="mail:group:1")).text
    await admin("Словари")
    await admin("Задание https://example.org/hw")
    assert "Проверьте" in (await admin("31.02.2027")).text
    await admin("15.02.2027")
    assert "будущее" in (await admin("01.01.2000 12:00")).text
    assert "09-615" in (await admin(button="mail:now")).text
    assert (await admin(button="mail:confirm", panel=99)).show_alert
    async with sessions() as session:
        assert await session.scalar(select(Broadcast.id)) is None
    assert "в очередь" in (await admin(button="mail:confirm")).text
    assert (await admin(button="mail:confirm")).show_alert

    bot = AsyncMock()
    settings = load_settings(tmp_path)
    await send_due(bot, sessions, settings)
    await send_due(bot, sessions, settings)
    assert bot.send_message.await_count == 2  # Студент и сводка преподавателю.
    student, summary = bot.send_message.await_args_list
    assert student.args[0] == 42 and summary.args[0] == 77
    assert "Словари" in student.args[1] and "https://example.org/hw" in student.args[1]
    assert "15.02.2027" in student.args[1] and "1 из 1" in summary.args[1]


@pytest.mark.asyncio
async def test_scheduled_document(admin, sessions, tmp_path):
    await admin("/broadcast")
    await admin(button="mail:all")
    await admin("Практика")
    await admin(document=tmp_path / "students.csv")
    await admin(button="mail:skip")
    await admin("12.03.2099 18:30")
    await admin(button="mail:confirm")

    bot = AsyncMock()
    settings = load_settings(tmp_path)
    await restore_queue(sessions)
    await send_due(bot, sessions, settings)
    bot.send_document.assert_not_awaited()
    with patch("bot.services.mailing.local_time", return_value=datetime(2099, 3, 12, 18, 30)):
        await send_due(bot, sessions, settings)
    calls = bot.send_document.await_args_list
    assert {call.args[0] for call in calls} == {42, 43}
    assert all("Практика" in call.kwargs["caption"] for call in calls)


@pytest.mark.asyncio
async def test_blocked_student(admin, sessions, tmp_path):
    await admin("/broadcast")
    await admin(button="mail:all")
    await admin("Лекция")
    await admin("Урок")
    await admin(button="mail:skip")
    await admin(button="mail:now")
    await admin(button="mail:confirm")

    bot = AsyncMock()
    error = TelegramForbiddenError(method=SendMessage(chat_id=42, text="Урок"), message="blocked")
    bot.send_message.side_effect = [error, True, True]
    await send_due(bot, sessions, load_settings(tmp_path))
    async with sessions() as session:
        status = list(await session.scalars(select(Delivery.status).order_by(Delivery.telegram_id)))
        assert status == ["failed", "sent"]
    assert "1 из 2" in bot.send_message.await_args.args[1]


@pytest.mark.asyncio
async def test_recover_after_stop(admin, sessions, tmp_path):
    await admin("/broadcast")
    await admin(button="mail:all")
    await admin("Лекция")
    await admin("Урок")
    await admin(button="mail:skip")
    await admin(button="mail:now")
    await admin(button="mail:confirm")
    async with sessions.begin() as session:
        row = await session.scalar(select(Delivery).filter_by(telegram_id=42))
        row.status = "sending"

    await restore_queue(sessions)
    bot = AsyncMock()
    await send_due(bot, sessions, load_settings(tmp_path))
    assert [call.args[0] for call in bot.send_message.await_args_list] == [43, 77]
