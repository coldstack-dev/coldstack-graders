"""Language-Drift Gate (`langleak`, 100% Python stdlib).

NFKC-first Unicode non-Latin script detector covering `L*` (all Unicode letter
categories) and `Nl` (letter numbers such as Runic Golden Number U+16EE) after
NFKC compatibility normalization.

This catches stray non-Latin leaks including CJK, Hiragana, Katakana, Hangul,
Cyrillic, Arabic, Bengali, Devanagari, Thai, Hebrew, Greek, Tamil, Runic
(U+16EE), and NFKC-expanding CJK square symbols (U+337F), while cleanly passing
legitimate Latin text and Latin-folding compatibility characters (accented
Latin like `cafe` with acute e, modifier letter U+02B0, Kelvin sign U+212A,
and Roman numeral U+2163).
"""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path
from typing import Any

from ._corpus import extract_brief_from_row, extract_draft_from_row

KNOWN_NON_LATIN_SCRIPTS: tuple[str, ...] = (
    "CJK",
    "HIRAGANA",
    "KATAKANA",
    "HANGUL",
    "CYRILLIC",
    "ARABIC",
    "DEVANAGARI",
    "THAI",
    "HEBREW",
    "GREEK",
    "BENGALI",
    "TAMIL",
    "RUNIC",
)


def classify_non_latin_script(ch: str) -> str | None:
    """Return the non-Latin script name if `ch` expands via NFKC to non-Latin L*/Nl."""
    if not ch or ord(ch) <= 127:
        return None
    nfkc = unicodedata.normalize("NFKC", ch)
    for c in nfkc:
        if ord(c) <= 127:
            continue
        cat = unicodedata.category(c)
        if not (cat.startswith("L") or cat == "Nl"):
            continue
        name = unicodedata.name(c, "")
        if "LATIN" in name:
            continue
        for script in KNOWN_NON_LATIN_SCRIPTS:
            if script in name:
                return script
        return "OTHER_NON_LATIN"
    return None


def check_langleak(draft: str, brief: str = "") -> list[dict[str, Any]]:
    """Return all non-Latin script leak spans in `draft` that were not present in `brief`."""
    brief_chars = set(brief or "")
    leaks: list[dict[str, Any]] = []
    for idx, ch in enumerate(draft or ""):
        if ch in brief_chars:
            continue
        script = classify_non_latin_script(ch)
        if script is not None:
            leaks.append(
                {
                    "index": idx,
                    "char": ch,
                    "codepoint": f"U+{ord(ch):04X}",
                    "script": script,
                }
            )
    return leaks


def evaluate_langleak(*, draft: str, brief: str = "") -> dict[str, Any]:
    """Grade a single draft for unexpected non-Latin script drift."""
    spans = check_langleak(draft=draft, brief=brief)
    passed = len(spans) == 0
    scripts_found = sorted({sp["script"] for sp in spans})
    return {
        "grader": "langleak",
        "passed": passed,
        "all_pass": passed,
        "score": 1.0 if passed else 0.0,
        "gates": {"langleak_ok": passed},
        "langleak_ok": passed,
        "leak_count": len(spans),
        "scripts_found": scripts_found,
        "langleak_spans": spans,
    }


def evaluate_langleak_file(drafts_path: Path) -> dict[str, Any]:
    """Evaluate a JSONL file of drafts for non-Latin script drift."""
    if not drafts_path.is_file():
        raise FileNotFoundError(f"Drafts file not found: {drafts_path}")

    rows = [
        json.loads(line)
        for line in drafts_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    items: list[dict[str, Any]] = []
    for idx, row in enumerate(rows):
        res = evaluate_langleak(
            draft=extract_draft_from_row(row),
            brief=extract_brief_from_row(row),
        )
        items.append({"id": row.get("id", f"item_{idx}"), **res})

    n = max(1, len(items))
    leaked = sum(1 for it in items if not it["passed"])
    summary = {
        "grader": "langleak",
        "n": len(items),
        "all_pass_count": len(items) - leaked,
        "all_pass_pct": round(100.0 * (len(items) - leaked) / n, 1),
        "langleak_rate_pct": round(100.0 * leaked / n, 2),
        "langleak_leaked_examples": leaked,
        "langleak_total_examples": len(items),
    }
    return {"summary": summary, "items": items}
