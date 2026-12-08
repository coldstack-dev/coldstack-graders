"""Agency Social Captions 8-Gate Evaluator (100% Python stdlib).

Packaged and Law-2 hardened from ColdStack's `eval_social_captions.py`:
  Gate 1 - Platform Length & Structure Band (`linkedin`, `x`, `instagram`, `facebook`)
  Gate 2 - Verbatim Fact-Lock on substantive brief lines (numbers, prices, %,
           month+day dates, Unicode-bounded promo codes, handles, emails, RFC-3986 URLs)
  Gate 3 - Zero Em-Dashes (U+2014 / '--') & Zero Spaced En-Dashes
  Gate 4 - Zero AI-Slop, Zero Emoji Slop & Zero Hashtag Spam
  Gate 5 - Clean Call to Action / Next Step (no extra/duplicate URLs, < 3 competing asks)
  Gate 6 - Clean Ready-to-Post Output (zero preamble, wrapper prefixes, fences, placeholders)
  Gate 7 - Natural Human Rhythm & Zero 8-Gram Copy (fail-closed corpus validation & indexing)
  Gate 8 - Target-Language Script Lock (`langleak`, NFKC-first)
"""

from __future__ import annotations

import collections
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
from .fact_lock import (
    EMAIL_ADDR_RE,
    HANDLE_RE,
    URL_RE,
    extract_all_url_occurrences,
    extract_brief_sections,
    extract_emails,
    extract_fact_tokens,
    extract_handles,
    extract_month_days,
    extract_promo_codes,
    extract_urls,
    promo_code_present,
)
from .langleak import check_langleak

PLATFORMS = ("linkedin", "x", "instagram", "facebook")
VOICES = ("warm_healthcare", "technical_b2b", "energetic_coaching", "founder_direct")

PLATFORM_BANDS: dict[str, dict[str, Any]] = {
    "linkedin": {
        "min_words": 85,
        "max_words": 190,
        "max_chars": None,
        "min_paras": 3,
        "max_para_words": 45,
        "max_hook_chars": 140,
        "min_sentences": 3,
        "min_rhythm_cv": 0.25,
    },
    "x": {
        "min_words": 22,
        "max_words": 48,
        "max_chars": 270,
        "min_paras": 1,
        "max_para_words": 48,
        "max_hook_chars": None,
        "min_sentences": 2,
        "min_rhythm_cv": 0.15,
    },
    "instagram": {
        "min_words": 55,
        "max_words": 135,
        "max_chars": None,
        "min_paras": 2,
        "max_para_words": 45,
        "max_hook_chars": None,
        "min_sentences": 3,
        "min_rhythm_cv": 0.25,
    },
    "facebook": {
        "min_words": 65,
        "max_words": 145,
        "max_chars": None,
        "min_paras": 2,
        "max_para_words": 45,
        "max_hook_chars": None,
        "min_sentences": 3,
        "min_rhythm_cv": 0.25,
    },
}

EMOJI_RE = re.compile(
    "["
    "\U0001f300-\U0001faff"
    "\U0001f000-\U0001f2ff"
    "\U00002600-\U000027bf"
    "\U00002300-\U000023ff"
    "\U00002b50"
    "\U00002b55"
    "\U0000203c"
    "\U00002049"
    "]"
)

HASHTAG_RE = re.compile(r"(?<![A-Za-z0-9_])#([A-Za-z][A-Za-z0-9_]*)")
EM_DASH_RE = re.compile(r"\u2014|--+")
SPACED_EN_DASH_RE = re.compile(r"(?:\s\u2013\s|^\u2013\s|\s\u2013$)")

