from aiogram.fsm.state import State, StatesGroup


class Mailing(StatesGroup):
    group = State()
    title = State()
    content = State()
    deadline = State()
    time = State()
    confirm = State()
