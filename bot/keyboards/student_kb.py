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


def group_list(groups, prefix, page=0):
    start = page * PAGE_SIZE
    rows = []
    for group in groups[start:start + PAGE_SIZE]:
        rows.append([InlineKeyboardButton(
            text=f"{group.course_code} · {group.code}", callback_data=f"{prefix}:group:{getattr(group, 'key', group.id)}"
        )])
    arrows = []
    if page:
        arrows.append(InlineKeyboardButton(text="←", callback_data=f"{prefix}:groups:{page - 1}"))
    if start + PAGE_SIZE < len(groups):
        arrows.append(InlineKeyboardButton(text="→", callback_data=f"{prefix}:groups:{page + 1}"))
    if arrows:
        rows.append(arrows)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def work_list(labs, page=0):
    start = page * PAGE_SIZE
    rows = []
    for lab, passed in labs[start:start + PAGE_SIZE]:
        label = "✅" if passed else "▫️"
        text = f"{label} {lab.course_code} · {lab.number} · {lab.deadline:%d.%m} · {lab.title[:30]}"
        rows.append([InlineKeyboardButton(text=text, callback_data=f"work:lab:{lab.id}")])
    arrows = []
    if page:
        arrows.append(InlineKeyboardButton(text="←", callback_data=f"work:page:{page - 1}"))
    if start + PAGE_SIZE < len(labs):
        arrows.append(InlineKeyboardButton(text="→", callback_data=f"work:page:{page + 1}"))
    if arrows:
        rows.append(arrows)
    return InlineKeyboardMarkup(inline_keyboard=rows)
