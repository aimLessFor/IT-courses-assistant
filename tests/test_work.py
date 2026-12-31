from datetime import datetime
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import pytest
import pytest_asyncio
from sqlalchemy import select

from bot.db.models import Lab, Submission
from bot.services.downloader import TelegramFile
from bot.services.parser import MAX_SIZE, WorkError, latin_name, parse_work_name
from bot.services.storage import check_zip, save_work
from scripts.create_examples import create_examples

NAME = "PY_lab01_Ivanov_09-615.zip"
LAST_MINUTE = int(datetime(2027, 2, 1, 23, 59, tzinfo=ZoneInfo("Europe/Moscow")).timestamp())


@pytest_asyncio.fixture
async def student(send, tmp_path):
    create_examples(tmp_path)
    await send("/students", user=77)
    await send(user=77, document=tmp_path / "students.xlsx")
    await send("/labs", user=77)
    await send(user=77, document=tmp_path / "labs_deadlines.csv")
    await send("/register")
    await send("09-615")
    result = await send("Иванов Иван Иванович")
    assert "Регистрация завершена" in result.text
    return send


def test_name():
    name = parse_work_name(NAME, "application/zip")
    assert name.course == "PY" and name.number == "lab01"
    assert name.group == "09-615" and name.surname == "Ivanov"
    assert latin_name("Иванов") == "Ivanov"
    assert latin_name("Жиганов") == "Zhiganov"


@pytest.mark.parametrize("filename", [
    "PY_lab00_Ivanov_09-615.zip", "PY_lab1_Ivanov_09-615.zip", NAME + ".exe",
    "PY_lab01_../Ivanov_09-615.zip", "../" + NAME, "lab01.zip",
])
def test_bad_name(filename):
    with pytest.raises(WorkError):
        parse_work_name(filename)


def test_archive_checks():
    with pytest.raises(WorkError):
        parse_work_name(NAME, "application/pdf")
    with pytest.raises(WorkError, match="10 МБ"):
        TelegramFile().write(b"x" * (MAX_SIZE + 1))
    with pytest.raises(WorkError):
        check_zip(b"PK\x03\x04bad", MAX_SIZE)
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("main.py", "print(42)")
    broken = buffer.getvalue().replace(b"print(42)", b"print(41)")
    with pytest.raises(WorkError, match="повреждён"):
        check_zip(broken, MAX_SIZE)


@pytest.mark.parametrize("path", ["../test.py", r"..\test.py", "/root.py", "C:/file.py", "empty/"])
def test_invalid_zip_paths(path):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr(path, b"")
    with pytest.raises(WorkError):
        check_zip(buffer.getvalue(), MAX_SIZE)


@pytest.mark.asyncio
async def test_guest(send, tmp_path):
    create_examples(tmp_path)
    assert "/register" in (await send("/submit")).text
    assert "/register" in (await send(document=tmp_path / NAME)).text
    assert not (tmp_path / "uploads").exists()


@pytest.mark.asyncio
async def test_submit_deadline_and_retry(student, sessions, tmp_path):
    assert NAME in (await student("/submit")).text
    file = tmp_path / NAME
    for _ in range(2):
        result = await student(document=file, mime="application/zip", timestamp=LAST_MINUTE)
        assert "в срок" in result.text and "01.02.2027" in result.text
    other = tmp_path / NAME.replace("Ivanov", "Иванов")
    other.write_bytes(file.read_bytes())
    result = await student(document=other, timestamp=LAST_MINUTE + 60)
    assert "с опозданием" in result.text
    async with sessions() as session:
        works = list(await session.scalars(select(Submission).order_by(Submission.id)))
    assert [work.is_late for work in works] == [False, False, True]
    assert [work.status for work in works] == ["в срок", "в срок", "опоздание"]
    assert works[0].submitted_at == datetime(2027, 2, 1, 23, 59)
    assert works[0].file_path == "09-615/PY/lab01/Ivanov_2027-02-01_23-59.zip"
    assert works[1].file_path.endswith("_2.zip")
    for work in works:
        assert (tmp_path / "uploads" / work.file_path).read_bytes() == file.read_bytes()


@pytest.mark.asyncio
async def test_invalid_submissions(student, sessions, tmp_path):
    for filename, reason in [
        ("PY_lab01_Petrov_09-615.zip", "фамилию"),
        ("PY_lab01_Ivanov_09-616.zip", "группа"),
        ("JS_lab01_Ivanov_09-615.zip", "курс"),
        ("PY_lab09_Ivanov_09-615.zip", "нет"),
        ("answer.zip", "имя"),
        (NAME, "ZIP"),
    ]:
        file = tmp_path / filename
        file.write_bytes(b"not a zip")
        assert reason in (await student(document=file)).text
    async with sessions() as session:
        assert await session.scalar(select(Submission.id)) is None
    assert not (tmp_path / "uploads").exists()


@pytest.mark.asyncio
async def test_db_failure_keeps_first_file(student, tmp_path, sessions):
    file = tmp_path / NAME
    await student(document=file)
    async with sessions() as session:
        first = await session.scalar(select(Submission))
        lab = await session.get(Lab, first.lab_id)
    with patch("bot.db.repository.add_submission", side_effect=RuntimeError("test")):
        with pytest.raises(RuntimeError, match="test"):
            await save_work(sessions, tmp_path / "uploads", first.student_id, lab,
                            parse_work_name(NAME), first.submitted_at, file.read_bytes(), MAX_SIZE)
    assert (tmp_path / "uploads" / first.file_path).read_bytes() == file.read_bytes()
    assert len(list((tmp_path / "uploads").rglob("*.zip"))) == 1
    async with sessions() as session:
        assert len(list(await session.scalars(select(Submission)))) == 1
