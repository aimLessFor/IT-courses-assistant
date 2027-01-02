"""Проверка инструкций README с файлами из репозитория и тестовыми аккаунтами."""
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from openpyxl import load_workbook

from bot.config import load_settings
from bot.services.mailing import send_due

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def button(panel, label):
    return next(b.callback_data for row in panel.reply_markup.inline_keyboard
                for b in row if label in b.text)


@pytest.mark.asyncio
async def test_from_invitation_to_excel(send, sessions, tmp_path):
    owner, teacher, student, other = 77, 201, 202, 203

    async def teach(text=None, **options):
        return await send(text, user=teacher, **options)

    invitation = await send("/invite", user=owner)
    token = invitation.text.split()[0].split("?start=")[1]
    assert str(teacher) in (await teach("/start " + token)).text
    assert "только преподавателю" in (await teach("/students")).text
    pending = await send("/teachers", user=owner)
    await send(user=owner, button=button(pending, "Разрешить"))
    assert "Доступ подтверждён" in (await teach("/menu")).text

    await teach("/students")
    assert "Добавлено студентов — 5" in (await teach(document=EXAMPLES / "students.xlsx")).text
    await teach("/labs")
    assert "группам — 6" in (await teach(document=EXAMPLES / "labs_deadlines.csv")).text
    links = (await teach("/join")).text.splitlines()
    for user, group, name in [(student, "09-615", "Иванов"), (other, "09-616", "Орлова")]:
        link = next(line for line in links if group in line)
        names = await send("/start " + link.split("?start=")[1], user=user)
        reply = await send(button=button(names, name), user=user)
        assert "Регистрация завершена" in reply.text
    assert "только преподавателю" in (await send("/report", user=student)).text

    groups = await teach("/broadcast")
    await teach(button=button(groups, "09-615"))
    await teach("Практика")
    deadline = await teach("Решите первую задачу")
    time = await teach(button=button(deadline, "Без дедлайна"))
    preview = await teach(button=button(time, "Сейчас"))
    await teach(button=button(preview, "Подтвердить"))
    bot = AsyncMock()
    await send_due(bot, sessions, load_settings(tmp_path))
    recipients = [call.args[0] for call in bot.send_message.await_args_list if "Практика" in call.args[1]]
    assert recipients == [student]

    labs = await send("/submit", user=student)
    hint = await send(user=student, button=button(labs, "lab01"))
    archive = EXAMPLES / "PY_lab01_Ivanov_09-615.zip"
    assert archive.name in hint.text
    assert "принята" in (await send(user=student, document=archive)).text
    works = await teach("/reviews")
    attempt = await teach(button=button(works, "Иванов"))
    await teach(button=button(attempt, "Зачтено"))
    assert "Сохранено" in (await teach("5 Отличная работа")).text
    assert "Отличная работа" in (await send("/stats", user=student)).text
    assert "Отличная работа" not in (await send("/stats", user=other)).text

    courses = await teach("/attendance")
    calendar = await teach(button=button(courses, "09-615"))
    students = await teach(button=button(calendar, "Сегодня"))
    marked = await teach(button=button(students, "Иванов"))
    await teach(button=button(marked, "Сохранить"))
    groups = await teach("/report")
    report = await teach(button=button(groups, "09-615"))
    book = load_workbook(BytesIO(report.document.data))
    assert book.sheetnames == ["Сданные работы", "Посещаемость", "Сводка по студентам"]
    work = list(book.worksheets[0].values)[1]
    assert work[-3:] == ("Зачтено", 5, "Отличная работа")
    assert (tmp_path / "uploads" / work[8]).read_bytes() == archive.read_bytes()
    assert book.worksheets[1]["E2"].value == "Присутствует"
    assert list(book.worksheets[2].values)[1][3:] == (1, 2, 1, 0, 100)
    approved = await send("/teachers", user=owner)
    await send(user=owner, button=button(approved, "Отозвать доступ"))
    assert "только преподавателю" in (await teach("/report")).text
