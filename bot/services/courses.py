"""У каждой группы один список студентов, но несколько журналов."""
import re
from dataclasses import dataclass

from sqlalchemy import select

from bot.db.models import Course, Group
from bot.services.parser import TableError


@dataclass(frozen=True)
class Subject:
    id: int
    code: str
    course_code: str
    key: int


async def subjects(session, groups):
    # Старые кнопки используют ID группы. Для новых дисциплин используем
    # отрицательный ID связи, чтобы кнопки разных журналов не совпадали.
    extras = await session.scalars(select(Course).where(Course.group_id.in_([g.id for g in groups])).order_by(Course.code))
    by_group = {}
    for extra in extras:
        by_group.setdefault(extra.group_id, []).append(extra)
    result = []
    for group in groups:
        result.append(Subject(group.id, group.code, group.course_code, group.id))
        for extra in by_group.get(group.id, []):
            result.append(Subject(group.id, group.code, extra.code, -extra.id))
    return result


async def subject(session, key):
    extra = await session.get(Course, -key) if key < 0 else None
    if key < 0 and not extra:
        return None
    group = await session.get(Group, extra.group_id if extra else key)
    if group:
        return Subject(group.id, group.code, extra.code if extra else group.course_code, key)


async def add_course(session, group, code):
    code = code.strip().upper() if isinstance(code, str) else ""
    if not re.fullmatch(r"[A-Z][A-Z0-9]{0,11}", code):
        raise TableError("Укажите шифр курса латиницей, например SQL или PY2.")
    original = await session.get(Group, group.id)
    if await has_course(session, original, code):
        raise TableError("Эта дисциплина уже есть в группе.")
    item = Course(group_id=group.id, code=code)
    session.add(item)
    await session.flush()
    return dict(group=-item.id, message=f"К группе {group.code} добавлен курс {code}")


async def has_course(session, group, code):
    if group.course_code == code:
        return True
    return bool(await session.scalar(select(Course.id).filter_by(group_id=group.id, code=code)))
