"""Pytest fixture'lar — mock Telethon client va boshqa umumiy sozlamalar."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest


@pytest.fixture
def mock_telethon_client() -> MagicMock:
    """
    Haqiqiy Telegram API'ga hech qanday chaqiruv qilmaydigan mock client.
    `iter_messages`, `send_file`, `send_message`, `forward_messages` mock qilingan.
    """
    client = MagicMock()
    client.iter_messages = AsyncMock()
    client.send_file = AsyncMock()
    client.send_message = AsyncMock()
    client.forward_messages = AsyncMock()
    client.get_entity = AsyncMock()
    client.is_user_authorized = AsyncMock(return_value=True)
    return client


def make_text_message(msg_id: int, text: str):
    """Faqat matnli xabarni simulyatsiya qiluvchi yordamchi obyekt."""
    msg = MagicMock()
    msg.id = msg_id
    msg.text = text
    msg.media = None
    msg.grouped_id = None
    msg.entities = None
    return msg


def make_album_messages(base_id: int, grouped_id: int, count: int, caption: str = ""):
    """Bir xil grouped_id'ga ega bir nechta media xabarni simulyatsiya qiladi."""
    messages = []
    for i in range(count):
        msg = MagicMock()
        msg.id = base_id + i
        msg.grouped_id = grouped_id
        msg.text = caption if i == 0 else ""
        msg.media = MagicMock()
        msg.file = MagicMock(size=1024)
        messages.append(msg)
    return messages
