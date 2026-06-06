from aiogram.fsm.state import State, StatesGroup


class SetupStates(StatesGroup):
    waiting_for_welcome_message = State()
    waiting_for_photo = State()
    waiting_for_parse_mode = State()
    waiting_for_broadcast_message = State()
    waiting_for_broadcast_photo = State()
    confirm_broadcast = State()


class ScheduledBroadcastStates(StatesGroup):
    waiting_for_message = State()
    waiting_for_photo = State()
    waiting_for_datetime = State()
    confirm = State()


class TemplateStates(StatesGroup):
    waiting_for_name = State()
    waiting_for_text = State()
    waiting_for_photo = State()
    waiting_for_buttons = State()
    confirm = State()


class AutoSendStates(StatesGroup):
    waiting_for_channel = State()
    waiting_for_template = State()
    waiting_for_delay = State()
    confirm = State()