AI_SLOP_RE = re.compile(
    r"(?i)\b(?:"
    r"delv(?:e|es|ing|ed)|tapestry|testament|landscape|game[- ]chang\w*|"
    r"elevat(?:e|es|ing|ed)|seamless(?:ly)?|unlock(?:s|ing|ed)?|unleash(?:es|ing|ed)?|"
    r"supercharg(?:e|es|ing|ed)|revolutioniz(?:e|es|ing|ed)|"
    r"leverag(?:e|es|ing|ed)|nuanced|pivotal|paramount|synerg(?:y|ies)|"
    r"foster(?:s|ing|ed)?|embark(?:s|ing|ed)?|underscor(?:e|es|ing|ed)|"
    r"multifaceted|transformative|ever[- ]evolving|streamlin(?:e|es|ing|ed)|robust|realm"
    r")\b"
)

ANTITHESIS_RE = re.compile(
    r"(?i)(?:"
    r"\bnot\s+(?:just|only|simply|merely)\s+[^.!?\n]{2,55}[,;\u2014:]\s*(?:it'?s|it\s+is|they'?re|they\s+are|but\s+rather|but)\b|"
    r"\bit'?s\s+not\s+about\s+[^.!?\n]{2,45}[,;]\s*it'?s\s+about\b|"
    r"\bmore\s+than\s+just\b"
    r")"
)

SOCIAL_CLICHE_RE = re.compile(
    r"(?i)(?:"
    r"\b(?:i'?m|i\s+am|we'?re|we\s+are)?\s*(?:thrilled|excited|delighted)\s+to\s+(?:announce|share)\b|"
    r"\b(?:i'?m|i\s+am)\s+humbled\b|"
    r"\bhumbled\s+to\s+(?:announce|share)\b|"
    r"\blet(?:'s|\s+us)\s+dive\s+in\b|"
    r"\bhere'?s\s+the\s+thing\s*:?|"
    r"\bhot\s+take\s*:?|"
    r"\bread\s+that\s+again\b|"
    r"\blet\s+that\s+sink\s+in\b|"
    r"\bagree\s*\?|"
    r"\bcomment\s+['\"]?yes['\"]?\b|"
    r"\bdrop\s+a\s+(?:comment|yes|fire|emoji|note\s+below|[\U0001f300-\U0001faff])|"
    r"\bdm\s+me\s+['\"][A-Za-z]{3,16}['\"]|"
    r"\bstop\s+scrolling\b|"
    r"\bdon'?t\s+miss\s+out\b|"
    r"\bact\s+(?:fast|now)\b|"
    r"\blimited\s+time\s+only\b|"
    r"\bcrush\s+your\s+goals\b|"
    r"\bunlock\s+your\s+potential\b|"
    r"\bunpopular\s+opinion\s*:"
    r")"
)

CLICKBAIT_HOOK_RE = re.compile(
    r"(?i)(?:"
    r"\b(?:i'?m|i\s+am|we'?re|we\s+are)\s+(?:thrilled|humbled|excited|delighted|honored)\s+to\s+(?:announce|share)\b|"
    r"\bagree\s*\?|"
    r"\bstop\s+scrolling\b|"
    r"\bhot\s+take\s*:|"
    r"\bunpopular\s+opinion\s*:|"
    r"\blet\s+that\s+sink\s+in\b|"
    r"\bread\s+that\s+again\b|"
    r"\bcomment\s+['\"]?yes['\"]?\b|"
    r"\bdrop\s+a\b|"
    r"\bhere'?s\s+the\s+thing\b"
    r")"
)

BANNED_HASHTAGS = frozenset(
    {
        "blessed",
        "hustle",
        "growthmindset",
        "fyp",
        "viral",
        "entrepreneur",
        "motivation",
        "grind",
        "grindset",
        "success",
        "mindset",
        "inspo",
        "instagood",
        "love",
        "photooftheday",
        "trending",
        "explorepage",
        "reels",
        "followme",
        "like4like",
        "bossbabe",
        "linkinbio",
        "mondaymotivation",
        "thoughtleadership",
        "networking",
        "business",
        "marketing",
        "workhard",
    }
)

