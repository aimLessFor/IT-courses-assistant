from aiogram.fsm.state import State, StatesGroup


class Registration(StatesGroup):
    group = State()
    name = State()


class Upload(StatesGroup):
    file = State()
