import hmac
import json
import time
from io import BytesIO
from unittest.mock import AsyncMock
from urllib.parse import urlencode
from zipfile import ZipFile

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from openpyxl import load_workbook

from bot.config import load_settings
from bot.keyboards.menu import LABELS
from bot.panel.local import examples
from bot.panel.server import make_app

TOKEN = "123456:test"
KEY = {"X-Panel-Key": "example"}


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TOKEN)
    monkeypatch.setenv("ADMIN_IDS", "77")
    monkeypatch.setenv("PANEL_URL", "https://panel.example.org/")
    monkeypatch.setenv("UPLOADS_DIR", "uploads")
    return load_settings(tmp_path)


def browser_for(app, headers=None):
    return AsyncClient(transport=ASGITransport(app=app), headers=headers, base_url="http://test")


@pytest_asyncio.fixture
async def client(sessions, settings):
    app = make_app(sessions, settings, local_key="example")
    async with browser_for(app, KEY) as browser:
        yield browser


def login(user=77, age=0):
    # Данные для тестового токена в формате Telegram WebApp.
    fields = {"user": json.dumps({"id": user, "first_name": "Test"}),
              "auth_date": str(int(time.time()) - age)}
    check = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hmac.digest(b"WebAppData", TOKEN.encode(), "sha256")
    fields["hash"] = hmac.digest(secret, check.encode(), "sha256").hex()
    return {"X-Telegram-Data": urlencode(fields)}


@pytest.mark.asyncio
async def test_teacher_login_and_delivery(sessions, settings):
    await examples(sessions, settings)
    bot = AsyncMock()
    async with browser_for(make_app(sessions, settings, bot)) as browser:
        assert "telegram-web-app.js" in (await browser.get("/")).text
        for headers in [{}, KEY, login(42), login(age=3700), login(age=-300),
                        {"X-Telegram-Data": login()["X-Telegram-Data"] + "bad"}]:
            assert (await browser.get("/api/state", headers=headers)).status_code == 403
            assert (await browser.post("/api/report/1", headers=headers)).status_code == 403
        bot.send_document.assert_not_awaited()
        response = await browser.get("/api/state", headers=login())
        data = response.json()
        assert data["telegram"] and not data["demo"]
        assert "telegram_id" not in str(data) and "file_path" not in str(data)
        response = await browser.post("/api/report/1", headers=login(), json={"user": 42})
        assert response.status_code == 200
        bot.send_document.assert_awaited_once()
        user, file = bot.send_document.await_args.args
        assert user == 77 and file.filename.endswith(".xlsx")


@pytest.mark.asyncio
async def test_local_access(sessions, settings):
    async with browser_for(make_app(sessions, settings, local_key="private")) as browser:
        assert "telegram-web-app.js" not in (await browser.get("/")).text
        for path in ["/app.js", "/style.css", "/htmx.min.js"]:
            assert (await browser.get(path)).status_code == 200
        assert (await browser.get("/.env")).status_code == 404
        assert (await browser.get("/api/state")).status_code == 401
        assert (await browser.post("/api/group", headers=KEY)).status_code == 401
        assert (await browser.get("/api/state", headers=login())).status_code == 401


async def state(client):
    response = await client.get("/api/state")
    assert response.status_code == 200
    return response.json()


@pytest.mark.asyncio
async def test_add_group_and_lab(client):
    assert (await state(client))["groups"] == []
    group = dict(group="09–615", course_code="py", names=["Петров Иван", "Смирнова Вера"])
    assert (await client.post("/api/group", json={**group, "names": ["Ошибка"]})).status_code == 400
    assert (await state(client))["groups"] == []
    assert (await client.post("/api/group", json=group)).status_code == 200
    assert (await client.post("/api/group", json=group)).status_code == 400
    data = await state(client)
    assert data["groups"][0]["code"] == "09-615"
    group["group_id"] = data["group"]
    group["names"].append("Иванов Пётр")
    assert (await client.post("/api/people", json=group)).status_code == 200
    assert len((await state(client))["students"]) == 3
    lab = dict(group_id=data["group"], lab_number="lab01", title="Циклы", deadline="2027-01-21")
    assert (await client.post("/api/lab", json=lab)).status_code == 200
    assert (await client.post("/api/lab", json=lab)).status_code == 400
    lab["id"] = (await state(client))["labs"][0]["id"]
    lab["deadline"] = "2027-01-22"
    assert (await client.post("/api/lab", json=lab)).status_code == 200
    assert (await state(client))["labs"][0]["deadline"] == lab["deadline"]


