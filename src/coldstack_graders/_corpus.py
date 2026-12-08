"""Fail-closed training-corpus n-gram loader for 8-gram copy detection.

Strictly validates every present candidate field on every JSONL row so that
missing files, empty files, wrong-schema rows, non-string fields, blank
fields, or malformed secondary fields fail closed with FileNotFoundError,
TypeError, or ValueError. Every valid present field is indexed into the
returned n-gram set so secondary fields (for example `chosen` alongside
`target`) are both validated and checked against candidate drafts.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

DEFAULT_CORPUS_FIELDS: tuple[str, ...] = ("target", "chosen", "draft", "human_text")


def norm_words(text: str) -> list[str]:
    """Normalize text to lowercase alphanumeric/apostrophe word tokens."""
    return re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)?", (text or "").casefold())


def build_ngram_index(texts: list[str], n: int = 8) -> set[tuple[str, ...]]:
    """Build a set of normalized word n-grams across all input strings."""
    idx: set[tuple[str, ...]] = set()
    for text in texts:
        words = norm_words(text)
        for i in range(max(0, len(words) - n + 1)):
            idx.add(tuple(words[i : i + n]))
    return idx


def count_copied_ngrams(
    text: str,
    train_ngrams: set[tuple[str, ...]] | None,
    n: int = 8,
) -> int:
    """Count how many n-grams in `text` appear in `train_ngrams`."""
    if not train_ngrams:
        return 0
    words = norm_words(text)
    if len(words) < n:
        return 0
    return sum(
        1 for i in range(len(words) - n + 1) if tuple(words[i : i + n]) in train_ngrams
    )


def load_train_ngrams(
    train_corpus_path: Path,
    *,
    fields: tuple[str, ...] = DEFAULT_CORPUS_FIELDS,
    n: int = 8,
) -> set[tuple[str, ...]]:
    """Load and strictly validate a JSONL training corpus, returning its n-gram set."""
    if not train_corpus_path.is_file():
        raise FileNotFoundError(f"Training corpus not found: {train_corpus_path}")

    train_texts: list[str] = []
    for idx, line in enumerate(
        train_corpus_path.read_text(encoding="utf-8").splitlines(), 1
    ):
        if not line.strip():
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise TypeError(
                f"Training corpus row {idx} must be JSON object: {train_corpus_path}"
            )
        present_texts: list[str] = []
        for key in fields:
            if key in obj:
                raw_txt = obj[key]
                if not isinstance(raw_txt, str):
                    raise TypeError(
                        f"Training corpus row {idx} field {key!r} must be a string, "
                        f"got {type(raw_txt).__name__}: {train_corpus_path}"
                    )
                if not raw_txt.strip():
                    raise ValueError(
                        f"Training corpus row {idx} field {key!r} has blank text: {train_corpus_path}"
                    )
                present_texts.append(raw_txt)
        if not present_texts:
            joined = "/".join(fields)
            raise ValueError(
                f"Training corpus row {idx} missing {joined} field: {train_corpus_path}"
            )
        train_texts.extend(present_texts)

    if not train_texts:
        joined = "/".join(fields)
        raise ValueError(
            f"Training corpus contains 0 valid {joined} texts: {train_corpus_path}"
        )

    ngrams = build_ngram_index(train_texts, n=n)
    if not ngrams:
        raise ValueError(
            f"Training corpus produced 0 {n}-grams: {train_corpus_path}"
        )
    return ngrams


def extract_brief_from_row(row: dict[str, Any]) -> str:
    """Extract source brief/prompt text from standard JSONL row schemas."""
    for key in ("brief", "input", "sloppy_input", "prompt", "source"):
        val = row.get(key)
        if isinstance(val, str) and val.strip():
            return val
    msgs = row.get("messages")
    if isinstance(msgs, list):
        for msg in reversed(msgs):
            if isinstance(msg, dict) and msg.get("role") == "user":
                return str(msg.get("content", ""))
    return ""


def extract_draft_from_row(row: dict[str, Any]) -> str:
    """Extract candidate draft text from standard JSONL row schemas."""
    for key in ("draft", "raw_output", "completion", "output", "response", "target", "chosen"):
        val = row.get(key)
        if isinstance(val, str):
            return val
    return ""
