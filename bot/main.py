import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import SimpleEventIsolation
from aiogram.utils.token import TokenValidationError
from sqlalchemy.ext.asyncio import async_sessionmaker

from bot.config import Settings, load_settings
from bot.db.database import create_engine, create_tables
from bot.handlers import admin, common, student
from bot.middlewares.auth import PrivateChat
from bot.middlewares.logging import EventLog, setup_logging


def create_dispatcher(settings: Settings) -> Dispatcher:
    dp = Dispatcher(settings=settings, events_isolation=SimpleEventIsolation())
    dp.message.outer_middleware(PrivateChat())
    dp.callback_query.outer_middleware(PrivateChat())
    dp.message.outer_middleware(EventLog())
    dp.callback_query.outer_middleware(EventLog())
    dp.include_routers(common.create_router(), admin.create_router(), student.create_router())
    return dp


async def main():
    settings = load_settings()
    setup_logging(settings.log_path)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    engine = create_engine(settings.database_path)
    try:
        await create_tables(engine)
        logging.info("База данных готова")
        dp = create_dispatcher(settings)
        dp["sessions"] = async_sessionmaker(engine, expire_on_commit=False)
        async with Bot(settings.token.get_secret_value()) as bot:
            await dp.start_polling(bot, close_bot_session=False)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except TokenValidationError:
        raise SystemExit("Проверьте формат BOT_TOKEN в .env.") from None
    except ValueError as error:
        raise SystemExit(str(error)) from None
