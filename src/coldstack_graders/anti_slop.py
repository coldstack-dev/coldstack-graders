"""Anti-Slop & Voice-Fidelity 9-Gate Scorer (`anti_slop`, 100% Python stdlib).

Packaged from ColdStack's `eval_anti_slop_v2.py` with Law-2 fail-closed
training-corpus validation and secondary-field indexing:
  Gate 1 - Exact numeric token preservation (rewrite mode)
  Gate 2 - Zero invented numeric tokens (rewrite mode)
  Gate 3 - Zero em-dashes (U+2014 or '--')
  Gate 4 - Zero AI slop words, Slop Index tells, or antithesis crutches
  Gate 5 - Zero chat preamble or markdown code fences
  Gate 6 - Conciseness word ratio / register band + zero copied 8-grams
  Gate 7 - 100% inline-code backtick span lock (rewrite mode)
  Gate 8 - 100% quantitative / scope qualifier lock (rewrite mode)
  Gate 9 - Zero spaced en-dashes, zero formulaic AI openers/closers,
           and natural sentence-length variance (CV >= 0.28 on >= 4 sentences)
"""

from __future__ import annotations

import json
import re
import statistics as st
from pathlib import Path
from typing import Any

from ._corpus import (
    count_copied_ngrams,
    extract_brief_from_row,
    extract_draft_from_row,
    load_train_ngrams,
    norm_words,
)

NUM_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9.])(?:-\$|\$-|-|\$)?\d+(?:,\d{3})*(?:\.\d+)?%?")
URL_OR_DOI_RE = re.compile(r"https?://\S+|10\.\d{4,9}/\S+")
EM_DASH_RE = re.compile(r"\u2014|--+")

ANTITHESIS_RE = re.compile(
    r"\bnot\s+(?:just\s+|only\s+|simply\s+|merely\s+)?[^.!?\n]{2,50},\s*(?:it'?s|but\s+rather|but)\b",
    re.IGNORECASE,
)
EXTENDED_ANTITHESIS_RE = re.compile(
    r"(?i)\bnot\s+(?:just\s+|only\s+|simply\s+|merely\s+)?[^.!?\n]{2,55}[,;\u2014]\s*"
    r"(?:it'?s|it\s+is|they'?re|they\s+are|but\s+rather|but)\b"
)
SLOP_RE = re.compile(
    r"\b(?:delve|tapestry|testament|landscape|underscores|pivotal|fostering|beacon|"
    r"game[- ]changer|in conclusion|it'?s worth noting|let'?s dive in)\b",
    re.IGNORECASE,
)
EXTENDED_SLOP_RE = re.compile(
    r"(?i)\b(?:"
    r"delv(?:e|es|ing|ed)|tapestry|testament|underscor(?:e|es|ing|ed)|pivotal|nuanced|multifaceted|landscape|realm|"
    r"embark(?:s|ing)?|foster(?:s|ing)?|leverag(?:e|es|ing)|synergy|seamless(?:ly)?|transformative|game[- ]chang\w*|"
    r"ever[- ]evolving|plays? a (?:crucial|vital|pivotal) role|serves? as a|stands? as a|"
    r"in today'?s (?:fast[- ]paced|digital|modern)|it is important to note|"
    r"it'?s worth noting|at the end of the day|in conclusion|let'?s dive in|"
    r"a double[- ]edged sword|furthermore|moreover|additionally|"
    r"elevat(?:e|es|ing)|streamlin(?:e|es|ing)|robust"
    r")\b"
)
PREAMBLE_RE = re.compile(
    r"(?i)^\s*(?:"
    r"here(?:'s| is) (?:the |a )?(?:rewritten|revised|cleaned|edited|plain|concise|updated)|"
    r"(?:sure|certainly|of course)[!.]|"
    r"(?:sure|certainly|of course),\s+(?:here|i(?:'ve| have| can| will)|below)|"
    r"(?:rewritten|revised|edited|cleaned) (?:version|draft|text)\s*:|"
    r"```"
    r")"
)

