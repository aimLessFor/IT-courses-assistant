from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message


async def start(message: Message, is_admin: bool, state: FSMContext):
    await state.clear()
    role = "преподаватель" if is_admin else "студент"
    first_step = "/admin — меню преподавателя" if is_admin else "/register — регистрация в группе"
    await message.answer(
        "Привет! Я ассистент по ИТ-курсам.\n"
        f"Ваша роль — {role}.\n{first_step}\n"
        "Список команд доступен через /help."
    )


async def show_id(message: Message):
    await message.answer(f"Ваш Telegram ID — {message.from_user.id}")


async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Действие отменено. Доступные команды — /help.")


async def help_command(message: Message, is_admin: bool):
    commands = [
        "/start — приветствие",
        "/id — узнать свой Telegram ID",
        "/register — зарегистрироваться в группе",
        "/submit — как сдать лабораторную работу",
        "/stats — мои работы и ближайшие сроки",
        "/cancel — отменить текущее действие",
        "/help — список команд",
    ]
    if is_admin:
        commands.extend([
            "/admin — меню преподавателя",
            "/students — загрузить студентов",
            "/labs — загрузить дедлайны",
            "/broadcast — разослать материалы",
            "/attendance — отметить посещаемость",
            "/посещаемость 09-615 — статистика и график",
            "/report — выгрузить отчёт",
        ])
    await message.answer("\n".join(commands))


def create_router() -> Router:
    router = Router()
    router.message.register(start, CommandStart())
    router.message.register(show_id, Command("id"))
    router.message.register(help_command, Command("help"))
    router.message.register(cancel, Command("cancel"))
    return router
