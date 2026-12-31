from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

# Подписи хранятся вместе с командами, чтобы клавиатура и обработчики совпадали.
LABELS = {
    "students": "👥 Студенты",
    "labs": "📅 Дедлайны",
    "groups": "📚 Группы",
    "attendance": "🗓 Журнал",
    "attendance_stats": "📊 Аналитика",
    "report": "📥 Отчёт",
    "broadcast": "📣 Рассылка",
    "student": "🎓 Я студент",
    "register": "📝 Регистрация",
    "submit": "📤 Сдать работу",
    "stats": "📊 Мои работы",
    "deadlines": "📅 Мои сроки",
    "profile": "👤 Профиль",
    "menu": "🏠 Меню",
    "cancel": "✖ Отмена",
    "help": "❓ Помощь",
}
COMMANDS = {label: "/" + key for key, label in LABELS.items()}


def menu(teacher=False, registered=False):
    if teacher:
        rows = [
            ["students", "labs"], ["attendance", "attendance_stats"],
            ["broadcast", "report"], ["groups", "student"],
        ]
    elif registered:
        rows = [["submit", "stats"], ["deadlines", "profile"]]
    else:
        rows = [["register"], ["profile"]]
    rows.append(["menu", "cancel", "help"])
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=LABELS[key]) for key in row] for row in rows],
        resize_keyboard=True, is_persistent=True,
        input_field_placeholder="Выберите действие или введите команду",
    )
