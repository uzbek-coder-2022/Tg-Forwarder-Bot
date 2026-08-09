"""Yangi ko'chirish vazifasini yaratish FSM oqimi (3.3-bo'lim, dry-run + canary + yetkazish usuli)."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from telethon import utils  # to'g'ri "peer ID" formatini olish uchun

from bot.config import settings
from bot.db import crud
from bot.db.models import DeliveryMethod
from bot.keyboards.inline import confirm_cancel_kb, delivery_method_kb, dry_run_kb, mode_selection_kb
from bot.services import membership_service, queue_service, telethon_service
from bot.services.membership_service import NotAMemberError
from bot.services.telethon_service import SessionInvalidError
from bot.states.forwarding_states import ForwardingStates

router = Router(name="forwarding")


@router.callback_query(F.data == "task:new")
async def start_new_task(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer("📥 Manba kanal ID yoki username'ini yuboring:")
    await state.set_state(ForwardingStates.waiting_source)
    await callback.answer()


@router.message(ForwardingStates.waiting_source)
async def process_source(message: Message, state: FSMContext):
    source = message.text.strip()
    await message.answer("🔍 Tekshirilmoqda...")

    try:
        client = await telethon_service.get_user_client(message.from_user.id)
    except SessionInvalidError:
        await message.answer("🔐 Sessiyangiz endi amal qilmaydi. Iltimos qaytadan ro'yxatdan o'ting: /start")
        await state.clear()
        return

    try:
        entity = await client.get_entity(_parse_chat_ref(source))
    except (ValueError, TypeError):
        await message.answer("⚠️ Kanal topilmadi. ID yoki username'ni tekshirib qaytadan yuboring:")
        return

    blocked = await crud.is_chat_blocked(entity.id)
    if blocked:
        await message.answer(
            "🚫 Ushbu kanaldan ko'chirish taqiqlangan (admin tomonidan bloklangan). "
            "Boshqa manba kanal yuboring yoki bekor qiling."
        )
        return

    try:
        await membership_service.check_source_access(client, entity)
    except NotAMemberError as exc:
        await message.answer(f"⚠️ {exc}")
        return

    await state.update_data(
        source=source,
        source_id=utils.get_peer_id(entity),
        source_title=_build_source_title(entity)
    )

    # Endi maqsadni so'rash o'rniga — avval YETKAZISH USULINI so'raymiz (yangi qadam)
    await message.answer(
        "✅ Siz ushbu kanalga a'zosiz, davom etamiz.\n\n"
        "📤 Kontentni qayerga yetkazamiz?",
        reply_markup=delivery_method_kb(),
    )
    await state.set_state(ForwardingStates.choosing_delivery)


@router.callback_query(ForwardingStates.choosing_delivery, F.data == "task:delivery:channel")
async def choose_channel_delivery(callback: CallbackQuery, state: FSMContext):
    await state.update_data(delivery_method=DeliveryMethod.TELETHON.value)
    await callback.message.answer("📤 Endi maqsad kanal/guruhni yuboring:")
    await state.set_state(ForwardingStates.waiting_target)
    await callback.answer()


@router.callback_query(ForwardingStates.choosing_delivery, F.data == "task:delivery:bot_dm")
async def choose_bot_dm_delivery(callback: CallbackQuery, state: FSMContext):
    """
    🤖 Menga yuborish — kanal/guruh so'ralmaydi, kontent bot orqali (aiogram, 2GB
    limit bilan) foydalanuvchining shaxsiy chatiga yuboriladi. Foydalanuvchi keyin
    buni o'zi, oddiy Telegram forward orqali istalgan kanalga ko'chirishi mumkin.
    """
    await state.update_data(
        delivery_method=DeliveryMethod.BOT_DM.value,
        target=f"🤖 Bot orqali (user_id={callback.from_user.id})",
        target_id=callback.from_user.id,
    )
    await callback.message.answer(
        "🤖 Tanlandi: kontent avval sizga (shu chatga) yuboriladi. "
        "Keyin uni o'zingiz istalgan kanalga forward qilishingiz mumkin.\n\n"
        "Qanday oraliqda ko'chiramiz?",
        reply_markup=mode_selection_kb(),
    )
    await state.set_state(ForwardingStates.waiting_mode)
    await callback.answer()


@router.message(ForwardingStates.waiting_target)
async def process_target(message: Message, state: FSMContext):
    target = message.text.strip()

    try:
        client = await telethon_service.get_user_client(message.from_user.id)
    except SessionInvalidError:
        await message.answer("🔐 Sessiyangiz endi amal qilmaydi. Iltimos qaytadan ro'yxatdan o'ting: /start")
        await state.clear()
        return

    try:
        entity = await client.get_entity(_parse_chat_ref(target))
    except (ValueError, TypeError):
        await message.answer("⚠️ Kanal/guruh topilmadi. ID yoki username'ni tekshirib qaytadan yuboring:")
        return

    blocked = await crud.is_chat_blocked(entity.id)
    if blocked:
        await message.answer(
            "🚫 Ushbu kanal/guruhga ko'chirish taqiqlangan (admin tomonidan bloklangan). "
            "Boshqa maqsad yuboring yoki bekor qiling."
        )
        return

    try:
        await membership_service.check_target_write_access(client, entity)
    except NotAMemberError as exc:
        await message.answer(f"⚠️ {exc}")
        return

    await state.update_data(target=target, target_id=utils.get_peer_id(entity))

    await message.answer("Qanday oraliqda ko'chiramiz?", reply_markup=mode_selection_kb())
    await state.set_state(ForwardingStates.waiting_mode)


@router.callback_query(ForwardingStates.waiting_mode, F.data.startswith("task:mode:"))
async def process_mode(callback: CallbackQuery, state: FSMContext):
    mode = callback.data.split(":")[-1]
    await state.update_data(mode=mode)
    await callback.message.answer("Boshlang'ich ID:")
    await state.set_state(ForwardingStates.waiting_range_from)
    await callback.answer()


@router.message(ForwardingStates.waiting_range_from)
async def process_range_from(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("⚠️ Raqam kiriting:")
        return
    await state.update_data(range_from=int(message.text))
    await message.answer("Oxirgi ID:")
    await state.set_state(ForwardingStates.waiting_range_to)


@router.message(ForwardingStates.waiting_range_to)
async def process_range_to(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("⚠️ Raqam kiriting:")
        return
    data = await state.get_data()
    range_to = int(message.text)
    if range_to <= data["range_from"]:
        await message.answer("⚠️ Oxirgi ID boshlang'ich ID'dan katta bo'lishi kerak. Qaytadan kiriting:")
        return
    await state.update_data(range_to=range_to)

    default_max = int(await crud.get_setting("default_max_messages_per_task", str(settings.DEFAULT_MAX_MESSAGES_PER_TASK)))
    await message.answer(f"Nechta xabargacha ruxsat berilgan (max: {default_max}):")
    await state.set_state(ForwardingStates.waiting_max_messages)


@router.message(ForwardingStates.waiting_max_messages)
async def process_max_messages(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("⚠️ Raqam kiriting:")
        return

    default_max = int(await crud.get_setting("default_max_messages_per_task", str(settings.DEFAULT_MAX_MESSAGES_PER_TASK)))
    requested = int(message.text)
    max_messages = min(requested, default_max)
    await state.update_data(max_messages=max_messages)

    await _show_dry_run_preview(message, state)


async def _show_dry_run_preview(message: Message, state: FSMContext) -> None:
    """🔍 Oldindan ko'rish — birinchi 3 ta xabarni ko'rsatadi, hech narsa yuklab olmaydi (3-taklif)."""
    data = await state.get_data()
    client = await telethon_service.get_user_client(message.from_user.id)
    source_ref = data["source_id"]

    preview_lines: list[str] = []
    count = 0
    async for msg in client.iter_messages(source_ref, min_id=data["range_from"] - 1, max_id=data["range_to"] + 1, limit=3, reverse=True):
        count += 1
        if msg.text and not msg.media:
            snippet = (msg.text[:40] + "…") if len(msg.text) > 40 else msg.text
            preview_lines.append(f"{count}. [📄 Matn] \"{snippet}\"")
        elif msg.photo:
            preview_lines.append(f"{count}. [🖼 Rasm{' + caption' if msg.text else ''}]" + (f' "{msg.text[:30]}…"' if msg.text else ""))
        elif msg.video:
            size_mb = round((msg.file.size or 0) / 1024 / 1024, 1) if msg.file else 0
            preview_lines.append(f"{count}. [🎬 Video, {size_mb}MB]" + (" caption bor" if msg.text else " caption yo'q"))
        else:
            preview_lines.append(f"{count}. [📎 Fayl]")

    total_estimate = data["max_messages"]
    text = (
        "🔍 Oldindan ko'rish (birinchi 3 ta):\n" + "\n".join(preview_lines) +
        f"\n\nJami taxminan: {total_estimate} ta post"
    )
    await message.answer(text, reply_markup=dry_run_kb())
    await state.set_state(ForwardingStates.dry_run_preview)


@router.callback_query(ForwardingStates.dry_run_preview, F.data == "task:dryrun:retry")
async def dry_run_retry(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer("📥 Manba kanal ID yoki username'ini yuboring:")
    await state.set_state(ForwardingStates.waiting_source)
    await callback.answer()


@router.callback_query(ForwardingStates.dry_run_preview, F.data == "task:dryrun:accept")
async def dry_run_accept(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    target_display = "🤖 Menga yuborish (bot orqali)" if data.get("delivery_method") == DeliveryMethod.BOT_DM.value else data["target"]
    summary = (
        "📋 Xulosa:\n"
        f"Manba: {data['source']}\n"
        f"Maqsad: {target_display}\n"
        f"Oraliq: {data['range_from']}–{data['range_to']} (max {data['max_messages']})\n"
    )
    await callback.message.answer(summary, reply_markup=confirm_cancel_kb("task:confirm:start"))
    await state.set_state(ForwardingStates.confirm)
    await callback.answer()


@router.callback_query(ForwardingStates.confirm, F.data == "task:confirm:start")
async def confirm_and_enqueue(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    hashtag = _build_hashtag(data.get("source_title", ""), data["source_id"])
    delivery_method = data.get("delivery_method", DeliveryMethod.TELETHON.value)

    task = await crud.create_task(
        user_id=callback.from_user.id,
        source_chat_id=data["source_id"],
        target_chat_id=data["target_id"],
        mode=str(data["mode"]).lower(),
        range_from=data["range_from"],
        range_to=data["range_to"],
        max_messages=data["max_messages"],
        source_title=data.get("source_title"),
        hashtag=hashtag,
        delivery_method=delivery_method,
    )
    await queue_service.enqueue_forward_task(str(task.id))

    # Admin uchun kuzatuv — kim, qachon, qayerdan-qayerga, qanday usulda (5-taklif kengaytirildi)
    await crud.log_activity(
        callback.from_user.id,
        "task_created",
        f"task={task.id} source={data['source_id']} target={data['target_id']} "
        f"delivery={delivery_method} max={data['max_messages']}",
    )
    await state.clear()

    delivery_note = (
        "🤖 Kontent avval sizga shu chatda yuboriladi — keyin o'zingiz kerakli kanalga forward qilasiz."
        if delivery_method == DeliveryMethod.BOT_DM.value
        else f"Har bir post oxiriga \"📤 Manba: {data.get('source_title', '?')}\" va {hashtag} qo'shib ko'chiriladi."
    )
    await callback.message.answer(
        f"🚀 Jarayon boshlandi... (task #{str(task.id)[:4]})\n"
        f"{delivery_note}\n"
        "Holatni /mytasks orqali kuzatishingiz mumkin."
    )
    await callback.answer()


@router.callback_query(F.data == "common:cancel")
async def cancel_task_creation(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer("❌ Bekor qilindi.")
    await callback.answer()


def _build_source_title(entity) -> str:
    """Atributsiyada ko'rsatiladigan manba nomi — username bo'lsa @username, aks holda title."""
    username = getattr(entity, "username", None)
    if username:
        return f"@{username}"
    return getattr(entity, "title", None) or str(entity.id)


def _build_hashtag(source_title: str, source_id: int) -> str:
    """Manba nomidan bitta hashtag generatsiya qiladi (faqat harf/raqam, bo'sh joysiz)."""
    cleaned = "".join(ch for ch in source_title if ch.isalnum())
    if not cleaned:
        cleaned = f"manba{abs(source_id)}"
    return f"#{cleaned}"


def _parse_chat_ref(raw: str) -> str | int:
    raw = raw.strip()

    # Agar foydalanuvchi yopiq kanal havolasini yuborgan bo'lsa (masalan: t.me/c/2061672883/1)
    if "t.me/c/" in raw:
        try:
            # "t.me/c/" dan keyingi birinchi qismni ID sifatida olamiz
            raw_id = raw.split("t.me/c/")[1].split("/")[0]
            return int(f"-100{raw_id}")
        except IndexError:
            pass  # Agar noto'g'ri bo'lsa pastdagi shartlarga o'tadi

    # Agar faqat raqam bo'lsa
    if raw.lstrip("-").isdigit():
        num = int(raw)
        # Agar son musbat bo'lsa va u katta ehtimol bilan kanal/guruh ID si bo'lsa (Telegram ID lari)
        # Odamlar ID lari ham musbat bo'ladi, lekin biz maqsad/manba sifatida odatda kanal so'raymiz
        if num > 0 and (len(str(num)) > 8):
            return int(f"-100{num}")
        return num

    return raw