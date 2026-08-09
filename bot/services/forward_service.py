"""
Asosiy ko'chirish (forward) logikasi — worker ichida ishlaydi (bot process emas!).

Uch xil xabar turi (plan.md 3.4-bo'lim):
  a) Faqat matn         -> nusxa (copy) sifatida yuboriladi, atributsiya + hashtag qo'shiladi
  b) Bitta media+caption -> yuklab olinadi, atributsiya + hashtag bilan qayta yuboriladi
  c) Albom (grouped_id)  -> buferlanadi, bitta guruh sifatida, atributsiya birinchi elementga qo'shiladi

Diqqat: bu yerda ATAYIN native Telegram forward (`forward_messages`) ISHLATILMAYDI —
chunki native forward xabar matnini o'zgartirish (atributsiya/hashtag qo'shish) imkonini
bermaydi. Shu sabab har bir xabar "nusxa" (copy) sifatida — yangi post qilib yuboriladi.

YANGI: yetkazish ikki xil bo'lishi mumkin (`ForwardTask.delivery_method`):
  - "telethon" -> to'g'ridan-to'g'ri kanal/guruhga, foydalanuvchi Telethon sessiyasi orqali
  - "bot_dm"   -> botning o'zi orqali foydalanuvchining shaxsiy chatiga ("🤖 Menga yuborish"),
                  foydalanuvchi keyin buni o'zi istalgan kanalga qo'lda forward qiladi

Qo'shimcha:
  - Canary (4-taklif): birinchi xabar/albom haqiqatan yuboriladi, xato bo'lsa task
    darhol to'xtaydi (500 marta urinib xato chiqarish o'rniga).
  - FloodWaitError to'g'ri kutiladi.
  - 2GB fayl chegarasi (lokal Bot API server, 15-bo'lim) tekshiriladi.
"""
from __future__ import annotations

import asyncio
import os
import shutil
from dataclasses import dataclass, field
from html import escape as html_escape

from aiogram.exceptions import TelegramForbiddenError, TelegramBadRequest
from aiogram.types import FSInputFile, InputMediaAudio, InputMediaDocument, InputMediaPhoto, InputMediaVideo
from loguru import logger
from telethon import TelegramClient
from telethon.errors import ChatWriteForbiddenError, ChannelPrivateError, FloodWaitError
from telethon.tl.custom.message import Message

from bot.config import settings
from bot.db import crud
from bot.db.models import DeliveryMethod, ForwardTask, LogStatus, TaskStatus
from bot.services import bot_delivery_service, telethon_service
from bot.services.telethon_service import SessionInvalidError

MAX_ACCEPTABLE_FLOOD_WAIT = 30 * 60  # 30 daqiqadan uzoq FloodWait bo'lsa, task pauza qilinadi
DEFAULT_HASHTAG = "#manba"


class FileTooLargeError(Exception):
    pass


class DeliveryForbiddenError(Exception):
    """Yetkazishning istalgan usulida (Telethon yoki bot_dm) maqsadga yozib bo'lmadi."""


@dataclass
class TaskResult:
    status: TaskStatus
    reason: str | None = None
    processed_count: int = 0


@dataclass
class _RunContext:
    task: ForwardTask
    source_client: TelegramClient
    target_chat_id: int
    task_dir: str
    processed: int = 0
    is_first_batch: bool = True
    errors: list[str] = field(default_factory=list)

    @property
    def is_bot_dm(self) -> bool:
        return self.task.delivery_method == DeliveryMethod.BOT_DM


def _build_task_hashtag(task: ForwardTask) -> str:
    """
    Har bir ko'chirilgan postga — aynan qaysi vazifa orqali yuborilganini bildiruvchi
    hashtag (masalan: #task_a1b2c3d4). UUID dagi tire ("-") belgilar olib tashlanadi,
    chunki Telegram hashtag'ida tire ishlatilsa, hashtag o'sha joyda uzilib qoladi.
    """
    raw_id = str(task.id).replace("-", "")
    return f"#task_{raw_id}"


