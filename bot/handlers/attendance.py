import asyncio
from datetime import date, datetime

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile
from sqlalchemy import text

from bot.db import repository
from bot.services.courses import subject, subjects
from bot.keyboards.attendance import calendar_buttons, export_buttons, student_buttons
from bot.keyboards.student_kb import PAGE_SIZE, group_list
from bot.middlewares.auth import AdminOnly
from bot.services.attendance import get_marks, present_ids, totals, update_marks
from bot.services.parser import TableError, group_code
from bot.services.charts import attendance_chart
from bot.services.reports import excel_file, report_data
from bot.services.stats import split_stats


class Journal(StatesGroup):
    group = State()
    calendar = State()
    marks = State()


async def start(message, command: CommandObject, state, sessions):
    await state.clear()
    task = command.command
    if task not in ("attendance", "report"):
        task = "summary"
    async with sessions() as session:
        groups = await subjects(session, await repository.list_groups(session))
        parts = (command.args or "").upper().split()
        choices = [g for g in groups if parts and g.code == group_code(parts[0])
                   and (len(parts) == 1 or parts[1:] == [g.course_code])]
        group = choices[0] if len(choices) == 1 else None
        if choices:
            groups = choices
    if not groups:
        await message.answer("Сначала загрузите список студентов через /students.")
        return
    if group and task == "summary":
        await show_stats(message, sessions, group)
        return
    if group and task == "report":
        await export(message, sessions, group)
        return
    prompt = "Выберите дисциплину и группу."
    if command.args and not choices:
        prompt = "Группа не найдена. " + prompt
    panel = await message.answer(prompt, reply_markup=group_list(groups, "att"))
    await state.set_state(Journal.group)
    await state.update_data(panel=panel.message_id, task=task, choices=groups)


async def show_stats(message, sessions, group):
    async with sessions() as session:
        students = await repository.group_students(session, group.id)
        marks = await get_marks(session, group)
    if not marks:
        await message.answer("Для этой группы нет отметок. Заполните журнал через /attendance.")
        return
    people, days, average = totals(students, marks)
    lines = [f"{group.course_code} · {group.code} · занятий {len(days)}",
             f"Средняя посещаемость группы — {average:g}%",
             "ФИО | Посещено | Пропущено | %"]
    for name, visits, missed, percent in people:
        rate = f"{percent:g}%" if percent is not None else "—"
        lines.append(f"{name} | {visits} | {missed} | {rate}")
    for text in split_stats(lines):
        await message.answer(text)
    chart = await asyncio.to_thread(attendance_chart, group, days)
    await message.answer_photo(BufferedInputFile(chart, filename="attendance.png"))


async def export(message, sessions, group, day=None):
    async with sessions() as session:
        sheets = await report_data(session, group, day)
    if day and not sheets["Посещаемость"][1]:
        await message.answer("За этот день нет сохранённых отметок.")
        return
    file = await asyncio.to_thread(excel_file, sheets)
    name = f"attendance_{group.code}_{group.course_code}_{day}" if day else f"report_{group.code}_{group.course_code}"
    await message.answer_document(BufferedInputFile(file, filename=name + ".xlsx"))


async def export_button(callback, sessions):
    _, action, number, *dates = callback.data.split(":")
    async with sessions() as session:
        group = await subject(session, int(number))
    try:
        day = date.fromisoformat(dates[0]) if action == "daily" else None
    except (ValueError, IndexError):
        group = None
    if not group:
        await callback.answer("Недоступная группа или дата.", show_alert=True)
        return
    await callback.answer()
    await export(callback.message, sessions, group, day)


async def choose_group(message, state, sessions, settings, data, action, number):
    groups = data["choices"]
    if action == "groups":
        if 0 <= number * PAGE_SIZE < len(groups):
            await message.edit_reply_markup(reply_markup=group_list(groups, "att", number))
        return
    group = next((g for g in groups if g.key == number), None)
    if not group:
        return
    title = f"{group.course_code} · группа {group.code}"
    if data["task"] == "attendance":
        month = datetime.now(settings.timezone).date().replace(day=1)
        await state.set_state(Journal.calendar)
        await state.update_data(group=group, month=month)
        await message.edit_text(f"{title}\nВыберите дату занятия.", reply_markup=calendar_buttons(month))
        return
    await state.clear()
    await message.edit_text(title)
    if data["task"] == "report":
        await export(message, sessions, group)
    else:
        await show_stats(message, sessions, group)


