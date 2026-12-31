from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from bot.db.models import Attendance
from bot.keyboards.menu import LABELS
from scripts.create_examples import create_examples


def labels(message):
    return [button.text for row in message.reply_markup.keyboard for button in row]


def find(message, text):
    return next(button.callback_data for row in message.reply_markup.inline_keyboard
                for button in row if text in button.text)


async def fill(send, tmp_path):
    create_examples(tmp_path)
    for command, name in [("students", "students.xlsx"), ("labs", "labs_deadlines.csv")]:
        await send(LABELS[command], user=77)
        await send(user=77, document=tmp_path / name)


async def register(send, user=42):
    groups = await send(LABELS["register"], user=user)
    people = await send(user=user, button=find(groups, "09-615"))
    return await send(user=user, button=find(people, "Иванов"))


@pytest.mark.asyncio
async def test_menus_and_access(send):
    teacher = await send("/start", user=77)
    assert teacher.reply_markup.is_persistent
    assert "Групп — 0" in teacher.text and "👥 Студенты" in labels(teacher)
    guest = await send("/start")
    assert "📝 Регистрация" in labels(guest)
    for action in ("students", "labs", "groups", "report", "attendance", "attendance_stats", "broadcast"):
        assert LABELS[action] not in labels(guest)
        assert "только преподавателю" in (await send(LABELS[action])).text
    assert "только преподавателю" in (await send(button="sample:students")).text
    assert "/students" not in (await send("❓ Помощь")).text
    assert "Зарегистрированы" in (await send("меню", user=77)).text


@pytest.mark.asyncio
async def test_templates_and_summary(send, tmp_path):
    for action, extension in [("students", "XLSX"), ("labs", "CSV")]:
        panel = await send(LABELS[action], user=77)
        button = find(panel, extension)
        assert "Снова" in (await send(user=77, button=button, panel=9)).text
        reply = await send(user=77, button=button)
        path = tmp_path / reply.document.filename
        path.write_bytes(reply.document.data)
        assert "Добавлено" in (await send(user=77, document=path)).text
        assert "Снова" in (await send(user=77, button=button)).text
    await register(send)
    overview = await send("🏠 Меню", user=77)
    assert "Групп — 2" in overview.text and "В списках — 5" in overview.text
    assert "Зарегистрированы — 1" in overview.text
    groups = await send("📚 Группы", user=77)
    assert "1 из 3" in groups.text and "0 из 2" in groups.text
    assert groups.text.count("Заданий — 3") == 2


@pytest.mark.asyncio
async def test_student_flow(send, tmp_path):
    await fill(send, tmp_path)
    success = await register(send)
    assert "Регистрация завершена" in success.text
    assert "📤 Сдать работу" in labels(success) and LABELS["register"] not in labels(success)
    profile = await send("👤 Профиль")
    assert "Иванов" in profile.text and "0 из 3" in profile.text
    works = await send("📤 Сдать работу")
    assert "PY_lab01_Ivanov_09-615.zip" in works.text
    hint = await send(button=find(works, "lab02"))
    name = "PY_lab02_Ivanov_09-615.zip"
    assert name in hint.text and "15.02.2027" in hint.text
    assert "недоступно" in (await send(button="work:lab:99999")).text
    assert "зарегистрируйтесь" in (await send(user=43, button=find(works, "lab02"))).text
    await send(document=tmp_path / name)
    await send(document=tmp_path / name)
    assert "1 из 3" in (await send("📊 Мои работы")).text
    assert "1 из 3" in (await send("👤 Профиль")).text
    remaining = await send("📅 Мои сроки")
    assert "lab01" in remaining.text and "lab02" not in remaining.text
    assert "уже сдана" in (await send(button=find(works, "lab02"))).text


@pytest.mark.asyncio
async def test_teacher_student_view_and_cancel(send, tmp_path):
    await fill(send, tmp_path)
    preview = await send("🎓 Я студент", user=77)
    assert "📝 Регистрация" in labels(preview)
    await register(send, 77)
    assert "📤 Сдать работу" in labels(await send("👤 Профиль", user=77))
    assert "👥 Студенты" in labels(await send("🏠 Меню", user=77))
    await send("📣 Рассылка", user=77)
    await send(user=77, button="mail:all")
    assert "завершите" in (await send("📊 Аналитика", user=77)).text
    assert "Отправьте текст" in (await send("Новая тема", user=77)).text
    assert "завершите" in (await send("📅 Дедлайны", user=77)).text
    assert "отменено" in (await send("✖ Отмена", user=77)).text
    assert "👥 Студенты" in labels(await send("🏠 Меню", user=77))


@pytest.mark.asyncio
async def test_journal_today_and_all(send, sessions, tmp_path):
    await fill(send, tmp_path)
    groups = await send("🗓 Журнал", user=77)
    calendar = await send(user=77, button=find(groups, "09-615"))
    day = await send(user=77, button=find(calendar, "Сегодня"))
    today = datetime.now(ZoneInfo("Europe/Moscow")).date()
    assert today.strftime("%d.%m.%Y") in day.text
    marked = await send(user=77, button=find(day, "Отметить всех"))
    assert find(marked, "3 из 3") == "att:save"
    reset = await send(user=77, button=find(marked, "Снять все"))
    assert find(reset, "0 из 3") == "att:save"
    await send(user=77, button=find(reset, "Отметить всех"))
    await send(user=77, button=find(marked, "Петров"))
    assert "завершите" in (await send("🏠 Меню", user=77)).text
    saved = await send(user=77, button="att:save")
    assert "2 из 3" in saved.text
    async with sessions() as session:
        rows = list(await session.scalars(select(Attendance)))
        assert all(m.lecture_date == today for m in rows)
        assert len(rows) == 3 and sum(m.present for m in rows) == 2
    panel = await send("📊 Аналитика", user=77)
    chart = await send(user=77, button=find(panel, "09-615"))
    assert chart.photo.data.startswith(b"\x89PNG")
    panel = await send("📥 Отчёт", user=77)
    doc = await send(user=77, button=find(panel, "09-615"))
    assert len(load_workbook(BytesIO(doc.document.data)).sheetnames) == 3


@pytest.mark.asyncio
async def test_two_accounts_and_old_buttons(send, tmp_path):
    await fill(send, tmp_path)
    await register(send)
    prompt = await send("📤 Сдать работу")
    hint = find(prompt, "lab01")
    await send("📝 Регистрация", user=43)
    await send("09-616", user=43)
    await send("Орлова Мария Петровна", user=43)
    assert "недоступно" in (await send(user=43, button=hint)).text
    assert "Orlova" in (await send("📤 Сдать работу", user=43)).text
    assert "/menu" in (await send("что делать?")).text


@pytest.mark.asyncio
async def test_work_pages_and_titles(send, tmp_path):
    await fill(send, tmp_path)
    await register(send)
    csv = tmp_path / "list.csv"
    csv.write_text("course_code,lab_number,title,deadline\n" + "".join(
        f"PY,lab{i:02},A < B & C,2028-05-{i:02}\n" for i in range(1, 11)
    ), encoding="utf-8")
    await send("📅 Дедлайны", user=77)
    await send(user=77, document=csv)
    first = await send("📤 Сдать работу")
    second = await send(button=find(first, "→"))
    assert find(second, "←") == "work:page:0"
    hint = await send(button=find(second, "lab10"))
    assert "A &lt; B &amp; C" in hint.text
    assert "PY_lab10_Ivanov_09-615.zip" in hint.text
