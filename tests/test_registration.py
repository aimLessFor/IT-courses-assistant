import asyncio
from datetime import datetime

import pytest
from sqlalchemy import select

from bot.db.models import Lab, Student
from bot.db.repository import RegistrationError, register_student, save_students
from bot.services.parser import parse_table
from scripts.create_examples import create_examples


@pytest.mark.asyncio
async def test_import_and_register(send, sessions, tmp_path):
    create_examples(tmp_path)
    assert "только преподавателю" in (await send("/students")).text
    assert "только преподавателю" in (await send("/labs")).text
    await send("/students", user=77)
    bad = tmp_path / "bad.csv"
    bad.write_text("group,full_name\n09-615,Тест Имя\n09-616,", encoding="utf8")
    assert "Строка 3" in (await send(user=77, document=bad)).text
    async with sessions() as session:
        assert await session.scalar(select(Student.id)) is None

    result = await send(user=77, document=tmp_path / "students.xlsx")
    assert "Добавлено студентов — 5" in result.text
    await send("/labs", user=77)
    result = await send(user=77, document=tmp_path / "labs_deadlines.csv")
    assert "заданий по группам — 6" in result.text

    await send("/register")
    assert "не найдена" in (await send("09-999")).text
    panel = await send("09-615")
    names = panel.reply_markup.inline_keyboard
    assert len(names) == 3
    assert "Иванов" in names[0][0].text
    button = names[0][0].callback_data
    assert "устарел" in (await send(button=button, panel=10)).text
    assert "недоступно" in (await send(button="student:4")).text
    assert "Регистрация завершена" in (await send(button=button)).text
    assert "устарел" in (await send(button=button)).text
    assert "уже зарегистрированы" in (await send("/register")).text

    await send("/students", user=77)
    reply = await send(user=77, document=tmp_path / "students.csv")
    assert "Уже в списке — 5" in reply.text
    async with sessions() as session:
        ivan = await session.scalar(select(Student).where(Student.telegram_id == 42))
        assert ivan.full_name == "Иванов Иван Иванович" and ivan.registered_at
        assert len(list(await session.scalars(select(Lab)))) == 6


@pytest.mark.asyncio
async def test_manual_name_and_cancel(send, tmp_path):
    create_examples(tmp_path)
    await send("/students", user=77)
    await send(user=77, document=tmp_path / "students.csv")
    await send("/register")
    await send("09-615")
    assert "в группе нет" in (await send("Орлова Мария Петровна")).text
    assert "Регистрация завершена" in (await send("  петров   олег Игоревич  ")).text
    await send("/register", user=43)
    await send("09-615", user=43)
    assert "уже выбрано" in (await send("Петров Олег Игоревич", user=43)).text
    assert "отменено" in (await send("/cancel", user=43)).text
    assert "устарел" in (await send(user=43, button="student:1")).text


@pytest.mark.asyncio
async def test_second_page(send, sessions):
    rows = ["group,full_name"] + [f"09-615,Фамилия Имя{letter}" for letter in "АБВГДЕЖЗИ"]
    async with sessions.begin() as session:
        await save_students(session, parse_table("list.csv", "\n".join(rows).encode(), "students"))
    await send("/register")
    first = await send("09-615")
    next_page = first.reply_markup.inline_keyboard[-1][0].callback_data
    second = await send(button=next_page)
    assert "ИмяИ" in second.reply_markup.inline_keyboard[0][0].text
    assert second.reply_markup.inline_keyboard[-1][0].callback_data == "page:0"


@pytest.mark.asyncio
async def test_duplicate_account(sessions):
    data = b"group,full_name\n09-615,First Student\n09-615,Second Student"
    async with sessions.begin() as session:
        await save_students(session, parse_table("students.csv", data, "students"))
    async with sessions.begin() as session:
        await register_student(session, 1, 1, 42, datetime.now())
    with pytest.raises(RegistrationError):
        async with sessions.begin() as session:
            await register_student(session, 1, 2, 42, datetime.now())


@pytest.mark.asyncio
async def test_two_accounts_choose_same_name(sessions):

    data = b"group,full_name\n09-615,First Student"
    async with sessions.begin() as session:
        await save_students(session, parse_table("students.csv", data, "students"))

    async def choose(user_id):
        try:
            async with sessions.begin() as session:
                await register_student(session, 1, 1, user_id, datetime.now())
            return user_id
        except RegistrationError:
            return None

    answers = await asyncio.gather(choose(100), choose(200))
    assert answers.count(None) == 1
    async with sessions() as session:
        assert await session.scalar(select(Student.telegram_id)) == next(x for x in answers if x)


@pytest.mark.asyncio
async def test_cancel_upload(send, tmp_path):
    create_examples(tmp_path)
    await send("/students", user=77)
    assert "Ожидаю документ" in (await send("текст", user=77)).text
    await send("/cancel", user=77)
    assert await send(user=77, document=tmp_path / "students.csv") is None


@pytest.mark.asyncio
async def test_empty_list_and_group_buttons(send, tmp_path):
    assert "преподавателя" in (await send("/register")).text
    assert "/students" in (await send("/register", user=77)).text
    create_examples(tmp_path)
    await send("/students", user=77)
    result = await send(user=77, document=tmp_path / "students.xlsx")
    assert "09-615, 09-616" in result.text
    panel = await send("/register")
    button = panel.reply_markup.inline_keyboard[1][0]
    assert "09-616" in button.text
    assert "устарел" in (await send(button=button.callback_data, panel=8)).text
    names = await send(button=button.callback_data)
    assert "Орлова" in names.reply_markup.inline_keyboard[0][0].text
    assert "устарел" in (await send(button=button.callback_data)).text


@pytest.mark.asyncio
async def test_dashes_in_group(send, tmp_path):
    file = tmp_path / "students.csv"
    file.write_text("group,full_name\n09 ‑ 615,Фамилия Имя", encoding="utf-8")
    await send("/students", user=77)
    assert "09-615" in (await send(user=77, document=file)).text
    await send("/register", user=77)
    assert "Выберите своё ФИО" in (await send(" 09–615 ", user=77)).text