BACKTICK_SPAN_RE = re.compile(r"`([^`\n]{1,80})`")

QUALIFIER_RULES: list[tuple[str, re.Pattern[str], re.Pattern[str]]] = [
    (
        "maximum",
        re.compile(r"\bmaximum\b", re.IGNORECASE),
        re.compile(r"\b(?:maximum|max|upper limit|at most)\b", re.IGNORECASE),
    ),
    (
        "minimum",
        re.compile(r"\bminimum\b", re.IGNORECASE),
        re.compile(r"\b(?:minimum|min|at least|lower limit)\b", re.IGNORECASE),
    ),
    (
        "at_least",
        re.compile(r"\bat least\b", re.IGNORECASE),
        re.compile(r"\b(?:at least|minimum of|no fewer than|no less than|\d+\+)\b", re.IGNORECASE),
    ),
    (
        "at_most",
        re.compile(r"\bat most\b", re.IGNORECASE),
        re.compile(r"\b(?:at most|no more than|maximum of|up to)\b", re.IGNORECASE),
    ),
    (
        "up_to",
        re.compile(
            r"\bup to\b(?=\s+(?:about\s+|around\s+|roughly\s+)?(?:\$|\d|a\s+|one|two|three|four|five|six|seven|eight|nine|ten))",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:up to|as much as|as many as|at most|no more than|maximum of)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "early_stages",
        re.compile(r"\bearly\s+stages?\b", re.IGNORECASE),
        re.compile(r"\b(?:early\s+stages?|early|earliest|beginning|initial)\b", re.IGNORECASE),
    ),
    (
        "preliminary",
        re.compile(r"\bpreliminary\b", re.IGNORECASE),
        re.compile(r"\b(?:preliminary|initial|provisional)\b", re.IGNORECASE),
    ),
    (
        "all_time",
        re.compile(r"\ball[- ]time\b", re.IGNORECASE),
        re.compile(r"\b(?:all[- ]time|record|highest ever|lowest ever|ever recorded)\b", re.IGNORECASE),
    ),
    (
        "only_numeric",
        re.compile(r"\bonly\s+(?:about\s+|around\s+|roughly\s+)?(?:\$|\d)", re.IGNORECASE),
        re.compile(r"\b(?:only|just|merely|solely)\b", re.IGNORECASE),
    ),
]

SPACED_EN_DASH_RE = re.compile(r"(?:\s\u2013\s|^\u2013\s|\s\u2013$)")
FORMULAIC_OPENER_CLOSER_RE = re.compile(
    r"(?im)(?:"
    r"i\s+hope\s+this\s+(?:email\s+|message\s+|note\s+)?finds\s+you\s+well|"
    r"hope\s+(?:this|the)\s+(?:email|message)\s+finds\s+you|"
    r"hope\s+you(?:'re|\s+are)\s+doing\s+well|"
    r"please\s+let\s+me\s+know\s+if\s+you\s+have\s+any\s+questions|"
    r"don'?t\s+hesitate\s+to\s+(?:reach\s+out|contact|ask|let\s+me\s+know)|"
    r"here'?s\s+the\s+thing\s*:|"
    r"let'?s\s+dive\s+in|"
    r"unpopular\s+opinion\s*:|"
    r"hot\s+take\s*:|"
    r"\b(?:best\s+regards|kind\s+regards|warm\s+regards|sincerely)\s*,|"
    r"(?:^|\n)\s*best\s*,\s*(?:$|\n)"
    r")"
)

