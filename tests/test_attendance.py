from datetime import date
from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from bot.db.models import Attendance
from bot.keyboards.attendance import calendar_buttons
from bot.services.attendance import totals
from scripts.create_examples import create_examples


async def prepare(send, tmp_path):
    create_examples(tmp_path)
    await send("/students", user=77)
    await send(user=77, document=tmp_path / "students.xlsx")


def buttons(panel):
    return [b for row in panel.reply_markup.inline_keyboard for b in row]


async def open_day(send):
    groups = await send("/attendance", user=77)
    calendar = await send(user=77, button=buttons(groups)[0].callback_data)
    day = next(b.callback_data for b in buttons(calendar) if b.text == "1")
    return await send(user=77, button=day)


def test_leap_month():
    rows = calendar_buttons(date(2028, 2, 1)).inline_keyboard
    assert rows[0][0].callback_data == "att:month:2028-01-01"
    assert rows[0][2].callback_data == "att:month:2028-03-01"
    assert any(b.callback_data == "att:day:2028-02-29" for row in rows for b in row)
    assert rows[2][1].text == "1"


@pytest.mark.asyncio
async def test_journal_rights(send):
    for text in ["/attendance", "/посещаемость 09-615", "/report", "/attendance_stats"]:
        assert "только преподавателю" in (await send(text)).text
    for data in ["att:save", "att:group:1", "att:report:1", "att:daily:1:2026-01-01"]:
        assert "только преподавателю" in (await send(button=data)).text
    assert "/students" in (await send("/attendance", user=77)).text


@pytest.mark.asyncio
async def test_journal_and_export(send, sessions, tmp_path):
    await prepare(send, tmp_path)
    assert "нет отметок" in (await send("/посещаемость 09-615", user=77)).text
    panel = await open_day(send)
    assert "⬜ Иванов" in buttons(panel)[0].text
    assert "устарела" in (await send(user=77, button="att:save", panel=99)).text
    check = await send(user=77, button="att:student:1")
    assert "✅ Иванов" in buttons(check)[0].text
    await send(user=77, button="att:cancel")
    async with sessions() as session:
        assert await session.scalar(select(Attendance.id)) is None

    await open_day(send)
    await send(user=77, button="att:student:1")
    saved = await send(user=77, button="att:save")
    assert "1 из 3" in saved.text
    assert "устарела" in (await send(user=77, button="att:save")).text
    file = await send(user=77, button=buttons(saved)[0].callback_data)
    book = load_workbook(BytesIO(file.document.data))
    assert book.sheetnames == ["Посещаемость"]
    assert book.active.max_row == 4
    assert book.active["E2"].value == "Присутствует"
    assert book.active["E3"].value == "Отсутствует"

    panel = await open_day(send)
    assert "✅ Иванов" in buttons(panel)[0].text
    await send(user=77, button="att:student:2")
    await send(user=77, button="att:save")
    async with sessions() as session:
        rows = list(await session.scalars(select(Attendance)))
        assert len(rows) == 3 and sum(m.present for m in rows) == 2
        assert totals([], rows)[2] == 66.7
    graph = await send("/посещаемость 09-615", user=77)
    assert graph.photo.data.startswith(b"\x89PNG")
    assert "нет отметок" in (await send("/посешаемость 09-616", user=77)).text

    await send("/labs", user=77)
    await send(user=77, document=tmp_path / "labs_deadlines.csv")
    await send("/register")
    await send("09-615")
    await send("Иванов Иван Иванович")
    for _ in range(2):
        await send(document=tmp_path / "PY_lab01_Ivanov_09-615.zip")
    report = await send(user=77, button=buttons(saved)[1].callback_data)
    book = load_workbook(BytesIO(report.document.data))
    assert book.sheetnames == ["Сданные работы", "Посещаемость", "Сводка по студентам"]
    assert book.worksheets[0].max_row == 3
    assert book.worksheets[2].max_row == 4
    assert list(book.worksheets[2].values)[1][3:] == (1, 2, 1, 0, 100)
    export = await send("/report 09-616", user=77)
    empty = load_workbook(BytesIO(export.document.data))
    assert empty.worksheets[0].max_row == empty.worksheets[1].max_row == 1
    assert empty.worksheets[2].max_row == 3


