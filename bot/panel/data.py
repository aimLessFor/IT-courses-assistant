from collections import defaultdict
from datetime import date

from pydantic import BaseModel, Field, StrictInt, ValidationError
from sqlalchemy import select

from bot.db import repository
from bot.db.models import Lab, Student, Submission, Review
from bot.services.reviews import feedback
from bot.services.attendance import get_marks, totals, update_marks
from bot.services.parser import LabRow, StudentRow, TableError, group_code


class Roster(BaseModel):
    group: str
    course_code: str
    names: list[str] = Field(min_length=1, max_length=500)


class Marks(BaseModel):
    day: date
    roster: set[StrictInt]
    present: set[StrictInt]
    previous: set[StrictInt] | None


async def dashboard(session, group):
    students = await repository.group_students(session, group.id)
    marks = await get_marks(session, group)
    people, trend, average = totals(students, marks)
    calendar = defaultdict(list)
    for mark in marks:
        ids = calendar[mark.lecture_date.isoformat()]
        if mark.present:
            ids.append(mark.student_id)

    labs = list(await session.scalars(
        select(Lab).filter_by(group_id=group.id, course_code=group.course_code)
        .order_by(Lab.deadline, Lab.number)
    ))
    works = []
    completed = defaultdict(set)
    query = (select(Submission, Lab.number, Student.full_name, Review)
             .outerjoin(Review, Review.work_id == Submission.id)
             .join(Student, Student.id == Submission.student_id)
             .join(Lab, Lab.id == Submission.lab_id)
             .where(Student.group_id == group.id, Lab.group_id == group.id,
                    Lab.course_code == group.course_code)
             .order_by(Submission.submitted_at.desc(), Submission.id.desc()))
    for work, number, name, review in await session.execute(query):
        completed[work.student_id].add(work.lab_id)
        works.append(dict(id=work.id, name=name, number=number, student=work.student_id,
                          late=work.is_late, time=work.submitted_at.isoformat(), **feedback(review)))
    return dict(
        students=[dict(id=s.id, name=s.full_name, registered=s.telegram_id is not None,
                       passed=len(completed[s.id]),
                       visits=stats[1], missed=stats[2], rate=stats[3])
                  for s, stats in zip(students, people)],
        labs=[dict(id=lab.id, number=lab.number, title=lab.title, deadline=lab.deadline.isoformat())
              for lab in labs],
        works=works, marks=calendar, average=average,
        trend=[dict(day=day.isoformat(), rate=rate) for day, rate in trend],
    )


async def add_people(session, group, data):
    try:
        entry = Roster.model_validate(data)
    except ValidationError:
        raise TableError("Укажите группу, шифр курса и от 1 до 500 ФИО.") from None
    rows = []
    for index, name in enumerate(entry.names, start=1):
        try:
            rows.append(StudentRow(group=group_code(entry.group), course_code=entry.course_code.strip().upper(),
                                   full_name=" ".join(name.split())))
        except ValidationError as exc:
            field = exc.errors()[0]["loc"][0]
            message = {"group": "Пример группы — 09-615.", "course_code": "Пример шифра курса — PY.",
                       "full_name": f"Строка {index}. Укажите фамилию и имя без цифр, до 100 символов."}
            raise TableError(message[field]) from None
    if group and (group.code, group.course_code) != (rows[0].group, rows[0].course_code):
        raise TableError("Проверьте группу и курс.")
    if not group and await repository.find_group(session, rows[0].group):
        raise TableError("Такая группа уже есть. Выберите её в списке.")
    count = await repository.save_students(session, rows)
    saved = await repository.find_group(session, rows[0].group)
    return dict(group=group.key if group else saved.id, message=f"Добавлено студентов — {count}")


async def edit_lab(session, group, data):
    entry = LabRow.model_validate({**data, "course_code": group.course_code})
    lab = await repository.find_lab(session, group, entry.lab_number)
    if lab:
        if data.get("id") != lab.id:
            raise TableError("Этот номер уже занят. Откройте задание из календаря.")
        lab.title, lab.deadline = entry.title, entry.deadline
    elif data.get("id") is not None:
        raise TableError("Обновите список заданий.")
    else:
        session.add(Lab(group_id=group.id, number=entry.lab_number, course_code=group.course_code,
                        title=entry.title, deadline=entry.deadline))
    return dict(message="Задание сохранено")


async def edit_marks(session, group, data):
    entry = Marks.model_validate(data)
    await update_marks(session, group, entry.day, entry.roster, entry.previous, entry.present)
    return dict(message=f"Сохранено. Присутствуют {len(entry.present)} из {len(entry.roster)}")
