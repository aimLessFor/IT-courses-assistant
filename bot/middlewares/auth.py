from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery
from sqlalchemy import select

from bot.db.models import Invitation


async def is_teacher(settings, sessions, user_id):
    if user_id in settings.admin_ids:
        return True
    async with sessions() as session:
        return bool(await session.scalar(select(Invitation.approved).filter_by(user_id=user_id)))


class PrivateChat(BaseMiddleware):
    async def __call__(self, handler, event, data):
        message = event.message if isinstance(event, CallbackQuery) else event
        if not message or message.chat.type != "private":
            return

        data["is_admin"] = await is_teacher(data["settings"], data["sessions"], event.from_user.id)
        return await handler(event, data)


class AdminOnly(BaseMiddleware):
    async def __call__(self, handler, event, data):
        if data["is_admin"]:
            return await handler(event, data)

        text = "Эта команда доступна только преподавателю."
        if isinstance(event, CallbackQuery):
            return await event.answer(text, show_alert=True)
        return await event.answer(text)
