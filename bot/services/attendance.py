from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from bot.db.models import Attendance, Student
from bot.db.repository import group_students
from bot.services.parser import TableError


async def get_marks(session, group, day=None):
    query = (
        select(Attendance).join(Student)
        .where(Student.group_id == group.id, Attendance.course_code == group.course_code)
        .order_by(Attendance.lecture_date, Student.full_name)
    )
    if day is not None:
        query = query.where(Attendance.lecture_date == day)
    return list(await session.scalars(query))


def present_ids(marks):
    # Нет занятия и занятие с нулевой явкой — разные состояния.
    return {m.student_id for m in marks if m.present} if marks else None


async def update_marks(session, group, day, roster, previous, present):
    """Проверка и сохранение выполняются под одной блокировкой записи SQLite."""
    students = await group_students(session, group.id)
    ids = {student.id for student in students}
    if not ids or roster != ids or not present <= ids:
        raise TableError("Состав группы изменился. Обновите журнал.")
    current = await get_marks(session, group, day)
    if present_ids(current) != previous:
        raise TableError("Отметки уже изменены. Обновите журнал перед записью.")
    await save_marks(session, group, day, students, present)


async def save_marks(session, group, day, students, present):
    rows = [
        dict(student_id=student.id, course_code=group.course_code,
             lecture_date=day, present=student.id in present)
        for student in students
    ]
    # Повторное сохранение исправляет отметки за тот же день.
    statement = insert(Attendance)
    await session.execute(statement.on_conflict_do_update(
        index_elements=["student_id", "course_code", "lecture_date"],
        set_={"present": statement.excluded.present},
    ), rows)


def totals(students, marks):
    by_person = defaultdict(list)
    by_day = defaultdict(list)
    for mark in marks:
        by_person[mark.student_id].append(mark.present)
        by_day[mark.lecture_date].append(mark.present)

    people = []
    for student in students:
        values = by_person[student.id]
        visits = sum(values)
        percent = round(100 * visits / len(values), 1) if values else None
        people.append((student.full_name, visits, len(values) - visits, percent))

    days = [(day, round(100 * sum(values) / len(values), 1))
            for day, values in sorted(by_day.items())]
    average = round(100 * sum(m.present for m in marks) / len(marks), 1) if marks else None
    return people, days, average
