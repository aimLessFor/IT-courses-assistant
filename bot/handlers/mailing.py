from datetime import datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from bot.db.models import Group
from bot.keyboards.admin_kb import mail_buttons, mail_groups
from bot.middlewares.auth import AdminOnly
from bot.services.mailing import local_time, mail_text, recipients, save_mail
from bot.services.parser import check_material, TableError
from bot.states.mailing import Mailing


async def start_mail(message: Message, state: FSMContext, sessions):
    await state.clear()
    async with sessions() as session:
        groups = list(await session.scalars(select(Group).order_by(Group.code)))
    if not groups:
        await message.answer("Сначала загрузите список через /students.")
        return
    panel = await message.answer("Кому отправить материалы?", reply_markup=mail_groups(groups))
    await state.set_state(Mailing.group)
    await state.update_data(panel=panel.message_id)


async def choose_group(callback, state, sessions, action):
    async with sessions() as session:
        if action.startswith("page:"):
            page = int(action.split(":")[1])
            groups = list(await session.scalars(select(Group).order_by(Group.code)))
            await callback.message.edit_reply_markup(reply_markup=mail_groups(groups, page))
            return
        group = None
        if action != "all":
            group = await session.get(Group, int(action.split(":")[1]))
            if group is None:
                await callback.message.answer("Группа не найдена. Начните заново через /broadcast.")
                return
        group_id = group.id if group else None
        users = await recipients(session, group_id)
    if not users:
        await callback.message.answer("Здесь ещё нет зарегистрированных студентов. Выберите другую группу.")
        return
    target = group.code if group else "Все группы"
    await state.update_data(
        group_id=group_id, course_code=group.course_code if group else "ALL",
        target=target, users=users, panel=None,
    )
    await state.set_state(Mailing.title)
    await callback.message.edit_text(f"{target} · получателей {len(users)}.\nВведите тему лекции или ДЗ.")


async def read_title(message: Message, state: FSMContext):
    title = (message.text or "").strip()
    if not 1 <= len(title) <= 120:
        await message.answer("Введите тему текстом, до 120 символов.")
        return
    await state.update_data(title=title)
    await state.set_state(Mailing.content)
    await message.answer("Отправьте текст, ссылку или документ с подписью. Для отмены — /cancel.")


async def read_content(message: Message, state: FSMContext):
    doc = message.document
    body = (message.text or message.caption or "").strip()
    if not doc and not message.text:
        await message.answer("Нужен текст или документ.")
        return
    if doc:
        try:
            check_material(doc)
        except TableError as error:
            await message.answer(str(error))
            return
    if len(body) > (800 if doc else 3600):
        await message.answer("Сократите текст до 800 символов при отправке файла или 3600 без него.")
        return
    panel = await message.answer(
        "Введите дедлайн в формате ДД.ММ.ГГГГ или пропустите этот шаг.",
        reply_markup=mail_buttons("Без дедлайна", "skip"),
    )
    await state.update_data(body=body, file_id=doc.file_id if doc else None, panel=panel.message_id)
    await state.set_state(Mailing.deadline)


async def ask_time(message, state, settings, deadline=None):
    data = await state.get_data()
    body = data["body"]
    if deadline:
        body = f"{body}\n\nСрок сдачи — {deadline:%d.%m.%Y}".strip()
    panel = await message.answer(
        f"Когда отправить? Введите ДД.ММ.ГГГГ ЧЧ:ММ ({settings.timezone}) или нажмите кнопку.",
        reply_markup=mail_buttons("Сейчас", "now"),
    )
    await state.update_data(body=body, panel=panel.message_id)
    await state.set_state(Mailing.time)


async def read_deadline(message: Message, state: FSMContext, settings):
    try:
        day = datetime.strptime((message.text or "").strip(), "%d.%m.%Y").date()
    except ValueError:
        await message.answer("Проверьте дату. Пример — 15.02.2027.")
        return
    await ask_time(message, state, settings, day)


async def preview(message, state, send_at):
    data = await state.get_data()
    text = mail_text(data["title"], data["body"], send_at)
    if data["file_id"]:
        await message.answer_document(data["file_id"], caption=text)
    else:
        await message.answer(text)
    panel = await message.answer(
        f"Выше показано сообщение для студентов.\n"
        f"{data['target']} · получателей {len(data['users'])}\n"
        f"Отправка {send_at:%d.%m.%Y %H:%M}",
        reply_markup=mail_buttons("Подтвердить", "confirm"),
    )
    await state.update_data(send_at=send_at, panel=panel.message_id)
    await state.set_state(Mailing.confirm)


async def read_time(message: Message, state: FSMContext, settings):
    try:
        date = datetime.strptime((message.text or "").strip(), "%d.%m.%Y %H:%M")
    except ValueError:
        await message.answer("Проверьте дату и время. Пример — 14.02.2027 10:30.")
        return
    if date <= local_time(settings):
        await message.answer("Введите будущее время или нажмите «Сейчас».")
        return
    await preview(message, state, date)


async def press_mail(callback: CallbackQuery, state: FSMContext, sessions, settings):
    data = await state.get_data()
    current = await state.get_state()
    action = callback.data.removeprefix("mail:")
    if data.get("panel") != callback.message.message_id or current not in Mailing:
        await callback.answer("Эта кнопка устарела. Начните с /broadcast.", show_alert=True)
        return
    await callback.answer()
    if action == "cancel":
        await state.clear()
        await callback.message.edit_text("Рассылка отменена.")
    elif current == Mailing.group and (action == "all" or action.startswith(("page:", "group:"))):
        await choose_group(callback, state, sessions, action)
    elif current == Mailing.deadline and action == "skip":
        await ask_time(callback.message, state, settings)
    elif current == Mailing.time and action == "now":
        await preview(callback.message, state, local_time(settings))
    elif current == Mailing.confirm and action == "confirm":
        async with sessions.begin() as session:
            key = await save_mail(session, data)
        await state.clear()
        await callback.message.edit_text(f"Рассылка №{key} поставлена в очередь.")


def create_router() -> Router:
    router = Router()
    router.message.middleware(AdminOnly())
    router.callback_query.middleware(AdminOnly())
    router.message.register(start_mail, Command("broadcast"))
    for step, handler in [
        (Mailing.title, read_title), (Mailing.content, read_content),
        (Mailing.deadline, read_deadline), (Mailing.time, read_time),
    ]:
        router.message.register(handler, step, ~F.text.startswith("/"))
    router.callback_query.register(press_mail, F.data.regexp(r"^mail:(all|group:\d+|page:\d+|skip|now|confirm|cancel)$"))
    return router
