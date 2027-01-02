"""Общие правила для сдачи работы в чате и личном кабинете."""
from bot.db import repository
from bot.services.parser import WorkError, latin_name


def archive_name(student, group, number):
    surname = latin_name(student.full_name.split()[0])
    return f"{group.course_code}_{number}_{surname}_{group.code}.zip"


async def check_assignment(sessions, student, group, name):
    if name.group != group.code or name.course != group.course_code:
        raise WorkError(f"Ваша группа — {group.code}, курс — {group.course_code}. Исправьте имя файла.")
    surname = student.full_name.split()[0]
    if name.surname.casefold() not in {surname.casefold(), latin_name(surname).casefold()}:
        raise WorkError(f"В имени ZIP укажите свою фамилию — {surname} или {latin_name(surname)}.")

    async with sessions() as session:
        lab = await repository.find_lab(session, group, name.number)
    if not lab:
        raise WorkError(f"Задания {name.number} у вашей группы нет. Проверьте номер.")
    return lab
