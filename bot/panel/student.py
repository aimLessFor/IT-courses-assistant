"""Личный кабинет. ID пользователя приходит только из проверенной сессии."""
import json
from collections import defaultdict
from datetime import datetime

from fastapi import APIRouter, Request
from sqlalchemy import select, text

from bot.db import repository
from bot.db.models import Attendance, Broadcast, Delivery, Submission, Review
from bot.services.courses import subjects
from bot.services.reviews import feedback
from bot.services.attendance import totals
from bot.services.downloader import download_link
from bot.services.parser import MAX_SIZE, WorkError, parse_work_name
from bot.services.storage import LINK_LIMIT, save_work
from bot.services.submission import archive_name, check_assignment


async def read_body(request, limit):
    body = bytearray()
    async for part in request.stream():
        if len(body) + len(part) > limit:
            raise WorkError("Размер файла превышает 10 МБ." if limit == MAX_SIZE else "Слишком большой запрос.")
        body.extend(part)
    return bytes(body)


async def form(request):
    data = json.loads(await read_body(request, 16384))
    if not isinstance(data, dict):
        raise WorkError("Проверьте заполнение формы.")
    return data


def delivered(user_id):
    return (select(Broadcast).join(Delivery)
            .where(Delivery.telegram_id == user_id, Delivery.status == "sent"))


async def details(session, student, group):
    labs = await repository.student_labs(session, student, group)
    attempts = defaultdict(list)
    query = (select(Submission, Review).outerjoin(Review).where(Submission.student_id == student.id)
             .order_by(Submission.submitted_at, Submission.id))
    for work, review in await session.execute(query):
        attempts[work.lab_id].append(dict(time=work.submitted_at.isoformat(), late=work.is_late, **feedback(review)))

    query = select(Attendance).filter_by(student_id=student.id, course_code=group.course_code)
    marks = list(await session.scalars(query.order_by(Attendance.lecture_date.desc())))
    people, _, _ = totals([student], marks)
    _, visits, missed, rate = people[0]
    mail = await session.scalars(delivered(student.telegram_id).order_by(Broadcast.scheduled_at.desc()))
    return dict(
        name=student.full_name, group=group.code, course=group.course_code,
        visits=visits, missed=missed, rate=rate,
        marks=[dict(day=m.lecture_date.isoformat(), present=m.present) for m in marks],
        labs=[dict(number=lab.number, title=lab.title, deadline=lab.deadline.isoformat(),
                   filename=archive_name(student, group, lab.number), attempts=attempts[lab.id])
              for lab, _ in labs],
        materials=[dict(id=m.id, title=m.title, body=m.body, time=m.scheduled_at.isoformat(),
                        attachment=bool(m.file_id)) for m in mail],
    )


def student_router(sessions, settings, bot, demo):
    router = APIRouter(prefix="/api/student")

    def now():
        return datetime.now(settings.timezone).replace(tzinfo=None)

    @router.get("/state")
    async def state(request: Request):
        async with sessions() as session:
            profile = await repository.student_profile(session, request.state.user_id)
            data = {}
            if profile:
                student, group = profile
                options = await subjects(session, [group])
                code = request.query_params.get("course", group.course_code)
                selected = next((g for g in options if g.course_code == code), None)
                if not selected:
                    raise WorkError("Дисциплина не найдена.")
                data = await details(session, student, selected)
                data["courses"] = [g.course_code for g in options]
        return dict(registered=bool(profile), demo=demo, today=now().date().isoformat(), **data)

    @router.post("/register")
    async def register(request: Request):
        values = await form(request)
        code = str(values.get("group", ""))
        name = " ".join(str(values.get("name", "")).split()).casefold()
        async with sessions.begin() as session:
            await session.execute(text("BEGIN IMMEDIATE"))
            group = await repository.find_group(session, code)
            students = await repository.group_students(session, group.id) if group else []
            student = next((s for s in students if s.full_name.casefold() == name), None)
            if not student:
                raise WorkError("Проверьте номер группы и полное ФИО по списку преподавателя.")
            await repository.register_student(session, group.id, student.id, request.state.user_id, now())
        return {"message": "Регистрация завершена"}

    @router.post("/submit/{number}")
    async def submit(number: str, request: Request):
        async with sessions() as session:
            profile = await repository.student_profile(session, request.state.user_id)
        if not profile:
            raise WorkError("Сначала зарегистрируйтесь.")
        student, group = profile
        mime = request.headers.get("content-type", "").split(";")[0]
        if mime == "application/json":
            if demo:
                raise WorkError("В деморежиме выберите ZIP с компьютера.")
            link = (await form(request)).get("link")
            if not isinstance(link, str):
                raise WorkError("Укажите ссылку на ZIP.")
            name, content = await download_link(link, settings.direct_hosts)
            limit = LINK_LIMIT
        else:
            name = parse_work_name(request.query_params.get("filename", ""), mime)
            content = await read_body(request, MAX_SIZE)
            limit = MAX_SIZE
        if name.course != request.query_params.get("course", group.course_code):
            raise WorkError("Шифр курса в архиве отличается от выбранной дисциплины.")
        if name.number != number:
            raise WorkError("Номер задания в имени ZIP отличается от выбранного.")
        lab = await check_assignment(sessions, student, group, name)
        work = await save_work(sessions, settings.uploads_dir, student.id, lab, name, now(), content, limit)
        return {"message": f"{number} · Работа принята, {work.status}"}

    @router.post("/material/{mail_id}")
    async def material(mail_id: int, request: Request):
        user_id = request.state.user_id
        async with sessions() as session:
            mail = await session.scalar(delivered(user_id).where(Broadcast.id == mail_id))
        if not bot or not mail or not mail.file_id:
            raise WorkError("Вложение недоступно.")
        await bot.send_document(user_id, mail.file_id)
        return {"message": "Файл отправлен в ваш чат с ботом"}

    return router
