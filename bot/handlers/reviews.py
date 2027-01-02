"""Проверка работ прямо в чате, в том числе без Mini App."""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select, text

from bot.db.models import Group, Lab, Review, Student, Submission
from bot.middlewares.auth import AdminOnly
from bot.services.courses import subjects
from bot.services.parser import MAX_SIZE, TableError
from bot.services.reviews import mark_work, result_text

RESULTS = ["Зачтено", "На доработку", "На проверке"]
SIZE = 7


class Checking(StatesGroup):
    choose = State()
    result = State()
    comment = State()


def button(label, action):
    return InlineKeyboardButton(text=label, callback_data="check:" + action)


def work_query():
    return (select(Submission, Student, Group, Lab, Review)
            .join(Student, Student.id == Submission.student_id)
            .join(Group, Student.group_id == Group.id)
            .join(Lab, Lab.id == Submission.lab_id)
            .outerjoin(Review, Review.work_id == Submission.id)
            .where(Lab.group_id == Group.id))


async def show_list(message, sessions, state, page=0):
    query = work_query().order_by(Submission.id.desc()).offset(page * SIZE).limit(SIZE + 1)
    async with sessions() as session:
        works = (await session.execute(query)).all()
    if not works:
        await message.answer("Работ пока нет.")
        return
    rows = []
    for work, student, group, lab, review in works[:SIZE]:
        status = {"Зачтено": "✅", "На доработку": "↩️"}.get(review.result if review else None, "⏳")
        label = f"{status} {group.code} · {lab.course_code} {lab.number} · {student.full_name}"
        rows.append([button(label, f"work:{work.id}")])
    arrows = []
    if page:
        arrows.append(button("← Назад", f"page:{page-1}"))
    if len(works) > SIZE:
        arrows.append(button("Далее →", f"page:{page+1}"))
    if arrows:
        rows.append(arrows)
    panel = await message.answer("Выберите попытку. Новые работы сверху. Для отмены — /cancel.",
                                 reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await state.set_state(Checking.choose)
    await state.set_data({"panel": panel.message_id, "ids": [r[0].id for r in works[:SIZE]]})


async def start(message, sessions, state):
    await state.clear()
    await show_list(message, sessions, state)


async def select_work(callback, state, sessions, settings):
    _, action, number = callback.data.split(":")
    index = int(number)
    message = callback.message
    data = await state.get_data()
    step = await state.get_state()
    if data.get("panel") != message.message_id or step not in Checking:
        await callback.answer("Откройте /reviews заново.", show_alert=True)
        return
    await callback.answer()
    if step == Checking.result and action == "result" and index < len(RESULTS):
        await state.update_data(result=RESULTS[index])
        await state.set_state(Checking.comment)
        await message.edit_text(
            f"{data['label']}\n{RESULTS[index]}\n\n"
            "Отправьте оценку от 2 до 5 и комментарий одним сообщением. "
            "Пример — 5 Отличная работа!\nБез оценки начните с дефиса. "
            "Один дефис сохранит только статус. Для отмены — /cancel."
        )
        return
    if step != Checking.choose:
        return
    if action == "page" and index < 100000:
        await show_list(message, sessions, state, index)
        return
    if action != "work" or index not in data["ids"]:
        return
    async with sessions() as session:
        row = (await session.execute(work_query().where(Submission.id == index))).first()
        if not row:
            await message.answer("Работа недоступна. Обновите список через /reviews.")
            return
        work, student, group, lab, review = row
        courses = await subjects(session, [group])
        course = next(g for g in courses if g.course_code == lab.course_code)
    root = settings.uploads_dir.resolve()
    path = (root / work.file_path).resolve()
    if path.is_relative_to(root) and path.suffix == ".zip" and path.is_file() and path.stat().st_size <= MAX_SIZE:
        await message.answer_document(FSInputFile(path))
    else:
        await message.answer("Архив не найден или больше 10 МБ. Проверьте папку uploads на ПК.")
    label = f"{student.full_name} · {group.code}\n{lab.course_code} · {lab.number} · {work.submitted_at:%d.%m.%Y %H:%M}"
    rows = [[button(value, f"result:{i}")] for i, value in enumerate(RESULTS)]
    panel = await message.answer(f"{label}\n{work.status} · {result_text(review)}\n\nВыберите новый статус.",
                                 reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await state.set_state(Checking.result)
    await state.set_data(dict(panel=panel.message_id, work_id=index, course=course, label=label,
                              revision=review.revision if review else 0))


async def comment(message, state, sessions):
    parts = (message.text or "").split(maxsplit=1)
    if not parts or parts[0] not in {"2", "3", "4", "5", "-"}:
        await message.answer("Сначала укажите оценку от 2 до 5 или дефис. Отмена — /cancel.")
        return
    data = await state.get_data()
    data["grade"] = None if parts[0] == "-" else int(parts[0])
    data["comment"] = parts[1] if len(parts) == 2 else ""
    if len(data["comment"]) > 1000:
        await message.answer("Сократите комментарий до 1000 символов.")
        return
    try:
        async with sessions.begin() as session:
            await session.execute(text("BEGIN IMMEDIATE"))
            result = await mark_work(session, data["course"], data)
    except TableError as error:
        await message.answer(f"{error} Откройте /reviews.")
    else:
        await message.answer(result["message"])
    await state.clear()


def create_router():
    router = Router()
    router.message.middleware(AdminOnly())
    router.callback_query.middleware(AdminOnly())
    router.message.register(start, Command("reviews"))
    router.message.register(comment, Checking.comment, ~F.text.startswith("/"))
    router.callback_query.register(select_work, F.data.regexp(r"^check:(work|page|result):[0-9]{1,10}$"))
    return router
