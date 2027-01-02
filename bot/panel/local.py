"""Личный кабинет на этом компьютере или отдельный демонстрационный журнал."""
import asyncio
import secrets
import sys
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import async_sessionmaker

from bot.config import load_settings
from bot.db import repository
from bot.db.database import create_engine, create_tables
from bot.db.models import Broadcast, Delivery, Group, Lab, Student
from bot.panel.server import make_app, serve_app
from bot.services.attendance import save_marks


async def examples(sessions, settings):
    now = datetime.now(settings.timezone).replace(tzinfo=None)
    names = """Волкова Алиса,Смирнов Артём,Ким Мария,Соколов Максим,Орлова Дарья,
    Кузнецов Кирилл,Сафина Алина,Петров Олег,Козлова Анна,Громов Никита,
    Павлова Елена,Зайцев Денис,Романов Алексей,Иванова Полина,Попов Илья,
    Гусева Анна,Васильева София,Крылов Тимур,Белова Ева,Морозов Пётр,
    Захарова Ирина,Яковлев Иван,Егорова Вера,Зорин Матвей,Седова Ольга,
    Егоров Леонид,Николаев Денис,Соколова Яна,Власов Дмитрий,Кузьмина Инна""".split(",")
    settings.uploads_dir.mkdir()
    with ZipFile(settings.uploads_dir / "example.zip", "w") as archive:
        archive.writestr("main.py", "print('Demo')\n")
    async with sessions.begin() as session:
        mail = Broadcast(course_code="PY", title="Практикум по API", scheduled_at=now, sent_at=now,
                         body="Разберите запрос и ответ сервера. Для lab06 приложите пример обработки ошибки.")
        session.add(mail)
        await session.flush()
        session.add(Delivery(broadcast_id=mail.id, telegram_id=1000, status="sent"))
        for i, size in enumerate([20, 10]):
            group = Group(code=f"09-61{5+i}", course_code="PY")
            session.add(group)
            await session.flush()
            students = [Student(group_id=group.id, full_name=name.strip(),
                                telegram_id=1000 + j + 20*i if j < size-2 else None)
                        for j, name in enumerate(names[20*i:20*i+size])]
            session.add_all(students)
            await session.flush()
            for j, n in enumerate([14, 17, 15, 18, 16, 19, 17, 18, 20, 18]):
                day = now.date() - timedelta(days=(9-j)*3 + 1)
                ids = {s.id for k, s in enumerate(students) if (k+j) % size < n//(i+1)}
                await save_marks(session, group, day, students, ids)
            titles = ["Типы данных", "Функции и модули", "Коллекции", "Анализ данных",
                      "Визуализация данных", "Работа с API"]
            for j, (title, offset) in enumerate(zip(titles, [-22, -15, -4, 2, 6, 12])):
                lab = Lab(group_id=group.id, number=f"lab0{j+1}", course_code="PY",
                          deadline=now.date()+timedelta(days=offset), title=title)
                session.add(lab)
                await session.flush()
                for k, student in enumerate(students[:[18, 17, 14, 8, 3, 0][j]//(i+1)]):
                    time = now - timedelta(days=[24, 16, 3, 0, 0, 0][j], minutes=17*k+2+j, hours=2*k+j%2)
                    name = f"{student.id}_{lab.number}.zip"
                    (settings.uploads_dir / name).write_bytes((settings.uploads_dir / "example.zip").read_bytes())
                    repository.add_submission(session, student.id, lab, name, time)


async def serve(settings, demo):
    key = secrets.token_urlsafe(32)
    engine = create_engine(settings.database_path)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    runner = None
    try:
        await create_tables(engine)
        if demo:
            await examples(sessions, settings)
        runner = await serve_app(make_app(sessions, settings, local_key=key, demo=demo), 0)
        url = f"http://127.0.0.1:{runner.addresses[0][1]}/#key={key}"
        print("Демонстрационная база" if demo else "Рабочая база преподавателя", flush=True)
        print("Личная ссылка. Не пересылайте её. Для остановки нажмите Ctrl+C.", flush=True)
        print(url, flush=True)
        webbrowser.open(url)
        await asyncio.Event().wait()
    finally:
        if runner:
            await runner.cleanup()
        await engine.dispose()


if __name__ == "__main__":
    try:
        if "--demo" in sys.argv:
            with TemporaryDirectory() as folder:
                demo_settings = SimpleNamespace(database_path=Path(folder)/"demo.db",
                                                uploads_dir=Path(folder)/"uploads",
                                                default_course="PY", timezone=ZoneInfo("Europe/Moscow"))
                asyncio.run(serve(demo_settings, True))
        else:
            asyncio.run(serve(load_settings(), False))
    except KeyboardInterrupt:
        pass
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
