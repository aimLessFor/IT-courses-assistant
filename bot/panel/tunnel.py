"""Временный HTTPS-адрес для показа Mini App с компьютера."""
import asyncio
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from threading import Thread

import httpx

ADDRESS = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com(?=[\s|]|$)")


def executable():
    if os.name == "nt":
        for key in ("ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(key):
                path = Path(os.environ[key]) / "cloudflared" / "cloudflared.exe"
                if path.is_file():
                    return str(path)
    return shutil.which("cloudflared")


class Tunnel:
    def __init__(self):
        self.url = ""
        self.process = None

    def read_output(self):
        # Продолжаем читать вывод, чтобы запущенный процесс не завис на записи в канал.
        for line in self.process.stdout:
            match = ADDRESS.search(line)
            if match and not self.url:
                self.url = match.group()

    async def open(self, port, instance):
        program = executable()
        if not program:
            raise OSError("Установите cloudflared по инструкции в README.")
        target = f"http://127.0.0.1:{port}"
        env = {k: v for k, v in os.environ.items() if k not in ("BOT_TOKEN", "TELEGRAM_PROXY")}
        self.process = subprocess.Popen(
            [program, "tunnel", "--url", target], stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env,
        )
        Thread(target=self.read_output, daemon=True).start()
        async with asyncio.timeout(60), httpx.AsyncClient(timeout=4, follow_redirects=False) as client:
            while self.process.poll() is None:
                if self.url:
                    try:
                        response = await client.get(self.url + "/health")
                        if response.status_code == 200 and response.json() == {"instance": instance}:
                            return self.url
                    except (httpx.HTTPError, ValueError):
                        pass
                await asyncio.sleep(1)
        raise OSError("cloudflared завершился до подключения.")

    async def watch(self, settings):
        while self.process.poll() is None:
            await asyncio.sleep(2)
        settings.panel_url = ""
        logging.warning("Туннель закрыт. Чат работает. Для нового адреса перезапустите Telegram.cmd.")

    def close(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