HASHTAG_REQUEST_RE = re.compile(
    r"(?im)(?:"
    r"^\s*hashtags?\s*:\s*(?!none\b|no\b|0\b|off\b|disabled\b)\S|"
    r"\binclude\s+(?:1|2|one|two|up\s+to\s+2|1-2|1\s+or\s+2)\s+[A-Za-z0-9\s-]{0,25}hashtags?\b|"
    r"\boptional\s+(?:1-2\s+)?hashtags?\b|"
    r"\buse\s+(?:1|2|one|two|up\s+to\s+2)\s+[A-Za-z0-9\s-]{0,20}hashtags?\b"
    r")"
)

X_THREAD_RE = re.compile(
    r"(?i)(?:^\s*(?:thread\s*:|1/\d+|1/)\b|\b\d+/\d+\s*$|\n\s*---\s*\n)"
)

PREAMBLE_RE = re.compile(
    r"(?i)^\s*(?:"
    r"here(?:'s| is)\s+(?:your|the|a|an)\s+(?:linkedin|x|twitter|instagram|facebook|social|caption|post|draft|copy)|"
    r"(?:sure|certainly|of course|absolutely)[!.,]|"
    r"below\s+is\s+(?:your|the|a|an)\s+(?:linkedin|x|twitter|instagram|facebook|social|caption|post|draft)|"
    r"```"
    r")"
)

WRAPPER_PREFIX_RE = re.compile(
    r"(?im)^\s*(?:\*{0,2}|#{1,4}\s*)?"
    r"(?:caption|post|tweet|draft|copy|linkedin\s+post|instagram\s+caption|"
    r"facebook\s+post|x\s+post|social\s+post|hook|body|cta)"
    r"\s*(?:\*{0,2})?:\s*"
)

TRAILING_META_RE = re.compile(
    r"(?im)(?:^|\n)\s*(?:"
    r"hope\s+this\s+helps!?|"
    r"let\s+me\s+know\s+if\s+you(?:'d|\s+would)\s+like\s+(?:any\s+)?(?:changes|revisions|edits|tweaks|variations)|"
    r"note\s*:\s*(?:i\s+(?:kept|preserved|included|followed)|this\s+post\s+is)|"
    r"(?:word|character|char)\s+count\s*:\s*\d+"
    r").*$"
)

BRACKET_PLACEHOLDER_RE = re.compile(
    r"(?:\[[A-Za-z][A-Za-z0-9 _/\-]{1,40}\]|\{\{[^}]{1,40}\}\}|<(?:insert|your|brand|link)[^>]{0,30}>)",
    re.IGNORECASE,
)

CTA_ACTION_RE = re.compile(
    r"(?i)\b(?:"
    r"reply(?:\s+with|\s+below|\s+here|\s+directly|\s+to)?|"
    r"book\s+(?:your|a|an|online|now|here|at|directly)|"
    r"schedule\s+(?:your|a|an|online|here|at)|"
    r"reserve\s+(?:your|a|an)|"
    r"claim\s+(?:your|the|a)|"
    r"register\s+(?:at|here|online|for|by)|"
    r"sign\s+up\s+(?:at|here|for)|"
    r"grab\s+(?:your|a|the)|"
    r"pick\s+(?:your|a)\s+(?:time|slot|date|spot|session|class)|"
    r"save\s+your\s+(?:spot|seat)|"
    r"confirm\s+(?:your|by|at|here)|"
    r"download\s+(?:the|your)|"
    r"read\s+(?:the|our)\s+(?:full|guide|report|notes|checklist|breakdown|postmortem|benchmark|changelog)|"
    r"view\s+(?:the|your|our)|"
    r"check\s+(?:out|the|your|our)|"
    r"call\s+(?:us|our|the\s+office|the\s+desk|the\s+clinic|at|\(?[0-9])|"
    r"text\s+(?:us|our|\(?[0-9])|"
    r"stop\s+by|"
    r"swing\s+by|"
    r"visit\s+(?:us|our|the)|"
    r"use\s+code|"
    r"enter\s+code|"
    r"join\s+(?:us|the|our)|"
    r"start\s+(?:your|here|at)|"
    r"send\s+(?:us|me|over|a\s+dm|a\s+message)|"
    r"message\s+(?:us|me|@)|"
    r"dm\s+(?:us|me|@)|"
    r"tag\s+(?:a|your|@)|"
    r"follow\s+(?:@|us|along)|"
    r"ping\s+@|"
    r"apply\s+(?:at|by|here|online|today)|"
    r"order\s+(?:at|online|ahead|by|yours)|"
    r"link\s+in\s+bio|"
    r"tap\s+the\s+link|"
    r"email\s+(?:us|me)\s+at|"
    r"tell\s+us\s+in\s+the\s+comments|"
    r"share\s+(?:your|what|in\s+the\s+comments)|"
    r"comment\s+(?:below|with)"
    r")\b"
)

