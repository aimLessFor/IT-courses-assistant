import asyncio

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.config import Settings
from bot.db.repository import save_labs, save_students
from bot.middlewares.auth import AdminOnly
from bot.services.parser import TableError, check_file, parse_table
from bot.states.registration import Upload


async def admin_menu(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Меню преподавателя. Доступ подтверждён.\n"
        "1. /students — загрузить список студентов\n"
        "2. /labs — загрузить дедлайны\n"
        "3. /broadcast — разослать материалы\n"
        "4. /attendance — отметить посещаемость\n"
        "5. /attendance_stats — аналитика и график\n"
        "6. /report — выгрузить отчёт\n"
        "/cancel — отменить действие"
    )


async def ask_file(message: Message, command: CommandObject, state: FSMContext):
    await state.clear()
    await state.set_state(Upload.file)
    await state.update_data(kind=command.command)
    if command.command == "students":
        text = (
            "Пришлите CSV или XLSX со столбцами group, full_name.\n"
            "Для другого курса добавьте столбец course_code.\nПример для проверки — data/examples/students.xlsx."
        )
    else:
        text = (
            "Пришлите labs_deadlines.csv со столбцами course_code, lab_number, title, deadline.\n"
            "Пример строки\nPY,lab01,Списки,2027-02-01"
        )
    await message.answer(text + "\nМаксимум 10 МБ. Для отмены — /cancel.")


async def upload_file(message: Message, state: FSMContext, sessions, settings: Settings):
    kind = (await state.get_data())["kind"]
    file = message.document
    name = file.file_name or ""
    try:
        check_file(name, file.mime_type, file.file_size, kind)
        content = await message.bot.download(file)
        rows = await asyncio.to_thread(
            parse_table, name, content.getvalue(), kind, settings.default_course, file.mime_type
        )
        # Вся таблица загружается одной транзакцией.
        async with sessions.begin() as session:
            if kind == "students":
                count = await save_students(session, rows)
                result = f"Добавлено студентов — {count}. Уже в списке — {len(rows) - count}."
                codes = sorted({row.group for row in rows})
                result += "\nГруппы в файле — " + ", ".join(codes[:10])
                if len(codes) > 10:
                    result += f" и ещё {len(codes) - 10}"
                result += ". Для регистрации — /register."
            else:
                count = await save_labs(session, rows)
                result = f"Добавлено или обновлено заданий по группам — {count}."
    except TableError as error:
        await message.answer(f"{error}\nИзменения не сохранены. Пришлите исправленный файл или /cancel.")
        return

    await state.clear()
    await message.answer(result)


async def remind_file(message: Message):
    await message.answer("Ожидаю документ. Для отмены отправьте /cancel.")


def create_router() -> Router:
    router = Router()
    router.message.middleware(AdminOnly())
    router.callback_query.middleware(AdminOnly())
    router.message.register(admin_menu, Command("admin"))
    router.message.register(ask_file, Command("students", "labs"))
    router.message.register(upload_file, Upload.file, F.document)
    router.message.register(remind_file, Upload.file, ~F.text.startswith("/"))
    return router
