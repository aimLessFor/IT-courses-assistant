from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery


class PrivateChat(BaseMiddleware):
    async def __call__(self, handler, event, data):
        message = event.message if isinstance(event, CallbackQuery) else event
        if not message or message.chat.type != "private":
            return

        data["is_admin"] = event.from_user.id in data["settings"].admin_ids
        return await handler(event, data)


class AdminOnly(BaseMiddleware):
    async def __call__(self, handler, event, data):
        if data["is_admin"]:
            return await handler(event, data)

        text = "Эта команда доступна только преподавателю."
        if isinstance(event, CallbackQuery):
            return await event.answer(text, show_alert=True)
        return await event.answer(text)