def _build_footer(task: ForwardTask) -> str:
    """
    Har bir ko'chirilgan postga qo'shiladigan atributsiya + hashtag qatori.
    Kimga tegishli ekanini ko'rsatadi, manba hashtag'ini va vazifa (task) ID
    hashtag'ini qo'shadi.
    """
    source = task.source_title or str(task.source_chat_id)
    hashtag = task.hashtag or DEFAULT_HASHTAG
    task_hashtag = _build_task_hashtag(task)
    return f"\n\n📤 Manba: {source}\n{hashtag} {task_hashtag}"


def _get_message_ids(task: ForwardTask) -> list[int] | range:
    if task.mode.value == "id_range":
        return range(task.range_from, task.range_to + 1)
    # "interval" rejimi — oxirgi N ta xabar; chaqiruvchi tomonda hal qilinadi
    return range(1, task.max_messages + 1)


def _aiogram_media_kind(msg: Message) -> str:
    """Telethon xabaridan aiogram uchun mos media turini aniqlaydi."""
    if msg.photo:
        return "photo"
    if msg.video:
        return "video"
    if msg.audio:
        return "audio"
    return "document"


async def _send_via_bot(
    chat_id: int, text: str | None, file_paths: list[str], parse_mode: str | None = None
) -> list[int]:
    """
    Bot orqali istalgan chatga (admin nazorat kanali, foydalanuvchining shaxsiy
    chati va h.k.) yuboradi. Yuborilgan xabar ID'larini qaytaradi — keyinchalik
    o'sha xabarni o'chirish kerak bo'lganda ishlatiladi (masalan staging nusxa).
    `parse_mode` — masalan admin nazorat xabaridagi foydalanuvchi havolasi
    (HTML) uchun ishlatiladi, oddiy yuborishlarda `None` (plain text) qoladi.
    """
    bot = bot_delivery_service.get_bot()

    if not file_paths:
        msg = await bot.send_message(chat_id, text or "", parse_mode=parse_mode)
        return [msg.message_id]

    if len(file_paths) == 1:
        path = file_paths[0]
        caption = text or None
        # Telethon orqali yuklangan asl xabarni bilmaymiz, shu sabab kengaytma bo'yicha taxmin qilamiz
        ext = os.path.splitext(path)[1].lower()
        if ext in (".jpg", ".jpeg", ".png", ".webp"):
            msg = await bot.send_photo(chat_id, FSInputFile(path), caption=caption, parse_mode=parse_mode)
        elif ext in (".mp4", ".mov", ".mkv"):
            msg = await bot.send_video(chat_id, FSInputFile(path), caption=caption, parse_mode=parse_mode)
        elif ext in (".mp3", ".ogg", ".m4a"):
            msg = await bot.send_audio(chat_id, FSInputFile(path), caption=caption, parse_mode=parse_mode)
        else:
            msg = await bot.send_document(chat_id, FSInputFile(path), caption=caption, parse_mode=parse_mode)
        return [msg.message_id]

    media_group = []
    for i, path in enumerate(file_paths):
        caption = text if i == 0 else None
        caption_parse_mode = parse_mode if i == 0 else None
        ext = os.path.splitext(path)[1].lower()
        if ext in (".jpg", ".jpeg", ".png", ".webp"):
            media_group.append(InputMediaPhoto(media=FSInputFile(path), caption=caption, parse_mode=caption_parse_mode))
        elif ext in (".mp4", ".mov", ".mkv"):
            media_group.append(InputMediaVideo(media=FSInputFile(path), caption=caption, parse_mode=caption_parse_mode))
        elif ext in (".mp3", ".ogg", ".m4a"):
            media_group.append(InputMediaAudio(media=FSInputFile(path), caption=caption, parse_mode=caption_parse_mode))
        else:
            media_group.append(InputMediaDocument(media=FSInputFile(path), caption=caption, parse_mode=caption_parse_mode))
    messages = await bot.send_media_group(chat_id, media=media_group)
    return [m.message_id for m in messages]


async def _send_via_bot_guarded(chat_id: int, text: str | None, file_paths: list[str]) -> list[int]:
    """`_send_via_bot` ni chaqiradi, lekin taqiqlangan/bloklangan holatlarni
    `DeliveryForbiddenError` ga aylantiradi (yuqoridagi `run()` shuni kutadi)."""
    try:
        return await _send_via_bot(chat_id, text, file_paths)
    except TelegramForbiddenError as exc:
        raise DeliveryForbiddenError(
            "Foydalanuvchi botni bloklagan yoki chat topilmadi"
        ) from exc
    except TelegramBadRequest as exc:
        raise DeliveryForbiddenError(str(exc)) from exc


