from datetime import datetime, timedelta
from io import BytesIO
from unittest.mock import AsyncMock, patch

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from bot.config import load_settings
from bot.db.models import Invitation, Lab
from bot.services.reminders import remind
from scripts.create_examples import create_examples


async def register(send, tmp_path):
    create_examples(tmp_path)
    for command, name in [("/students", "students.xlsx"), ("/labs", "labs_deadlines.csv")]:
        await send(command, user=77)
        await send(user=77, document=tmp_path / name)
    links = await send("/join", user=77)
    assert "start=group_1" in links.text
    assert "Выберите своё" in (await send("/start group_1")).text
    assert "завершена" in (await send("Иванов Иван Иванович")).text
    assert "уже зарегистрированы" in (await send("/start group_2")).text


@pytest.mark.asyncio
async def test_two_subjects(send, tmp_path):
    await register(send, tmp_path)
    assert "только преподавателю" in (await send("/course 09-615 SQL")).text
    assert "добавлен курс SQL" in (await send("/course 09-615 sql", user=77)).text
    assert "уже есть" in (await send("/course 09-615 SQL", user=77)).text
    assert "PY, SQL" in (await send("/groups", user=77)).text
    doc = tmp_path / "sql.csv"
    doc.write_text("course_code,lab_number,title,deadline\nSQL,lab01,Запросы,2027-01-03", encoding="utf-8")
    await send("/labs", user=77)
    assert "группам — 1" in (await send(user=77, document=doc)).text
    zip_file = tmp_path / "SQL_lab01_Ivanov_09-615.zip"
    zip_file.write_bytes((tmp_path / "PY_lab01_Ivanov_09-615.zip").read_bytes())
    assert "принята" in (await send(document=zip_file)).text
    assert "1 из 4" in (await send("/stats")).text
    assert "SQL_lab01" in (await send(button="work:lab:7")).text
    groups = await send("/attendance", user=77)
    key = next(row[0].callback_data for row in groups.reply_markup.inline_keyboard if "SQL" in row[0].text)
    assert "SQL" in (await send(user=77, button=key)).text
    await send(user=77, button="att:today")
    await send(user=77, button="att:all")
    marks = await send(user=77, button="att:save")
    export = marks.reply_markup.inline_keyboard[0][0].callback_data
    day = await send(user=77, button=export)
    assert load_workbook(BytesIO(day.document.data)).active["B2"].value == "SQL"
    for code, count in [("PY", 0), ("SQL", 1)]:
        doc = await send(f"/report 09-615 {code}", user=77)
        book = load_workbook(BytesIO(doc.document.data))
        assert book["Сданные работы"].max_row == count + 1
        assert book["Посещаемость"].max_row == count * 3 + 1


@pytest.mark.asyncio
async def test_reminders(send, tmp_path, sessions):
    await register(send, tmp_path)
    settings = load_settings(tmp_path)
    bot = AsyncMock()
    with patch("bot.services.reminders.local_time") as clock:
        clock.return_value = datetime(2027, 1, 31, 8)
        await remind(bot, sessions, settings)
        bot.send_message.assert_not_called()
        clock.return_value = datetime(2027, 1, 31, 10)
        await remind(bot, sessions, settings)
        await remind(bot, sessions, settings)
        bot.send_message.assert_awaited_once()
        user, message = bot.send_message.await_args.args
        assert user == 42 and "PY · lab01" in message
        clock.return_value = datetime(2027, 2, 14, 11)
        await send(document=tmp_path / "PY_lab02_Ivanov_09-615.zip")
        await remind(bot, sessions, settings)
        bot.send_message.assert_awaited_once()
        async with sessions.begin() as session:
            lab = await session.get(Lab, 1)
            lab.deadline = clock.return_value.date() + timedelta(days=1)
        settings.reminders = False
        await remind(bot, sessions, settings)
        bot.send_message.assert_awaited_once()
        settings.reminders = True
        await remind(bot, sessions, settings)
        assert bot.send_message.await_count == 2


@pytest.mark.asyncio
async def test_expired_invite(send, sessions):
    link = (await send("/invite", user=77)).text.split()[0].split("=")[1]
    async with sessions.begin() as session:
        invitation = await session.scalar(select(Invitation))
        invitation.expires = datetime(2000, 1, 1)
    assert "недействительна" in (await send("/start " + link)).text
    assert "только преподавателю" in (await send("/admin")).text


@pytest.mark.asyncio
async def test_material_formats(send, tmp_path):
    await register(send, tmp_path)
    await send("/broadcast", user=77)
    await send(button="mail:all", user=77)
    await send("Тема", user=77)
    doc = tmp_path / "file.exe"
    doc.write_bytes(b"test")
    assert "Формат" in (await send(user=77, document=doc)).text
    doc = doc.rename(tmp_path / "lesson.pdf")
    assert "Тип документа" in (await send(user=77, document=doc, mime="text/html")).text
    assert "дедлайн" in (await send(user=77, document=doc, mime="application/pdf")).text


@pytest.mark.asyncio
async def test_chat_review(send, tmp_path):
    await register(send, tmp_path)
    assert "только преподавателю" in (await send("/reviews")).text
    await send(document=tmp_path / "PY_lab01_Ivanov_09-615.zip")
    works = await send("/reviews", user=77)
    choose = works.reply_markup.inline_keyboard[0][0].callback_data
    assert (await send(button=choose)).show_alert
    work = await send(user=77, button=choose)
    assert "На проверке" in work.text
    result = work.reply_markup.inline_keyboard[0][0].callback_data
    assert "Зачтено" in (await send(user=77, button=result)).text
    assert "Сначала" in (await send("6 невозможно", user=77)).text
    assert "Сохранено" in (await send("5 Отлично", user=77)).text
    stats = (await send("/stats")).text
    assert "Зачтено · оценка 5" in stats and "Отлично" in stats and "в срок" in stats
    assert (await send(user=77, button=result)).show_alert
