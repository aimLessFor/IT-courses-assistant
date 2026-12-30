from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message


async def start(message: Message, is_admin: bool):
    role = "преподаватель" if is_admin else "студент"
    await message.answer(
        "Привет! Я ассистент по ИТ-курсам.\n"
        f"Ваша роль — {role}.\n"
        "Список команд доступен через /help."
    )


async def show_id(message: Message):
    await message.answer(f"Ваш Telegram ID — {message.from_user.id}")


async def help_command(message: Message, is_admin: bool):
    commands = [
        "/start — приветствие",
        "/id — узнать свой Telegram ID",
        "/help — список команд",
    ]
    if is_admin:
        commands.append("/admin — меню преподавателя")
    await message.answer("\n".join(commands))


def create_router() -> Router:
    router = Router()
    router.message.register(start, CommandStart())
    router.message.register(show_id, Command("id"))
    router.message.register(help_command, Command("help"))
    return router