DIRECT_TELLS_RE: dict[str, re.Pattern[str]] = {
    "finds_you_well": re.compile(r"hope (?:this|the) (?:email|message) finds you", re.IGNORECASE),
    "reach_out": re.compile(r"\b(?:reach(?:ing)? out|reached out)\b", re.IGNORECASE),
    "circle_back": re.compile(r"\b(?:circl(?:e|ing) back|touch base|following up on my)\b", re.IGNORECASE),
    "not_just_but": re.compile(
        r"\bnot just [^.,;]{1,40},? but\b|\bit'?s not (?:just )?about [^.,;]{1,40}[,;] it'?s\b",
        re.IGNORECASE,
    ),
    "delve": re.compile(r"\bdelv(?:e|ing|ed)\b", re.IGNORECASE),
    "tapestry_testament": re.compile(r"\b(?:tapestry|testament to|underscore(?:s|d)?|pivotal)\b", re.IGNORECASE),
    "thrilled_excited": re.compile(r"\b(?:thrilled|excited|delighted) to (?:announce|share)\b", re.IGNORECASE),
    "elevate_seamless": re.compile(
        r"\b(?:elevate|seamless|streamline|leverage|robust|game[- ]chang)\w*\b",
        re.IGNORECASE,
    ),
    "dont_hesitate": re.compile(r"don'?t hesitate", re.IGNORECASE),
    "let_that_sink": re.compile(r"\b(?:let that sink in|read that again|agree\?)\b", re.IGNORECASE),
    "signoff": re.compile(r"\b(?:best regards|kind regards|warm regards|sincerely|best,)\b", re.IGNORECASE),
    "greeting": re.compile(r"^\s*(?:hi|hello|hey|dear)\b[^\n]{0,30}[,!]", re.IGNORECASE | re.MULTILINE),
    "em_dash": re.compile(r"\u2014"),
    "rule_of_three": re.compile(r"\b\w+ing\b,\s+\b\w+ing\b,?\s+and\s+\b\w+ing\b", re.IGNORECASE),
    "as_an_ai": re.compile(r"\bas an ai\b", re.IGNORECASE),
    "apology": re.compile(r"\b(?:i apologize|sorry for|apologies for|my apologies)\b", re.IGNORECASE),
}

REGISTER_WORD_BANDS: dict[str, tuple[int, int]] = {
    "email": (28, 125),
    "slack": (8, 52),
    "social": (12, 110),
    "essay": (90, 510),
}


def extract_fact_tokens(text: str) -> list[str]:
    """Extract numeric tokens outside URLs and DOIs."""
    cleaned = URL_OR_DOI_RE.sub(" ", text or "")
    seen: dict[str, None] = {}
    for match in NUM_TOKEN_RE.findall(cleaned):
        seen.setdefault(match, None)
    return list(seen.keys())


def extract_backtick_spans(text: str) -> list[str]:
    """Extract deduplicated inline-code backtick spans."""
    seen: dict[str, None] = {}
    for m in BACKTICK_SPAN_RE.finditer(text or ""):
        inner = m.group(1).strip()
        if inner:
            seen.setdefault(f"`{m.group(1)}`", None)
    return list(seen.keys())


def check_qualifiers(source_input: str, draft: str) -> list[str]:
    """Return names of quantitative/scope qualifiers present in source but dropped in draft."""
    missing: list[str] = []
    for name, src_re, dst_re in QUALIFIER_RULES:
        if src_re.search(source_input or "") and not dst_re.search(draft or ""):
            missing.append(name)
    return missing


def split_sentences(text: str) -> list[str]:
    """Split prose into sentences while preserving standard abbreviations."""
    cleaned = re.sub(
        r"\b(?:Mr|Mrs|Ms|Dr|Prof|Jr|Sr|vs|etc|e\.g|i\.e|U\.S|U\.K)\.",
        lambda m: m.group(0).replace(".", "_DOT_"),
        (text or "").strip(),
    )
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n{2,}", cleaned) if s.strip()]
    return [p.replace("_DOT_", ".") for p in parts if len(norm_words(p)) >= 1]