@pytest.mark.asyncio
async def test_pages(send, tmp_path):
    file = tmp_path / "students.csv"
    file.write_text("group,full_name\n" + "".join(
        f"09-615,Студент {letter}\n" for letter in "АБВГДЕЖЗИ"
    ), encoding="utf-8")
    await send("/students", user=77)
    await send(user=77, document=file)
    await open_day(send)
    await send(user=77, button="att:student:1")
    await send(user=77, button="att:page:1")
    await send(user=77, button="att:student:9")
    first = await send(user=77, button="att:page:0")
    assert "✅" in buttons(first)[0].text
    assert "2 из 9" in (await send(user=77, button="att:save")).text


@pytest.mark.asyncio
async def test_month_switch_and_empty_day(send, tmp_path):
    await prepare(send, tmp_path)
    await send("/attendance", user=77)
    first = await send(user=77, button="att:group:1")
    arrow = first.reply_markup.inline_keyboard[0][2]
    calendar = await send(user=77, button=arrow.callback_data)
    day = next(b.callback_data for b in buttons(calendar) if b.text == "2")
    await send(user=77, button=day)
    assert "0 из 3" in (await send(user=77, button="att:save")).text
    await send("/report", user=77)
    file = await send(user=77, button="att:group:1")
    book = load_workbook(BytesIO(file.document.data))
    assert book.worksheets[1]["C2"].value.date().isoformat() == day.split(":")[-1]
    assert book.worksheets[2]["H2"].value == 0
    await send("/attendance_stats", user=77)
    chart = await send(user=77, button="att:group:1")
    assert chart.photo.filename == "attendance.png"


def test_student_without_marks():
    from bot.db.models import Student

    students = [Student(id=1, full_name="Анна"), Student(id=2, full_name="Вера")]
    marks = [Attendance(student_id=1, lecture_date=date(2027, 1, 2), present=False),
             Attendance(student_id=1, lecture_date=date(2027, 1, 1), present=True)]
    people, days, average = totals(students, marks)
    assert average == 50 and people == [("Анна", 1, 1, 50), ("Вера", 0, 0, None)]
    assert days == [(date(2027, 1, 1), 100), (date(2027, 1, 2), 0)]


@pytest.mark.asyncio
async def test_old_chat_cannot_overwrite_panel(send, sessions, tmp_path):
    from bot.db.models import Group
    from bot.panel.data import edit_marks

    await prepare(send, tmp_path)
    # Панель сохраняет другие отметки после открытия журнала в чате.
    await send("/attendance", user=77)
    calendar = await send(user=77, button="att:group:1")
    day = next(b.callback_data for b in buttons(calendar) if b.text == "1")
    await send(user=77, button=day)
    await send(user=77, button="att:student:1")
    async with sessions.begin() as session:
        group = await session.get(Group, 1)
        await edit_marks(session, group, dict(day=day.split(":")[-1], roster=[1, 2, 3],
                                               previous=None, present=[2, 3]))
    answer = await send(user=77, button="att:save")
    assert "измен" in answer.text and "/attendance" in answer.text
    async with sessions() as session:
        marked = await session.scalars(select(Attendance.student_id).filter_by(present=True))
        assert set(marked) == {2, 3}


@pytest.mark.asyncio
async def test_changed_roster_in_chat(send, sessions, tmp_path):
    from bot.db.models import Student

    await prepare(send, tmp_path)
    await open_day(send)
    async with sessions.begin() as session:
        session.add(Student(group_id=1, full_name="Новый Студент"))
    answer = await send(user=77, button="att:save")
    assert "Состав группы" in answer.text and "/attendance" in answer.text
    async with sessions() as session:
        assert await session.scalar(select(Attendance.id)) is None
