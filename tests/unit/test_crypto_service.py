"""Fernet shifrlash/deshifrlash unit testlari."""
from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from bot.services.crypto_service import CryptoService, DecryptionError


@pytest.fixture
def crypto() -> CryptoService:
    return CryptoService(key=Fernet.generate_key().decode())


def test_encrypt_decrypt_roundtrip(crypto: CryptoService):
    original = "maxfiy_api_hash_123"
    encrypted = crypto.encrypt(original)
    assert encrypted != original.encode()
    decrypted = crypto.decrypt(encrypted)
    assert decrypted == original


def test_decrypt_with_wrong_key_raises(crypto: CryptoService):
    other_crypto = CryptoService(key=Fernet.generate_key().decode())
    encrypted = crypto.encrypt("sir")
    with pytest.raises(DecryptionError):
        other_crypto.decrypt(encrypted)


def test_no_twofa_field_regression():
    """
    Regression himoyasi (8-taklif): UserCredentials modelida 2FA ustuni
    umuman bo'lmasligi kerak.
    """
    from bot.db.models import UserCredentials

    assert not hasattr(UserCredentials, "twofa_enc")
    column_names = {c.name for c in UserCredentials.__table__.columns}
    assert "twofa_enc" not in column_names


def test_blocked_chat_model_has_expected_columns():
    """Taqiqlangan kanallar (bloklist) jadvali kerakli ustunlarga ega bo'lishi kerak."""
    from bot.db.models import BlockedChat

    column_names = {c.name for c in BlockedChat.__table__.columns}
    assert {"chat_id", "title", "reason", "added_by", "added_at"} <= column_names
    assert BlockedChat.__table__.primary_key.columns.keys() == ["chat_id"]
