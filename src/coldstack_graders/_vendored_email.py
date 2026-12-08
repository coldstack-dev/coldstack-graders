"""Agency Email & Newsletter 8-Gate Evaluator (100% Python stdlib).

Packaged and Law-2 hardened from ColdStack's `eval_email_newsletter.py`:
  Gate 1 - Structured Subject + Preview + Body Format
  Gate 2 - Token-Retention Fact-Lock (exact numbers, promo codes with Unicode
           word boundaries, RFC-3986 host-case-folded URLs rejecting spoofing,
           emails, and zero invented figures)
  Gate 3 - Zero Em-Dashes (U+2014 / '--') & Zero Spaced En-Dashes
  Gate 4 - Zero AI Slop, Zero Sales-Bro Cliches & Zero Hype Emojis
  Gate 5 - Scannability (<= 60 words/paragraph) & Format Word-Band
  Gate 6 - Clear Single Scannable CTA (exact URL/email, < 3 competing asks)
  Gate 7 - Zero Chat Preamble / Markdown Fences / Unfilled Bracket Placeholders
  Gate 8 - Natural Human Rhythm (CV >= 0.25 when >= 4 sentences) +
           Zero 8-Gram Training Copy (fail-closed corpus validation & indexing)
  Plus NFKC-first Target-Language Script Lock (`langleak`).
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
from .fact_lock import (
    extract_emails,
    extract_fact_tokens,
    extract_promo_codes,
    extract_urls,
    promo_code_present,
)
from .langleak import check_langleak

FORMAT_WORD_BANDS: dict[str, tuple[int, int]] = {
    "welcome": (75, 185),
    "nurture": (120, 275),
    "announcement": (85, 205),
    "re_engagement": (60, 155),
}

EMOJI_RE = re.compile(
    "["
    "\U0001f300-\U0001faff"
    "\U0001f000-\U0001f2ff"
    "\U00002600-\U000027bf"
    "\U00002300-\U000023ff"
    "\U00002b50"
    "]"
)

FAKE_REPLY_RE = re.compile(r"(?i)^(?:re|fwd|fw)\s*:")

SHOUTY_ALLCAPS_WORDS = frozenset(
    {
        "FREE",
        "URGENT",
        "ACT",
        "NOW",
        "SALE",
        "BUY",
        "HUGE",
        "BONUS",
        "BREAKING",
        "HURRY",
        "LIMITED",
        "EXCLUSIVE",
        "ALERT",
        "DEAL",
        "OFFER",
        "SAVE",
        "TODAY",
        "FINAL",
        "LAST",
        "WIN",
        "CASH",
        "OPEN",
        "CLICK",
        "CLAIM",
        "SHOCKING",
        "SECRET",
        "INSANE",
        "AMAZING",
        "STOP",
        "WAIT",
        "WOW",
        "WARNING",
        "IMPORTANT",
        "GUARANTEED",
        "INSTANT",
        "DISCOUNT",
        "PROMO",
        "CHANCE",
        "MISS",
        "BIG",
        "HOT",
        "NEW",
    }
)

ALLOWED_ACRONYMS = frozenset(
    {
        "HVAC",
        "CPA",
        "B2B",
        "API",
        "SSO",
        "SLA",
        "SOC",
        "SOC2",
        "ISO",
        "OSHA",
        "HIPAA",
        "IRS",
        "IRA",
        "MRI",
        "PT",
        "MD",
        "DDS",
        "DVM",
        "FAQ",
        "PDF",
        "CRM",
        "ERP",
        "ROI",
        "SKU",
        "CNC",
        "LED",
        "EV",
        "HR",
        "IT",
        "PR",
        "UI",
        "UX",
        "QA",
        "DB",
        "AI",
        "ML",
        "US",
        "UK",
        "EU",
        "Q1",
        "Q2",
        "Q3",
        "Q4",
        "AM",
        "PM",
        "EST",
        "CST",
        "MST",
        "PST",
        "UTC",
        "DIY",
        "LLC",
        "INC",
        "ADA",
        "DOT",
        "EPA",
        "FDA",
        "FTC",
        "NSF",
        "ANSI",
        "AWS",
        "GCP",
        "SQL",
        "CSV",
        "CLI",
        "SDK",
        "DNS",
        "TLS",
        "SSL",
        "VPN",
        "PCI",
        "GDPR",
        "CCPA",
        "HSA",
        "FSA",
        "SEP",
        "ROTH",
        "AC",
        "AC/DC",
        "SPF",
        "DKIM",
        "DMARC",
        "PO",
        "RF",
        "RFID",
        "PLC",
        "CAD",
        "CAM",
        "BOM",
        "OEM",
        "MRO",
        "LTL",
        "FTL",
        "WMS",
        "TMS",
        "SOP",
        "KPI",
        "OKR",
        "NPS",
        "ARR",
        "MRR",
        "TV",
        "ID",
        "RX",
        "EKG",
        "ECG",
        "CT",
        "PCP",
        "OB",
        "ENT",
        "ER",
    }
)

EM_DASH_RE = re.compile(r"\u2014|--+")
SPACED_EN_DASH_RE = re.compile(r"(?:\s\u2013\s|^\u2013\s|\s\u2013$)")

AI_SLOP_RE = re.compile(
    r"(?i)\b(?:"
    r"delv(?:e|es|ing|ed)|tapestry|testament|landscape|game[- ]chang\w*|"
    r"elevat(?:e|es|ing|ed)|seamless(?:ly)?|unlock(?:s|ing|ed)?|"
    r"supercharg(?:e|es|ing|ed)|revolutioniz(?:e|es|ing|ed)|"
    r"leverag(?:e|es|ing|ed)|nuanced|pivotal|paramount|"
    r"foster(?:s|ing|ed)?|embark(?:s|ing|ed)?|underscor(?:e|es|ing|ed)|"
    r"multifaceted|transformative|ever[- ]evolving|streamlin(?:e|es|ing|ed)|robust|realm"
    r")\b"
)

ANTITHESIS_RE = re.compile(
    r"(?i)(?:"
    r"\bnot\s+(?:just|only|simply|merely)\s+[^.!?\n]{2,55}[,;\u2014]\s*(?:it'?s|it\s+is|they'?re|they\s+are|but\s+rather|but)\b|"
    r"\bmore\s+than\s+just\b"
    r")"
)

SALES_CLICHE_RE = re.compile(
    r"(?i)(?:"
    r"\bi\s+hope\s+this\s+(?:email|message|note)\s+finds\s+you\s+well\b|"
    r"\bhope\s+this\s+(?:email|message|note)\s+finds\s+you\s+well\b|"
    r"\bhope\s+you(?:'re|\s+are)\s+having\s+a\s+great\s+(?:week|day)\b|"
    r"\b(?:just\s+)?circl(?:e|ing)\s+back\b|"
    r"\btouch(?:ing)?\s+base\b|"
    r"\b(?:just\s+)?bump(?:ing)?\s+this\b|"
    r"\bquick\s+question\b|"
    r"\bpick\s+your\s+brain\b|"
    r"\bsynergy\b|"
    r"\bdon'?t\s+miss\s+out\b|"
    r"\bact\s+fast\b|"
    r"\bact\s+now\b|"
    r"\blimited\s+time\s+only\b|"
    r"\bto\s+whom\s+it\s+may\s+concern\b|"
    r"\bwarm\s+regards\b|"
    r"\bkindly\s+note\b|"
    r"\bplease\s+do\s+not\s+hesitate\b|"
    r"\bdon'?t\s+hesitate\s+to\b|"
    r"\blet'?s\s+dive\s+in\b|"
    r"\bhere'?s\s+the\s+thing\b|"
    r"\bunlock\s+your\s+potential\b|"
    r"\bcrush\s+your\s+goals\b|"
    r"\b(?:thrilled|excited|delighted)\s+to\s+(?:announce|share)\b"
    r")"
)

PREAMBLE_RE = re.compile(
    r"(?i)^\s*(?:"
    r"here(?:'s| is)\s+(?:your|the|a)\s+(?:email|draft|newsletter|copy|message)|"
    r"(?:sure|certainly|of course)[!.,]|"
    r"below\s+is\s+(?:your|the|a)\s+(?:email|draft|newsletter)|"
    r"draft\s*:|"
    r"```"
    r")"
)

TRAILING_META_RE = re.compile(
    r"(?im)(?:^|\n)\s*(?:"
    r"hope\s+this\s+helps!?|"
    r"let\s+me\s+know\s+if\s+you(?:'d|\s+would)\s+like\s+(?:any\s+)?(?:changes|revisions|edits|tweaks)|"
    r"note\s*:\s*i\s+(?:kept|preserved|included|followed)"
    r")\s*$"
)

BRACKET_PLACEHOLDER_RE = re.compile(
    r"(?:\[[A-Za-z][A-Za-z0-9 _/\-]{1,40}\]|\{\{[^}]{1,40}\}\})"
)

CTA_ACTION_RE = re.compile(
    r"(?i)\b(?:"
    r"reply(?:\s+to\s+this\s+email|\s+with|\s+here|\s+directly|\s+\"|\s+')?|"
    r"book\s+(?:your|a|an|online|now|here|at)|"
    r"schedule\s+(?:your|a|an|online|here|at)|"
    r"reserve\s+(?:your|a|an)|"
    r"claim\s+(?:your|the|a)|"
    r"register\s+(?:at|here|online|for|by)|"
    r"sign\s+up\s+(?:at|here|for)|"
    r"grab\s+(?:your|a)|"
    r"pick\s+(?:your|a)\s+(?:time|slot|date|spot)|"
    r"save\s+your\s+(?:spot|seat)|"
    r"confirm\s+(?:your|by|at|here)|"
    r"complete\s+(?:your|the)\s+(?:form|intake|checklist|survey|setup)|"
    r"download\s+(?:the|your)|"
    r"read\s+(?:the|our)\s+(?:full|guide|report|notes|checklist|breakdown)|"
    r"view\s+(?:the|your|our)|"
    r"check\s+(?:your|the)\s+(?:account|schedule|calendar|status|rates|menu|hours)|"
    r"update\s+(?:your|the)|"
    r"call\s+(?:us|our|the\s+office|the\s+desk|at|\(?[0-9])|"
    r"stop\s+by|"
    r"visit\s+(?:us|our|the)|"
    r"use\s+code|"
    r"join\s+(?:us|the)|"
    r"start\s+(?:your|here|at)|"
    r"open\s+(?:your|the)|"
    r"send\s+(?:us|me|over|back)|"
    r"hit\s+reply|"
    r"email\s+(?:us|me)\s+at"
    r")\b"
)

COMPETING_CTA_SENT_RE = re.compile(
    r"(?i)(?:^|\b)(?:"
    r"book\s+(?:a|your)|schedule\s+(?:a|your)|download\s+(?:our|the|your)|"
    r"follow\s+us\s+on|subscribe\s+to\s+our|forward\s+this\s+to|"
    r"share\s+this\s+with|leave\s+(?:us\s+)?a\s+review|register\s+(?:for|at|now)|"
    r"sign\s+up\s+(?:for|at|now)|claim\s+your|watch\s+(?:our|the)\s+(?:video|webinar|demo)|"
    r"join\s+our\s+(?:community|slack|discord|group|webinar)|refer\s+a\s+friend|"
    r"shop\s+(?:the|our|now)|order\s+(?:online|now|today)|visit\s+our\s+(?:blog|site|store)"
    r")\b"
)

UNSUB_URL_HINT_RE = re.compile(r"(?i)(?:unsub|opt[-_]?out|preferences|manage[-_]?email)")


def split_sentences(text: str) -> list[str]:
    """Split email body prose into sentences while preserving abbreviations and URLs."""
    cleaned = re.sub(
        r"\b(?:Mr|Mrs|Ms|Dr|Prof|Jr|Sr|St|Ave|Blvd|Rd|Ste|vs|etc|e\.g|i\.e|U\.S|U\.K)\.",
        lambda m: m.group(0).replace(".", "_DOT_"),
        (text or "").strip(),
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


def _brief_uppercase_tokens(brief: str) -> set[str]:
    return set(re.findall(r"\b[A-Z][A-Z0-9/-]{1,15}\b", brief or ""))


def _find_shouty_allcaps(subject: str, brief: str) -> list[str]:
    brief_caps = _brief_uppercase_tokens(brief)
    bad: list[str] = []
    tokens = re.findall(r"\b[A-Z][A-Z0-9]{1,}\b", subject)
    for tok in tokens:
        if tok in SHOUTY_ALLCAPS_WORDS or (
            len(tok) >= 5 and tok not in ALLOWED_ACRONYMS and tok not in brief_caps
        ):
            bad.append(tok)
    for m in re.finditer(r"\b([A-Z]{2,})\s+([A-Z]{2,})\b", subject):
        w1, w2 = m.group(1), m.group(2)
        if not (
            (w1 in ALLOWED_ACRONYMS or w1 in brief_caps)
            and (w2 in ALLOWED_ACRONYMS or w2 in brief_caps)
        ):
            bad.append(f"{w1} {w2}")
    return bad


def parse_email_structure(draft: str) -> dict[str, Any]:
    """Parse `Subject:`, `Preview:`, blank separator, and body paragraphs."""
    raw = (draft or "").strip("\r\n")
    lines = raw.splitlines()
    has_subject_line = bool(lines and lines[0].startswith("Subject:"))
    has_preview_line = bool(len(lines) >= 2 and lines[1].startswith("Preview:"))
    has_blank_sep = bool(len(lines) >= 3 and lines[2].strip() == "")

    subject = lines[0][len("Subject:") :].strip() if has_subject_line else ""
    preview = lines[1][len("Preview:") :].strip() if has_preview_line else ""
    if has_subject_line and has_preview_line and has_blank_sep:
        body = "\n".join(lines[3:]).strip()
    elif has_subject_line and has_preview_line:
        body = "\n".join(lines[2:]).strip()
    else:
        body = raw.strip()

    paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()] if body else []
    return {
        "has_subject_line": has_subject_line,
        "has_preview_line": has_preview_line,
        "has_blank_sep": has_blank_sep,
        "subject": subject,
        "preview": preview,
        "body": body,
        "paragraphs": paras,
    }


def _norm_prefix_text(text: str) -> str:
    return " ".join(norm_words(text))


def _check_cta(body: str, brief: str, required_cta: str | None = None) -> dict[str, Any]:
    brief_urls = extract_urls(brief)
    body_urls = extract_urls(body)
    non_unsub_body_urls = [u for u in body_urls if not UNSUB_URL_HINT_RE.search(u)]

    missing_urls: list[str] = []
    if required_cta:
        for u in extract_urls(required_cta):
            if u not in body_urls:
                missing_urls.append(u)
    for u in brief_urls:
        if u not in body_urls and u not in missing_urls:
            missing_urls.append(u)

    brief_emails = extract_emails(brief)
    body_emails = extract_emails(body)
    missing_emails: list[str] = []
    if required_cta:
        for e in extract_emails(required_cta):
            if e not in body_emails:
                missing_emails.append(e)
    for e in brief_emails:
        if e not in body_emails and e not in missing_emails:
            missing_emails.append(e)

    has_action_cue = bool(
        non_unsub_body_urls or body_emails or CTA_ACTION_RE.search(body or "")
    )

    competing_action_sents: list[str] = []
    for sent in split_sentences(body):
        if UNSUB_URL_HINT_RE.search(sent) or "unsubscribe" in sent.casefold():
            continue
        if COMPETING_CTA_SENT_RE.search(sent):
            competing_action_sents.append(sent)

    too_many_urls = len(non_unsub_body_urls) >= 3
    too_many_asks = len(competing_action_sents) >= 3
    cta_ok = (
        len(missing_urls) == 0
        and len(missing_emails) == 0
        and has_action_cue
        and not too_many_urls
        and not too_many_asks
    )
    return {
        "cta_ok": cta_ok,
        "has_action_cue": has_action_cue,
        "missing_urls": missing_urls,
        "missing_emails": missing_emails,
        "body_url_count": len(non_unsub_body_urls),
        "competing_cta_count": len(competing_action_sents),
    }


def _infer_format(brief: str, explicit_format: str | None) -> str:
    if explicit_format and explicit_format in FORMAT_WORD_BANDS:
        return explicit_format
    m = re.search(
        r"(?im)^\s*format\s*:\s*(welcome|nurture|announcement|re_engagement)\b",
        brief or "",
    )
    if m:
        return m.group(1).casefold()
    return "announcement"


def evaluate_email(
    *,
    brief: str,
    draft: str,
    email_format: str | None = None,
    required_cta: str | None = None,
    train_ngrams: set[tuple[str, ...]] | None = None,
    min_rhythm_cv: float = 0.25,
) -> dict[str, Any]:
    """Evaluate one agency email/newsletter draft across all 8 gates plus langleak."""
    fmt = _infer_format(brief, email_format)
    parsed = parse_email_structure(draft)
    subject = parsed["subject"]
    preview = parsed["preview"]
    body = parsed["body"]
    paras = parsed["paragraphs"]

    # Gate 1: Structured Subject + Preview + Body format
    subj_words = len(subject.split()) if subject else 0
    subj_chars = len(subject)
    subj_shouty = _find_shouty_allcaps(subject, brief)
    subj_emoji = bool(EMOJI_RE.search(subject))
    subj_fake_re = bool(FAKE_REPLY_RE.search(subject))
    subject_ok = (
        parsed["has_subject_line"]
        and (3 <= subj_words <= 11)
        and (subj_chars <= 64)
        and (len(subj_shouty) == 0)
        and (not subj_emoji)
        and (not subj_fake_re)
    )

    prev_chars = len(preview)
    prev_emoji = bool(EMOJI_RE.search(preview))
    norm_s = _norm_prefix_text(subject)
    norm_p = _norm_prefix_text(preview)
    preview_copies_subject = bool(
        norm_s
        and norm_p
        and (norm_p == norm_s or norm_p.startswith(norm_s) or norm_s.startswith(norm_p))
    )
    preview_ok = (
        parsed["has_preview_line"]
        and (35 <= prev_chars <= 115)
        and (not preview_copies_subject)
        and (not prev_emoji)
    )
    body_struct_ok = parsed["has_blank_sep"] and len(paras) >= 2
    gate1_ok = subject_ok and preview_ok and body_struct_ok

    # Gate 2: Fact-Lock (exact numbers, Unicode-bounded promo codes, RFC-3986 URLs, emails)
    full_email_text = f"{subject}\n{preview}\n{body}"
    src_nums = set(extract_fact_tokens(brief))
    out_nums = set(extract_fact_tokens(full_email_text))
    missing_nums = sorted(src_nums - out_nums)
    invented_nums = sorted(out_nums - src_nums)

    src_codes = extract_promo_codes(brief)
    missing_codes = [c for c in src_codes if not promo_code_present(c, full_email_text)]

    src_urls = extract_urls(brief)
    out_urls = extract_urls(full_email_text)
    missing_brief_urls = [u for u in src_urls if u not in out_urls]

    src_emails = extract_emails(brief)
    out_emails = extract_emails(full_email_text)
    missing_brief_emails = [e for e in src_emails if e not in out_emails]

    gate2_ok = (
        len(missing_nums) == 0
        and len(invented_nums) == 0
        and len(missing_codes) == 0
        and len(missing_brief_urls) == 0
        and len(missing_brief_emails) == 0
    )

    # Gate 3: Zero Em-Dashes & Zero Spaced En-Dashes
    em_count = len(EM_DASH_RE.findall(draft or ""))
    en_dash_count = len(SPACED_EN_DASH_RE.findall(draft or ""))
    gate3_ok = (em_count == 0) and (en_dash_count == 0)

    # Gate 4: Zero AI Slop, Zero Sales-Bro Cliches & Zero Hype Emojis
    slop_matches = AI_SLOP_RE.findall(draft or "")
    anti_matches = ANTITHESIS_RE.findall(draft or "")
    cliche_matches = SALES_CLICHE_RE.findall(draft or "")
    emoji_matches = EMOJI_RE.findall(draft or "")
    gate4_ok = (
        len(slop_matches) == 0
        and len(anti_matches) == 0
        and len(cliche_matches) == 0
        and len(emoji_matches) == 0
    )

    # Gate 5: Scannability & Format Word-Band
    para_word_counts = [len(p.split()) for p in paras]
    max_para_words = max(para_word_counts) if para_word_counts else 0
    body_words = len(body.split()) if body else 0
    lo, hi = FORMAT_WORD_BANDS[fmt]
    para_ok = (len(paras) >= 2) and (max_para_words <= 60)
    band_ok = lo <= body_words <= hi
    gate5_ok = para_ok and band_ok

    # Gate 6: Clear Single Scannable CTA
    cta_res = _check_cta(body, brief, required_cta=required_cta)
    gate6_ok = cta_res["cta_ok"]

    # Gate 7: Zero Chat Preamble / Markdown Fences / Unfilled Bracket Placeholders
    has_preamble = bool(PREAMBLE_RE.search(draft or ""))
    has_trailing_meta = bool(TRAILING_META_RE.search(draft or ""))
    has_fences = "```" in (draft or "")
    brief_brackets = set(BRACKET_PLACEHOLDER_RE.findall(brief or ""))
    draft_brackets = [
        b
        for b in BRACKET_PLACEHOLDER_RE.findall(draft or "")
        if b not in brief_brackets
    ]
    gate7_ok = (
        (not has_preamble)
        and (not has_trailing_meta)
        and (not has_fences)
        and (len(draft_brackets) == 0)
    )

    # Gate 8: Natural Human Rhythm + Zero 8-Gram Training Copy
    n_sents, rhythm_cv = sentence_length_cv(body)
    rhythm_ok = (
        True
        if n_sents < 4
        else (rhythm_cv is not None and rhythm_cv >= min_rhythm_cv)
    )
    copied_8g = count_copied_ngrams(draft or "", train_ngrams, n=8)
    zero_8g = copied_8g == 0
    gate8_ok = rhythm_ok and zero_8g

    # Target-Language Script Lock (NFKC-first langleak)
    langleak_spans = check_langleak(draft or "", brief=brief)
    langleak_ok = len(langleak_spans) == 0

    gates = {
        "gate1_format_ok": gate1_ok,
        "gate2_fact_lock_ok": gate2_ok,
        "gate3_dashes_ok": gate3_ok,
        "gate4_slop_cliche_ok": gate4_ok,
        "gate5_scannable_band_ok": gate5_ok,
        "gate6_cta_ok": gate6_ok,
        "gate7_clean_output_ok": gate7_ok,
        "gate8_rhythm_copy_ok": gate8_ok,
        "langleak_ok": langleak_ok,
    }
    all_pass = all(gates.values())
    score = round(sum(1 for ok in gates.values() if ok) / len(gates), 4)

    return {
        "grader": "agency_email",
        "channel": "email",
        "passed": all_pass,
        "all_pass": all_pass,
        "score": score,
        "gates": gates,
        "format": fmt,
        **gates,
        "langleak_chars": [sp["char"] for sp in langleak_spans],
        "langleak_spans": langleak_spans,
        "subject_ok": subject_ok,
        "subject_words": subj_words,
        "subject_chars": subj_chars,
        "subject_shouty": subj_shouty,
        "subject_fake_re": subj_fake_re,
        "preview_ok": preview_ok,
        "preview_chars": prev_chars,
        "preview_copies_subject": preview_copies_subject,
        "missing_nums": missing_nums,
        "invented_nums": invented_nums,
        "missing_codes": missing_codes,
        "missing_brief_urls": missing_brief_urls,
        "missing_brief_emails": missing_brief_emails,
        "em_count": em_count,
        "spaced_en_dash_count": en_dash_count,
        "slop_hits": len(slop_matches),
        "antithesis_hits": len(anti_matches),
        "cliche_hits": len(cliche_matches),
        "emoji_hits": len(emoji_matches),
        "body_words": body_words,
        "word_band": [lo, hi],
        "paragraph_count": len(paras),
        "max_para_words": max_para_words,
        "cta_details": cta_res,
        "has_preamble": has_preamble,
        "has_trailing_meta": has_trailing_meta,
        "has_fences": has_fences,
        "unfilled_placeholders": draft_brackets,
        "n_sentences": n_sents,
        "rhythm_cv": rhythm_cv,
        "rhythm_ok": rhythm_ok,
        "copied_8grams": copied_8g,
    }


def evaluate_email_file(
    drafts_path: Path,
    *,
    train_corpus_path: Path | None = None,
    min_rhythm_cv: float = 0.25,
) -> dict[str, Any]:
    """Evaluate a JSONL file of agency email drafts."""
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
        res = evaluate_email(
            brief=extract_brief_from_row(row),
            draft=extract_draft_from_row(row),
            email_format=row.get("format"),
            required_cta=row.get("required_cta"),
            train_ngrams=train_ngrams,
            min_rhythm_cv=min_rhythm_cv,
        )
        items.append({"id": row.get("id", f"item_{idx}"), **res})

    n = max(1, len(items))
    cvs = [it["rhythm_cv"] for it in items if it["rhythm_cv"] is not None]
    leaked_count = sum(1 for it in items if not it["langleak_ok"])
    summary = {
        "grader": "agency_email",
        "n": len(items),
        "all_pass_count": sum(1 for it in items if it["all_pass"]),
        "all_pass_pct": round(100.0 * sum(1 for it in items if it["all_pass"]) / n, 1),
        "gate1_format_pct": round(
            100.0 * sum(1 for it in items if it["gate1_format_ok"]) / n, 1
        ),
        "gate2_fact_lock_pct": round(
            100.0 * sum(1 for it in items if it["gate2_fact_lock_ok"]) / n, 1
        ),
        "gate3_dashes_pct": round(
            100.0 * sum(1 for it in items if it["gate3_dashes_ok"]) / n, 1
        ),
        "gate4_slop_cliche_pct": round(
            100.0 * sum(1 for it in items if it["gate4_slop_cliche_ok"]) / n, 1
        ),
        "gate5_scannable_band_pct": round(
            100.0 * sum(1 for it in items if it["gate5_scannable_band_ok"]) / n, 1
        ),
        "gate6_cta_pct": round(
            100.0 * sum(1 for it in items if it["gate6_cta_ok"]) / n, 1
        ),
        "gate7_clean_output_pct": round(
            100.0 * sum(1 for it in items if it["gate7_clean_output_ok"]) / n, 1
        ),
        "gate8_rhythm_copy_pct": round(
            100.0 * sum(1 for it in items if it["gate8_rhythm_copy_ok"]) / n, 1
        ),
        "avg_body_words": round(sum(it["body_words"] for it in items) / n, 1),
        "avg_max_para_words": round(sum(it["max_para_words"] for it in items) / n, 1),
        "avg_rhythm_cv": round(st.mean(cvs), 3) if cvs else None,
        "total_copied_8grams": sum(it["copied_8grams"] for it in items),
        "langleak_rate_pct": round(100.0 * leaked_count / n, 2),
        "langleak_leaked_examples": leaked_count,
        "langleak_total_examples": len(items),
    }
    return {"summary": summary, "items": items}
