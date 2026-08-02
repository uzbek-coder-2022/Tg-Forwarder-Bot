"""
aiogram'ning `ExpandableBlockQuote` (accordion) formatiga asoslangan yordamchi.

Qoida (plan.md 13-bo'lim): 500 belgidan uzun har qanday yordamchi/hisobot matni
default holda accordion ichiga olinadi. Asosiy natija/xulosa har doim ochiq qismda.
"""
from __future__ import annotations

from aiogram.utils.formatting import ExpandableBlockQuote, Text

LONG_TEXT_THRESHOLD = 500


def wrap_long_section(intro: str, detail: str, *, force_expandable: bool = False) -> Text:
    """
    `intro` — har doim ochiq ko'rinadigan qisqa xulosa.
    `detail` — agar LONG_TEXT_THRESHOLD'dan uzun bo'lsa (yoki force_expandable=True),
    ExpandableBlockQuote ichiga o'raladi, aks holda oddiy matn sifatida qo'shiladi.
    """
    if force_expandable or len(detail) > LONG_TEXT_THRESHOLD:
        return Text(intro, "\n\n", ExpandableBlockQuote(detail))
    return Text(intro, "\n\n", detail)
