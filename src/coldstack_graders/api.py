"""Unified Python API for ColdStack deterministic graders."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ._vendored_email import evaluate_email, evaluate_email_file
from ._vendored_social import evaluate_social, evaluate_social_file
from .agency_marketing import evaluate_marketing, evaluate_marketing_file
from .anti_slop import evaluate_anti_slop, evaluate_anti_slop_file
from .fact_lock import evaluate_fact_lock, evaluate_fact_lock_file
from .langleak import evaluate_langleak, evaluate_langleak_file
from .web_design_taste import evaluate_web_design_taste, evaluate_web_design_taste_file

FLAGSHIP_GRADERS: tuple[str, ...] = (
    "fact_lock",
    "langleak",
    "agency_marketing",
    "anti_slop",
    "web_design_taste",
)

GRADERS: dict[str, dict[str, Any]] = {
    "fact_lock": {
        "title": "Fact-Lock Verifier",
        "requires_train_corpus": False,
        "summary": (
            "Verbatim numeric, date, Unicode-bounded promo code, RFC-3986 host-case-folded "
            "URL, handle, and email verification with zero invented figures."
        ),
    },
    "langleak": {
        "title": "Language-Drift Gate",
        "requires_train_corpus": False,
        "summary": (
            "NFKC-first L* and Nl Unicode non-Latin script detector catching stray CJK, "
            "Cyrillic, Arabic, Bengali, Devanagari, Runic, and CJK square symbols."
        ),
    },
    "agency_marketing": {
        "title": "Agency Email & Social Marketing Rubric",
        "requires_train_corpus": True,
        "summary": (
            "Unified 8-gate agency email newsletter and social caption rubric with "
            "fact-lock, anti-slop, CTA, rhythm, 8-gram copy, and langleak checks."
        ),
    },
    "agency_email": {
        "title": "Agency Email & Newsletter Rubric",
        "requires_train_corpus": True,
        "summary": "8-gate agency email and newsletter evaluator plus langleak gate.",
    },
    "agency_social": {
        "title": "Agency Social Captions Rubric",
        "requires_train_corpus": True,
        "summary": "8-gate agency social caption evaluator across LinkedIn, X, Instagram, and Facebook.",
    },
    "anti_slop": {
        "title": "Anti-Slop & Voice-Fidelity Scorer",
        "requires_train_corpus": True,
        "summary": (
            "9-gate plain-English prose and rewrite evaluator with backtick lock, "
            "qualifier lock, natural sentence rhythm, and zero AI slop."
        ),
    },
    "web_design_taste": {
        "title": "Web Design Taste Judge",
        "requires_train_corpus": False,
        "summary": (
            "8-Smell HTML/CSS/copy linter combined with static WCAG contrast, "
            "focus-visible, reduced-motion, and optional Playwright browser checks."
        ),
    },
}

_ALIASES: dict[str, str] = {
    "fact-lock": "fact_lock",
    "factlock": "fact_lock",
    "lang-leak": "langleak",
    "lang_leak": "langleak",
    "agency-marketing": "agency_marketing",
    "agency-email": "agency_email",
    "email": "agency_email",
    "agency-social": "agency_social",
    "social": "agency_social",
    "anti-slop": "anti_slop",
    "antislop": "anti_slop",
    "web-design-taste": "web_design_taste",
    "ui-taste": "web_design_taste",
    "ui_taste": "web_design_taste",
}


def resolve_grader_name(name: str) -> str:
    """Resolve a canonical grader name or hyphenated alias."""
    raw = (name or "").strip().casefold()
    canonical = _ALIASES.get(raw, raw)
    if canonical not in GRADERS:
        valid = ", ".join(sorted(GRADERS))
        raise ValueError(f"Unknown grader {name!r}. Available graders: {valid}")
    return canonical


def list_graders(*, include_subgraders: bool = True) -> list[str]:
    """Return available grader names."""
    if include_subgraders:
        return list(GRADERS.keys())
    return list(FLAGSHIP_GRADERS)


def grade(
    grader: str,
    draft: str,
    *,
    brief: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    """Grade a single candidate draft using any registered ColdStack grader."""
    canonical = resolve_grader_name(grader)

    if canonical == "fact_lock":
        return evaluate_fact_lock(brief=brief, draft=draft, **kwargs)
    if canonical == "langleak":
        return evaluate_langleak(draft=draft, brief=brief)
    if canonical == "agency_marketing":
        return evaluate_marketing(brief=brief, draft=draft, **kwargs)
    if canonical == "agency_email":
        return evaluate_email(brief=brief, draft=draft, **kwargs)
    if canonical == "agency_social":
        return evaluate_social(brief=brief, draft=draft, **kwargs)
    if canonical == "anti_slop":
        sloppy_input = kwargs.pop("sloppy_input", brief)
        return evaluate_anti_slop(sloppy_input=sloppy_input, draft=draft, **kwargs)
    if canonical == "web_design_taste":
        return evaluate_web_design_taste(draft=draft, **kwargs)

    raise ValueError(f"Unsupported grader: {grader!r}")


def grade_file(
    grader: str,
    drafts_path: str | Path,
    *,
    train_corpus_path: str | Path | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Grade a JSONL file of candidate drafts using any registered ColdStack grader."""
    canonical = resolve_grader_name(grader)
    dp = Path(drafts_path)
    tp = Path(train_corpus_path) if train_corpus_path is not None else None

    if canonical == "fact_lock":
        return evaluate_fact_lock_file(dp, **kwargs)
    if canonical == "langleak":
        return evaluate_langleak_file(dp)
    if canonical == "agency_marketing":
        return evaluate_marketing_file(dp, train_corpus_path=tp, **kwargs)
    if canonical == "agency_email":
        return evaluate_email_file(dp, train_corpus_path=tp, **kwargs)
    if canonical == "agency_social":
        return evaluate_social_file(dp, train_corpus_path=tp, **kwargs)
    if canonical == "anti_slop":
        return evaluate_anti_slop_file(dp, train_corpus_path=tp, **kwargs)
    if canonical == "web_design_taste":
        return evaluate_web_design_taste_file(dp, **kwargs)

    raise ValueError(f"Unsupported grader: {grader!r}")
