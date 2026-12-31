from collections import defaultdict

from sqlalchemy import select

from bot.db.models import Lab, Submission
from bot.db.repository import student_profile


async def student_stats(session, telegram_id, today):
    profile = await student_profile(session, telegram_id)
    if not profile:
        return ["Сначала зарегистрируйтесь через /register."]

    student, group = profile
    labs = list(await session.scalars(
        select(Lab).filter_by(group_id=group.id, course_code=group.course_code)
        .order_by(Lab.deadline, Lab.number)
    ))
    lines = [f"{student.full_name} · {group.code} · {group.course_code}"]
    if not labs:
        return lines + ["Для вашей группы пока нет заданий."]

    attempts = defaultdict(list)
    works = await session.scalars(
        select(Submission).filter_by(student_id=student.id)
        .order_by(Submission.submitted_at, Submission.id)
    )
    for work in works:
        attempts[work.lab_id].append(work)

    passed = sum(lab.id in attempts for lab in labs)
    lines.append(f"Сдано работ — {passed} из {len(labs)}")
    deadlines = []
    details = []
    for lab in labs:
        history = attempts.get(lab.id)
        if history:
            first = history[0]
            status = f"{first.status}, {first.submitted_at:%d.%m.%Y %H:%M}"
            if len(history) > 1:
                last = history[-1]
                status += f" · попыток {len(history)}, последняя {last.submitted_at:%d.%m.%Y %H:%M}"
        else:
            status = "не сдано"
            if lab.deadline >= today:
                deadlines.append(f"{lab.deadline:%d.%m.%Y} — {lab.number} · {lab.title}")
            else:
                status += ", срок прошёл"

        details.append(
            f"{lab.number} · {lab.title}\nСрок {lab.deadline:%d.%m.%Y} · {status}"
        )

    lines.append("\nБлижайшие дедлайны")
    lines.extend(deadlines[:3] or ["Нет предстоящих сдач."])
    return lines + ["\nВсе задания"] + details


def split_stats(lines):
    # Не разрываем описание одного задания между сообщениями Telegram.
    text = ""
    for line in lines:
        if len(text) + len(line) > 3500:
            yield text.strip()
            text = ""
        text += line + "\n"
    if text.strip():
        yield text.strip()
