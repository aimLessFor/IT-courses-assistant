"""Приглашение преподавателя подтверждает владелец из ADMIN_IDS."""
import secrets
from datetime import datetime, timedelta, timezone

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import delete, select, text

from bot.db import repository
from bot.db.models import Group, Invitation
from bot.handlers.student import show_names
from bot.middlewares.auth import AdminOnly
from bot.services.courses import add_course
from bot.services.parser import TableError
from bot.services.stats import split_stats


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def invite(message, settings, sessions):
    if message.from_user.id not in settings.admin_ids:
        await message.answer("Только владелец может приглашать преподавателей.")
        return
    username = (await message.bot.me()).username
    key = secrets.token_urlsafe(24)
    async with sessions.begin() as session:
        await session.execute(delete(Invitation).where(~Invitation.approved, Invitation.expires <= now()))
        session.add(Invitation(key=key, expires=now() + timedelta(days=1)))
    await message.answer(
        f"https://t.me/{username}?start=teacher_{key}\n\n"
        "Ссылка для одного преподавателя на 24 часа. Передайте её лично. "
        "После перехода сверьте Telegram ID и подтвердите заявку в /teachers. "
        "Преподаватель получит доступ ко всем группам и работам."
    )


def actions(row):
    # Суффикс отличает новую заявку от старой даже при повторном использовании ID.
    buttons = []
    for action, label in ([("revoke", "Отозвать доступ")] if row.approved else
                          [("approve", "Разрешить"), ("deny", "Отклонить")]):
        buttons.append(InlineKeyboardButton(
            text=label, callback_data=f"teacher:{action}:{row.id}:{row.key[-12:]}"
        ))
    return InlineKeyboardMarkup(inline_keyboard=[buttons])


async def claim(message, sessions, key):
    user = message.from_user
    async with sessions.begin() as session:
        await session.execute(text("BEGIN IMMEDIATE"))
        await session.execute(delete(Invitation).where(~Invitation.approved, Invitation.expires <= now()))
        row = await session.scalar(select(Invitation).filter_by(key=key))
        existing = await session.scalar(select(Invitation).filter_by(user_id=user.id))
        if existing:
            reply = "Заявка уже подана. Дождитесь решения владельца."
        elif not row or row.user_id is not None:
            reply = "Ссылка недействительна или уже использована. Запросите новую у владельца."
        else:
            row.user_id = user.id
            row.name = user.full_name
            reply = f"Заявка отправлена. Сообщите владельцу свой Telegram ID — {user.id}. После одобрения откройте /menu."
    await message.answer(reply)


async def teachers(message, settings, sessions):
    if message.from_user.id not in settings.admin_ids:
        await message.answer("Заявки доступны только владельцу.")
        return
    async with sessions() as session:
        query = select(Invitation).where(Invitation.user_id.is_not(None),
                                         Invitation.approved | (Invitation.expires > now()))
        rows = list(await session.scalars(query.order_by(Invitation.approved, Invitation.id)))
    if not rows:
        await message.answer("Нет заявок и приглашённых преподавателей. Создать ссылку — /invite.")
    for row in rows:
        title = "Преподаватель" if row.approved else "Заявка · проверьте ID перед выдачей доступа ко всем группам"
        await message.answer(f"{title}\n{row.name} · ID {row.user_id}", reply_markup=actions(row))


async def decide(callback, settings, sessions):
    if callback.from_user.id not in settings.admin_ids:
        await callback.answer("Только для владельца.", show_alert=True)
        return
    _, action, number, suffix = callback.data.split(":")
    async with sessions.begin() as session:
        await session.execute(text("BEGIN IMMEDIATE"))
        row = await session.get(Invitation, int(number))
        valid = (row and row.user_id and row.key.endswith(suffix)
                 and row.approved == (action == "revoke") and (row.approved or row.expires > now()))
        if valid:
            if action == "approve":
                row.approved = True
                reply = "Доступ преподавателя открыт. Используйте /menu."
            else:
                reply = "Доступ преподавателя отозван." if row.approved else "Заявка отклонена."
                await session.delete(row)
    if not valid:
        await callback.answer("Решение уже принято или заявка устарела.", show_alert=True)
        return
    await callback.answer()
    try:
        await callback.bot.send_message(row.user_id, reply)
    except TelegramAPIError:
        reply += " Не удалось уведомить пользователя."
    await callback.message.edit_text(f"{row.name} · ID {row.user_id}\n{reply}")


async def join_links(message, sessions):
    async with sessions() as session:
        groups = await repository.list_groups(session)
    if not groups:
        await message.answer("Сначала загрузите список через /students.")
        return
    username = (await message.bot.me()).username
    lines = [f"{g.code} — https://t.me/{username}?start=group_{g.id}" for g in groups]
    for part in split_stats(lines):
        await message.answer(part)


async def welcome(message, command, sessions, state, is_admin):
    await state.clear()
    arg = command.args or ""
    if arg.startswith("teacher_"):
        if is_admin:
            await message.answer("У вас уже есть доступ. Откройте /admin.")
        else:
            await claim(message, sessions, arg[8:])
        return
    async with sessions() as session:
        student = await repository.find_student(session, message.from_user.id)
        group = await session.get(Group, int(arg[6:]))
    if student:
        await message.answer("Вы уже зарегистрированы. Откройте /profile.")
    else:
        await show_names(message, state, sessions, group)


async def course(message, sessions, command):
    parts = (command.args or "").split()
    if len(parts) != 2:
        await message.answer("Добавление дисциплины к группе. Пример — /course 09-615 SQL")
        return
    try:
        async with sessions.begin() as session:
            await session.execute(text("BEGIN IMMEDIATE"))
            group = await repository.find_group(session, parts[0])
            if not group:
                raise TableError("Сначала загрузите группу через /students.")
            result = await add_course(session, group, parts[1])
    except TableError as error:
        await message.answer(str(error))
        return
    await message.answer(result["message"] + ". Загрузите задания через /labs.")


def create_router():
    router = Router()
    router.message.register(welcome, Command("start"), F.text.regexp(
        r"^/start(?:@\w+)?\s+(?:teacher_[a-zA-Z0-9_-]{32}|group_[0-9]{1,10})$"))
    admin = Router()
    admin.message.middleware(AdminOnly())
    admin.callback_query.middleware(AdminOnly())
    admin.message.register(invite, Command("invite"))
    admin.message.register(teachers, Command("teachers"))
    admin.message.register(join_links, Command("join"))
    admin.message.register(course, Command("course"))
    admin.callback_query.register(decide, F.data.regexp(r"^teacher:(approve|deny|revoke):[0-9]{1,10}:[\w-]{12}$"))
    router.include_router(admin)
    return router
