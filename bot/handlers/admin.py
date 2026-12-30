from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from bot.middlewares.auth import AdminOnly


async def admin_menu(message: Message):
    await message.answer("Меню преподавателя. Доступ подтверждён.")


def create_router() -> Router:
    router = Router()
    router.message.middleware(AdminOnly())
    router.callback_query.middleware(AdminOnly())
    router.message.register(admin_menu, Command("admin"))
    return router
