from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message


async def start(message: Message):
    await message.answer(
        "Привет! Я ассистент по ИТ-курсам.\n"
        "Чтобы увидеть список команд, напиши /help."
    )


async def show_id(message: Message):
    await message.answer(f"Ваш Telegram ID — {message.from_user.id}")


async def help_command(message: Message):
    await message.answer(
        "/start — приветствие\n"
        "/id — узнать свой Telegram ID\n"
        "/help — список команд"
    )


def create_router() -> Router:
    router = Router()
    router.message.filter(F.chat.type == "private")
    router.message.register(start, CommandStart())
    router.message.register(show_id, Command("id"))
    router.message.register(help_command, Command("help"))
    return router