@pytest.mark.asyncio
async def test_journal_and_conflicts(client):
    group = dict(group="01", course_code="PY", names=["Иванов Иван", "Петров Пётр"])
    await client.post("/api/group", json=group)
    data = await state(client)
    ids = [s["id"] for s in data["students"]]
    entry = dict(group_id=data["group"], day=data["today"], roster=ids, previous=None, present=ids[:1])
    assert (await client.post("/api/marks", json={**entry, "present": [999]})).status_code == 400
    assert (await client.post("/api/marks", json=entry)).status_code == 200
    assert (await state(client))["average"] == 50
    assert (await client.post("/api/marks", json=entry)).status_code == 400
    entry.update(previous=ids[:1], present=[])
    assert (await client.post("/api/marks", json=entry)).status_code == 200
    data = await state(client)
    assert data["marks"] == {entry["day"]: []}
    assert data["trend"] == [dict(day=entry["day"], rate=0)]
    assert data["average"] == 0
    profile = await client.get(f"/api/profile/{data['group']}/{ids[0]}")
    assert "Пропусков — 1" in profile.text
    assert ".".join(reversed(entry["day"].split("-"))) in profile.text
    await client.post("/api/people", json={**group, "group_id": data["group"], "names": ["Сидоров Иван"]})
    entry["previous"] = []
    assert (await client.post("/api/marks", json=entry)).status_code == 400


@pytest.mark.asyncio
async def test_dashboard_matches_excel_and_zip(client, sessions, settings):
    await examples(sessions, settings)
    data = await state(client)
    assert [g["total"] for g in data["groups"]] == [20, 10]
    assert data["average"] == 86
    assert len(data["works"]) == 60
    assert len((await client.get("/api/state?group=2")).json()["students"]) == 10
    response = await client.post("/api/report/1")
    book = load_workbook(BytesIO(response.content))
    counts = list(book["Посещаемость"].values)[1:]
    assert len(counts) == 200
    assert 100 * sum(row[-1] == "Присутствует" for row in counts) / len(counts) == data["average"]
    assert book["Сданные работы"].max_row == 61
    rows = list(book["Сводка по студентам"].values)[1:]
    assert [(r[2], r[3], r[7]) for r in rows] == [(s["name"], s["passed"], s["rate"]) for s in data["students"]]
    book.close()
    work = data["works"][0]["id"]
    assert (await client.post(f"/api/work/2/{work}")).status_code == 404
    response = await client.post(f"/api/work/1/{work}")
    with ZipFile(BytesIO(response.content)) as archive:
        assert "main.py" in archive.namelist()


@pytest.mark.asyncio
async def test_button(send):
    assert "только преподавателю" in (await send("/panel")).text
    response = await send(LABELS["panel"], user=77)
    assert "Panel.cmd" in response.text


@pytest.mark.asyncio
async def test_web_app_link(settings):
    from bot.handlers.admin import open_panel

    message = AsyncMock()
    await open_panel(message, settings)
    markup = message.answer.await_args.kwargs["reply_markup"]
    assert markup.inline_keyboard[0][0].web_app.url == settings.panel_url


@pytest.mark.asyncio
async def test_server_start_and_stop(settings, sessions, monkeypatch):
    from bot.panel import server

    monkeypatch.setattr(server, "PORT", 0)
    runner = await server.start_panel(sessions, settings, AsyncMock())
    try:
        host, port = runner.addresses[0]
        assert host == "127.0.0.1" and port > 0
    finally:
        await runner.cleanup()


