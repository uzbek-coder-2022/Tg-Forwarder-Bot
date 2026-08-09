"""Yangi ko'chirish vazifasini yaratish FSM oqimi (3.3-bo'lim, dry-run + canary + yetkazish usuli)."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from telethon import utils  # to'g'ri "peer ID" formatini olish uchun

from bot.config import settings
from bot.db import crud
from bot.db.models import DeliveryMethod
from bot.keyboards.inline import confirm_cancel_kb, delivery_method_kb, dry_run_kb, mode_selection_kb, range_type_kb
from bot.services import membership_service, queue_service, telethon_service
from bot.services.membership_service import NotAMemberError
from bot.services.telethon_service import SessionInvalidError
from bot.states.forwarding_states import ForwardingStates

router = Router(name="forwarding")


@router.callback_query(F.data == "task:new")
async def start_new_task(callback: CallbackQuery, state: FSMContext):
    await _start_new_task_flow(callback.message, state)
    await callback.answer()


@router.message(F.text == "➕ Yangi vazifa")
async def start_new_task_from_reply(message: Message, state: FSMContext):
    """Reply-klaviaturadagi "➕ Yangi vazifa" tugmasi — inline "task:new" bilan bir xil oqim."""
    await _start_new_task_flow(message, state)


async def _start_new_task_flow(message: Message, state: FSMContext) -> None:
    # Boshqa FSM holati o'rtasida bo'lsa ham — yangi vazifa boshlanganda eski, yarim
    # to'ldirilgan ma'lumotlar tozalanadi
    await state.clear()
    await message.answer("📥 Manba kanal ID yoki username'ini yuboring:")
    await state.set_state(ForwardingStates.waiting_source)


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

    source_chat_ref, source_msg_id = _parse_chat_link(source)

    try:
        entity = await client.get_entity(source_chat_ref)
    except (ValueError, TypeError):
        await message.answer("⚠️ Kanal topilmadi. ID, username yoki post havolasini tekshirib qaytadan yuboring:")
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
        source_title=_build_source_title(entity),
        # Agar foydalanuvchi to'g'ridan-to'g'ri post havolasini yuborgan bo'lsa,
        # o'sha post ID keyinroq "Boshlang'ich ID" sifatida taklif qilinadi
        source_msg_id=source_msg_id,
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

    target_chat_ref, _ = _parse_chat_link(target)

    try:
        entity = await client.get_entity(target_chat_ref)
    except (ValueError, TypeError):
        await message.answer("⚠️ Kanal/guruh topilmadi. ID, username yoki post havolasini tekshirib qaytadan yuboring:")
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

    data = await state.get_data()
    source_msg_id = data.get("source_msg_id")
    if source_msg_id:
        prompt = (
            f"Boshlang'ich ID (raqam yoki post havolasi):\n"
            f"💡 Siz yuborgan manba havolasidagi post ID — {source_msg_id}. "
            f"Shuni ishlatish uchun shu raqamni yuboring."
        )
    else:
        prompt = "Boshlang'ich ID (raqam yoki post havolasi):"

    await callback.message.answer(prompt)
    await state.set_state(ForwardingStates.waiting_range_from)
    await callback.answer()


@router.message(ForwardingStates.waiting_range_from)
async def process_range_from(message: Message, state: FSMContext):
    range_from = _extract_message_id(message.text)
    if range_from is None:
        await message.answer(
            "⚠️ Raqam kiriting yoki post havolasini yuboring "
            "(masalan: https://t.me/c/2061672883/123):"
        )
        return
    await state.update_data(range_from=range_from)
    await message.answer(
        "Oxiri qanday belgilansin?",
        reply_markup=range_type_kb(),
    )
    await state.set_state(ForwardingStates.waiting_range_type)


@router.callback_query(ForwardingStates.waiting_range_type, F.data == "task:rangetype:count")
async def choose_range_by_count(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer("Nechta post yuklab olamiz? (raqam kiriting):")
    await state.set_state(ForwardingStates.waiting_max_messages)
    await callback.answer()


@router.callback_query(ForwardingStates.waiting_range_type, F.data == "task:rangetype:until")
async def choose_range_by_until(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer("Oxirgi ID (raqam yoki post havolasi):")
    await state.set_state(ForwardingStates.waiting_range_to)
    await callback.answer()


@router.message(ForwardingStates.waiting_range_to)
async def process_range_to(message: Message, state: FSMContext):
    """
    "🎯 Oxirgi post ID/link" oqimi — foydalanuvchi oraliqning oxirini beradi,
    postlar soni SHU ORALIQDAN o'zi hisoblanadi (qayta so'ralmaydi).
    """
    range_to = _extract_message_id(message.text)
    if range_to is None:
        await message.answer(
            "⚠️ Raqam kiriting yoki post havolasini yuboring "
            "(masalan: https://t.me/c/2061672883/456):"
        )
        return
    data = await state.get_data()
    if range_to <= data["range_from"]:
        await message.answer("⚠️ Oxirgi ID boshlang'ich ID'dan katta bo'lishi kerak. Qaytadan kiriting:")
        return

    default_max = int(await crud.get_setting("default_max_messages_per_task", str(settings.DEFAULT_MAX_MESSAGES_PER_TASK)))
    implied_count = range_to - data["range_from"] + 1
    max_messages = min(implied_count, default_max)
    await state.update_data(range_to=range_to, max_messages=max_messages)

    if implied_count > default_max:
        await message.answer(
            f"ℹ️ Belgilangan oraliqda {implied_count} ta post bor, lekin ruxsat etilgan maksimal "
            f"{default_max} ta — shu sabab faqat birinchi {default_max} tasi olinadi."
        )

    await _show_dry_run_preview(message, state)


@router.message(ForwardingStates.waiting_max_messages)
async def process_max_messages(message: Message, state: FSMContext):
    """
    "🔢 Postlar soni" oqimi — foydalanuvchi nechta post kerakligini beradi,
    oraliqning oxiri (range_to) SHU SONDAN o'zi hisoblanadi.
    """
    if not message.text.isdigit():
        await message.answer("⚠️ Raqam kiriting:")
        return

    requested = int(message.text)
    if requested <= 0:
        await message.answer("⚠️ 0 dan katta raqam kiriting:")
        return

    default_max = int(await crud.get_setting("default_max_messages_per_task", str(settings.DEFAULT_MAX_MESSAGES_PER_TASK)))
    max_messages = min(requested, default_max)

    data = await state.get_data()
    range_to = data["range_from"] + max_messages - 1
    await state.update_data(max_messages=max_messages, range_to=range_to)

    if requested > default_max:
        await message.answer(
            f"ℹ️ Siz so'ragan {requested} ta post ruxsat etilgan maksimal ({default_max}) dan katta — "
            f"shu sabab faqat {default_max} tasi olinadi."
        )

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


def _parse_chat_link(raw: str) -> tuple[str | int, int | None]:
    """
    Kanal/guruh havolasi (yoki oddiy ID/username) dan CHAT ID va, agar mavjud
    bo'lsa, POST (xabar) ID sini birga ajratib oladi.

    Qo'llab-quvvatlanadigan formatlar:
      - https://t.me/c/2061672883/123   -> yopiq kanal post havolasi (chat + post)
      - https://t.me/c/2061672883       -> yopiq kanal havolasi (faqat chat)
      - https://t.me/username/123       -> ochiq kanal post havolasi (chat + post)
      - https://t.me/username           -> ochiq kanal havolasi (faqat chat)
      - -1002061672883 / 2061672883     -> oddiy raqamli ID
      - @username / username            -> oddiy username
    """
    raw = raw.strip()
    msg_id: int | None = None

    # Yopiq kanal havolasi: t.me/c/<internal_id>[/<post_id>]
    if "t.me/c/" in raw:
        try:
            tail = raw.split("t.me/c/")[1]
            parts = [p for p in tail.split("/") if p]
            raw_id = parts[0]
            if len(parts) > 1 and parts[1].isdigit():
                msg_id = int(parts[1])
            return int(f"-100{raw_id}"), msg_id
        except (IndexError, ValueError):
            pass  # Agar noto'g'ri bo'lsa pastdagi shartlarga o'tadi

    # Ochiq kanal/guruh havolasi: t.me/<username>[/<post_id>]
    if "t.me/" in raw and "joinchat" not in raw and "t.me/+" not in raw:
        try:
            tail = raw.split("t.me/")[1]
            parts = [p for p in tail.split("/") if p]
            if parts:
                username = parts[0]
                if len(parts) > 1 and parts[1].isdigit():
                    msg_id = int(parts[1])
                return username, msg_id
        except IndexError:
            pass

    # Agar faqat raqam bo'lsa
    if raw.lstrip("-").isdigit():
        num = int(raw)
        # Agar son musbat bo'lsa va u katta ehtimol bilan kanal/guruh ID si bo'lsa (Telegram ID lari)
        # Odamlar ID lari ham musbat bo'ladi, lekin biz maqsad/manba sifatida odatda kanal so'raymiz
        if num > 0 and (len(str(num)) > 8):
            return int(f"-100{num}"), None
        return num, None

    return raw, None


def _parse_chat_ref(raw: str) -> str | int:
    """Orqaga moslik uchun — faqat chat ID/username qaytaradi (post ID e'tiborga olinmaydi)."""
    chat_ref, _ = _parse_chat_link(raw)
    return chat_ref


def _extract_message_id(raw: str) -> int | None:
    """
    Oraliq ID maydonlari uchun: foydalanuvchi oddiy raqam yoki to'g'ridan-to'g'ri
    post havolasini yuborishi mumkin — ikkalasidan ham xabar ID sini ajratib oladi.
    """
    raw = raw.strip()
    if raw.isdigit():
        return int(raw)
    _, msg_id = _parse_chat_link(raw)
    return msg_id