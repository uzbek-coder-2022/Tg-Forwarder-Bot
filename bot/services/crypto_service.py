"""
Fernet (AES-128-CBC + HMAC) asosida maxfiy ma'lumotlarni shifrlash/deshifrlash.

Shifrlanadigan maydonlar: api_id, api_hash, telefon raqami, Telethon StringSession.
2FA parol BU YERDA UMUMAN ISHLATILMAYDI — u hech qachon bazaga yozilmaydi
(qarang: registration handler, faqat RAM'da bir martalik ishlatiladi).
"""
from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from bot.config import settings


class DecryptionError(Exception):
    """Shifrlangan qiymatni ochib bo'lmadi (noto'g'ri kalit yoki buzilgan ma'lumot)."""


class CryptoService:
    def __init__(self, key: str | None = None) -> None:
        self._fernet = Fernet((key or settings.MASTER_ENCRYPTION_KEY).encode())

    def encrypt(self, plaintext: str) -> bytes:
        """Matnni shifrlab, bazaga yozish uchun bytes qaytaradi."""
        return self._fernet.encrypt(plaintext.encode("utf-8"))

    def decrypt(self, ciphertext: bytes) -> str:
        """Bazadan o'qilgan shifrlangan bytes'ni asl matnga qaytaradi."""
        try:
            return self._fernet.decrypt(ciphertext).decode("utf-8")
        except InvalidToken as exc:
            raise DecryptionError("Ma'lumotni deshifrlab bo'lmadi — kalit mos kelmadi yoki ma'lumot buzilgan") from exc


# Modul darajasidagi bitta nusxa — butun ilova bo'ylab shu ishlatiladi
crypto_service = CryptoService()
