from datetime import datetime
from html import escape

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.db import repository
from bot.keyboards.menu import menu
from bot.keyboards.student_kb import PAGE_SIZE, group_list, student_list, work_list
from bot.services.downloader import download_document, download_link
from bot.services.parser import MAX_SIZE, WorkError, latin_name, parse_work_name
from bot.services.stats import split_stats, student_stats
from bot.services.storage import LINK_LIMIT, save_work
from bot.states.registration import Registration


async def start_registration(message: Message, state: FSMContext, sessions, is_admin):
    await state.clear()
    async with sessions() as session:
        student = await repository.find_student(session, message.from_user.id)
    if student:
        await message.answer(f"Вы уже зарегистрированы. ФИО — {student.full_name}.",
                             reply_markup=menu(registered=True))
        return
    async with sessions() as session:
        groups = await repository.list_groups(session)
    if not groups:
        hint = ("Отправьте /students и загрузите файл data/examples/students.xlsx."
                if is_admin else "Попросите преподавателя загрузить список студентов.")
        await message.answer(f"Список студентов пока пуст. {hint} Затем повторите /register.")
        return

    panel = await message.answer(
        "Выберите группу или введите её номер. Для отмены — /cancel.",
        reply_markup=group_list(groups, "reg"),
    )
    await state.set_state(Registration.group)
    await state.update_data(panel=panel.message_id)


async def group_button(callback: CallbackQuery, state: FSMContext, sessions):
    data = await state.get_data()
    if await state.get_state() != Registration.group or data.get("panel") != callback.message.message_id:
        await old_button(callback)
        return
    _, action, number = callback.data.split(":")
    async with sessions() as session:
        groups = await repository.list_groups(session)
    value = int(number)
    if action == "groups" and value * PAGE_SIZE < len(groups):
        await callback.answer()
        await callback.message.edit_reply_markup(reply_markup=group_list(groups, "reg", value))
        return
    group = next((g for g in groups if g.id == value), None)
    if action != "group" or not group:
        await old_button(callback)
        return
    await callback.answer()
    await show_names(callback.message, state, sessions, group)


async def choose_group(message: Message, state: FSMContext, sessions):
    async with sessions() as session:
        group = await repository.find_group(session, message.text)
    await show_names(message, state, sessions, group)


async def show_names(message, state, sessions, group):
    async with sessions() as session:
        students = await repository.group_students(session, group.id) if group else []
    if not students:
        await message.answer("Группа не найдена. Выберите группу кнопкой выше или уточните номер у преподавателя.")
        return
    panel = await message.answer(
        f"Группа {group.code} · Курс {group.course_code}\n"
        "Выберите своё ФИО или введите его полностью, как в списке преподавателя.",
        reply_markup=student_list(students),
    )
    await state.update_data(group_id=group.id, code=group.code, panel=panel.message_id)
    await state.set_state(Registration.name)


async def finish_registration(state, sessions, settings, student_id, telegram_id):
    data = await state.get_data()
    now = datetime.now(settings.timezone).replace(tzinfo=None)
    async with sessions.begin() as session:
        full_name = await repository.register_student(
            session, data["group_id"], student_id, telegram_id, now
        )
    await state.clear()
    return f"Регистрация завершена. {full_name}, группа {data['code']}."


async def type_name(message: Message, state: FSMContext, sessions, settings):
    group_id = (await state.get_data())["group_id"]
    async with sessions() as session:
        students = await repository.group_students(session, group_id)
    name = " ".join(message.text.split()).casefold()
    student = next((person for person in students if person.full_name.casefold() == name), None)
    if not student:
        await message.answer("Такого ФИО в группе нет. Попробуйте ещё раз или выберите кнопку.")
        return
    try:
        text = await finish_registration(state, sessions, settings, student.id, message.from_user.id)
    except repository.RegistrationError as error:
        await message.answer(str(error))
        return
    await message.answer(text, reply_markup=menu(registered=True))


async def press_button(callback: CallbackQuery, state: FSMContext, sessions, settings):
    data = await state.get_data()
    if data["panel"] != callback.message.message_id:
        await old_button(callback)
        return

    action, value = callback.data.split(":")
    if action == "page":
        async with sessions() as session:
            students = await repository.group_students(session, data["group_id"])
        page = int(value)
        if page * PAGE_SIZE >= len(students):
            await old_button(callback)
            return
        await callback.answer()
        await callback.message.edit_reply_markup(reply_markup=student_list(students, page))
        return

    try:
        text = await finish_registration(state, sessions, settings, int(value), callback.from_user.id)
    except repository.RegistrationError as error:
        await callback.answer(str(error), show_alert=True)
        return

    await callback.answer()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(text, reply_markup=menu(registered=True))


async def old_button(callback: CallbackQuery):
    await callback.answer("Список устарел. Откройте /register заново.", show_alert=True)


async def remind_text(message: Message):
    await message.answer("Пришлите ответ текстом или отмените регистрацию через /cancel.")


async def show_stats(message: Message, sessions, settings):
    today = datetime.now(settings.timezone).date()
    async with sessions() as session:
        lines = await student_stats(session, message.from_user.id, today)
    for part in split_stats(lines):
        await message.answer(part)


def archive_name(student, group, number):
    surname = latin_name(student.full_name.split()[0])
    return f"{group.course_code}_{number}_{surname}_{group.code}.zip"


