from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

PAGE_SIZE = 8


def student_list(students, page=0):
    start = page * PAGE_SIZE
    rows = []
    for student in students[start:start + PAGE_SIZE]:
        button = InlineKeyboardButton(text=student.full_name, callback_data=f"student:{student.id}")
        rows.append([button])

    arrows = []
    if page > 0:
        arrows.append(InlineKeyboardButton(text="← Назад", callback_data=f"page:{page - 1}"))
    if start + PAGE_SIZE < len(students):
        arrows.append(InlineKeyboardButton(text="Далее →", callback_data=f"page:{page + 1}"))
    if arrows:
        rows.append(arrows)
    return InlineKeyboardMarkup(inline_keyboard=rows)
