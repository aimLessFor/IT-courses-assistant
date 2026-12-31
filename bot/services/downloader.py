import asyncio
import ipaddress
import json
import re
import socket
from io import BytesIO

import aiohttp
from aiogram.exceptions import TelegramAPIError
from yarl import URL

from bot.services.parser import MAX_SIZE, WorkError, parse_work_name
from bot.services.storage import LINK_LIMIT, MB

GOOGLE = {"drive.google.com", "drive.usercontent.google.com"}
DROPBOX = {"dropbox.com", "www.dropbox.com", "dl.dropboxusercontent.com"}
YANDEX = {"yadi.sk", "disk.yandex.ru", "disk.yandex.com", "disk.360.yandex.ru"}
YANDEX_API = "cloud-api.yandex.net"


class TelegramFile(BytesIO):
    def write(self, data):
        if self.tell() + len(data) > MAX_SIZE:
            raise WorkError("Вложение превышает 10 МБ. Можно прислать ссылку на ZIP до 20 МБ.")
        return super().write(data)


async def download_document(bot, document):
    if document.file_size and document.file_size > MAX_SIZE:
        raise WorkError("Вложение превышает 10 МБ. Можно прислать ссылку на ZIP до 20 МБ.")
    try:
        with TelegramFile() as output:
            await bot.download(document, destination=output)
            return output.getvalue()
    except (TelegramAPIError, aiohttp.ClientError, OSError) as error:
        raise WorkError("Telegram не отдал документ. Отправьте архив ещё раз.") from error


def public_socket(address_info):
    # Проверяется адрес, к которому открывается соединение, включая переходы по ссылкам.
    family, kind, protocol, _, address = address_info
    ip = ipaddress.ip_address(address[0])
    if not ip.is_global or ip.is_multicast:
        raise WorkError("Ссылка должна вести на публичный сервер.")
    return socket.socket(family, kind, protocol)


def check_url(url: URL, direct_hosts, redirect=False):
    host = url.host or ""
    if url.scheme != "https" or not host or url.user is not None or url.port != 443:
        raise WorkError("Укажите публичную HTTPS-ссылку без логина и пароля.")

    allowed = host in GOOGLE | DROPBOX | YANDEX | direct_hosts
    if redirect:
        allowed = allowed or host == YANDEX_API or host.endswith((
            ".googleusercontent.com", ".dropboxusercontent.com", ".disk.yandex.ru", ".disk.yandex.net"
        ))
    if not allowed:
        raise WorkError("Домен не разрешён. Используйте Google Drive, Dropbox или Яндекс Диск.")


def file_url(url: URL):
    if url.host == "drive.google.com":
        match = re.search(r"/file/d/([A-Za-z0-9_-]+)", url.path)
        file_id = match[1] if match else url.query.get("id")
        if not file_id:
            raise WorkError("Нужна ссылка на один файл Google Drive.")
        return URL("https://drive.google.com/uc").with_query(export="download", id=file_id)
    if url.host in DROPBOX:
        return url.update_query(dl="1")
    if url.host in YANDEX:
        api = URL(f"https://{YANDEX_API}/v1/disk/public/resources/download")
        return api.with_query(public_key=str(url))
    return url


async def read_data(response, limit):
    if response.content_length and response.content_length > limit:
        raise WorkError(f"Ответ сервера превышает лимит {limit // MB} МБ.")
    data = bytearray()
    async for chunk in response.content.iter_chunked(65536):
        if len(data) + len(chunk) > limit:
            raise WorkError(f"Ответ сервера превышает лимит {limit // MB} МБ.")
        data.extend(chunk)
    return bytes(data)


async def download_link(text: str, direct_hosts):
    match = re.search(r"https?://[^\s<>]+", text, re.IGNORECASE)
    if not match:
        raise WorkError("Пришлите HTTPS-ссылку на ZIP.")
    try:
        original = URL(match[0].rstrip(".,;!?)"))
        check_url(original, direct_hosts)
        url = file_url(original)
        async with asyncio.timeout(45), aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(socket_factory=public_socket),
            cookie_jar=aiohttp.DummyCookieJar(),
            auto_decompress=False,
            headers={"Accept-Encoding": "identity"},
        ) as client:
            for _ in range(7):
                check_url(url, direct_hosts, redirect=True)
                async with client.get(url, allow_redirects=False) as response:
                    if response.status in {301, 302, 303, 307, 308}:
                        url = url.join(URL(response.headers["Location"]))
                        continue
                    if response.status != 200:
                        raise WorkError(f"Загрузка не удалась (HTTP {response.status}). Проверьте доступ к файлу.")
                    if url.host == YANDEX_API:
                        info = json.loads(await read_data(response, MB))
                        url = URL(info["href"])
                        continue
                    header = response.content_disposition
                    filename = header.filename if header else None
                    if not filename:
                        filename = url.name if url.name.lower().endswith(".zip") else original.name
                    name = parse_work_name(filename, response.content_type)
                    return name, await read_data(response, LINK_LIMIT)
        raise WorkError("Слишком много перенаправлений. Пришлите прямую ссылку.")
    except WorkError:
        raise
    except (aiohttp.ClientError, OSError, ValueError, TypeError, KeyError) as error:
        raise WorkError("Не удалось скачать архив. Проверьте ссылку или отправьте ZIP в чат.") from error
