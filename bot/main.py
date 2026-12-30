import asyncio

from aiogram import Bot, Dispatcher
from aiogram.utils.token import TokenValidationError

from bot.config import Settings, load_settings
from bot.handlers import admin, common
from bot.middlewares.auth import PrivateChat
from bot.middlewares.logging import EventLog, setup_logging


def create_dispatcher(settings: Settings) -> Dispatcher:
    dp = Dispatcher(settings=settings)
    dp.message.outer_middleware(PrivateChat())
    dp.callback_query.outer_middleware(PrivateChat())
    dp.message.outer_middleware(EventLog())
    dp.callback_query.outer_middleware(EventLog())
    dp.include_routers(common.create_router(), admin.create_router())
    return dp


async def main():
    settings = load_settings()
    setup_logging(settings.log_path)
    dp = create_dispatcher(settings)
    async with Bot(settings.token.get_secret_value()) as bot:
        await dp.start_polling(bot, close_bot_session=False)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except TokenValidationError:
        raise SystemExit("Проверьте формат BOT_TOKEN в .env.") from None
    except ValueError as error:
        raise SystemExit(str(error)) from None
