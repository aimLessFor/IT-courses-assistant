from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from bot.db.models import Attendance, Student


async def get_marks(session, group, day=None):
    query = (
        select(Attendance).join(Student)
        .where(Student.group_id == group.id, Attendance.course_code == group.course_code)
        .order_by(Attendance.lecture_date, Student.full_name)
    )
    if day is not None:
        query = query.where(Attendance.lecture_date == day)
    return list(await session.scalars(query))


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