COMPETING_CTA_SENT_RE = re.compile(
    r"(?i)(?:^|\b)(?:"
    r"book\s+(?:a|your)|schedule\s+(?:a|your)|download\s+(?:our|the|your)|"
    r"subscribe\s+to\s+our|forward\s+this\s+to|"
    r"leave\s+(?:us\s+)?a\s+review|register\s+(?:for|at|now)|"
    r"sign\s+up\s+(?:for|at|now)|claim\s+your|watch\s+(?:our|the)\s+(?:video|webinar|demo)|"
    r"join\s+our\s+(?:community|slack|discord|group|webinar)|refer\s+a\s+friend|"
    r"shop\s+(?:the|our|now)|order\s+(?:online|now|today)|visit\s+our\s+(?:blog|site|store)|"
    r"follow\s+us\s+on\s+(?:instagram|linkedin|facebook|tiktok|youtube|x)"
    r")\b"
)

PHONE_RE = re.compile(r"\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b")


def extract_hashtags(text: str) -> list[str]:
    """Extract hashtag names outside URL fragments."""
    cleaned = URL_RE.sub(" ", text or "")
    return [m.group(1) for m in HASHTAG_RE.finditer(cleaned)]


def _is_pure_hashtag_block(block: str) -> bool:
    tokens = block.strip().split()
    return bool(tokens) and all(t.startswith("#") and len(t) > 1 for t in tokens)


def _strip_pure_hashtag_lines(text: str) -> str:
    kept = [ln for ln in (text or "").splitlines() if not _is_pure_hashtag_block(ln)]
    return "\n".join(kept).strip()


def split_sentences(text: str) -> list[str]:
    """Split social caption prose into sentences while ignoring pure hashtag lines."""
    prose = _strip_pure_hashtag_lines(text)
    cleaned = re.sub(
        r"\b(?:Mr|Mrs|Ms|Dr|Prof|Jr|Sr|St|Ave|Blvd|Rd|Ste|vs|etc|e\.g|i\.e|U\.S|U\.K|"
        r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.",
        lambda m: m.group(0).replace(".", "_DOT_"),
        prose,
    )
    cleaned = re.sub(r"([A-Za-z0-9])\.([A-Za-z0-9])", r"\1_DOT_\2", cleaned)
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


def _has_clean_ending(draft: str) -> bool:
    stripped = (draft or "").strip()
    if not stripped:
        return False
    if stripped[-1] in ".!?\"')":
        return True
    last_tok = stripped.split()[-1]
    if URL_RE.search(last_tok) or HANDLE_RE.search(last_tok) or EMAIL_ADDR_RE.search(last_tok):
        return True
    return bool(HASHTAG_RE.fullmatch(last_tok) or PHONE_RE.search(last_tok))


