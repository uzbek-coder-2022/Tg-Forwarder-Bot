"""
`forward_service` integratsion testlari — mock Telethon client bilan,
haqiqiy Telegram API'ga hech qanday chaqiruv qilinmaydi.

Muhim test holatlari (plan.md 16.1-bo'lim):
- Faqat matnli xabar ham nusxa (copy) sifatida, atributsiya+hashtag bilan yuborilishi
- Albom bitta guruh sifatida, atributsiya+hashtag birinchi elementga qo'shilib yuborilishi
- Native forward endi umuman ishlatilmasligi
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.conftest import make_album_messages, make_text_message


def _make_task(**overrides):
    task = MagicMock()
    task.id = overrides.get("id", "task-1")
    task.source_title = overrides.get("source_title", "@mysource")
    task.hashtag = overrides.get("hashtag", "#mysource")
    task.source_chat_id = overrides.get("source_chat_id", -100111)
    return task


@pytest.mark.asyncio
async def test_text_only_message_gets_attribution_and_hashtag(mock_telethon_client):
    """a) Matnli xabar ham copy qilinadi, oxiriga manba+hashtag qo'shiladi."""
    from bot.services.forward_service import _RunContext, _process_single

    ctx = _RunContext(
        task=_make_task(),
        source_client=mock_telethon_client,
        target_chat_id=-100123,
        task_dir="/tmp/task-1",
    )
    message = make_text_message(1, "Bu faqat matnli xabar")

    await _process_single(ctx, message)

    mock_telethon_client.send_message.assert_awaited_once()
    sent_text = mock_telethon_client.send_message.call_args.args[1]
    assert "Bu faqat matnli xabar" in sent_text
    assert "📤 Manba: @mysource" in sent_text
    assert "#mysource" in sent_text
    mock_telethon_client.forward_messages.assert_not_called()  # native forward ishlatilmasligi kerak


@pytest.mark.asyncio
async def test_album_sent_with_attribution_on_first_item(mock_telethon_client, tmp_path):
    """c) 5 elementli albom — bitta guruh, atributsiya+hashtag caption'ga qo'shiladi."""
    from bot.services.forward_service import _RunContext, _process_batch

    ctx = _RunContext(
        task=_make_task(source_title="Mening Kanalim", hashtag="#meningkanalim"),
        source_client=mock_telethon_client,
        target_chat_id=-100123,
        task_dir=str(tmp_path),
    )
    messages = make_album_messages(base_id=10, grouped_id=999, count=5, caption="Albom caption")
    for msg in messages:
        msg.download_media = AsyncMock(return_value=str(tmp_path / f"file_{msg.id}.jpg"))

    await _process_batch(ctx, messages)

    mock_telethon_client.forward_messages.assert_not_called()  # native forward ishlatilmasligi kerak
    mock_telethon_client.send_file.assert_awaited_once()
    _, kwargs = mock_telethon_client.send_file.call_args
    assert kwargs.get("album") is True
    assert "Albom caption" in kwargs["caption"]
    assert "📤 Manba: Mening Kanalim" in kwargs["caption"]
    assert "#meningkanalim" in kwargs["caption"]