def sentence_length_cv(text: str) -> tuple[int, float | None]:
    """Return `(sentence_count, population_cv)` for sentence word lengths."""
    sents = split_sentences(text)
    lens = [len(norm_words(s)) for s in sents if len(norm_words(s)) >= 2]
    if len(lens) < 2:
        return len(lens), None
    mean_len = st.mean(lens)
    if mean_len <= 0:
        return len(lens), 0.0
    return len(lens), round(st.pstdev(lens) / mean_len, 3)


def paragraph_variance(text: str) -> float | None:
    """Return population standard deviation of paragraph word counts."""
    paras = [p for p in (text or "").split("\n\n") if p.strip()]
    lens = [len(re.findall(r"\b[\w']+\b", p)) for p in paras]
    if len(lens) < 2:
        return None
    return round(st.pstdev(lens), 2)


def direct_tells_hits(text: str) -> dict[str, int]:
    """Count Slop Index mechanical tells in direct-writing drafts."""
    return {
        k: len(rx.findall(text or ""))
        for k, rx in DIRECT_TELLS_RE.items()
        if rx.search(text or "")
    }


def evaluate_anti_slop(
    *,
    sloppy_input: str = "",
    draft: str,
    train_ngrams: set[tuple[str, ...]] | None = None,
    mode: str = "rewrite",
    register: str | None = None,
    min_rhythm_cv: float = 0.28,
) -> dict[str, Any]:
    """Evaluate a rewrite or direct-writing draft across all 9 anti-slop gates."""
    words_out = norm_words(draft)
    out_words = len((draft or "").split())

    # Gates 1 & 2: Numbers (rewrite mode)
    if mode == "rewrite":
        src_nums = set(extract_fact_tokens(sloppy_input))
        out_nums = set(extract_fact_tokens(draft))
        missing_nums = sorted(src_nums - out_nums)
        invented_nums = sorted(out_nums - src_nums)
        exact_nums_ok = len(missing_nums) == 0
        zero_invented_nums = len(invented_nums) == 0
    else:
        missing_nums = []
        invented_nums = []
        exact_nums_ok = True
        zero_invented_nums = True

    # Gate 3: Zero em-dashes
    em_count = len(EM_DASH_RE.findall(draft or ""))
    zero_em_ok = em_count == 0

    # Gate 4: Zero slop & antithesis
    slop_hits = max(len(SLOP_RE.findall(draft or "")), len(EXTENDED_SLOP_RE.findall(draft or "")))
    anti_hits = max(
        len(ANTITHESIS_RE.findall(draft or "")),
        len(EXTENDED_ANTITHESIS_RE.findall(draft or "")),
    )
    zero_slop_ok = (slop_hits == 0) and (anti_hits == 0)

    # Gate 5: No preamble / fences
    no_preamble = not bool(PREAMBLE_RE.search(draft or "")) and "```" not in (draft or "")

    # Gate 6: Concise + zero 8-gram copy
    copied_8g = count_copied_ngrams(draft or "", train_ngrams, n=8)
    zero_8g = copied_8g == 0

    in_words = max(1, len((sloppy_input or "").split()))
    len_ratio = round(out_words / in_words, 3)
    if mode == "rewrite":
        src_set = set(norm_words(sloppy_input))
        out_set = set(words_out)
        jaccard = round(len(src_set & out_set) / max(1, len(src_set | out_set)), 3)
        min_out_w = 18 if register in ("slack", "social") else 35
        concise_ok = (0.35 <= len_ratio <= 0.92) and (jaccard < 0.78) and (out_words >= min_out_w)
    else:
        jaccard = 0.0
        lo, hi = REGISTER_WORD_BANDS.get(register or "", (8, 300))
        concise_ok = lo <= out_words <= hi
    gate6_ok = concise_ok and zero_8g

    # Gate 7: Inline-code backtick lock
    if mode == "rewrite":
        src_bt = extract_backtick_spans(sloppy_input)
        missing_bt = [span for span in src_bt if span not in (draft or "")]
        backtick_lock_ok = len(missing_bt) == 0
    else:
        src_bt = []
        missing_bt = []
        backtick_lock_ok = True

    # Gate 8: Quantitative / scope qualifier lock
    if mode == "rewrite":
        missing_qualifiers = check_qualifiers(sloppy_input, draft)
        qualifier_lock_ok = len(missing_qualifiers) == 0
    else:
        missing_qualifiers = []
        qualifier_lock_ok = True

    # Gate 9: Zero spaced en-dashes, zero formulaic openers/closers, natural rhythm
    en_dash_count = len(SPACED_EN_DASH_RE.findall(draft or ""))
    formulaic_hits = len(FORMULAIC_OPENER_CLOSER_RE.findall(draft or ""))
    n_sents, rhythm_cv = sentence_length_cv(draft or "")
    rhythm_ok = (
        True
        if n_sents < 4
        else (rhythm_cv is not None and rhythm_cv >= min_rhythm_cv)
    )
    gate9_ok = (en_dash_count == 0) and (formulaic_hits == 0) and rhythm_ok

    d_tells = direct_tells_hits(draft or "")
    para_var = paragraph_variance(draft or "")

    gates = {
        "gate1_exact_nums_ok": exact_nums_ok,
        "gate2_zero_invented_nums_ok": zero_invented_nums,
        "gate3_zero_em_dashes_ok": zero_em_ok,
        "gate4_zero_slop_antithesis_ok": zero_slop_ok,
        "gate5_no_preamble_ok": no_preamble,
        "gate6_concise_and_zero_copy_ok": gate6_ok,
        "gate7_backtick_lock_ok": backtick_lock_ok,
        "gate8_qualifier_lock_ok": qualifier_lock_ok,
        "gate9_rhythm_and_style_ok": gate9_ok,
    }
    v1_all_pass = (
        exact_nums_ok
        and zero_invented_nums
        and zero_em_ok
        and zero_slop_ok
        and no_preamble
        and gate6_ok
    )
    v2_all_pass = all(gates.values())
    score = round(sum(1 for ok in gates.values() if ok) / len(gates), 4)

    return {
        "grader": "anti_slop",
        "passed": v2_all_pass,
        "all_pass": v2_all_pass,
        "score": score,
        "gates": gates,
        "v1_all_pass": v1_all_pass,
        "v2_all_pass": v2_all_pass,
        "exact_nums_ok": exact_nums_ok,
        "zero_invented_nums": zero_invented_nums,
        "missing_nums": missing_nums,
        "invented_nums": invented_nums,
        "em_count": em_count,
        "slop_hits": slop_hits,
        "antithesis_hits": anti_hits,
        "no_preamble": no_preamble,
        "len_ratio": len_ratio,
        "concise_ok": concise_ok,
        "input_jaccard": jaccard,
        "copied_8grams": copied_8g,
        "backtick_total": len(src_bt),
        "missing_backticks": missing_bt,
        "backtick_lock_ok": backtick_lock_ok,
        "missing_qualifiers": missing_qualifiers,
        "qualifier_lock_ok": qualifier_lock_ok,
        "spaced_en_dash_count": en_dash_count,
        "formulaic_opener_closer_hits": formulaic_hits,
        "n_sentences": n_sents,
        "rhythm_cv": rhythm_cv,
        "rhythm_ok": rhythm_ok,
        "gate9_ok": gate9_ok,
        "para_variance": para_var,
        "direct_tells": d_tells,
        "out_words": out_words,
        "in_words": in_words,
    }