async def choose_date(message, state, sessions, data, action, value):
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return
    if action == "month":
        if 1900 <= day.year <= 2100 and day.day == 1 and day != data["month"]:
            await state.update_data(month=day)
            await message.edit_reply_markup(reply_markup=calendar_buttons(day))
        return
    if day.replace(day=1) != data["month"]:
        return
    group = data["group"]
    async with sessions() as session:
        students = await repository.group_students(session, group.id)
        marks = await get_marks(session, group, day)
    previous = present_ids(marks)
    present = previous or set()
    await state.set_state(Journal.marks)
    await state.update_data(day=day, students=students, present=present, previous=previous, page=0)
    await message.edit_text(
        f"{group.course_code} · {group.code} · {day:%d.%m.%Y}\n"
        "Нажмите на ФИО, чтобы изменить отметку.\n✅ присутствует   ⬜ отсутствует",
        reply_markup=student_buttons(students, present, 0),
    )


async def mark_students(message, state, sessions, data, action, value):
    students = data["students"]
    present = data["present"].copy()
    page = data["page"]
    if action == "save":
        group, day = data["group"], data["day"]
        roster = {student.id for student in students}
        try:
            async with sessions.begin() as session:
                await session.execute(text("BEGIN IMMEDIATE"))
                await update_marks(session, group, day, roster, data["previous"], present)
        except TableError as error:
            await state.clear()
            await message.edit_text(f"{error} Откройте /attendance заново.")
            return
        await state.clear()
        await message.edit_text(
            f"Сохранено · {group.course_code} · {group.code} · {day:%d.%m.%Y}\n"
            f"Присутствуют — {len(present)} из {len(students)}. "
            f"Отсутствуют — {len(students) - len(present)}.",
            reply_markup=export_buttons(group.key, day),
        )
        return
    if action == "all":
        present = {student.id for student in students}
    elif action == "none":
        present.clear()
    elif action == "student":
        start = page * PAGE_SIZE
        if not any(s.id == int(value) for s in students[start:start + PAGE_SIZE]):
            return
        present.symmetric_difference_update({int(value)})
    elif action == "page" and int(value) * PAGE_SIZE < len(students) and int(value) != page:
        page = int(value)
    else:
        return
    if page == data["page"] and present == data["present"]:
        return
    await message.edit_reply_markup(reply_markup=student_buttons(students, present, page))
    await state.update_data(present=present, page=page)


async def press(callback, state, sessions, settings):
    data = await state.get_data()
    step = await state.get_state()
    if step not in Journal or data.get("panel") != callback.message.message_id:
        await callback.answer("Кнопка устарела. Начните заново.", show_alert=True)
        return
    action, _, value = callback.data[4:].partition(":")
    message = callback.message
    await callback.answer()
    if action == "cancel":
        await state.clear()
        await message.edit_text("Изменения отменены.")
    elif step == Journal.group and action in ("group", "groups"):
        await choose_group(message, state, sessions, settings, data, action, int(value))
    elif step == Journal.calendar and action == "today":
        today = datetime.now(settings.timezone).date()
        data["month"] = today.replace(day=1)
        await choose_date(message, state, sessions, data, "day", today.isoformat())
    elif step == Journal.calendar and action in ("month", "day"):
        await choose_date(message, state, sessions, data, action, value)
    elif step == Journal.marks and action in ("student", "page", "save", "all", "none"):
        await mark_students(message, state, sessions, data, action, value)


def create_router():
    router = Router()
    router.message.middleware(AdminOnly())
    router.callback_query.middleware(AdminOnly())
    router.message.register(start, Command(
        "attendance", "посещаемость", "посешаемость", "attendance_stats", "report"
    ))
    router.callback_query.register(export_button, F.data.regexp(
        r"^att:(report:-?[0-9]{1,10}|daily:-?[0-9]{1,10}:[0-9-]{10})$"
    ))
    router.callback_query.register(press, F.data.regexp(
        r"^att:((group|groups|student|page):-?[0-9]{1,10}|(day|month):[0-9-]{10}|cancel|noop|save|all|none|today)$"
    ))
    return router
