"""Agency Email & Social Marketing Rubric (`agency_marketing`).

Unifies ColdStack's Law-2-approved agency email (`evaluate_email`) and agency
social captions (`evaluate_social`) 8-gate evaluators behind a single interface
with automatic channel detection (`email` vs `social`) or explicit override.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ._corpus import (
    extract_brief_from_row,
    extract_draft_from_row,
    load_train_ngrams,
)
from ._vendored_email import FORMAT_WORD_BANDS, evaluate_email, evaluate_email_file
from ._vendored_social import (
    PLATFORM_BANDS,
    PLATFORMS,
    VOICES,
    evaluate_social,
    evaluate_social_file,
)

__all__ = [
    "FORMAT_WORD_BANDS",
    "PLATFORMS",
    "PLATFORM_BANDS",
    "VOICES",
    "detect_marketing_channel",
    "evaluate_email",
    "evaluate_email_file",
    "evaluate_marketing",
    "evaluate_marketing_file",
    "evaluate_social",
    "evaluate_social_file",
]

_EMAIL_BRIEF_RE = re.compile(
    r"(?im)^\s*format\s*:\s*(welcome|nurture|announcement|re_engagement)\b"
)
_SOCIAL_BRIEF_RE = re.compile(
    r"(?im)^\s*platform\s*:\s*(linkedin|x|twitter|instagram|facebook)\b"
)


def detect_marketing_channel(
    *,
    brief: str = "",
    draft: str = "",
    channel: str | None = None,
    platform: str | None = None,
    email_format: str | None = None,
) -> str:
    """Resolve marketing channel to `'email'` or `'social'`."""
    if channel is not None:
        norm = channel.strip().casefold()
        if norm in ("email", "newsletter", "agency_email"):
            return "email"
        if norm in ("social", "caption", "captions", "agency_social"):
            return "social"
        if norm != "auto":
            raise ValueError(f"Unsupported marketing channel: {channel!r}")

    if platform and platform.strip().casefold() in (*PLATFORMS, "twitter"):
        return "social"
    if email_format and email_format.strip().casefold() in FORMAT_WORD_BANDS:
        return "email"
    if _SOCIAL_BRIEF_RE.search(brief or ""):
        return "social"
    if _EMAIL_BRIEF_RE.search(brief or ""):
        return "email"
    if (draft or "").lstrip().startswith("Subject:"):
        return "email"
    return "social"


def evaluate_marketing(
    *,
    brief: str,
    draft: str,
    channel: str | None = None,
    email_format: str | None = None,
    platform: str | None = None,
    voice: str | None = None,
    required_cta: str | None = None,
    train_ngrams: set[tuple[str, ...]] | None = None,
    min_rhythm_cv: float = 0.25,
) -> dict[str, Any]:
    """Evaluate a marketing draft (email newsletter or social caption)."""
    resolved = detect_marketing_channel(
        brief=brief,
        draft=draft,
        channel=channel,
        platform=platform,
        email_format=email_format,
    )
    if resolved == "email":
        res = evaluate_email(
            brief=brief,
            draft=draft,
            email_format=email_format,
            required_cta=required_cta,
            train_ngrams=train_ngrams,
            min_rhythm_cv=min_rhythm_cv,
        )
    else:
        res = evaluate_social(
            brief=brief,
            draft=draft,
            platform=platform,
            voice=voice,
            required_cta=required_cta,
            train_ngrams=train_ngrams,
            min_rhythm_cv=min_rhythm_cv,
        )
    return {**res, "grader": "agency_marketing"}


def evaluate_marketing_file(
    drafts_path: Path,
    *,
    channel: str | None = None,
    train_corpus_path: Path | None = None,
    min_rhythm_cv: float = 0.25,
) -> dict[str, Any]:
    """Evaluate a JSONL file containing email drafts, social captions, or a mix."""
    train_ngrams = (
        load_train_ngrams(train_corpus_path, fields=("target", "chosen", "draft"), n=8)
        if train_corpus_path is not None
        else None
    )
    if not drafts_path.is_file():
        raise FileNotFoundError(f"Drafts file not found: {drafts_path}")

    rows = [
        json.loads(line)
        for line in drafts_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    items: list[dict[str, Any]] = []
    for idx, row in enumerate(rows):
        res = evaluate_marketing(
            brief=extract_brief_from_row(row),
            draft=extract_draft_from_row(row),
            channel=row.get("channel", channel),
            email_format=row.get("format"),
            platform=row.get("platform"),
            voice=row.get("voice"),
            required_cta=row.get("required_cta"),
            train_ngrams=train_ngrams,
            min_rhythm_cv=min_rhythm_cv,
        )
        items.append({"id": row.get("id", f"item_{idx}"), **res})

    n = max(1, len(items))
    email_items = [it for it in items if it["channel"] == "email"]
    social_items = [it for it in items if it["channel"] == "social"]
    summary: dict[str, Any] = {
        "grader": "agency_marketing",
        "n": len(items),
        "all_pass_count": sum(1 for it in items if it["passed"]),
        "all_pass_pct": round(100.0 * sum(1 for it in items if it["passed"]) / n, 1),
        "email_count": len(email_items),
        "social_count": len(social_items),
        "total_copied_8grams": sum(it["copied_8grams"] for it in items),
    }
    if email_items:
        summary["email_pass_pct"] = round(
            100.0 * sum(1 for it in email_items if it["passed"]) / len(email_items), 1
        )
    if social_items:
        summary["social_pass_pct"] = round(
            100.0 * sum(1 for it in social_items if it["passed"]) / len(social_items), 1
        )
    return {"summary": summary, "items": items}
