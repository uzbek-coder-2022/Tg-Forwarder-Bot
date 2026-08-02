"""
`forward_service` integratsion testlari — mock Telethon client bilan,
haqiqiy Telegram API'ga hech qanday chaqiruv qilinmaydi.

Muhim test holatlari (plan.md 16.1-bo'lim):
- Faqat matnli xabar hech qanday fayl yaratmasdan ko'chirilishi
- Albom bitta guruh sifatida yuborilishi
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from tests.conftest import make_album_messages, make_text_message


@pytest.mark.asyncio
async def test_text_only_message_uses_send_message_not_download(mock_telethon_client):
    """a) Faqat matnli xabar — send_file/download_media chaqirilmasligi kerak."""
    from bot.services.forward_service import _process_single, _RunContext

    ctx = _RunContext(
        task=AsyncMock(id="task-1"),
        source_client=mock_telethon_client,
        target_chat_id=-100123,
        task_dir="/tmp/task-1",
    )
    message = make_text_message(1, "Bu faqat matnli xabar")

    await _process_single(ctx, message)

    mock_telethon_client.send_message.assert_awaited_once()
    mock_telethon_client.send_file.assert_not_called()


@pytest.mark.asyncio
async def test_album_sent_as_single_group(mock_telethon_client):
    """c) 5 elementli albom — forward_messages orqali bitta chaqiruvda ketishi kerak."""
    from bot.services.forward_service import _process_batch, _RunContext

    ctx = _RunContext(
        task=AsyncMock(id="task-2"),
        source_client=mock_telethon_client,
        target_chat_id=-100123,
        task_dir="/tmp/task-2",
    )
    messages = make_album_messages(base_id=10, grouped_id=999, count=5, caption="Albom caption")

    await _process_batch(ctx, messages)

    # Native forward bitta chaqiruvda barcha 5 ta ID bilan ishlatilgan bo'lishi kerak
    mock_telethon_client.forward_messages.assert_awaited_once()
    called_ids = mock_telethon_client.forward_messages.call_args.args[1]
    assert len(called_ids) == 5
