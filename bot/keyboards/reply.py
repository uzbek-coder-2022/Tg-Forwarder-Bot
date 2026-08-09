from aiogram.types import KeyboardButton, ReplyKeyboardMarkup
from aiogram.utils.keyboard import ReplyKeyboardBuilder


def main_reply_kb() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.button(text="➕ Yangi vazifa")
    builder.button(text="📋 Mening vazifalarim")
    # builder.button(text="⚙️ Sozlamalarim")
    builder.adjust(1, 2)
    return builder.as_markup(resize_keyboard=True)


def cancel_reply_kb() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.button(text="❌ Bekor qilish")
    return builder.as_markup(resize_keyboard=True)