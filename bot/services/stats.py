from collections import defaultdict

from sqlalchemy import select

from bot.db.models import Lab, Submission, Review
from bot.services.reviews import result_text
from bot.services.courses import subjects
from bot.db.repository import student_profile


async def student_stats(session, telegram_id, today):
    profile = await student_profile(session, telegram_id)
    if not profile:
        return ["Сначала зарегистрируйтесь через /register."]

    student, group = profile
    labs = list(await session.scalars(
        select(Lab).filter_by(group_id=group.id)
        .order_by(Lab.deadline, Lab.number)
    ))
    codes = ", ".join(s.course_code for s in await subjects(session, [group]))
    lines = [f"{student.full_name} · {group.code} · {codes}"]
    if not labs:
        return lines + ["Для вашей группы пока нет заданий."]

    attempts = defaultdict(list)
    reviews = {}
    works = await session.execute(
        select(Submission, Review).outerjoin(Review).where(Submission.student_id == student.id)
        .order_by(Submission.submitted_at, Submission.id)
    )
    for work, review in works:
        reviews[work.id] = review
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
            status += "\n" + result_text(reviews[history[-1].id])
        else:
            status = "не сдано"
            if lab.deadline >= today:
                deadlines.append(f"{lab.deadline:%d.%m.%Y} — {lab.number} · {lab.course_code} · {lab.title}")
            else:
                status += ", срок прошёл"

        details.append(
            f"{lab.number} · {lab.course_code} · {lab.title}\nСрок {lab.deadline:%d.%m.%Y} · {status}"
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
