"""Fact-Lock Verifier (100% Python stdlib).

Deterministically verifies verbatim fact retention between a source brief and
a candidate draft:
  - Exact numeric tokens (numbers, dollar prices, percentages, times, decimals)
  - Zero invented numeric tokens not present in the source brief
  - Month + day dates (e.g. May 12 / May 12th / May 12 normalized to may_12)
  - Promo/discount/coupon codes matched with strict Unicode word boundaries
    (`(?<![\\w-])CODE(?![\\w-])`) so prefix/suffix or accented concatenations fail
  - RFC-3986 host-case-folded exact URLs rejecting `.evil` extra labels,
    `@` userinfo spoofing, nested `?dest=` URL smuggling, and path case drift
  - Exact handles (`@handle`) and email addresses (case-folded)
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ._corpus import extract_brief_from_row, extract_draft_from_row

# Hardened URL matcher:
# - Lookbehind `(?<![@A-Za-z0-9._\-=/?&#])` prevents matching email domains or
#   nested URLs smuggled inside query parameters like `?dest=https://...`.
# - Captures optional `userinfo@` after scheme AND trailing `.evil` labels or
#   `@host` authority spoofs so spoofed URLs never collapse onto a clean host.
URL_RE = re.compile(
    r"(?<![@A-Za-z0-9._\-=/?&#])"
    r"(?:https?://(?:[A-Za-z0-9._~%!$&'()*+,;=:-]+@)?)?"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"(?:com|org|net|io|co|ai|app|dev|edu|gov|example|invalid|test|clinic|studio|shop|"
    r"health|care|fit|dental|tax|law|design|works|tools|cloud|coffee|run|gym|vet|med|"
    r"tech|build|press|club)"
    r"(?![A-Za-z0-9-])"
    r"(?:\.[A-Za-z0-9-]+)*"
    r"(?:@[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]*)?"
    r"(?:[/?#][A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]*)?",
    re.IGNORECASE,
)

EMAIL_ADDR_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

HANDLE_RE = re.compile(r"(?<![A-Za-z0-9._%+-])@[A-Za-z0-9_][A-Za-z0-9_.]{1,30}\b")

NUM_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9.])"
    r"(?:\d{1,2}:\d{2}|(?:-\$|\$-|-|\$)?\d+(?:,\d{3})*(?:\.\d+)?%?)"
)

PROMO_CODE_RE = re.compile(
    r"\b(?:promo\s+code|discount\s+code|coupon\s+code|code)\s*[:=]?\s*[\"'`]?([A-Z0-9][A-Z0-9_-]{3,20})[\"'`]?"
)

MONTH_MAP: dict[str, str] = {
    "jan": "jan",
    "january": "jan",
    "feb": "feb",
    "february": "feb",
    "mar": "mar",
    "march": "mar",
    "apr": "apr",
    "april": "apr",
    "may": "may",
    "jun": "jun",
    "june": "jun",
    "jul": "jul",
    "july": "jul",
    "aug": "aug",
    "august": "aug",
    "sep": "sep",
    "sept": "sep",
    "september": "sep",
    "oct": "oct",
    "october": "oct",
    "nov": "nov",
    "november": "nov",
    "dec": "dec",
    "december": "dec",
}

MONTH_DAY_RE = re.compile(
    r"\b("
    r"january|jan|february|feb|march|mar|april|apr|may|june|jun|"
    r"july|jul|august|aug|september|sept|sep|october|oct|november|nov|december|dec"
    r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b",
    re.IGNORECASE,
)

SUBSTANTIVE_HEADERS: tuple[str, ...] = (
    "brand:",
    "handle:",
    "key facts:",
    "facts:",
    "offer:",
    "details:",
    "call to action:",
    "cta:",
)

ALLOWED_NON_DIRECTIVE_HEADERS: tuple[str, ...] = (
    "audience:",
    "topic:",
    "context:",
    "sender:",
    "author:",
)

DIRECTIVE_HEADERS: tuple[str, ...] = (
    "platform:",
    "voice:",
    "brand voice:",
    "voice notes:",
    "tone:",
    "hashtags:",
    "hashtag policy:",
    "length:",
    "constraints:",
    "format:",
    "goal:",
)


def clean_url(raw: str) -> str:
    """Normalize a URL per RFC-3986: lowercase scheme and host, preserve path/query/fragment case.

    Userinfo (`user@`) before the host is preserved verbatim so credential/phishing
    URLs like `https://legit.example@evil.example/path` or `https://user@legit.example`
    never fold onto the clean target URL.
    """
    cleaned = (raw or "").rstrip(".,;:!?)\"'`")
    if not cleaned:
        return ""
    scheme = ""
    rest = cleaned
    low = rest.lower()
    if low.startswith("https://"):
        scheme = "https://"
        rest = rest[8:]
    elif low.startswith("http://"):
        scheme = "http://"
        rest = rest[7:]

    split_idx = len(rest)
    for sep in ("/", "?", "#"):
        pos = rest.find(sep)
        if pos != -1 and pos < split_idx:
            split_idx = pos
    authority = rest[:split_idx]
    tail = rest[split_idx:]

    if "@" in authority:
        userinfo, host = authority.rsplit("@", 1)
        norm_authority = f"{userinfo}@{host.casefold()}"
    else:
        norm_authority = authority.casefold()
    return f"{scheme}{norm_authority}{tail}"


def extract_urls(text: str) -> list[str]:
    """Extract deduplicated RFC-3986 host-case-folded URLs in appearance order."""
    seen: dict[str, None] = {}
    for m in URL_RE.finditer(text or ""):
        u = clean_url(m.group(0))
        if u:
            seen.setdefault(u, None)
    return list(seen.keys())


def extract_all_url_occurrences(text: str) -> list[str]:
    """Extract every URL occurrence (preserving duplicates for spam checks)."""
    out: list[str] = []
    for m in URL_RE.finditer(text or ""):
        u = clean_url(m.group(0))
        if u:
            out.append(u)
    return out


def extract_emails(text: str) -> list[str]:
    """Extract deduplicated case-folded email addresses."""
    seen: dict[str, None] = {}
    for m in EMAIL_ADDR_RE.finditer(text or ""):
        seen.setdefault(m.group(0).casefold(), None)
    return list(seen.keys())


def extract_handles(text: str) -> list[str]:
    """Extract deduplicated `@handle` mentions outside email addresses and URLs."""
    cleaned = EMAIL_ADDR_RE.sub(" ", text or "")
    cleaned = URL_RE.sub(" ", cleaned)
    seen: dict[str, None] = {}
    for m in HANDLE_RE.finditer(cleaned):
        handle = m.group(0).rstrip(".,;:!?)\"'`")
        if handle and len(handle) >= 3:
            seen.setdefault(handle, None)
    return list(seen.keys())


def extract_promo_codes(text: str) -> list[str]:
    """Extract explicit promo/coupon/discount codes from text."""
    seen: dict[str, None] = {}
    for m in PROMO_CODE_RE.finditer(text or ""):
        code = m.group(1).strip()
        if any(ch.isdigit() for ch in code) or len(code) >= 5:
            seen.setdefault(code, None)
    return list(seen.keys())


def extract_month_days(text: str) -> list[str]:
    """Extract normalized `mon_day` date tokens (e.g. `may_12`)."""
    seen: dict[str, None] = {}
    for m in MONTH_DAY_RE.finditer(text or ""):
        mon = MONTH_MAP[m.group(1).casefold()]
        day = str(int(m.group(2)))
        seen.setdefault(f"{mon}_{day}", None)
    return list(seen.keys())


def _strip_urls_emails_handles(text: str) -> str:
    cleaned = EMAIL_ADDR_RE.sub(" ", text or "")
    cleaned = URL_RE.sub(" ", cleaned)
    cleaned = HANDLE_RE.sub(" ", cleaned)
    return cleaned


def extract_fact_tokens(text: str) -> list[str]:
    """Extract deduplicated numeric, currency, percent, and time tokens."""
    cleaned = _strip_urls_emails_handles(text)
    seen: dict[str, None] = {}
    for match in NUM_TOKEN_RE.findall(cleaned):
        seen.setdefault(match, None)
    return list(seen.keys())


def extract_brief_sections(brief: str) -> tuple[str, str, str]:
    """Split structured briefs into `(substantive, allowed_non_directive, cta_lines)`.

    Directive lines (`Platform:`, `Voice:`, `Hashtags:`, `Length:`, `Constraints:`,
    `Format:`, `Goal:`) are excluded from required facts so formatting instructions
    do not pollute required numeric tokens. Unstructured briefs return the full text.
    """
    lines = (brief or "").splitlines()
    has_any_header = any(
        ln.strip()
        .casefold()
        .startswith(
            SUBSTANTIVE_HEADERS + ALLOWED_NON_DIRECTIVE_HEADERS + DIRECTIVE_HEADERS
        )
        for ln in lines
    )
    if not has_any_header:
        return brief or "", brief or "", ""

    sub_lines: list[str] = []
    allowed_lines: list[str] = []
    cta_lines: list[str] = []
    section = "none"

    for raw in lines:
        s = raw.strip()
        if not s:
            continue
        low = s.casefold()
        matched = False
        for header in SUBSTANTIVE_HEADERS:
            if low.startswith(header):
                section = "cta" if header in ("call to action:", "cta:") else "sub"
                body = s[len(header) :].strip()
                if body:
                    sub_lines.append(body)
                    allowed_lines.append(body)
                    if section == "cta":
                        cta_lines.append(body)
                matched = True
                break
        if matched:
            continue

        for header in ALLOWED_NON_DIRECTIVE_HEADERS:
            if low.startswith(header):
                section = "allowed"
                body = s[len(header) :].strip()
                if body:
                    allowed_lines.append(body)
                matched = True
                break
        if matched:
            continue

        for header in DIRECTIVE_HEADERS:
            if low.startswith(header):
                section = "directive"
                matched = True
                break
        if matched:
            continue

        if section == "sub":
            sub_lines.append(s)
            allowed_lines.append(s)
        elif section == "cta":
            sub_lines.append(s)
            allowed_lines.append(s)
            cta_lines.append(s)
        elif section == "allowed":
            allowed_lines.append(s)

    return "\n".join(sub_lines), "\n".join(allowed_lines), "\n".join(cta_lines)


def promo_code_present(code: str, text: str) -> bool:
    """Return True if `code` appears with strict Unicode word/hyphen boundaries."""
    return bool(re.search(rf"(?<![\w-]){re.escape(code)}(?![\w-])", text or ""))


def evaluate_fact_lock(
    *,
    brief: str,
    draft: str,
    check_dates: bool = True,
    check_handles: bool = True,
    reject_extra_urls: bool = True,
    respect_brief_sections: bool = True,
) -> dict[str, Any]:
    """Grade a single draft against a source brief for strict verbatim fact-locking."""
    if respect_brief_sections:
        sub_brief, allowed_brief, _ = extract_brief_sections(brief)
    else:
        sub_brief = brief or ""
        allowed_brief = brief or ""

    src_nums = set(extract_fact_tokens(sub_brief))
    allowed_nums = src_nums | set(extract_fact_tokens(allowed_brief))
    out_nums = set(extract_fact_tokens(draft))
    missing_nums = sorted(src_nums - out_nums)
    invented_nums = sorted(out_nums - allowed_nums)

    src_dates = set(extract_month_days(sub_brief)) if check_dates else set()
    out_dates = set(extract_month_days(draft)) if check_dates else set()
    missing_dates = sorted(src_dates - out_dates)

    src_codes = extract_promo_codes(sub_brief)
    missing_codes = [c for c in src_codes if not promo_code_present(c, draft)]

    src_urls = extract_urls(sub_brief)
    allowed_urls = set(src_urls) | set(extract_urls(allowed_brief))
    out_urls = extract_urls(draft)
    missing_urls = [u for u in src_urls if u not in out_urls]
    extra_urls = [u for u in out_urls if u not in allowed_urls] if reject_extra_urls else []

    src_emails = extract_emails(sub_brief)
    out_emails = extract_emails(draft)
    missing_emails = [e for e in src_emails if e not in out_emails]

    src_handles = extract_handles(sub_brief) if check_handles else []
    out_handles = extract_handles(draft) if check_handles else []
    missing_handles = [h for h in src_handles if h not in out_handles]

    gates = {
        "exact_numbers_ok": len(missing_nums) == 0,
        "zero_invented_numbers_ok": len(invented_nums) == 0,
        "dates_ok": len(missing_dates) == 0,
        "promo_codes_ok": len(missing_codes) == 0,
        "urls_ok": len(missing_urls) == 0 and len(extra_urls) == 0,
        "emails_ok": len(missing_emails) == 0,
        "handles_ok": len(missing_handles) == 0,
    }
    passed = all(gates.values())
    score = round(sum(1 for ok in gates.values() if ok) / len(gates), 4)

    return {
        "grader": "fact_lock",
        "passed": passed,
        "all_pass": passed,
        "score": score,
        "gates": gates,
        "missing_nums": missing_nums,
        "invented_nums": invented_nums,
        "missing_dates": missing_dates,
        "missing_codes": missing_codes,
        "missing_urls": missing_urls,
        "extra_urls": extra_urls,
        "missing_emails": missing_emails,
        "missing_handles": missing_handles,
        "source_nums": sorted(src_nums),
        "draft_nums": sorted(out_nums),
        "source_urls": src_urls,
        "draft_urls": out_urls,
    }


def evaluate_fact_lock_file(
    drafts_path: Path,
    *,
    check_dates: bool = True,
    check_handles: bool = True,
    reject_extra_urls: bool = True,
) -> dict[str, Any]:
    """Evaluate a JSONL file of `{brief, draft}` pairs with the Fact-Lock verifier."""
    if not drafts_path.is_file():
        raise FileNotFoundError(f"Drafts file not found: {drafts_path}")

    rows = [
        json.loads(line)
        for line in drafts_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    items: list[dict[str, Any]] = []
    for idx, row in enumerate(rows):
        res = evaluate_fact_lock(
            brief=extract_brief_from_row(row),
            draft=extract_draft_from_row(row),
            check_dates=check_dates,
            check_handles=check_handles,
            reject_extra_urls=reject_extra_urls,
        )
        items.append({"id": row.get("id", f"item_{idx}"), **res})

    n = max(1, len(items))
    summary = {
        "grader": "fact_lock",
        "n": len(items),
        "all_pass_count": sum(1 for it in items if it["passed"]),
        "all_pass_pct": round(100.0 * sum(1 for it in items if it["passed"]) / n, 1),
        "exact_numbers_pct": round(
            100.0 * sum(1 for it in items if it["gates"]["exact_numbers_ok"]) / n, 1
        ),
        "zero_invented_numbers_pct": round(
            100.0 * sum(1 for it in items if it["gates"]["zero_invented_numbers_ok"]) / n, 1
        ),
        "dates_pct": round(
            100.0 * sum(1 for it in items if it["gates"]["dates_ok"]) / n, 1
        ),
        "promo_codes_pct": round(
            100.0 * sum(1 for it in items if it["gates"]["promo_codes_ok"]) / n, 1
        ),
        "urls_pct": round(
            100.0 * sum(1 for it in items if it["gates"]["urls_ok"]) / n, 1
        ),
        "emails_pct": round(
            100.0 * sum(1 for it in items if it["gates"]["emails_ok"]) / n, 1
        ),
        "handles_pct": round(
            100.0 * sum(1 for it in items if it["gates"]["handles_ok"]) / n, 1
        ),
    }
    return {"summary": summary, "items": items}
