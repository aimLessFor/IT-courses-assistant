from datetime import date

import pytest
import pytest_asyncio
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from bot.db.database import create_engine, create_tables
from bot.db.models import Attendance, Group, Student


@pytest_asyncio.fixture
async def sessions(tmp_path):
    engine = create_engine(tmp_path / "data/bot.sqlite3")
    try:
        await create_tables(engine)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_tables_and_restart(tmp_path):
    path = tmp_path / "data/bot.sqlite3"
    engine = create_engine(path)
    try:
        await create_tables(engine)
        sessions = async_sessionmaker(engine)
        async with sessions.begin() as session:
            session.add(Group(code="09-615", course_code="PY"))
    finally:
        await engine.dispose()

    engine = create_engine(path)
    try:
        await create_tables(engine)
        async with engine.connect() as connection:
            tables = await connection.run_sync(lambda conn: inspect(conn).get_table_names())
            assert set(tables) == {
                "groups", "students", "labs", "submissions", "attendance", "broadcasts"
            }
            assert await connection.scalar(select(Group.code)) == "09-615"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_group_must_exist(sessions):
    with pytest.raises(IntegrityError):
        async with sessions.begin() as session:
            session.add(Student(group_id=500, full_name="Иванов Иван"))


@pytest.mark.asyncio
async def test_one_account_per_student(sessions):
    async with sessions.begin() as session:
        group = Group(code="09-615", course_code="PY")
        session.add(group)
        await session.flush()
        session.add(Student(group_id=group.id, full_name="Иванов Иван", telegram_id=123))

    with pytest.raises(IntegrityError):
        async with sessions.begin() as session:
            session.add(Student(group_id=group.id, full_name="Петров Олег", telegram_id=123))

    with pytest.raises(IntegrityError):
        async with sessions.begin() as session:
            session.add(Student(group_id=group.id, full_name="Иванов Иван", telegram_id=456))


@pytest.mark.asyncio
async def test_no_duplicate_attendance(sessions):
    async with sessions.begin() as session:
        group = Group(code="09-615", course_code="PY")
        session.add(group)
        await session.flush()
        student = Student(group_id=group.id, full_name="Иванов Иван")
        session.add(student)
        await session.flush()
        lecture = dict(student_id=student.id, course_code="PY", lecture_date=date(2026, 12, 1))
        session.add(Attendance(**lecture, present=True))

    with pytest.raises(IntegrityError):
        async with sessions.begin() as session:
            session.add(Attendance(**lecture, present=False))
