from datetime import datetime

from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from bot.db import repository
from bot.keyboards.menu import menu
from bot.services.courses import subjects
from bot.services.stats import split_stats


async def teacher_home(message, sessions, settings):
    async with sessions() as session:
        groups = await repository.group_counts(session)
    total = sum(row.total for row in groups)
    registered = sum(row.registered for row in groups)
    if not groups:
        hint = "Начните с «👥 Студенты». Скачайте пример списка и отправьте заполненный файл."
    elif any(row.labs == 0 for row in groups):
        hint = "Есть группы без заданий. Загрузите расписание через «📅 Дедлайны»."
    else:
        hint = "Откройте «📚 Группы», чтобы проверить регистрацию и число заданий."
    await message.answer(
        "Ассистент по ИТ-курсам · преподаватель\nДоступ подтверждён.\n\n"
        f"Групп — {len(groups)}\nВ списках — {total}\nЗарегистрированы — {registered}\n\n"
        f"{hint}\n\nВсе команды — /help",
        reply_markup=menu(teacher=True, owner=message.from_user.id in settings.admin_ids),
    )


async def student_home(message, sessions, settings, is_admin):
    today = datetime.now(settings.timezone).date()
    async with sessions() as session:
        profile = await repository.student_profile(session, message.from_user.id)
        if profile:
            student, group = profile
            options = await subjects(session, [group])
            assignments = await repository.student_labs(session, student, group, all_courses=True)
    title = "Ассистент по ИТ-курсам · студент"
    if profile:
        done = sum(passed for _, passed in assignments)
        upcoming = [lab for lab, passed in assignments if not passed and lab.deadline >= today]
        late = len(assignments) - done - len(upcoming)
        lines = [title, "", student.full_name, f"{group.code} · {', '.join(s.course_code for s in options)}"]
        if assignments:
            lines.append(f"Сдано работ — {done} из {len(assignments)}")
            if upcoming:
                lab = upcoming[0]
                lines.append(f"\nБлижайший срок · {lab.deadline:%d.%m.%Y}\n{lab.number} · {lab.course_code} · {lab.title}")
            if late:
                lines.append(f"Срок прошёл для заданий — {late}. Их ещё можно сдать.")
            if done == len(assignments):
                lines.append("Все задания сданы!")
        else:
            lines.append("Преподаватель ещё не загрузил задания.")
    else:
        lines = [title, "", "Нажмите «📝 Регистрация», выберите группу и своё ФИО.",
                 "Если группы нет, уточните у преподавателя, загружен ли список."]
    if is_admin:
        lines.append("\n«🏠 Меню» вернёт вас в раздел преподавателя.")
    lines.append(f"\nTelegram ID — {message.from_user.id} · /help")
    await message.answer("\n".join(lines), reply_markup=menu(registered=bool(profile)))


async def start(message: Message, is_admin: bool, state: FSMContext, sessions, settings):
    await state.clear()
    if is_admin:
        await teacher_home(message, sessions, settings)
    else:
        await student_home(message, sessions, settings, is_admin)


async def open_student(message, state, sessions, settings, is_admin):
    await state.clear()
    await student_home(message, sessions, settings, is_admin)


async def cabinet(message, settings):
    if not settings.panel_url:
        await message.answer("Кабинет пока отключён. Сдать работу можно через /submit, "
                             "проверить сроки через /deadlines, посмотреть результаты через /stats.")
        return
    button = InlineKeyboardButton(text="Открыть кабинет", web_app=WebAppInfo(url=settings.panel_url + "/student"))
    await message.answer("Личный кабинет · задания, материалы, сдача работ и посещаемость.",
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]))


async def deadlines(message, sessions, settings):
    today = datetime.now(settings.timezone).date()
    async with sessions() as session:
        profile = await repository.student_profile(session, message.from_user.id)
        if not profile:
            await message.answer("Сначала зарегистрируйтесь через /register.")
            return
        labs = await repository.student_labs(session, *profile, all_courses=True)
    pending = [lab for lab, passed in labs if not passed]
    if not pending:
        await message.answer("Все задания сданы!" if labs else "Заданий пока нет.")
        return
    lines = ["Осталось сдать"]
    for lab in pending:
        days = (lab.deadline - today).days
        label = "срок прошёл" if days < 0 else {0: "сегодня", 1: "завтра"}.get(days, "")
        suffix = f" · {label}" if label else ""
        lines.append(f"{lab.deadline:%d.%m.%Y}{suffix}\n{lab.number} · {lab.course_code} · {lab.title}")
    for part in split_stats(lines):
        await message.answer(part)


async def show_id(message: Message):
    await message.answer(f"Ваш Telegram ID — {message.from_user.id}")


async def cancel(message: Message, state: FSMContext):
    active = await state.get_state()
    await state.clear()
    await message.answer("Действие отменено. Выберите следующий шаг в меню." if active
                         else "Нет незавершённых действий. Главное меню — /menu.")


async def help_command(message: Message, is_admin: bool):
    commands = [
        "Навигация", "/menu — открыть главное меню", "/id — узнать Telegram ID",
        "/cancel — отменить текущее действие", "",
        "Студент", "/cabinet — личный кабинет", "/register — выбрать группу и ФИО", "/profile — мой профиль",
        "/submit — выбрать задание и узнать имя ZIP", "/stats — мои работы",
        "/deadlines — сроки несданных работ",
    ]
    if is_admin:
        commands.extend([
            "", "Преподаватель", "/admin — меню преподавателя", "/panel — открыть Mini App", "/groups — сводка по группам",
            "/students — загрузить студентов", "/labs — загрузить дедлайны",
            "/broadcast — разослать материалы", "/attendance — отметить посещаемость",
            "/attendance_stats — выбрать группу для аналитики",
            "/посещаемость 09-615 — статистика и график", "/report — выгрузить отчёт",
            "/reviews — проверить работу и выставить оценку",
            "/course 09-615 SQL — добавить дисциплину",
            "/join — ссылки для студентов по группам",
            "/invite — приглашение преподавателя (владелец)",
            "/teachers — подтвердить заявку или отозвать права (владелец)",
            "/student — открыть меню студента",
        ])
    await message.answer("\n".join(commands))


def create_router() -> Router:
    router = Router()
    router.message.register(start, CommandStart())
    router.message.register(start, Command("menu"))
    router.message.register(open_student, Command("student", "profile"))
    router.message.register(cabinet, Command("cabinet"))
    router.message.register(deadlines, Command("deadlines"))
    router.message.register(show_id, Command("id"))
    router.message.register(cancel, Command("cancel"))
    router.message.register(help_command, Command("help"))
    return router
