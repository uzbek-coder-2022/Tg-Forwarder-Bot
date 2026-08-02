"""/help va /admin_help — 13-bo'lim (accordion/expandable blockquote formatida)."""
from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from aiogram.utils.formatting import Bold, ExpandableBlockQuote, Text

from bot.db import crud

router = Router(name="help")


@router.message(Command("help"))
async def cmd_help(message: Message):
    content = Text(
        "📖 ", Bold("Foydalanuvchi qo'llanmasi"), "\n\n",
        "1️⃣ Ro'yxatdan o'tish — /start orqali API ma'lumotlaringizni ketma-ket kiritasiz.\n",
        ExpandableBlockQuote(
            "my.telegram.org saytidan api_id va api_hash oling. "
            "Bot so'ragan tartibda: API ID → API HASH → telefon → kod → (agar bor bo'lsa) 2FA parol. "
            "Har bir javobingiz o'qib olingach avtomatik o'chiriladi."
        ),
        "\n2️⃣ Yangi vazifa — ➕ tugmasi orqali manba/maqsad kanal, oraliq va limitni belgilaysiz.\n",
        ExpandableBlockQuote(
            "Manba kanal — siz a'zo bo'lgan, ochiq bo'lmagan kanal bo'lishi mumkin. "
            "Bot avval oldindan ko'rish (dry-run) va birinchi xabarni sinab yuborishni (canary) "
            "amalga oshiradi — xato bo'lsa, resurs behuda sarflanmaydi."
        ),
        "\n3️⃣ Vazifalarni kuzatish — /mytasks orqali barcha holatlarni ko'rasiz.\n",
        ExpandableBlockQuote(
            "Har bir vazifa yonida ⏸ To'xtatish yoki ▶️ Davom ettirish tugmasi bo'ladi. "
            "Vazifa uzilib qolsa (server qayta ishga tushsa ham) — to'xtagan joyidan davom etadi."
        ),
        "\n4️⃣ Ma'lumotlarni o'chirish — /delete_my_data orqali barcha shaxsiy ma'lumotlaringizni butunlay o'chirasiz.",
    )
    await message.answer(**content.as_kwargs())


@router.message(Command("admin_help"))
async def cmd_admin_help(message: Message):
    if not await crud.is_admin(message.from_user.id):
        return
    content = Text(
        "🛠 ", Bold("Admin qo'llanmasi"), "\n\n",
        "👥 Adminlar\n",
        ExpandableBlockQuote(
            "/admin → Adminlar → user_id yuboring — yangi admin qo'shiladi. "
            "Faqat super_admin yangi admin qo'sha oladi."
        ),
        "\n🏠 Guruhlar\n",
        ExpandableBlockQuote(
            "/admin → Guruhlar — har bir guruh yonida bot admin holati (✅/⚠️) ko'rsatiladi. "
            "Bot admin bo'lmasa, guruhga avtomatik ogohlantirish yuboriladi."
        ),
        "\n🚫 Taqiqlangan kanallar\n",
        ExpandableBlockQuote(
            "/admin → Taqiqlangan kanallar → ➕ Kanal qo'shish — ID kiritiladi (masalan shaxsiy "
            "kanalingiz). Shu ro'yxatdagi kanaldan yoki unga hech kim (a'zo bo'lsa ham) "
            "ko'chirish qila olmaydi. 📃 Ro'yxat orqali istalgan vaqtda o'chirish mumkin."
        ),
        "\n⚙️ Sozlamalar\n",
        ExpandableBlockQuote(
            "/setconfig KEY QIYMAT orqali: default_max_messages_per_task, "
            "max_concurrent_tasks_per_user, delay_between_messages_sec, max_tasks_per_day."
        ),
        "\n📊 Statistika / 📡 Navbat holati\n",
        ExpandableBlockQuote(
            "/admin panelidagi tugmalar orqali umumiy foydalanuvchilar, faol tasklar, "
            "yaroqsiz sessiyalar va Redis navbatidagi kutayotgan job'lar soni ko'rsatiladi."
        ),
    )
    await message.answer(**content.as_kwargs())
