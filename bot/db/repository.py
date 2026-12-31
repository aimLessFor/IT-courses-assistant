from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import Group, Lab, Student
from bot.services.parser import LabRow, StudentRow, TableError


async def save_students(session: AsyncSession, rows: list[StudentRow]) -> int:
    groups = {g.code: g for g in await session.scalars(select(Group))}
    names = await session.execute(select(Student.group_id, Student.full_name))
    existing = {(group_id, name.casefold()) for group_id, name in names}
    added = 0

    for row in rows:
        group = groups.get(row.group)
        if group is None:
            group = Group(code=row.group, course_code=row.course_code)
            session.add(group)
            await session.flush()
            groups[group.code] = group
        if group.course_code != row.course_code:
            raise TableError(f"Группа {row.group} уже связана с курсом {group.course_code}.")

        key = (group.id, row.full_name.casefold())
        if key not in existing:
            session.add(Student(group_id=group.id, full_name=row.full_name))
            existing.add(key)
            added += 1
    return added


async def save_labs(session: AsyncSession, rows: list[LabRow]) -> int:
    by_course = {}
    for group in await session.scalars(select(Group)):
        by_course.setdefault(group.course_code, []).append(group.id)

    tasks = []
    for row in rows:
        if row.course_code not in by_course:
            raise TableError(f"Сначала загрузите студентов курса {row.course_code}.")
        for group_id in by_course[row.course_code]:
            tasks.append({
                "group_id": group_id,
                "course_code": row.course_code,
                "number": row.lab_number,
                "title": row.title,
                "deadline": row.deadline,
            })

    # Повторный импорт меняет тему и срок, сохраняя прежний ID задания.
    statement = insert(Lab)
    statement = statement.on_conflict_do_update(
        index_elements=["group_id", "course_code", "number"],
        set_={"title": statement.excluded.title, "deadline": statement.excluded.deadline},
    )
    await session.execute(statement, tasks)
    return len(tasks)


async def find_student(session: AsyncSession, telegram_id: int):
    return await session.scalar(select(Student).where(Student.telegram_id == telegram_id))


async def find_group(session: AsyncSession, code: str):
    return await session.scalar(select(Group).where(Group.code == code.strip().upper()))


async def group_students(session: AsyncSession, group_id: int):
    query = select(Student).where(Student.group_id == group_id).order_by(Student.full_name)
    return list(await session.scalars(query))


class RegistrationError(ValueError):
    """Проблема с выбором ФИО или повторной регистрацией."""


async def register_student(session, group_id, student_id, telegram_id, now: datetime):
    # Проверяем свободное место внутри UPDATE, чтобы два человека не заняли одно ФИО.
    query = (
        update(Student)
        .where(
            Student.id == student_id,
            Student.group_id == group_id,
            Student.telegram_id.is_(None),
        )
        .values(telegram_id=telegram_id, registered_at=now)
        .returning(Student.full_name)
    )
    try:
        name = await session.scalar(query)
    except IntegrityError as error:
        raise RegistrationError("Этот аккаунт Telegram уже зарегистрирован.") from error
    if not name:
        raise RegistrationError("ФИО недоступно в этой группе или уже выбрано.")
    return name
