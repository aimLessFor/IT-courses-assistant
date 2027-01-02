from datetime import date

import pytest
from sqlalchemy import select

from bot.db.models import Group, Lab, Student
from bot.db.repository import save_labs, save_students
from bot.services.parser import MAX_SIZE, TableError, check_file, parse_table
from scripts.create_examples import create_examples


def test_example_files(tmp_path):
    create_examples(tmp_path)
    csv = parse_table("students.csv", (tmp_path / "students.csv").read_bytes(), "students")
    excel = parse_table("students.xlsx", (tmp_path / "students.xlsx").read_bytes(), "students")
    assert len(excel) == 5 and csv == excel
    assert excel[0].group == "09-615"
    assert excel[0].course_code == "PY"
    labs = parse_table("labs.csv", (tmp_path / "labs_deadlines.csv").read_bytes(), "labs")
    assert labs[0].deadline == date(2027, 2, 1)
    assert len(labs) == 3


def test_custom_course():
    data = "full_name;group;course_code\nИванов Иван;09-615;db".encode()
    assert parse_table("students.csv", data, "students")[0].course_code == "DB"


@pytest.mark.parametrize("data, message", [
    ("group,name\n09-615,Иванов Иван", "заголовок"),
    ("group,full_name\n", "нет данных"),
    ("group,full_name\n09-615,Иванов", "full_name"),
    ("group,full_name\n../x,Иванов Иван", "group"),
    ("group,full_name\n09-615,Иванов Иван\n09-615,ИВАНОВ  ИВАН", "Строка 3"),
    ("group,full_name\n09-615,Иванов Иван,лишнее", "Строка 2"),
])
def test_bad_students(data, message):
    with pytest.raises(TableError, match=message):
        parse_table("students.csv", data.encode(), "students")


@pytest.mark.parametrize("day", ["2027-02-29", "01.02.2027", "20270201", ""])
def test_bad_deadline(day):
    csv = f"course_code,lab_number,title,deadline\nPY,lab01,Списки,{day}"
    with pytest.raises(TableError, match=r"Строка 2.*deadline"):
        parse_table("labs.csv", csv.encode(), "labs")


def test_file_checks():
    with pytest.raises(TableError, match="10 МБ"):
        check_file("students.csv", "text/csv", MAX_SIZE + 1, "students")
    with pytest.raises(TableError, match="Тип документа"):
        check_file("students.xlsx", "application/pdf", 200, "students")
    with pytest.raises(TableError, match="CSV"):
        check_file("labs.xlsx", None, 200, "labs")
    with pytest.raises(TableError, match="XLSX"):
        parse_table("students.xlsx", b"not an excel workbook", "students")


@pytest.mark.asyncio
async def test_import_rollback(sessions):
    data = b"group,full_name,course_code\n09-615,Foo Bar,PY\n09-615,John Doe,JS"
    with pytest.raises(TableError, match="09-615"):
        async with sessions.begin() as session:
            await save_students(session, parse_table("students.csv", data, "students"))
    async with sessions() as session:
        assert await session.scalar(select(Group.id)) is None
        assert await session.scalar(select(Student.id)) is None


@pytest.mark.asyncio
async def test_update_labs(sessions, tmp_path):
    create_examples(tmp_path)
    students = parse_table("students.csv", (tmp_path / "students.csv").read_bytes(), "students")
    labs = parse_table("labs.csv", (tmp_path / "labs_deadlines.csv").read_bytes(), "labs")
    with pytest.raises(TableError, match="студентов курса"):
        async with sessions.begin() as session:
            await save_labs(session, labs)
    async with sessions.begin() as session:
        assert await save_students(session, students) == 5
        assert await save_labs(session, labs) == 6
    async with sessions.begin() as session:
        original = list(await session.scalars(select(Lab.id).order_by(Lab.id)))
        labs[0].deadline = date(2027, 3, 5)
        await save_labs(session, labs)
    async with sessions() as session:
        records = list(await session.scalars(select(Lab).order_by(Lab.id)))
        assert [lab.id for lab in records] == original
        changed = [lab.deadline for lab in records if lab.number == "lab01"]
        assert changed == [date(2027, 3, 5)] * 2


@pytest.mark.asyncio
async def test_import_limits_actual_file_size(send, tmp_path, sessions, monkeypatch):
    # Даже если размер из сообщения ещё укладывается в лимит, считаем полученные байты.
    monkeypatch.setattr("bot.services.downloader.MAX_SIZE", 32)
    table = tmp_path / "students.csv"
    table.write_text("group,full_name\n09-615,Петров Иван\n", encoding="utf-8")
    await send("/students", user=77)
    result = await send(user=77, document=table)
    assert "10 МБ" in result.text
    async with sessions() as session:
        assert await session.scalar(select(Student.id)) is None
    table.write_text("group,full_name\n01,A B\n", encoding="utf-8")
    assert "Добавлено студентов — 1" in (await send(user=77, document=table)).text
