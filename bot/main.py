import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import SimpleEventIsolation
from aiogram.utils.token import TokenValidationError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import async_sessionmaker

from bot.config import Settings, load_settings
from bot.connection import ConnectionFailed, connect, create_session
from bot.db.database import create_engine, create_tables
from bot.handlers import admin, attendance, common, mailing, student
from bot.middlewares.auth import PrivateChat
from bot.middlewares.menu import MenuButtons
from bot.middlewares.logging import EventLog, setup_logging
from bot.services.mailing import restore_queue, send_due


def create_dispatcher(settings: Settings) -> Dispatcher:
    dp = Dispatcher(settings=settings, events_isolation=SimpleEventIsolation())
    dp.message.outer_middleware(PrivateChat())
    dp.callback_query.outer_middleware(PrivateChat())
    dp.message.outer_middleware(EventLog())
    dp.message.outer_middleware(MenuButtons())
    dp.callback_query.outer_middleware(EventLog())
    dp.include_routers(
        common.create_router(), admin.create_router(), mailing.create_router(),
        attendance.create_router(), student.create_router(),
    )
    return dp


async def main(settings, attempts=3):
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    engine = create_engine(settings.database_path)
    try:
        await create_tables(engine)
        logging.info("База данных готова")
        dp = create_dispatcher(settings)
        dp["sessions"] = async_sessionmaker(engine, expire_on_commit=False)
        async with Bot(settings.token.get_secret_value(), session=create_session(settings)) as bot:
            await connect(bot, attempts)
            await restore_queue(dp["sessions"])
            scheduler = AsyncIOScheduler(timezone=settings.timezone)
            scheduler.add_job(
                send_due, "interval", seconds=5, args=[bot, dp["sessions"], settings],
                max_instances=1, coalesce=True,
            )
            scheduler.start()
            try:
                await dp.start_polling(bot, close_bot_session=False)
            finally:
                scheduler.shutdown(wait=False)
    finally:
        await engine.dispose()


def run():
    settings = load_settings()
    setup_logging(settings.log_path)
    if sys.platform != "win32":
        asyncio.run(main(settings))
        return
    try:
        asyncio.run(main(settings, attempts=1))
    except ConnectionFailed:
        logging.warning("Первая попытка не удалась. Пробую другой сетевой цикл Windows.")
        asyncio.run(main(settings, attempts=2), loop_factory=asyncio.SelectorEventLoop)


if __name__ == "__main__":
    try:
        run()
    except ConnectionFailed:
        raise SystemExit(
            "Не удалось подключиться к api.telegram.org:443. "
            "Запустите Check-Telegram.cmd и проверьте доступ через другую сеть."
        ) from None
    except TokenValidationError:
        raise SystemExit("Проверьте формат BOT_TOKEN в .env.") from None
    except ValueError as error:
        raise SystemExit(str(error)) from None
    except KeyboardInterrupt:
        pass