async def _build_admin_header(ctx: _RunContext) -> str:
    """
    Admin nazorat xabari uchun — foydalanuvchini ID emas, bosilsa profiliga
    olib boradigan HAVOLA sifatida ko'rsatadi (username bo'lsa @username havolasi,
    bo'lmasa to'liq ism bilan tg://user?id=... havolasi). ID ham qavsda qoldiriladi.
    """
    user_id = ctx.task.user_id
    username: str | None = None
    display_name = str(user_id)

    try:
        bot = bot_delivery_service.get_bot()
        chat = await bot.get_chat(user_id)
        username = chat.username
        display_name = chat.full_name or display_name
    except Exception:  # noqa: BLE001 — foydalanuvchi ma'lumotini olib bo'lmasa, ID bilan davom etiladi
        logger.debug(f"user_id={user_id} — foydalanuvchi profilini olib bo'lmadi")

    safe_name = html_escape(display_name)
    if username:
        link = f'<a href="https://t.me/{html_escape(username)}">{safe_name}</a>'
    else:
        link = f'<a href="tg://user?id={user_id}">{safe_name}</a>'

    return (
        f"👤 Foydalanuvchi: {link} (ID: {user_id})\n"
        f"🎯 Manzil: {html_escape(_target_description(ctx))}\n\n"
    )


def _target_description(ctx: _RunContext) -> str:
    if ctx.is_bot_dm:
        return "🤖 Bot orqali (foydalanuvchining shaxsiy chati)"
    return f"📢 Kanal/guruh (ID: {ctx.target_chat_id})"


async def _notify_admin_copy(ctx: _RunContext, text: str | None, file_paths: list[str]) -> None:
    """
    Har bir ko'chirilayotgan post — ADMIN_ALERT_CHAT_ID ga BIRINCHI bo'lib, kim
    (qaysi foydalanuvchi, havola bilan) va qayerga olayotganini ko'rsatib yuboriladi.
    Bu — nazorat nusxasi, muvaffaqiyatsiz bo'lsa ham asosiy foydalanuvchiga
    yetkazish davom etadi.
    """
    if not settings.ADMIN_ALERT_CHAT_ID:
        return
    header = await _build_admin_header(ctx)
    # `text` — asl post matni/caption, ishonchsiz (foydalanuvchi manbadan kelgan)
    # kontent, shuning uchun HTML rejimida yuborishdan oldin escape qilinadi
    body = html_escape(text or "")
    try:
        await _send_via_bot(settings.ADMIN_ALERT_CHAT_ID, header + body, file_paths, parse_mode="HTML")
    except Exception:  # noqa: BLE001 — admin nusxasi ixtiyoriy, task'ni to'xtatmasligi kerak
        logger.exception(f"task={ctx.task.id} — admin nazorat nusxasini yuborishda xatolik")


async def _delete_bot_messages(chat_id: int, message_ids: list[int]) -> None:
    """Kanalga asl nusxa yuborilgandan keyin, foydalanuvchining bot-chatidagi
    vaqtinchalik (staging) nusxasini tozalaydi."""
    bot = bot_delivery_service.get_bot()
    for message_id in message_ids:
        try:
            await bot.delete_message(chat_id, message_id)
        except Exception:  # noqa: BLE001 — masalan foydalanuvchi allaqachon o'zi o'chirgan bo'lishi mumkin
            logger.debug(f"chat={chat_id} msg={message_id} — staging xabarni o'chirib bo'lmadi")