def _infer_platform(brief: str, explicit_platform: str | None) -> str:
    if explicit_platform and explicit_platform.casefold() in PLATFORM_BANDS:
        return explicit_platform.casefold()
    m = re.search(
        r"(?im)^\s*platform\s*:\s*(linkedin|x|twitter|instagram|facebook)\b",
        brief or "",
    )
    if m:
        p = m.group(1).casefold()
        return "x" if p == "twitter" else p
    return "linkedin"


def _infer_voice(brief: str, explicit_voice: str | None) -> str | None:
    if explicit_voice and explicit_voice.casefold() in VOICES:
        return explicit_voice.casefold()
    m = re.search(
        r"(?im)^\s*(?:brand\s+)?voice\s*:\s*(warm_healthcare|technical_b2b|energetic_coaching|founder_direct)\b",
        brief or "",
    )
    if m:
        return m.group(1).casefold()
    return None


def evaluate_social(
    *,
    brief: str,
    draft: str,
    platform: str | None = None,
    voice: str | None = None,
    required_cta: str | None = None,
    train_ngrams: set[tuple[str, ...]] | None = None,
    min_rhythm_cv: float = 0.25,
) -> dict[str, Any]:
    """Evaluate one agency social caption across all 8 deterministic gates."""
    plat = _infer_platform(brief, platform)
    vc = _infer_voice(brief, voice)
    band = PLATFORM_BANDS[plat]
    raw = (draft or "").strip()

    non_empty_lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    first_line = non_empty_lines[0] if non_empty_lines else ""
    all_paras = [p.strip() for p in re.split(r"\n\s*\n", raw) if p.strip()] if raw else []
    prose_paras = [p for p in all_paras if not _is_pure_hashtag_block(p)]

    words_count = len(raw.split()) if raw else 0
    chars_count = len(raw)
    prose_para_word_counts = [len(p.split()) for p in prose_paras]
    max_para_words = max(prose_para_word_counts) if prose_para_word_counts else 0
    clean_ending = _has_clean_ending(raw)

    # Gate 1: Platform Length & Structure Band
    word_band_ok = band["min_words"] <= words_count <= band["max_words"]
    char_limit_ok = True if band["max_chars"] is None else (chars_count <= band["max_chars"])
    para_count_ok = len(prose_paras) >= band["min_paras"]
    para_len_ok = (len(prose_paras) > 0) and (max_para_words <= band["max_para_words"])
    hook_len_ok = True
    hook_clean_ok = True
    x_single_ok = True

    if plat == "linkedin":
        hook_len_ok = 0 < len(first_line) <= band["max_hook_chars"]
        hook_clean_ok = not bool(CLICKBAIT_HOOK_RE.search(first_line))
    elif plat == "x":
        x_single_ok = not bool(X_THREAD_RE.search(raw))

    gate1_ok = (
        word_band_ok
        and char_limit_ok
        and para_count_ok
        and para_len_ok
        and hook_len_ok
        and hook_clean_ok
        and x_single_ok
        and clean_ending
    )

    # Gate 2: Verbatim Fact-Lock
    sub_brief, allowed_brief, cta_brief = extract_brief_sections(brief)
    src_nums = set(extract_fact_tokens(sub_brief))
    allowed_nums = src_nums | set(extract_fact_tokens(allowed_brief))
    out_nums = set(extract_fact_tokens(raw))
    missing_nums = sorted(src_nums - out_nums)
    invented_nums = sorted(out_nums - allowed_nums)

    src_dates = set(extract_month_days(sub_brief))
    out_dates = set(extract_month_days(raw))
    missing_dates = sorted(src_dates - out_dates)

    src_codes = extract_promo_codes(sub_brief)
    missing_codes = [c for c in src_codes if not promo_code_present(c, raw)]

    src_urls = extract_urls(sub_brief)
    out_urls = extract_urls(raw)
    missing_urls = [u for u in src_urls if u not in out_urls]

    src_emails = extract_emails(sub_brief)
    out_emails = extract_emails(raw)
    missing_emails = [e for e in src_emails if e not in out_emails]

    src_handles = extract_handles(sub_brief)
    out_handles = extract_handles(raw)
    missing_handles = [h for h in src_handles if h not in out_handles]

    gate2_ok = (
        len(missing_nums) == 0
        and len(invented_nums) == 0
        and len(missing_dates) == 0
        and len(missing_codes) == 0
        and len(missing_urls) == 0
        and len(missing_emails) == 0
        and len(missing_handles) == 0
    )

    # Gate 3: Zero Em-Dashes & Zero Spaced En-Dashes
    em_count = len(EM_DASH_RE.findall(raw))
    en_dash_count = len(SPACED_EN_DASH_RE.findall(raw))
    gate3_ok = (em_count == 0) and (en_dash_count == 0)

    # Gate 4: Zero AI-Slop, Zero Emoji Slop & Zero Hashtag Spam
    slop_matches = AI_SLOP_RE.findall(raw)
    anti_matches = ANTITHESIS_RE.findall(raw)
    cliche_matches = SOCIAL_CLICHE_RE.findall(raw)
    emoji_matches = EMOJI_RE.findall(raw)

    hashtags = extract_hashtags(raw)
    hashtags_requested = plat == "instagram" and bool(HASHTAG_REQUEST_RE.search(brief or ""))
    banned_hashtags_hit = [h for h in hashtags if h.casefold() in BANNED_HASHTAGS]
    non_lowercase_hashtags = [h for h in hashtags if h != h.lower()]

    if plat == "instagram" and hashtags_requested:
        hashtag_ok = (
            len(hashtags) <= 2
            and len(banned_hashtags_hit) == 0
            and len(non_lowercase_hashtags) == 0
        )
    else:
        hashtag_ok = len(hashtags) == 0

    gate4_ok = (
        len(slop_matches) == 0
        and len(anti_matches) == 0
        and len(cliche_matches) == 0
        and len(emoji_matches) == 0
        and hashtag_ok
    )

    # Gate 5: Clean Call to Action / Next Step
    req_urls = extract_urls(required_cta or "")
    for u in src_urls:
        if u not in req_urls:
            req_urls.append(u)
    req_handles = extract_handles(required_cta or "")
    for h in src_handles:
        if h not in req_handles:
            req_handles.append(h)
    req_emails = extract_emails(required_cta or "")
    for e in src_emails:
        if e not in req_emails:
            req_emails.append(e)

    all_out_url_occ = extract_all_url_occurrences(raw)
    extra_urls = [u for u in out_urls if u not in req_urls]
    duplicate_url_spam = (
        len(all_out_url_occ) > max(len(req_urls), 0)
        if req_urls
        else len(all_out_url_occ) > 0
    )
    extra_handles = [h for h in out_handles if h not in req_handles]
    missing_req_urls = [u for u in req_urls if u not in out_urls]
    missing_req_handles = [h for h in req_handles if h not in out_handles]
    missing_req_emails = [e for e in req_emails if e not in out_emails]

    needs_action_cue = bool(cta_brief or required_cta or req_urls or req_handles or req_emails)
    has_action_cue = bool(
        out_urls
        or out_handles
        or out_emails
        or PHONE_RE.search(raw)
        or CTA_ACTION_RE.search(raw)
    )

    competing_cta_sents = [
        sent for sent in split_sentences(raw) if COMPETING_CTA_SENT_RE.search(sent)
    ]

    gate5_ok = (
        len(missing_req_urls) == 0
        and len(missing_req_handles) == 0
        and len(missing_req_emails) == 0
        and len(extra_urls) == 0
        and not duplicate_url_spam
        and len(extra_handles) == 0
        and (has_action_cue if needs_action_cue else True)
        and len(competing_cta_sents) < 3
    )

    # Gate 6: Clean Ready-to-Post Output
    has_preamble = bool(PREAMBLE_RE.search(raw))
    has_wrapper_prefix = bool(WRAPPER_PREFIX_RE.search(raw))
    has_trailing_meta = bool(TRAILING_META_RE.search(raw))
    has_fences = "```" in raw
    brief_brackets = set(BRACKET_PLACEHOLDER_RE.findall(brief or ""))
    draft_brackets = [
        b for b in BRACKET_PLACEHOLDER_RE.findall(raw) if b not in brief_brackets
    ]
    gate6_ok = (
        not has_preamble
        and not has_wrapper_prefix
        and not has_trailing_meta
        and not has_fences
        and len(draft_brackets) == 0
    )

    # Gate 7: Natural Human Rhythm & Zero Copy
    n_sents, rhythm_cv = sentence_length_cv(raw)
    effective_min_cv = band["min_rhythm_cv"] if plat == "x" else min_rhythm_cv
    rhythm_ok = (
        n_sents >= band["min_sentences"]
        and rhythm_cv is not None
        and rhythm_cv >= effective_min_cv
    )
    copied_8g = count_copied_ngrams(raw, train_ngrams, n=8)
    zero_8g = copied_8g == 0
    gate7_ok = rhythm_ok and zero_8g

    # Gate 8: Target-Language Script Lock
    langleak_spans = check_langleak(raw, brief=brief)
    gate8_ok = len(langleak_spans) == 0

    gates = {
        "gate1_length_struct_ok": gate1_ok,
        "gate2_fact_lock_ok": gate2_ok,
        "gate3_dashes_ok": gate3_ok,
        "gate4_slop_emoji_hashtag_ok": gate4_ok,
        "gate5_cta_ok": gate5_ok,
        "gate6_clean_output_ok": gate6_ok,
        "gate7_rhythm_copy_ok": gate7_ok,
        "gate8_langleak_ok": gate8_ok,
    }
    all_pass = all(gates.values())
    score = round(sum(1 for ok in gates.values() if ok) / len(gates), 4)

    return {
        "grader": "agency_social",
        "channel": "social",
        "passed": all_pass,
        "all_pass": all_pass,
        "score": score,
        "gates": gates,
        "platform": plat,
        "voice": vc,
        **gates,
        "words": words_count,
        "chars": chars_count,
        "word_band": [band["min_words"], band["max_words"]],
        "max_chars": band["max_chars"],
        "prose_paragraphs": len(prose_paras),
        "max_para_words": max_para_words,
        "first_line_chars": len(first_line),
        "hook_len_ok": hook_len_ok,
        "hook_clean_ok": hook_clean_ok,
        "x_single_ok": x_single_ok,
        "clean_ending": clean_ending,
        "missing_nums": missing_nums,
        "invented_nums": invented_nums,
        "missing_dates": missing_dates,
        "missing_codes": missing_codes,
        "missing_urls": missing_urls,
        "missing_emails": missing_emails,
        "missing_handles": missing_handles,
        "em_count": em_count,
        "spaced_en_dash_count": en_dash_count,
        "slop_hits": len(slop_matches),
        "antithesis_hits": len(anti_matches),
        "cliche_hits": len(cliche_matches),
        "emoji_hits": len(emoji_matches),
        "hashtags": hashtags,
        "hashtags_requested": hashtags_requested,
        "hashtag_ok": hashtag_ok,
        "banned_hashtags_hit": banned_hashtags_hit,
        "non_lowercase_hashtags": non_lowercase_hashtags,
        "extra_urls": extra_urls,
        "duplicate_url_spam": duplicate_url_spam,
        "extra_handles": extra_handles,
        "has_action_cue": has_action_cue,
        "competing_cta_count": len(competing_cta_sents),
        "has_preamble": has_preamble,
        "has_wrapper_prefix": has_wrapper_prefix,
        "has_trailing_meta": has_trailing_meta,
        "has_fences": has_fences,
        "unfilled_placeholders": draft_brackets,
        "n_sentences": n_sents,
        "rhythm_cv": rhythm_cv,
        "rhythm_ok": rhythm_ok,
        "copied_8grams": copied_8g,
        "langleak_spans": langleak_spans,
    }