@pytest.mark.parametrize("url", ["http://example.org", "https://example.org/admin", "https://user@example.org"])
def test_panel_url(settings, tmp_path, monkeypatch, url):
    assert settings.panel_url == "https://panel.example.org"
    monkeypatch.setenv("PANEL_URL", url)
    with pytest.raises(ValueError):
        load_settings(tmp_path)

@pytest.mark.asyncio
async def test_profile(client, sessions, settings):
    await examples(sessions, settings)
    assert (await client.get("/api/profile/2/1")).status_code == 404
    assert (await client.post("/api/lab", json=dict(group_id=1, lab_number="lab07",
            title="<em>Тема</em>", deadline="2027-01-21"))).status_code == 200
    card = await client.get("/api/profile/1/1")
    assert "Волкова Алиса" in card.text and "5 из 7" in card.text
    assert "&lt;em&gt;Тема&lt;/em&gt;" in card.text and "<em>" not in card.text


@pytest.mark.asyncio
async def test_student_cabinet_command(send, settings):
    from bot.handlers.common import cabinet

    fallback = await send(LABELS["cabinet"])
    assert "/submit" in fallback.text
    message = AsyncMock()
    await cabinet(message, settings)
    markup = message.answer.await_args.kwargs["reply_markup"]
    assert markup.inline_keyboard[0][0].web_app.url == settings.panel_url + "/student"


@pytest.mark.asyncio
async def test_student_privacy(sessions, settings):
    await examples(sessions, settings)
    app = make_app(sessions, settings, AsyncMock())
    path = "/api/student/state"
    async with browser_for(app) as browser:
        assert (await browser.get(path)).status_code == 403
        assert (await browser.get(path, headers=login(1000, 4000))).status_code == 403
        page = (await browser.get("/student")).text
        assert "student.js" in page and "telegram-web-app.js" in page
        result = await browser.get(path + "?user_id=1001", headers=login(1000))
        data = result.json()
        assert data["name"] == "Волкова Алиса"
        assert len(data["marks"]) == 10 and data["rate"] == 100
        assert len(data["materials"]) == 1
        assert sum(bool(l["attempts"]) for l in data["labs"]) == 5
        for field in ("Смирнов", "telegram_id", "file_id", "file_path"):
            assert field not in result.text
        other = (await browser.get(path, headers=login(1001))).json()
        assert other["name"] == "Смирнов Артём" and not other["materials"]
        for url in ("/api/state", "/api/profile/1/1"):
            assert (await browser.get(url, headers=login(1000))).status_code == 403
        for url in ("/api/marks", "/api/report/1", "/api/work/1/1", "/api/import/students"):
            assert (await browser.post(url, headers=login(1000))).status_code == 403


@pytest.mark.asyncio
async def test_student_registration_in_web_and_chat(send, sessions, settings):
    await examples(sessions, settings)
    async with browser_for(make_app(sessions, settings), login(42)) as browser:
        before = (await browser.get("/api/student/state")).json()
        assert before["registered"] is False and "labs" not in before
        path = "/api/student/register"
        values = {"group": "09-615", "name": " Белова   Ева ", "telegram_id": 1001}
        assert (await browser.post(path, json={**values, "group": "01"})).status_code == 400
        assert (await browser.post(path, json=values)).status_code == 200
        assert (await browser.post(path, headers=login(43), json=values)).status_code == 400
        assert (await browser.post(path, json={**values, "name": "Морозов Пётр"})).status_code == 400
        assert (await browser.get("/api/student/state")).json()["name"] == "Белова Ева"
        assert "Белова Ева" in (await send("/profile", user=42)).text


