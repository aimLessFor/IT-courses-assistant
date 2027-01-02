"""Один раз напомнить о несданной работе за день до срока."""
import asyncio
import logging
from datetime import timedelta

from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError
from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert

from bot.db.models import Lab, Reminder, Student, Submission
from bot.services.mailing import local_time

logger = logging.getLogger(__name__)


async def remind(bot, sessions, settings):
    now = local_time(settings)
    if not settings.reminders or not 9 <= now.hour < 21:
        return
    deadline = now.date() + timedelta(days=1)
    submitted = select(Submission.id).where(
        Submission.lab_id == Lab.id, Submission.student_id == Student.id
    ).exists()
    notified = select(Reminder.student_id).where(
        Reminder.student_id == Student.id, Reminder.lab_id == Lab.id,
        Reminder.deadline == Lab.deadline,
    ).exists()
    query = (select(Student, Lab).join(Lab, Lab.group_id == Student.group_id)
             .where(Student.telegram_id.is_not(None), Lab.deadline == deadline, ~submitted, ~notified))
    async with sessions() as session:
        pending = (await session.execute(query)).all()
    for student, lab in pending:
        key = dict(student_id=student.id, lab_id=lab.id, deadline=deadline)
        async with sessions.begin() as session:
            claim = await session.execute(insert(Reminder).values(**key).on_conflict_do_nothing())
            if not claim.rowcount:
                continue
            # Студент мог сдать работу, пока отправлялись предыдущие напоминания.
            current = await session.scalar(select(Lab).where(
                Lab.id == lab.id, Lab.deadline == deadline,
                ~select(Submission.id).filter_by(student_id=student.id, lab_id=lab.id).exists()))
            if current is None:
                await session.execute(delete(Reminder).filter_by(**key))
                continue
        try:
            await bot.send_message(
                student.telegram_id,
                f"Завтра, {deadline:%d.%m.%Y}, срок сдачи {lab.course_code} · {lab.number}.\n"
                f"{current.title}\nОтправить архив — /submit",
            )
        except TelegramForbiddenError:
            logger.info("Студент %s запретил сообщения от бота", student.id)
        except (TelegramAPIError, OSError):
            logger.warning("Не доставлено напоминание студенту %s по заданию %s", student.id, lab.id)
            async with sessions.begin() as session:
                await session.execute(delete(Reminder).filter_by(**key))
        await asyncio.sleep(0.06)
