"""wrap_long_section() unit testlari (13-bo'lim)."""
from __future__ import annotations

from bot.utils.text_formatting import LONG_TEXT_THRESHOLD, wrap_long_section


def test_short_text_not_wrapped_in_accordion():
    result = wrap_long_section("Xulosa", "Qisqa tafsilot")
    rendered = result.render()
    # ExpandableBlockQuote ishlatilmagan bo'lishi kerak — entity ro'yxati bo'sh
    assert not any(e.type == "expandable_blockquote" for e in rendered[1])


def test_long_text_wrapped_in_accordion():
    long_detail = "x" * (LONG_TEXT_THRESHOLD + 1)
    result = wrap_long_section("Xulosa", long_detail)
    rendered = result.render()
    assert any(e.type == "expandable_blockquote" for e in rendered[1])


def test_force_expandable_overrides_length_check():
    result = wrap_long_section("Xulosa", "qisqa", force_expandable=True)
    rendered = result.render()
    assert any(e.type == "expandable_blockquote" for e in rendered[1])