def evaluate_anti_slop_file(
    drafts_path: Path,
    *,
    train_corpus_path: Path | None = None,
    mode: str = "rewrite",
    min_rhythm_cv: float = 0.28,
) -> dict[str, Any]:
    """Evaluate a JSONL file of prose drafts across all 9 anti-slop gates."""
    train_ngrams = (
        load_train_ngrams(
            train_corpus_path,
            fields=("human_text", "target", "chosen", "draft"),
            n=8,
        )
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
        row_mode = str(row.get("mode", mode))
        res = evaluate_anti_slop(
            sloppy_input=extract_brief_from_row(row),
            draft=extract_draft_from_row(row),
            train_ngrams=train_ngrams,
            mode=row_mode,
            register=row.get("register"),
            min_rhythm_cv=min_rhythm_cv,
        )
        items.append({"id": row.get("id", f"item_{idx}"), **res})

    n = max(1, len(items))
    tot_words = max(1, sum(it["out_words"] for it in items))
    cvs = [it["rhythm_cv"] for it in items if it["rhythm_cv"] is not None]
    bt_items = [it for it in items if it["backtick_total"] > 0]
    summary = {
        "grader": "anti_slop",
        "n": len(items),
        "all_pass_count": sum(1 for it in items if it["v2_all_pass"]),
        "all_pass_pct": round(100.0 * sum(1 for it in items if it["v2_all_pass"]) / n, 1),
        "v1_all_pass_count": sum(1 for it in items if it["v1_all_pass"]),
        "v1_all_pass_pct": round(100.0 * sum(1 for it in items if it["v1_all_pass"]) / n, 1),
        "v2_all_pass_count": sum(1 for it in items if it["v2_all_pass"]),
        "v2_all_pass_pct": round(100.0 * sum(1 for it in items if it["v2_all_pass"]) / n, 1),
        "exact_nums_pct": round(100.0 * sum(1 for it in items if it["exact_nums_ok"]) / n, 1),
        "zero_invented_pct": round(
            100.0 * sum(1 for it in items if it["zero_invented_nums"]) / n, 1
        ),
        "zero_em_pct": round(100.0 * sum(1 for it in items if it["em_count"] == 0) / n, 1),
        "em_per_1k": round(1000.0 * sum(it["em_count"] for it in items) / tot_words, 2),
        "zero_slop_pct": round(100.0 * sum(1 for it in items if it["slop_hits"] == 0) / n, 1),
        "zero_antithesis_pct": round(
            100.0 * sum(1 for it in items if it["antithesis_hits"] == 0) / n, 1
        ),
        "no_preamble_pct": round(100.0 * sum(1 for it in items if it["no_preamble"]) / n, 1),
        "concise_ok_pct": round(100.0 * sum(1 for it in items if it["concise_ok"]) / n, 1),
        "zero_copied_8g_pct": round(
            100.0 * sum(1 for it in items if it["copied_8grams"] == 0) / n, 1
        ),
        "backtick_lock_pct": round(
            100.0 * sum(1 for it in items if it["backtick_lock_ok"]) / n, 1
        ),
        "backtick_items_pass": f"{sum(1 for it in bt_items if it['backtick_lock_ok'])}/{len(bt_items)}",
        "qualifier_lock_pct": round(
            100.0 * sum(1 for it in items if it["qualifier_lock_ok"]) / n, 1
        ),
        "zero_spaced_en_dash_pct": round(
            100.0 * sum(1 for it in items if it["spaced_en_dash_count"] == 0) / n, 1
        ),
        "zero_formulaic_pct": round(
            100.0 * sum(1 for it in items if it["formulaic_opener_closer_hits"] == 0) / n, 1
        ),
        "rhythm_ok_pct": round(100.0 * sum(1 for it in items if it["rhythm_ok"]) / n, 1),
        "gate9_ok_pct": round(100.0 * sum(1 for it in items if it["gate9_ok"]) / n, 1),
        "avg_rhythm_cv": round(st.mean(cvs), 3) if cvs else None,
        "avg_len_ratio": round(sum(it["len_ratio"] for it in items) / n, 3),
        "avg_jaccard": round(sum(it["input_jaccard"] for it in items) / n, 3),
    }
    return {"summary": summary, "items": items}
