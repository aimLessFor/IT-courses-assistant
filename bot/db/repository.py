from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import Group, Lab, Student, Submission, Course
from bot.services.courses import has_course
from bot.services.parser import LabRow, StudentRow, TableError, group_code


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
        if group.course_code != row.course_code and not await has_course(session, group, row.course_code):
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

    for extra in await session.scalars(select(Course)):
        by_course.setdefault(extra.code, []).append(extra.group_id)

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


async def list_groups(session):
    query = select(Group).where(select(Student.id).where(Student.group_id == Group.id).exists())
    return list(await session.scalars(query.order_by(Group.course_code, Group.code)))


async def find_group(session: AsyncSession, code: str):
    return await session.scalar(select(Group).where(Group.code == group_code(code)))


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


async def student_profile(session: AsyncSession, telegram_id: int):
    query = select(Student, Group).join(Group).where(Student.telegram_id == telegram_id)
    return (await session.execute(query)).first()


async def find_lab(session: AsyncSession, group: Group, number: str, course=None):
    query = select(Lab).filter_by(group_id=group.id, course_code=course or group.course_code, number=number)
    return await session.scalar(query)


def add_submission(session, student_id, lab, path, submitted_at):
    # Дедлайн действует до конца указанного дня по времени курса.
    late = submitted_at.date() > lab.deadline
    work = Submission(
        student_id=student_id,
        lab_id=lab.id,
        file_path=path,
        submitted_at=submitted_at,
        is_late=late,
        status="опоздание" if late else "в срок",
    )
    session.add(work)
    return work


async def group_counts(session):
    labs = (
        select(func.count(Lab.id)).where(Lab.group_id == Group.id)
        .correlate(Group).scalar_subquery()
    )
    extra = select(func.group_concat(Course.code, ", ")).where(Course.group_id == Group.id).correlate(Group).scalar_subquery()
    courses = Group.course_code + func.coalesce(", " + extra, "")
    query = (
        select(Group.code, courses.label("course_code"), func.count(Student.id).label("total"),
               func.count(Student.telegram_id).label("registered"), labs.label("labs"))
        .join(Student).group_by(Group.id).order_by(Group.course_code, Group.code)
    )
    return (await session.execute(query)).all()


async def student_labs(session, student, group, all_courses=False):
    # Несколько попыток по одной работе дают одну отметку о сдаче.
    passed = select(Submission.id).where(
        Submission.student_id == student.id, Submission.lab_id == Lab.id
    ).exists()
    query = (
        select(Lab, passed).where(Lab.group_id == group.id)
        .order_by(Lab.deadline, Lab.number)
    )
    if not all_courses:
        query = query.where(Lab.course_code == group.course_code)
    return (await session.execute(query)).all()
