from aiogram.fsm.state import State, StatesGroup


class ForwardingStates(StatesGroup):
    waiting_source = State()
    choosing_delivery = State()  # 📢 kanal/guruhga vs 🤖 menga yuborish (bot orqali)
    waiting_target = State()
    waiting_mode = State()
    waiting_range_from = State()
    waiting_range_type = State()  # 🔢 postlar soni vs 🎯 oxirgi post ID/link — qaysi biri kiritilishini tanlash
    waiting_range_to = State()
    waiting_max_messages = State()
    dry_run_preview = State()  # 3-taklif
    confirm = State()