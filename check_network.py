"""Проверка прямого доступа к Telegram. Не читает .env, не использует токен."""
import asyncio
import socket
import ssl
import sys

import aiohttp
import certifi

HOST = "api.telegram.org"


async def check():
    try:
        loop = asyncio.get_running_loop()
        async with asyncio.timeout(8):
            await loop.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM)
        print("DNS: OK", flush=True)
    except (OSError, TimeoutError):
        print("DNS: не удалось получить адрес api.telegram.org")
        return False

    try:
        async with asyncio.timeout(10):
            _, writer = await asyncio.open_connection(HOST, 443, happy_eyeballs_delay=0.25)
            writer.close()
            await writer.wait_closed()
        print("TCP 443: OK", flush=True)
    except (OSError, TimeoutError):
        print("TCP 443: соединение не установлено")
        return False

    try:
        context = ssl.create_default_context(cafile=certifi.where())
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as client:
            async with client.get(f"https://{HOST}/", ssl=context, allow_redirects=False) as response:
                print(f"HTTPS: получен ответ HTTP {response.status}")
                return True
    except (ssl.SSLError, aiohttp.ClientSSLError):
        print("HTTPS: не прошла проверка TLS или сертификата")
    except (aiohttp.ClientError, OSError, TimeoutError):
        print("HTTPS: ответ не получен")
    return False


if __name__ == "__main__":
    print("Прямое соединение с api.telegram.org, без токена и настроек прокси бота.")
    ok = asyncio.run(check())
    if not ok and sys.platform == "win32":
        print("Повторная проверка через SelectorEventLoop…")
        ok = asyncio.run(check(), loop_factory=asyncio.SelectorEventLoop)
    if ok:
        print("Сервер ответил. Чтобы проверить токен, запустите Start.cmd.")
    else:
        print("Повторите проверку через другую сеть, например раздачу с телефона.")
        raise SystemExit(1)
