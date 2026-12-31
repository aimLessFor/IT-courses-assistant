from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def button(text, data):
    return InlineKeyboardButton(text=text, callback_data="mail:" + data)


def mail_groups(groups, page=0):
    start = page * 8
    rows = [[button("Все группы", "all")]]
    for group in groups[start:start + 8]:
        rows.append([button(f"{group.code} · {group.course_code}", f"group:{group.id}")])
    arrows = []
    if page:
        arrows.append(button("←", f"page:{page - 1}"))
    if start + 8 < len(groups):
        arrows.append(button("→", f"page:{page + 1}"))
    if arrows:
        rows.append(arrows)
    rows.append([button("Отмена", "cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def mail_buttons(label, action):
    return InlineKeyboardMarkup(inline_keyboard=[
        [button(label, action), button("Отмена", "cancel")]
    ])