async def submit_help(message: Message, state: FSMContext, sessions):
    await state.clear()
    async with sessions() as session:
        profile = await repository.student_profile(session, message.from_user.id)
        if not profile:
            await message.answer("Сначала зарегистрируйтесь через /register.")
            return
        student, group = profile
        labs = await repository.student_labs(session, student, group)
    if not labs:
        await message.answer("Для вашей группы пока нет заданий. Уточните сроки у преподавателя.")
        return
    first = next((lab for lab, passed in labs if not passed), labs[0][0])
    example = archive_name(student, group, first.number)
    await message.answer(
        "📤 Сдача работы\n\nВыберите задание для подсказки или сразу отправьте ZIP до 10 МБ "
        "либо публичную HTTPS-ссылку на ZIP до 20 МБ.\n\n"
        f"Пример имени для {first.number}\n<code>{escape(example)}</code>\n"
        "Фамилию можно написать кириллицей. ✅ — работа уже сдана.",
        parse_mode="HTML", reply_markup=work_list(labs),
    )


async def work_button(callback, sessions, state):
    if await state.get_state():
        await callback.answer("Завершите текущее действие или нажмите «✖ Отмена».", show_alert=True)
        return
    _, action, number = callback.data.split(":")
    value = int(number)
    async with sessions() as session:
        profile = await repository.student_profile(session, callback.from_user.id)
        if not profile:
            await callback.answer("Сначала зарегистрируйтесь через /register.", show_alert=True)
            return
        student, group = profile
        labs = await repository.student_labs(session, student, group)
    if action == "page" and value * PAGE_SIZE < len(labs):
        await callback.answer()
        await callback.message.edit_reply_markup(reply_markup=work_list(labs, value))
        return
    for lab, passed in labs:
        if action == "lab" and lab.id == value:
            await callback.answer()
            name = archive_name(student, group, lab.number)
            hint = "Работа уже сдана. Новая версия сохранится отдельно." if passed else "Отправьте архив в этот чат."
            await callback.message.answer(
                f"<b>{lab.number} · {escape(lab.title)}</b>\nСрок сдачи — {lab.deadline:%d.%m.%Y}\n\n"
                f"Имя архива\n<code>{escape(name)}</code>\n\n{hint}",
                parse_mode="HTML",
            )
            return
    await callback.answer("Задание недоступно. Обновите список через /submit.", show_alert=True)


def is_work_file(message: Message, is_admin: bool):
    if not message.document:
        return False
    # После /cancel таблица преподавателя не должна попасть в приём работ.
    filename = (message.document.file_name or "").lower()
    return not (is_admin and filename.endswith((".csv", ".xlsx")))


async def receive_work(message: Message, sessions, settings):
    async with sessions() as session:
        profile = await repository.student_profile(session, message.from_user.id)
    if not profile:
        await message.answer("Сначала зарегистрируйтесь через /register.")
        return

    student, group = profile
    submitted_at = message.date.astimezone(settings.timezone).replace(tzinfo=None)
    try:
        if message.document:
            name = parse_work_name(message.document.file_name or "", message.document.mime_type)
            limit = MAX_SIZE
        else:
            name, data = await download_link(message.text, settings.direct_hosts)
            limit = LINK_LIMIT

        if name.group != group.code or name.course != group.course_code:
            raise WorkError(f"Ваша группа — {group.code}, курс — {group.course_code}. Исправьте имя файла.")
        surname = student.full_name.split()[0]
        if name.surname.casefold() not in {surname.casefold(), latin_name(surname).casefold()}:
            raise WorkError(f"В имени ZIP укажите свою фамилию — {surname} или {latin_name(surname)}.")

        async with sessions() as session:
            lab = await repository.find_lab(session, group, name.number)
        if not lab:
            raise WorkError(f"Задания {name.number} у вашей группы нет. Проверьте номер.")

        if message.document:
            data = await download_document(message.bot, message.document)
        work = await save_work(
            sessions, settings.uploads_dir, student.id, lab, name, submitted_at, data, limit
        )
    except WorkError as error:
        await message.answer(str(error))
        return

    result = "⚠️ Работа принята с опозданием" if work.is_late else "✅ Работа принята в срок"
    await message.answer(f"{result}. Задание {lab.number}, дедлайн {lab.deadline:%d.%m.%Y}.")


async def unknown_text(message):
    await message.answer("Выберите действие на клавиатуре. Чтобы открыть её, отправьте /menu.")


def create_router() -> Router:
    router = Router()
    router.message.register(show_stats, Command("stats"))
    router.message.register(submit_help, Command("submit"))
    router.message.register(receive_work, StateFilter(None), is_work_file)
    router.message.register(receive_work, StateFilter(None), F.text.regexp(r"(?i)https?://", mode="search"))
    router.message.register(start_registration, Command("register"))
    router.message.register(choose_group, Registration.group, F.text)
    router.message.register(type_name, Registration.name, F.text)
    router.message.register(remind_text, Registration.group)
    router.message.register(remind_text, Registration.name)
    router.message.register(unknown_text, StateFilter(None), F.text)
    router.callback_query.register(group_button, F.data.regexp(r"^reg:groups?:[0-9]{1,10}$"))
    router.callback_query.register(work_button, F.data.regexp(r"^work:(lab|page):[0-9]{1,10}$"))
    buttons = F.data.regexp(r"^(student|page):[0-9]{1,10}$")
    router.callback_query.register(press_button, Registration.name, buttons)
    router.callback_query.register(old_button, buttons)
    return router