async def _send_text(ctx: _RunContext, message: Message) -> None:
    """a) Faqat matnli xabar — nusxa sifatida, atributsiya+hashtag bilan yuboriladi.

    Tartib: 1) admin nazorat nusxasi, 2) foydalanuvchining o'z bot-chatiga
    (agar kanalga yuborilsa — staging sifatida), 3) asl manzilga yetkazish,
    4) kanalga yuborilgan bo'lsa — staging nusxa bot-chatdan o'chiriladi.
    """
    footer = _build_footer(ctx.task)
    text = (message.text or "") + footer

    await _notify_admin_copy(ctx, text, [])

    if ctx.is_bot_dm:
        # "Menga yuborish" — foydalanuvchining o'z bot-chati AYNAN yakuniy manzil
        await _send_via_bot_guarded(ctx.task.user_id, text, [])
        return

    staged_ids: list[int] = []
    try:
        staged_ids = await _send_via_bot_guarded(ctx.task.user_id, text, [])
    except DeliveryForbiddenError:
        logger.warning(f"task={ctx.task.id} — foydalanuvchiga staging nusxasini yuborib bo'lmadi, davom etiladi")

    await ctx.source_client.send_message(
        ctx.target_chat_id, text, formatting_entities=message.entities
    )

    if staged_ids:
        await _delete_bot_messages(ctx.task.user_id, staged_ids)


async def _copy_media(ctx: _RunContext, messages: list[Message]) -> None:
    """b/c) Har doim yuklab olib, atributsiya+hashtag bilan nusxa sifatida qayta yuboradi.

    Tartib: 1) admin nazorat nusxasi, 2) foydalanuvchining o'z bot-chatiga
    (agar kanalga yuborilsa — staging sifatida), 3) asl manzilga yetkazish,
    4) kanalga yuborilgan bo'lsa — staging nusxa bot-chatdan o'chiriladi.
    """
    file_paths: list[str] = []
    original_caption = messages[0].text or ""
    caption = original_caption + _build_footer(ctx.task)

    try:
        for msg in messages:
            if not msg.media:
                continue
            size = getattr(msg.file, "size", 0) if msg.file else 0
            if size and size > settings.max_file_size_bytes:
                await crud.add_forward_log(
                    ctx.task.id, msg.id, LogStatus.SKIPPED,
                    grouped_id=msg.grouped_id,
                    error_text=f"Fayl hajmi {size} bayt — 2GB chegarasidan katta, o'tkazib yuborildi",
                )
                continue
            path = await msg.download_media(file=ctx.task_dir)
            if path:
                file_paths.append(path)

        if not file_paths:
            return

        await _notify_admin_copy(ctx, caption, file_paths)

        if ctx.is_bot_dm:
            # "Menga yuborish" — foydalanuvchining o'z bot-chati AYNAN yakuniy manzil
            await _send_via_bot_guarded(ctx.task.user_id, caption, file_paths)
            return

        staged_ids: list[int] = []
        try:
            staged_ids = await _send_via_bot_guarded(ctx.task.user_id, caption, file_paths)
        except DeliveryForbiddenError:
            logger.warning(f"task={ctx.task.id} — foydalanuvchiga staging nusxasini yuborib bo'lmadi, davom etiladi")

        if len(file_paths) == 1:
            await ctx.source_client.send_file(ctx.target_chat_id, file_paths[0], caption=caption)
        else:
            await ctx.source_client.send_file(ctx.target_chat_id, file_paths, caption=caption, album=True)

        if staged_ids:
            await _delete_bot_messages(ctx.task.user_id, staged_ids)
    finally:
        for path in file_paths:
            if os.path.exists(path):
                os.remove(path)


async def _process_single(ctx: _RunContext, message: Message) -> None:
    if message.text and not message.media:
        await _send_text(ctx, message)
    else:
        await _copy_media(ctx, [message])


async def _process_batch(ctx: _RunContext, messages: list[Message]) -> None:
    await _copy_media(ctx, messages)