@pytest.mark.asyncio
async def test_student_submits_and_teacher_receives(send, sessions, settings):
    await examples(sessions, settings)
    bot = AsyncMock()
    app = make_app(sessions, settings, bot)
    path = "/api/student/submit/lab06"
    archive = (settings.uploads_dir / "example.zip").read_bytes()
    name = "PY_lab06_Volkova_09-615.zip"
    async with browser_for(app, login(1000)) as browser:
        for bad in ["fail.zip", name.replace("Volkova", "Smirnov"), name.replace("615", "616"),
                    name.replace("lab06", "lab05"), name.replace("PY", "CPP")]:
            assert (await browser.post(path, params={"filename": bad}, content=archive)).status_code == 400
        path += "?filename=" + name
        assert (await browser.post(path, content=b"bad")).status_code == 400
        assert (await browser.post(path, content=archive, headers=login(42))).status_code == 400
        for _ in range(2):
            assert (await browser.post(path, content=archive)).status_code == 200
        student = (await browser.get("/api/student/state")).json()
        assert len(student["labs"][-1]["attempts"]) == 2
        assert "6 из 6" in (await send("/stats", user=1000)).text
        teacher = (await browser.get("/api/state", headers=login())).json()
        assert len(teacher["works"]) == 62
        assert sum(row["passed"] for row in teacher["students"]) == 61
        work_id = teacher["works"][0]["id"]
        assert teacher["works"][0]["number"] == "lab06"
        await browser.post(f"/api/work/1/{work_id}", headers=login())
        user, file = bot.send_document.await_args.args
        assert user == 77 and file.data == archive
        files = list((settings.uploads_dir / "09-615/PY/lab06").glob("Volkova_*.zip"))
        assert len(files) == 2 and files[0].read_bytes() == archive


@pytest.mark.asyncio
async def test_link_submission_and_late_status(sessions, settings, monkeypatch):
    from bot.services.parser import parse_work_name

    await examples(sessions, settings)
    link = "https://files.example.org/PY_lab01_Volkova_09-615.zip"
    archive = (settings.uploads_dir / "example.zip").read_bytes()
    download = AsyncMock(return_value=(parse_work_name(link.split("/")[-1]), archive))
    monkeypatch.setattr("bot.panel.student.download_link", download)
    async with browser_for(make_app(sessions, settings), login(1000)) as browser:
        result = await browser.post("/api/student/submit/lab01", json={"link": link})
        assert "опоздание" in result.json()["message"]
        download.assert_awaited_once_with(link, settings.direct_hosts)
        lab = (await browser.get("/api/student/state")).json()["labs"][0]
        assert [a["late"] for a in lab["attempts"]] == [False, True]


@pytest.mark.asyncio
async def test_material_receiver(sessions, settings):
    from bot.db.models import Broadcast, Delivery

    await examples(sessions, settings)
    async with sessions.begin() as session:
        mail = await session.get(Broadcast, 1)
        mail.file_id = "test_attachment"
        session.add(Delivery(telegram_id=1001, broadcast_id=1, status="pending"))
    bot = AsyncMock()
    async with browser_for(make_app(sessions, settings, bot)) as browser:
        path = "/api/student/material/1"
        assert (await browser.post(path, headers=login(1001))).status_code == 400
        assert (await browser.post(path, headers=login(1000), json={"id": 1001})).status_code == 200
        bot.send_document.assert_awaited_once_with(1000, "test_attachment")


@pytest.mark.asyncio
async def test_demo_cannot_be_enabled_by_visitor(client, sessions, settings):
    await examples(sessions, settings)
    assert (await client.get("/api/student/state?demo=1")).status_code == 403
    app = make_app(sessions, settings, local_key="example", demo=True)
    async with browser_for(app, KEY) as browser:
        state = (await browser.get("/api/student/state")).json()
        assert state["demo"] and state["name"] == "Волкова Алиса"
        url = "/api/student/submit/lab06"
        assert (await browser.post(url, json={"link": "https://example.org"})).status_code == 400


@pytest.mark.asyncio
async def test_teacher_import(client, tmp_path):
    from scripts.create_examples import create_examples

    create_examples(tmp_path)
    for name, kind in [("students.xlsx", "students"), ("labs_deadlines.csv", "labs")]:
        result = await client.post(f"/api/import/{kind}?filename={name}", content=(tmp_path / name).read_bytes())
        assert result.status_code == 200
    data = await state(client)
    assert len(data["groups"]) == 2 and len(data["labs"]) == 3
    bad = b"group,full_name\n01,A B\n02,wrong"
    response = await client.post("/api/import/students?filename=students.csv", content=bad)
    assert response.status_code == 400 and (await state(client))["groups"] == data["groups"]


