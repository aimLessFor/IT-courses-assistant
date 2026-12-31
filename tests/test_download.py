from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy import select
from yarl import URL

from bot.db.models import Submission
from bot.services.downloader import check_url, download_link, file_url, public_socket
from bot.services.parser import WorkError
from bot.services.storage import LINK_LIMIT
from scripts.create_examples import create_examples

NAME = "PY_lab01_Ivanov_09-615.zip"


class Response:
    """Ответ файлового сервера без обращения к сети."""

    def __init__(self, data=b"", filename=None, redirect=None, mime="application/zip"):
        self.body = data
        self.content_type = mime
        self.content_disposition = SimpleNamespace(filename=filename)
        self.headers = {"Location": redirect}
        self.status = 302 if redirect else 200
        self.content_length = None
        self.content = self

    async def iter_chunked(self, size):
        for start in range(0, len(self.body), size):
            yield self.body[start:start + size]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass


@pytest.mark.asyncio
async def test_student_link(send, sessions, tmp_path):
    create_examples(tmp_path)
    await send("/students", user=77)
    await send(user=77, document=tmp_path / "students.csv")
    await send("/labs", user=77)
    await send(user=77, document=tmp_path / "labs_deadlines.csv")
    await send("/register")
    await send("09-615")
    await send("Иванов Иван Иванович")

    data = (tmp_path / NAME).read_bytes()
    with patch("aiohttp.ClientSession.get", return_value=Response(data)):
        result = await send(f"Отправляю работу https://files.example.org/share/{NAME}.")
    assert "принята в срок" in result.text
    async with sessions() as session:
        work = await session.scalar(select(Submission))
        assert (tmp_path / "uploads" / work.file_path).read_bytes() == data

    with patch("aiohttp.ClientSession.get", return_value=Response(b"fake", NAME)):
        assert "ZIP" in (await send("https://dropbox.com/share/file")).text
    with patch("aiohttp.ClientSession.get", return_value=Response(data, NAME.replace("Ivanov", "Petrov"))):
        assert "фамилию" in (await send("https://dropbox.com/share/file")).text
    async with sessions() as session:
        assert len(list(await session.scalars(select(Submission)))) == 1


@pytest.mark.asyncio
async def test_cloud_links():
    google = "https://drive.google.com/file/d/test123/view"
    assert file_url(URL(google)).query["id"] == "test123"
    assert file_url(URL("https://www.dropbox.com/a?dl=0")).query["dl"] == "1"
    with patch("aiohttp.ClientSession.get", side_effect=[
        Response(redirect="https://drive.usercontent.google.com/file"),
        Response(b"archive", NAME),
    ]) as get:
        name, data = await download_link(google, set())
        assert name.number == "lab01" and data == b"archive"
        assert get.call_count == 2

    with patch("aiohttp.ClientSession.get", side_effect=[
        Response(b'{"href":"https://downloader.disk.yandex.ru/download/test"}'),
        Response(b"archive", NAME),
    ]) as get:
        await download_link("https://yadi.sk/d/test", set())
        assert get.call_args_list[0].args[0].host == "cloud-api.yandex.net"
        assert get.call_args_list[1].args[0].host == "downloader.disk.yandex.ru"


@pytest.mark.parametrize("url", [
    "http://drive.google.com/test",
    "https://drive.google.com.example.org/test",
    "https://dropbox.com@another.example.org/data",
    "https://user@dropbox.com/",
    "https://dropbox.com:4443/",
    "https://localhost/a",
])
def test_bad_address(url):
    with pytest.raises(WorkError):
        check_url(URL(url), set())


@pytest.mark.parametrize("ip", ["127.0.0.1", "192.168.10.1", "::1", "169.254.169.254"])
def test_non_public_address(ip):
    with pytest.raises(WorkError):
        public_socket((None, None, None, None, (ip, 443)))


@pytest.mark.asyncio
async def test_bad_redirect():
    redirect = Response(redirect="https://not-allowed.example.org/test")
    with patch("aiohttp.ClientSession.get", return_value=redirect) as get:
        with pytest.raises(WorkError, match="Домен"):
            await download_link("https://dropbox.com/file", set())
        assert get.call_count == 1


@pytest.mark.asyncio
async def test_size_checks():
    response = Response(filename=NAME)
    response.content_length = LINK_LIMIT + 1
    with patch("aiohttp.ClientSession.get", return_value=response):
        with pytest.raises(WorkError, match="20 МБ"):
            await download_link("https://dropbox.com/file", set())
        response.content_length = None
        response.body = b"x" * (LINK_LIMIT + 1)
        with pytest.raises(WorkError, match="20 МБ"):
            await download_link("https://dropbox.com/file", set())


@pytest.mark.asyncio
async def test_html_instead_of_archive():
    response = Response(b"<html>Login</html>", NAME, mime="text/html")
    with patch("aiohttp.ClientSession.get", return_value=response):
        with pytest.raises(WorkError, match="тип файла"):
            await download_link("https://dropbox.com/file", set())
