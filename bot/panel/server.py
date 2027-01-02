import asyncio
import json
import logging
import secrets
import socket
import time
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile
from aiogram.utils.web_app import safe_parse_webapp_init_data
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from bot.db.models import Group, Lab, Student, Submission
from bot.db.repository import RegistrationError, group_counts, save_labs, save_students
from bot.panel.data import add_people, dashboard, edit_lab, edit_marks
from bot.panel.profile import student_card
from bot.middlewares.auth import is_teacher
from bot.services.courses import subjects, subject, add_course
from bot.services.reviews import mark_work
from bot.panel.student import read_body, student_router
from bot.services.parser import MAX_SIZE, TableError, WorkError, parse_table
from bot.services.reports import excel_file, report_data

ROOT = Path(__file__).parent
PORT = 8080


def telegram_id(settings, raw):
    try:
        info = safe_parse_webapp_init_data(settings.token.get_secret_value(), raw)
        age = time.time() - info.auth_date.timestamp()
        if info.user and -30 <= age <= 3600:
            return info.user.id
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return None


def error(message, status=400):
    return JSONResponse({"error": message}, status_code=status)


def make_app(sessions, settings, bot=None, local_key=None, demo=False):
    local = bool(local_key)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def protect(request, handler):
        path = request.scope["path"]
        if path.startswith("/api/"):
            student_page = path.startswith("/api/student/")
            if local:
                key = request.headers.get("X-Panel-Key", "")
                if not secrets.compare_digest(key.encode(), local_key.encode()):
                    return error("Запустите панель заново через Panel.cmd или Demo.cmd.", 401)
                if student_page:
                    if not demo:
                        return error("Личный кабинет доступен через Telegram.", 403)
                    request.state.user_id = 1000
            else:
                user_id = telegram_id(settings, request.headers.get("X-Telegram-Data", ""))
                if not user_id:
                    return error("Откройте кабинет заново через чат с ботом.", 403)
                request.state.user_id = user_id
                if not student_page and not await is_teacher(settings, sessions, user_id):
                    return error("Раздел доступен только преподавателю.", 403)
        try:
            response = await handler(request)
        except (TableError, WorkError, RegistrationError) as exc:
            return error(str(exc))
        except IntegrityError:
            return error("Запись уже существует. Обновите данные.", 409)
        except (ValueError, TypeError, KeyError):
            return error("Проверьте поля. Пример номера работы — lab01, шифра курса — PY.")
        except TelegramAPIError:
            return error("Telegram не принял документ. Проверьте доступ к боту.", 502)
        except Exception as exc:
            logging.error("Ошибка панели — %s", type(exc).__name__)
            return error("Не удалось выполнить операцию. Обновите страницу.", 500)
        response.headers.update({
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; "
            "connect-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'" +
            ("" if local else " https://telegram.org") + "; frame-ancestors 'self' https://*.telegram.org",
        })
        return response

    app.include_router(student_router(sessions, settings, bot, demo))
    app.state.instance = secrets.token_urlsafe(16)

    @app.get("/health")
    async def health():
        return {"instance": app.state.instance}

    @app.get("/student")
    @app.get("/")
    async def page(request: Request):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        if request.scope["path"] == "/student":
            html = (html.replace("Кабинет преподавателя", "Кабинет студента")
                    .replace("<body>", '<body class="student">')
                    .replace("<b>П</b><div>Преподаватель", "<b>С</b><div>Студент")
                    .replace("/app.js", "/student.js"))
        script = '' if local else '<script src="https://telegram.org/js/telegram-web-app.js?65"></script>'
        return HTMLResponse(html.replace("<!-- telegram -->", script))

    @app.get("/api/state")
    async def state(request: Request):
        async with sessions() as session:
            rows = await group_counts(session)
            groups = list(await session.scalars(select(Group).order_by(Group.course_code, Group.code)))
            groups = await subjects(session, groups)
            counts = {row.code: row for row in rows}
            options = [dict(id=g.key, code=g.code, course=g.course_code,
                            total=counts[g.code].total if g.code in counts else 0) for g in groups]
            current = int(request.query_params.get("group", "0"))
            group = next((g for g in groups if g.key == current), groups[0] if groups else None)
            result = await dashboard(session, group) if group else {}
        return JSONResponse(dict(groups=options, group=group.key if group else 0, demo=demo,
                                      telegram=not local, today=datetime.now(settings.timezone).date().isoformat(),
                                      **result))

    @app.post("/api/import/{kind}")
    async def upload(kind: str, filename: str, request: Request):
        if kind not in ("students", "labs"):
            return error("Неизвестная таблица.", 404)
        content = await read_body(request, MAX_SIZE)
        mime = request.headers.get("content-type", "").split(";")[0]
        if mime == "application/octet-stream":
            mime = None
        rows = await asyncio.to_thread(parse_table, filename, content, kind,
                                       settings.default_course, mime)
        async with sessions.begin() as session:
            await session.execute(text("BEGIN IMMEDIATE"))
            if kind == "students":
                count = await save_students(session, rows)
                return {"message": f"Добавлено студентов — {count}. Уже в списке — {len(rows)-count}."}
            count = await save_labs(session, rows)
            return {"message": f"Добавлено или обновлено заданий — {count}",
                    "month": min(row.deadline for row in rows).strftime("%Y-%m")}

    @app.post("/api/{action}")
    async def change(action: str, request: Request):
        if action not in ("group", "people", "lab", "marks", "review", "course"):
            return error("Действие не найдено.", 404)
        data = json.loads(await read_body(request, 1024**2))
        if not isinstance(data, dict):
            return error("Ожидается форма.")
        async with sessions.begin() as session:
            # SQLite сериализует запись из чата и панели.
            await session.execute(text("BEGIN IMMEDIATE"))
            group = await subject(session, int(data.get("group_id", 0)))
            if action == "group":
                return JSONResponse(await add_people(session, None, data))
            if not group:
                return error("Группа не найдена.", 404)
            if action == "course":
                return await add_course(session, group, data.get("code"))
            method = {"people": add_people, "lab": edit_lab, "marks": edit_marks,
                      "review": mark_work}[action]
            result = await method(session, group, data)
        return JSONResponse(result)

    @app.post("/api/report/{group_id}")
    @app.post("/api/work/{group_id}/{work_id}")
    async def download(group_id: int, request: Request):
        async with sessions() as session:
            group = await subject(session, group_id)
            if not group:
                return error("Группа не найдена.", 404)
            if "work_id" in request.path_params:
                query = (select(Submission).join(Student).join(Lab, Lab.id == Submission.lab_id)
                         .where(Submission.id == int(request.path_params["work_id"]),
                                Student.group_id == group.id, Lab.group_id == group.id,
                                Lab.course_code == group.course_code))
                work = await session.scalar(query)
                if not work:
                    return error("Работа не найдена.", 404)
                root = settings.uploads_dir.resolve()
                path = (root / work.file_path).resolve()
                if not path.is_relative_to(root) or path.suffix != ".zip" or not path.is_file():
                    return error("Архив не найден в папке работ.", 404)
                content = await asyncio.to_thread(path.read_bytes)
                name = f"work_{work.id}.zip"
            else:
                sheets = await report_data(session, group)
                content = await asyncio.to_thread(excel_file, sheets)
                name = f"report_{group.id}_{group.course_code}.xlsx"
        if not local:
            await bot.send_document(request.state.user_id, BufferedInputFile(content, filename=name))
            return JSONResponse({"message": "Документ отправлен вам в Telegram"})
        return Response(content, media_type="application/octet-stream", headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/api/profile/{group_id}/{student_id}")
    async def profile(group_id: int, student_id: int):
        async with sessions() as session:
            group = await subject(session, group_id)
            student = await session.get(Student, student_id)
            if not group or not student or student.group_id != group.id:
                return error("Студент не найден.", 404)
            html = await student_card(session, group, student, datetime.now(settings.timezone).date())
        return HTMLResponse(html)

    @app.get("/{name}")
    async def asset(name: str):
        if name not in ("app.js", "style.css", "htmx.min.js", "student.js", "base.js", "student.css"):
            return error("Файл не найден.", 404)
        kind = "text/css" if name.endswith(".css") else "application/javascript"
        return FileResponse(ROOT / name, media_type=kind)

    return app


class PanelServer(uvicorn.Server):
    # Завершением программы управляет asyncio или диспетчер бота.
    def capture_signals(self):
        return nullcontext()

    async def cleanup(self):
        self.should_exit = True
        await self.task


async def serve_app(app, port):
    # Заранее резервируем порт, чтобы занятый порт не остановил бота.
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", port))
        config = uvicorn.Config(app, lifespan="off", access_log=False, log_config=None,
                                proxy_headers=False, ws="none", timeout_graceful_shutdown=5)
        server = PanelServer(config)
        server.addresses = [sock.getsockname()]
        server.task = asyncio.create_task(server.serve(sockets=[sock]))
        while not server.started:
            if server.task.done():
                await server.task
                raise OSError("Сервер панели остановлен")
            await asyncio.sleep(0.01)
        return server
    except BaseException:
        sock.close()
        raise


async def start_panel(sessions, settings, bot, temporary=False):
    port = 0 if temporary else PORT
    try:
        runner = await serve_app(make_app(sessions, settings, bot=bot), port)
    except OSError:
        logging.error("Не удалось запустить Mini App на порту %s. Чат продолжает работу.", port)
        return None
    logging.info("Mini App готово на порту %s", runner.addresses[0][1])
    return runner