@pytest.mark.asyncio
async def test_invite_approval_and_revocation(send, sessions, settings):
    assert "только преподавателю" in (await send("/invite")).text
    link = (await send("/invite", user=77)).text.split()[0].split("=")[1]
    assert "Заявка отправлена" in (await send("/start " + link)).text
    assert "недействительна" in (await send("/start " + link, user=43)).text
    pending = await send("/teachers", user=77)
    approve = pending.reply_markup.inline_keyboard[0][0].callback_data
    assert (await send(button=approve, user=42)).show_alert
    async with browser_for(make_app(sessions, settings), login(42)) as browser:
        assert (await browser.get("/api/state")).status_code == 403
        assert "Доступ преподавателя открыт" in (await send(user=77, button=approve)).text
        assert "Доступ подтверждён" in (await send("/admin")).text
        assert "владелец" in (await send("/invite")).text
        assert (await browser.get("/api/state")).status_code == 200
        teacher = await send("/teachers", user=77)
        remove = teacher.reply_markup.inline_keyboard[0][0].callback_data
        assert "отозван" in (await send(user=77, button=remove)).text
        assert (await browser.get("/api/state")).status_code == 403
        assert "только преподавателю" in (await send("/admin")).text
        assert (await send(user=77, button=approve)).show_alert


@pytest.mark.asyncio
async def test_review_and_subjects(client, sessions, settings, send):
    await examples(sessions, settings)
    original = await state(client)
    work = next(w for w in original["works"] if w["student"] == 1 and w["number"] == "lab01")
    assert work["result"] == "На проверке"
    review = dict(group_id=1, revision=0, work_id=work["id"], result="На доработку",
                  grade=3, comment="=A1")
    for patch_data in [dict(grade=6), dict(result="unknown"), dict(group_id=2), dict(comment="x"*1001)]:
        assert (await client.post("/api/review", json={**review, **patch_data})).status_code == 400
    assert (await client.post("/api/review", json=review)).status_code == 200
    assert (await client.post("/api/review", json=review)).status_code == 400
    assert "оценка 3" in (await send("/stats", user=1000)).text
    book = load_workbook(BytesIO((await client.post("/api/report/1")).content))
    row = next(row for row in book["Сданные работы"].rows if row[-1].value == "=A1")
    assert row[-1].data_type == "s" and row[-2].value == 3 and row[-3].value == "На доработку"
    extra = (await client.post("/api/course", json={"group_id": 1, "code": "SQL"})).json()["group"]
    assert (await client.post("/api/lab", json=dict(group_id=extra, lab_number="lab01",
                              title="JOIN", deadline="2027-03-10"))).status_code == 200
    assert (await client.post(f"/api/work/{extra}/{work['id']}")).status_code == 404
    assert (await client.post("/api/review", json={**review, "revision": 1, "group_id": extra})).status_code == 400
    async with browser_for(make_app(sessions, settings), login(1000)) as student:
        assert (await student.post("/api/review", json=review)).status_code == 403
        path = "/api/student/state"
        first = (await student.get(path)).json()
        assert first["courses"] == ["PY", "SQL"]
        assert first["labs"][0]["attempts"][0]["comment"] == "=A1"
        second = (await student.get(path + "?course=SQL")).json()
        assert second["marks"] == [] and len(second["labs"]) == 1
        assert second["labs"][0]["attempts"] == []
        assert (await student.get(path + "?course=ZZ")).status_code == 400
        archive = (settings.uploads_dir / "example.zip").read_bytes()
        for code in ["SQL", "PY"]:
            url = f"/api/student/submit/lab01?course={code}&filename={code}_lab01_Volkova_09-615.zip"
            assert (await student.post(url, content=archive)).status_code == 200
        attempts = (await student.get(path)).json()["labs"][0]["attempts"]
        assert [a["result"] for a in attempts] == ["На доработку", "На проверке"]
        assert len((await student.get(path + "?course=SQL")).json()["labs"][0]["attempts"]) == 1
