from html import escape

from sqlalchemy import select

from bot.db.models import Attendance
from bot.db.repository import student_labs
from bot.services.attendance import totals


async def student_card(session, group, student, today):
    """Фрагмент карточки, который HTMX вставляет в диалог на странице студентов."""
    query = select(Attendance).filter_by(student_id=student.id, course_code=group.course_code)
    marks = list(await session.scalars(query.order_by(Attendance.lecture_date)))
    people, _, _ = totals([student], marks)
    name, visits, missed, rate = people[0]
    percent = f"{rate:g}%".replace(".", ",") if rate is not None else "—"
    absent = ", ".join(f"{m.lecture_date:%d.%m.%Y}" for m in marks if not m.present)
    status = "В боте" if student.telegram_id is not None else "Нет регистрации"
    labs = await student_labs(session, student, group)
    pending = []
    for lab, passed in labs:
        if not passed:
            label = "Срок прошёл" if lab.deadline < today else "Сдать до"
            pending.append(f"<li><b>{escape(lab.number)}</b> · {escape(lab.title)}"
                           f"<small>{label} · {lab.deadline:%d.%m.%Y}</small></li>")
    if pending:
        details = "<p>Осталось сдать</p><ul>" + "".join(pending) + "</ul>"
    else:
        details = "<p>Все работы сданы.</p>" if labs else "<p>Заданий пока нет.</p>"
    return f"""
    <div class="row"><h2>{escape(name)}</h2>
      <button class="icon" data-act="close" aria-label="Закрыть">✕</button></div>
    <p>{escape(group.code)} · {escape(group.course_code)} · {status}</p>
    <h3>Посещаемость · {percent}</h3>
    <p>Посещено занятий — {visits}. Пропусков — {missed}.</p>
    <p>{absent}</p>
    <h3>Сдано работ · {len(labs) - len(pending)} из {len(labs)}</h3>
    {details}
    """
