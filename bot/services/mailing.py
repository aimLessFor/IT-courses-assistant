import asyncio
import logging
from datetime import datetime

from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from sqlalchemy import select, update

from bot.db.models import Broadcast, Delivery, Student

logger = logging.getLogger(__name__)


def local_time(settings):
    return datetime.now(settings.timezone).replace(tzinfo=None)


def mail_text(title, body, send_at):
    return f"{title}\n{send_at:%d.%m.%Y}\n\n{body}".strip()


async def recipients(session, group_id):
    query = select(Student.telegram_id).where(Student.telegram_id.is_not(None))
    if group_id is not None:
        query = query.where(Student.group_id == group_id)
    return list(await session.scalars(query.order_by(Student.id)))


async def save_mail(session, data):
    mail = Broadcast(
        group_id=data["group_id"], course_code=data["course_code"],
        title=data["title"], body=data["body"], file_id=data["file_id"],
        scheduled_at=data["send_at"],
    )
    session.add(mail)
    await session.flush()
    for user_id in data["users"]:
        session.add(Delivery(broadcast_id=mail.id, telegram_id=user_id))
    return mail.id


async def notify_admins(bot, settings, text):
    for admin in settings.admin_ids:
        try:
            await bot.send_message(admin, text)
        except TelegramAPIError:
            logger.warning("Не удалось уведомить преподавателя %s", admin)


async def send_one(bot, mail, user_id):
    text = mail_text(mail.title, mail.body, mail.scheduled_at)
    if mail.file_id:
        await bot.send_document(user_id, mail.file_id, caption=text)
    else:
        await bot.send_message(user_id, text)


async def send_mail(bot, sessions, settings, mail):
    async with sessions() as session:
        users = list(await session.scalars(
            select(Delivery.telegram_id).filter_by(broadcast_id=mail.id, status="pending")
        ))

    for user_id in users:
        # Сначала закрепляем получателя за этим запуском, затем обращаемся к Telegram.
        query = update(Delivery).filter_by(broadcast_id=mail.id, telegram_id=user_id)
        async with sessions.begin() as session:
            result = await session.execute(query.filter_by(status="pending").values(status="sending"))
            if not result.rowcount:
                continue
        try:
            try:
                await send_one(bot, mail, user_id)
            except TelegramRetryAfter as error:
                await asyncio.sleep(error.retry_after + 1)
                await send_one(bot, mail, user_id)
            status = "sent"
        except (TelegramAPIError, OSError):
            status = "failed"
            logger.warning("Не удалось доставить рассылку %s пользователю %s", mail.id, user_id)
        async with sessions.begin() as session:
            await session.execute(query.values(status=status))
        await asyncio.sleep(0.06)

    async with sessions.begin() as session:
        statuses = list(await session.scalars(
            select(Delivery.status).filter_by(broadcast_id=mail.id)
        ))
        if "pending" in statuses or "sending" in statuses:
            return
        done = await session.execute(
            update(Broadcast).filter_by(id=mail.id, sent_at=None).values(sent_at=local_time(settings))
        )
        if not done.rowcount:
            return

    text = f"Рассылка №{mail.id}. Доставлено {statuses.count('sent')} из {len(statuses)}."
    if "interrupted" in statuses:
        text += f" Не удалось подтвердить доставку для {statuses.count('interrupted')}."
    await notify_admins(bot, settings, text)


async def restore_queue(sessions):
    # Если процесс прервался между отправкой и записью ответа, не дублируем сообщение.
    async with sessions.begin() as session:
        await session.execute(
            update(Delivery).filter_by(status="sending").values(status="interrupted")
        )


async def send_due(bot, sessions, settings):
    try:
        async with sessions() as session:
            query = select(Broadcast).where(
                Broadcast.sent_at.is_(None), Broadcast.scheduled_at <= local_time(settings)
            ).order_by(Broadcast.scheduled_at, Broadcast.id)
            mails = list(await session.scalars(query))
        for mail in mails:
            await send_mail(bot, sessions, settings, mail)
    except Exception as error:
        logger.error("Ошибка очереди рассылок: %s", type(error).__name__)
        await notify_admins(bot, settings, "Ошибка очереди рассылок. Проверьте журнал бота.")