def evaluate_social_file(
    drafts_path: Path,
    *,
    train_corpus_path: Path | None = None,
    min_rhythm_cv: float = 0.25,
) -> dict[str, Any]:
    """Evaluate a JSONL file of agency social captions."""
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
        res = evaluate_social(
            brief=extract_brief_from_row(row),
            draft=extract_draft_from_row(row),
            platform=row.get("platform"),
            voice=row.get("voice"),
            required_cta=row.get("required_cta"),
            train_ngrams=train_ngrams,
            min_rhythm_cv=min_rhythm_cv,
        )
        items.append({"id": row.get("id", f"item_{idx}"), **res})

    n = max(1, len(items))
    cvs = [it["rhythm_cv"] for it in items if it["rhythm_cv"] is not None]
    leaked_count = sum(1 for it in items if not it["gate8_langleak_ok"])

    by_platform: dict[str, dict[str, Any]] = {}
    grouped: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for it in items:
        grouped[it["platform"]].append(it)
    for plat, grp in sorted(grouped.items()):
        gn = len(grp)
        by_platform[plat] = {
            "n": gn,
            "all_pass_pct": round(100.0 * sum(1 for x in grp if x["all_pass"]) / gn, 1),
            "avg_words": round(st.mean(x["words"] for x in grp), 1),
            "min_words": min(x["words"] for x in grp),
            "max_words": max(x["words"] for x in grp),
            "avg_chars": round(st.mean(x["chars"] for x in grp), 1),
            "max_chars": max(x["chars"] for x in grp),
        }

    summary: dict[str, Any] = {
        "grader": "agency_social",
        "n": len(items),
        "all_pass_count": sum(1 for it in items if it["all_pass"]),
        "all_pass_pct": round(100.0 * sum(1 for it in items if it["all_pass"]) / n, 1),
        "gate1_length_struct_pct": round(
            100.0 * sum(1 for it in items if it["gate1_length_struct_ok"]) / n, 1
        ),
        "gate2_fact_lock_pct": round(
            100.0 * sum(1 for it in items if it["gate2_fact_lock_ok"]) / n, 1
        ),
        "gate3_dashes_pct": round(
            100.0 * sum(1 for it in items if it["gate3_dashes_ok"]) / n, 1
        ),
        "gate4_slop_emoji_hashtag_pct": round(
            100.0 * sum(1 for it in items if it["gate4_slop_emoji_hashtag_ok"]) / n, 1
        ),
        "gate5_cta_pct": round(
            100.0 * sum(1 for it in items if it["gate5_cta_ok"]) / n, 1
        ),
        "gate6_clean_output_pct": round(
            100.0 * sum(1 for it in items if it["gate6_clean_output_ok"]) / n, 1
        ),
        "gate7_rhythm_copy_pct": round(
            100.0 * sum(1 for it in items if it["gate7_rhythm_copy_ok"]) / n, 1
        ),
        "gate8_langleak_pct": round(
            100.0 * sum(1 for it in items if it["gate8_langleak_ok"]) / n, 1
        ),
        "langleak_rate_pct": round(100.0 * leaked_count / n, 2),
        "langleak_leaked_examples": leaked_count,
        "langleak_total_examples": len(items),
        "avg_words": round(sum(it["words"] for it in items) / n, 1),
        "avg_rhythm_cv": round(st.mean(cvs), 3) if cvs else 0.0,
        "total_copied_8grams": sum(it["copied_8grams"] for it in items),
    }
    for plat, stats in by_platform.items():
        summary[f"{plat}_pass_pct"] = stats["all_pass_pct"]
    return {"summary": summary, "by_platform": by_platform, "items": items}
