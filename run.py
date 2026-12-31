"""Запуск из IDE или через Start.cmd. Отдельно активировать .venv не нужно."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def prepare():
    if sys.version_info < (3, 12):
        raise SystemExit("Для запуска нужен Python 3.12 или новее.")

    if not PYTHON.is_file():
        print("Создаю виртуальное окружение…", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(ENV)], check=True)

    requirements = ROOT / "requirements.txt"
    installed = ENV / "installed-requirements.txt"
    if not installed.exists() or installed.read_bytes() != requirements.read_bytes():
        print("Устанавливаю библиотеки проекта…", flush=True)
        subprocess.run([str(PYTHON), "-m", "pip", "install", "-r", str(requirements)], check=True)
        installed.write_bytes(requirements.read_bytes())

    subprocess.run([str(PYTHON), "scripts/create_examples.py"], cwd=ROOT, check=True)


def first_start():
    path = ROOT / ".env"
    if path.exists() or os.getenv("BOT_TOKEN"):
        return

    template = (ROOT / ".env.example").read_text(encoding="utf-8")
    if os.name == "nt":
        try:
            from tkinter import Tk, simpledialog

            window = Tk()
            window.withdraw()
            try:
                title = "Ассистент по ИТ-курсам"
                token = simpledialog.askstring(
                    title, "Вставьте токен от @BotFather. Он сохранится в локальном .env.",
                    parent=window, show="*",
                )
                if not token:
                    raise SystemExit("Настройка отменена. Для повтора откройте run.py.")
                admin = simpledialog.askstring(
                    title, "Ваш числовой Telegram ID. Можно оставить пустым и узнать через /id.",
                    parent=window,
                ) or ""
            finally:
                window.destroy()
        except ImportError:
            token = ""
            admin = ""
    else:
        token = ""
        admin = ""

    if token:
        import re

        if not re.fullmatch(r"[0-9]+:[\w-]+", token.strip(), re.ASCII):
            raise SystemExit("Проверьте токен от @BotFather и повторите запуск.")
        if admin.strip() and (not admin.strip().isdecimal() or int(admin) <= 0):
            raise SystemExit("ID преподавателя должен быть положительным числом.")
        template = template.replace("BOT_TOKEN=", "BOT_TOKEN=" + token.strip(), 1)
        template = template.replace("ADMIN_IDS=", "ADMIN_IDS=" + admin.strip(), 1)

    with path.open("x", encoding="utf-8") as file:
        file.write(template)
    if not token:
        raise SystemExit("Заполните BOT_TOKEN и ADMIN_IDS в .env и повторите запуск.")


if __name__ == "__main__":
    try:
        prepare()
        if "--setup" not in sys.argv:
            first_start()
            result = subprocess.run([str(PYTHON), "-m", "bot.main"], cwd=ROOT)
            raise SystemExit(result.returncode)
    except KeyboardInterrupt:
        print("Бот остановлен.")
    except subprocess.CalledProcessError:
        raise SystemExit("Ошибка подготовки. Проверьте версию Python и доступ к сети.") from None
