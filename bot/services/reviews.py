"""Рецензия относится к попытке, срок сдачи остаётся отдельным полем."""
import re
from typing import Literal

from pydantic import BaseModel, Field, StrictInt, ValidationError
from sqlalchemy import select

from bot.db.models import Lab, Review, Student, Submission
from bot.services.parser import TableError


class Mark(BaseModel):
    work_id: StrictInt
    revision: StrictInt
    result: Literal["На проверке", "Зачтено", "На доработку"]
    grade: StrictInt | None = Field(default=None, ge=2, le=5)
    comment: str = Field(default="", max_length=1000)


def feedback(review):
    if not review:
        return dict(result="На проверке", grade=None, comment="", revision=0)
    return dict(result=review.result, grade=review.grade, comment=review.comment, revision=review.revision)


def result_text(review):
    if not review:
        return "На проверке"
    value = review.result
    if review.grade:
        value += f" · оценка {review.grade}"
    if review.comment:
        value += f"\nКомментарий преподавателя — {review.comment}"
    return value


async def mark_work(session, group, data):
    try:
        mark = Mark.model_validate(data)
    except ValidationError:
        raise TableError("Выберите статус и оценку от 2 до 5 или оставьте оценку пустой.") from None
    comment = mark.comment.strip()
    if re.search(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", comment):
        raise TableError("Удалите служебные символы из комментария.")
    query = (select(Submission).join(Student).join(Lab, Lab.id == Submission.lab_id)
             .where(Submission.id == mark.work_id, Student.group_id == group.id,
                    Lab.group_id == group.id, Lab.course_code == group.course_code))
    work = await session.scalar(query)
    if not work:
        raise TableError("Работа не найдена в этой группе и дисциплине.")
    review = await session.get(Review, mark.work_id)
    if (review.revision if review else 0) != mark.revision:
        raise TableError("Работу уже проверили. Обновите список перед изменением.")
    if not review:
        review = Review(work_id=work.id)
        session.add(review)
    review.result = mark.result
    review.grade = mark.grade
    review.comment = comment
    review.revision = mark.revision + 1
    return dict(message="Сохранено. Студент увидит результат в кабинете и /stats.")
