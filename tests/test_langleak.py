"""Unit and Unicode NFKC edge-case tests for `coldstack_graders.langleak`."""

from __future__ import annotations

import pytest

from coldstack_graders import grade
from coldstack_graders.langleak import check_langleak, classify_non_latin_script


@pytest.mark.parametrize(
    ("char", "expected_script"),
    [
        ("\u4e2d", "CJK"),
        ("\u3042", "HIRAGANA"),
        ("\u30a2", "KATAKANA"),
        ("\ud55c", "HANGUL"),
        ("\u0414", "CYRILLIC"),
        ("\u0639", "ARABIC"),
        ("\u09ac", "BENGALI"),
        ("\u0915", "DEVANAGARI"),
        ("\u0e01", "THAI"),
        ("\u05d0", "HEBREW"),
        ("\u03b1", "GREEK"),
        ("\u0b85", "TAMIL"),
        ("\u16ee", "RUNIC"),
        ("\u337f", "CJK"),
    ],
)
def test_langleak_detects_non_latin_and_nfkc_expansions(char: str, expected_script: str) -> None:
    assert classify_non_latin_script(char) == expected_script
    res = grade("langleak", f"Clean English sentence with stray {char} token.")
    assert res["passed"] is False
    assert res["score"] == 0.0
    assert res["leak_count"] == 1
    assert expected_script in res["scripts_found"]


def test_langleak_passes_latin_and_latin_nfkc_compatibility_chars() -> None:
    # Accented Latin (cafe with e-acute), modifier letter h (U+02B0),
    # Kelvin sign (U+212A), Roman numeral IV (U+2163), ligature fi (U+FB01)
    sample = "Visit our caf\u00e9 bench at 295 \u212a for p\u02b0 phase \u2163 \ufb01lter tests."
    assert check_langleak(sample, "") == []
    res = grade("langleak", sample)
    assert res["passed"] is True
    assert res["score"] == 1.0


def test_langleak_allows_characters_explicitly_present_in_brief() -> None:
    brief = "Explain the meaning of the kanji \u672c in a library catalog."
    draft = "The catalog indexes \u672c under bookbinding references."
    res = grade("langleak", draft, brief=brief)
    assert res["passed"] is True
    assert res["leak_count"] == 0

    leaked = grade("langleak", draft + " \u4e2d", brief=brief)
    assert leaked["passed"] is False
    assert leaked["leak_count"] == 1