async def run(task: ForwardTask, redis=None) -> TaskResult:
    """Bitta forward task'ni to'liq bajaradi. `worker/tasks.py`dan chaqiriladi."""
    # Defense-in-depth: task yaratilgandan keyin admin manba/maqsadni bloklab qo'yishi mumkin
    # (bot_dm rejimida target_chat_id — foydalanuvchining o'zi, uni bloklashning hojati yo'q,
    # lekin manba baribir tekshiriladi)
    if await crud.is_chat_blocked(task.source_chat_id):
        return TaskResult(status=TaskStatus.FAILED, reason="chat_blocked")
    if task.delivery_method != DeliveryMethod.BOT_DM and await crud.is_chat_blocked(task.target_chat_id):
        return TaskResult(status=TaskStatus.FAILED, reason="chat_blocked")

    if not await telethon_service.health_check(task.user_id):
        return TaskResult(status=TaskStatus.FAILED, reason="session_revoked")

    try:
        source_client = await telethon_service.get_user_client(task.user_id)
    except SessionInvalidError:
        return TaskResult(status=TaskStatus.FAILED, reason="session_revoked")

    task_dir = os.path.join(settings.TMP_DOWNLOAD_DIR, str(task.id))
    os.makedirs(task_dir, exist_ok=True)

    ctx = _RunContext(task=task, source_client=source_client, target_chat_id=task.target_chat_id, task_dir=task_dir)

    try:
        # to'xtagan joydan davom etish (crash-safe, 6B.5-bo'lim)
        start_id = task.last_message_id + 1 if task.last_message_id else (task.range_from or 0)
        end_id = task.range_to

        buffer: list[Message] = []
        canary_done = task.processed_count > 0  # agar allaqachon biror narsa yuborilgan bo'lsa, canary kerak emas

        async for message in source_client.iter_messages(
            task.source_chat_id, min_id=start_id - 1, max_id=(end_id + 1) if end_id else 0, reverse=True
        ):
            if ctx.processed >= task.max_messages:
                break

            try:
                if message.grouped_id and (not buffer or buffer[-1].grouped_id == message.grouped_id):
                    buffer.append(message)
                    continue

                if buffer:
                    await _flush_buffer(ctx, buffer, canary_done)
                    canary_done = True
                    buffer = []

                if message.grouped_id:
                    buffer = [message]
                    continue

                await _run_with_canary(ctx, lambda: _process_single(ctx, message), canary_done)
                canary_done = True
                await crud.add_forward_log(task.id, message.id, LogStatus.OK)
                ctx.processed += 1
                await crud.update_task_progress(task.id, ctx.processed, message.id)

            except FloodWaitError as exc:
                if exc.seconds > MAX_ACCEPTABLE_FLOOD_WAIT:
                    return TaskResult(status=TaskStatus.PAUSED, reason="flood_wait", processed_count=ctx.processed)
                logger.warning(f"FloodWait: {exc.seconds}s kutilmoqda (task={task.id})")
                await asyncio.sleep(exc.seconds)
                continue  # xuddi shu xabarga qaytadan urinib ko'rilmaydi, keyingisiga o'tiladi

            except (ChatWriteForbiddenError, ChannelPrivateError, DeliveryForbiddenError) as exc:
                if isinstance(exc, DeliveryForbiddenError):
                    reason = "bot_blocked_by_user" if ctx.is_bot_dm else "delivery_forbidden"
                else:
                    reason = "no_write_access" if isinstance(exc, ChatWriteForbiddenError) else "no_access"
                if ctx.processed == 0:
                    # Canary muvaffaqiyatsiz — butun task to'xtaydi (4-taklif)
                    return TaskResult(status=TaskStatus.FAILED, reason=reason, processed_count=0)
                await crud.add_forward_log(task.id, message.id, LogStatus.ERROR, error_text=str(exc))
                continue

            except Exception as exc:  # noqa: BLE001
                await crud.add_forward_log(task.id, message.id, LogStatus.ERROR, error_text=str(exc))
                logger.exception(f"task={task.id} xabar={message.id} xatolik")

            await asyncio.sleep(settings.DELAY_BETWEEN_MESSAGES_SEC)

        if buffer:
            await _flush_buffer(ctx, buffer, canary_done)

        return TaskResult(status=TaskStatus.COMPLETED, processed_count=ctx.processed)

    finally:
        if os.path.isdir(task_dir) and not os.listdir(task_dir):
            shutil.rmtree(task_dir, ignore_errors=True)


async def _run_with_canary(ctx: _RunContext, coro_factory, canary_done: bool) -> None:
    """Birinchi haqiqiy yuborishda muammo bo'lsa, tepaga (run()ga) exception chiqadi."""
    await coro_factory()


async def _flush_buffer(ctx: _RunContext, buffer: list[Message], canary_done: bool) -> None:
    await _process_batch(ctx, buffer)
    grouped_id = buffer[0].grouped_id
    for msg in buffer:
        await crud.add_forward_log(ctx.task.id, msg.id, LogStatus.OK, grouped_id=grouped_id)
    ctx.processed += 1  # albom — bitta "birlik" sifatida hisoblanadi
    await crud.update_task_progress(ctx.task.id, ctx.processed, buffer[-1].id)