from calendar import Calendar
from datetime import timedelta

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.keyboards.student_kb import PAGE_SIZE

MONTHS = "Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь".split()


def button(text, data):
    return InlineKeyboardButton(text=text, callback_data="att:" + data)


def calendar_buttons(month):
    first = month.replace(day=1)
    prev = first - timedelta(days=1)
    following = (first + timedelta(days=32)).replace(day=1)
    rows = [[
        button("←", f"month:{prev:%Y-%m}-01"),
        button(f"{MONTHS[first.month - 1]} {first.year}", "noop"),
        button("→", f"month:{following.isoformat()}"),
    ], [button(day, "noop") for day in "Пн Вт Ср Чт Пт Сб Вс".split()]]
    for week in Calendar().monthdayscalendar(first.year, first.month):
        rows.append([
            button(str(day), f"day:{first:%Y-%m}-{day:02}") if day else button("·", "noop")
            for day in week
        ])
    rows.append([button("Сегодня", "today"), button("Отмена", "cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def student_buttons(students, present, page):
    start = page * PAGE_SIZE
    rows = []
    for person in students[start:start + PAGE_SIZE]:
        mark = "✅" if person.id in present else "⬜"
        rows.append([button(f"{mark} {person.full_name}", f"student:{person.id}")])
    arrows = []
    if page:
        arrows.append(button("←", f"page:{page - 1}"))
    if start + PAGE_SIZE < len(students):
        arrows.append(button("→", f"page:{page + 1}"))
    if arrows:
        rows.append(arrows)
    if len(present) == len(students):
        rows.append([button("Снять все отметки", "none")])
    else:
        rows.append([button("Отметить всех", "all")])
    rows.append([button(f"Сохранить · {len(present)} из {len(students)}", "save"),
                 button("Отмена", "cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def export_buttons(group_id, day):
    return InlineKeyboardMarkup(inline_keyboard=[
        [button("Отметки за день · XLSX", f"daily:{group_id}:{day}")],
        [button("Выгрузить отчёт", f"report:{group_id}")],
    ])
