import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery

logger = logging.getLogger(__name__)


def setup_logging(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    file = RotatingFileHandler(path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[logging.StreamHandler(sys.stdout), file],
    )


class EventLog(BaseMiddleware):
    async def __call__(self, handler, event, data):
        # Не записываем в журнал тексты сообщений, ссылки и содержимое файлов.
        logger.info("Событие %s от пользователя %s", type(event).__name__, event.from_user.id)
        try:
            return await handler(event, data)
        except Exception as error:
            name = type(error).__name__
            logger.error("Ошибка обработки события: %s", name)

        for admin_id in data["settings"].admin_ids:
            try:
                await data["bot"].send_message(
                    admin_id, f"Ошибка бота ({name}). Проверьте журнал событий."
                )
            except TelegramAPIError:
                logger.warning("Не удалось уведомить преподавателя %s", admin_id)

        text = "Не удалось выполнить действие. Попробуйте ещё раз позже."
        try:
            if isinstance(event, CallbackQuery):
                return await event.answer(text, show_alert=True)
            return await event.answer(text)
        except TelegramAPIError:
            logger.warning("Не удалось отправить ответ пользователю")
