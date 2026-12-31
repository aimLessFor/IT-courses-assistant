from aiogram import BaseMiddleware

from bot.keyboards.menu import COMMANDS


class MenuButtons(BaseMiddleware):
    async def __call__(self, handler, event, data):
        command = COMMANDS.get(event.text)
        if (event.text or "").strip().lower() in ("меню", "/menu"):
            command = "/menu"
        if command:
            # Нажатие во время рассылки не должно стать темой или текстом сообщения.
            if data.get("raw_state") and command not in ("/cancel", "/help"):
                return await event.answer(
                    "Сначала завершите текущее действие или нажмите «✖ Отмена». "
                    "Чтобы продолжить, ответьте на предыдущий вопрос."
                )
            # Дальше работают обычные обработчики команд, включая проверку прав.
            event = event.model_copy(update={"text": command})
        return await handler(event, data)
