import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from bot.config import Settings
from bot.db.repository import group_counts, save_labs, save_students
from bot.handlers.common import teacher_home
from bot.middlewares.auth import AdminOnly
from bot.services.downloader import download_document
from bot.services.parser import TableError, WorkError, check_file, parse_table
from bot.services.stats import split_stats
from bot.states.registration import Upload
from scripts.create_examples import create_examples


async def admin_menu(message, state, sessions, settings):
    await state.clear()
    await teacher_home(message, sessions, settings)


async def open_panel(message, settings):
    if not settings.panel_url:
        await message.answer(
            "На компьютере откройте Panel.cmd в папке бота. Для демонстрации есть Demo.cmd. "
            "Для теста внутри Telegram остановите бота и запустите Telegram.cmd. Для постоянного адреса настройте PANEL_URL."
        )
        return
    button = InlineKeyboardButton(text="Открыть панель", web_app=WebAppInfo(url=settings.panel_url))
    await message.answer("Группы, журнал, сроки и работы в одном окне.",
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]))


async def groups(message, sessions):
    async with sessions() as session:
        counts = await group_counts(session)
    if not counts:
        await message.answer("Групп пока нет. Нажмите «👥 Студенты» и загрузите список.")
        return
    lines = ["📚 Группы и регистрация"]
    for code, course, total, registered, labs in counts:
        lines.append(f"\n{course} · {code}\nЗарегистрированы — {registered} из {total}  ·  Заданий — {labs}")
    for part in split_stats(lines):
        await message.answer(part)


def make_template(name):
    # Всегда используем вымышленные данные, даже если локальный пример уже изменён.
    with TemporaryDirectory() as folder:
        create_examples(Path(folder))
        return (Path(folder) / name).read_bytes()


async def send_template(callback, state):
    kind = callback.data.split(":")[1]
    data = await state.get_data()
    if (await state.get_state() != Upload.file or kind != data.get("kind")
            or callback.message.message_id != data.get("panel")):
        await callback.answer("Снова откройте загрузку через меню.", show_alert=True)
        return
    await callback.answer()
    name = "students.xlsx" if kind == "students" else "labs_deadlines.csv"
    file = await asyncio.to_thread(make_template, name)
    await callback.message.answer_document(
        BufferedInputFile(file, filename=name),
        caption="Замените примеры своими данными и пришлите документ в этот чат. Заголовки оставьте.",
    )


async def ask_file(message: Message, command: CommandObject, state: FSMContext):
    await state.clear()
    await state.set_state(Upload.file)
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
    label = "Скачать пример XLSX" if command.command == "students" else "Скачать пример CSV"
    button = InlineKeyboardButton(text=label, callback_data=f"sample:{command.command}")
    panel = await message.answer(
        text + "\nМаксимум 10 МБ. Для отмены — /cancel.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]),
    )
    await state.update_data(kind=command.command, panel=panel.message_id)


async def upload_file(message: Message, state: FSMContext, sessions, settings: Settings):
    kind = (await state.get_data())["kind"]
    file = message.document
    name = file.file_name or ""
    try:
        check_file(name, file.mime_type, file.file_size, kind)
        content = await download_document(message.bot, file)
        rows = await asyncio.to_thread(
            parse_table, name, content, kind, settings.default_course, file.mime_type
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
                result += ". Для регистрации — /register.\nДобавьте задания через «📅 Дедлайны»."
            else:
                count = await save_labs(session, rows)
                result = f"Добавлено или обновлено заданий по группам — {count}."
    except (TableError, WorkError) as error:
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
    router.message.register(open_panel, Command("panel"))
    router.message.register(groups, Command("groups"))
    router.callback_query.register(send_template, F.data.in_({"sample:students", "sample:labs"}))
    router.message.register(ask_file, Command("students", "labs"))
    router.message.register(upload_file, Upload.file, F.document)
    router.message.register(remind_file, Upload.file, ~F.text.startswith("/"))
    return router
