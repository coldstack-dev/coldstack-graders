"""Comprehensive tests for `agency_marketing`, `agency_email`, and `agency_social`."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from coldstack_graders import grade, grade_file
from coldstack_graders._corpus import build_ngram_index

EMAIL_BRIEF = (
    "Format: welcome\n"
    "Brand: Sunnyside Physical Therapy\n"
    "Sender: Sunnyside Care Team\n"
    "Key facts:\n"
    "- Initial visit runs 55 minutes at 142 Cedar Lane\n"
    "- Self-pay rate is $110 with code MOVE15 for 15% off recovery bands\n"
    "- Arrive 10 minutes early\n"
    "Call to action: Complete intake at sunnyside-pt.example/intake\n"
)

EMAIL_GOOD = (
    "Subject: Before your first visit at Sunnyside PT\n"
    "Preview: Your 55-minute visit checklist, arrival note, and online intake link.\n"
    "\n"
    "Thanks for booking with Sunnyside Physical Therapy.\n"
    "\n"
    "Your initial visit runs 55 minutes at 142 Cedar Lane. "
    "The self-pay rate is $110, and code MOVE15 takes 15% off recovery bands at the front desk. "
    "We check movement range first.\n"
    "\n"
    "Arrive 10 minutes early so we can start right on schedule without rushing check-in. "
    "Complete your intake form online before heading over at sunnyside-pt.example/intake so paperwork never slows down your appointment.\n"
    "\n"
    "See you soon,\n"
    "Sunnyside Care Team"
)

SOCIAL_BRIEF = (
    "Platform: linkedin\n"
    "Voice: technical_b2b\n"
    "Brand: QuarryGrid Telemetry\n"
    "Handle: @quarrygrid\n"
    "Key facts:\n"
    "- Cut ingestion memory from 640 MB to 95 MB across 22 worker nodes\n"
    "- Zero dropped spans during the 11-minute upgrade on Jul 8\n"
    "- Use code TRACE20 for 20% off team seats\n"
    "Call to action: Read notes at quarrygrid.example/buffer or follow @quarrygrid\n"
    "Hashtags: none\n"
)

SOCIAL_GOOD = (
    "Most log pipeline OOM crashes start inside batch compression queues, not network sockets.\n"
    "\n"
    "On Jul 8, our infrastructure team ran an 11-minute collector upgrade across 22 worker nodes with zero dropped spans. "
    "Before the change, ingestion memory climbed to 640 MB during peak afternoon traffic spikes.\n"
    "\n"
    "After capping ring frames and recycling scratch buffers, memory settled at 95 MB. "
    "No restarts. No paging storms.\n"
    "\n"
    "Engineering teams testing self-hosted collectors can enter code TRACE20 for 20% off team seats this quarter. "
    "Read notes at quarrygrid.example/buffer or follow @quarrygrid for weekly reliability breakdowns."
)


def test_agency_marketing_auto_detects_email_and_social() -> None:
    r_email = grade("agency_marketing", EMAIL_GOOD, brief=EMAIL_BRIEF)
    assert r_email["passed"] is True
    assert r_email["channel"] == "email"

    r_social = grade("agency_marketing", SOCIAL_GOOD, brief=SOCIAL_BRIEF)
    assert r_social["passed"] is True
    assert r_social["channel"] == "social"


def test_email_gates_catch_violations() -> None:
    # Gate 1: fake Re: and shouty ALL-CAPS
    bad_subj = EMAIL_GOOD.replace(
        "Subject: Before your first visit at Sunnyside PT",
        "Subject: Re: FREE URGENT visit at Sunnyside PT",
    )
    r1 = grade("agency_email", bad_subj, brief=EMAIL_BRIEF)
    assert r1["gate1_format_ok"] is False and r1["subject_fake_re"] is True

    # Gate 2: URL spoofing + Unicode promo boundary
    for bad_url in (
        "sunnyside-pt.example.evil/intake",
        "sunnyside-pt.example/intake?dest=elsewhere",
        "https://sunnyside-pt.example@evil.example/intake",
        "https://else.invalid/?dest=https://sunnyside-pt.example/intake",
    ):
        r2 = grade("agency_email", EMAIL_GOOD.replace("sunnyside-pt.example/intake", bad_url), brief=EMAIL_BRIEF)
        assert r2["gate2_fact_lock_ok"] is False and r2["gate6_cta_ok"] is False

    r_promo = grade("agency_email", EMAIL_GOOD.replace("MOVE15", "\u00e9MOVE15"), brief=EMAIL_BRIEF)
    assert r_promo["gate2_fact_lock_ok"] is False and "MOVE15" in r_promo["missing_codes"]

    # Gate 3: em-dash and spaced en-dash
    r3a = grade("agency_email", EMAIL_GOOD.replace("check-in.", "check-in \u2014 always."), brief=EMAIL_BRIEF)
    assert r3a["gate3_dashes_ok"] is False
    r3b = grade("agency_email", EMAIL_GOOD.replace("check-in.", "check-in \u2013 always."), brief=EMAIL_BRIEF)
    assert r3b["gate3_dashes_ok"] is False

    # Gate 4: slop + emoji
    r4 = grade("agency_email", EMAIL_GOOD.replace("check movement", "elevate seamless movement \U0001f680"), brief=EMAIL_BRIEF)
    assert r4["gate4_slop_cliche_ok"] is False

    # Gate 7: preamble + placeholder
    r7 = grade("agency_email", "Here is your email:\n" + EMAIL_GOOD.replace("Sunnyside Care Team", "[Your Name]"), brief=EMAIL_BRIEF)
    assert r7["gate7_clean_output_ok"] is False

    # Gate 8: 8-gram copy
    ng = build_ngram_index([EMAIL_GOOD], n=8)
    r8 = grade("agency_email", EMAIL_GOOD, brief=EMAIL_BRIEF, train_ngrams=ng)
    assert r8["gate8_rhythm_copy_ok"] is False and r8["copied_8grams"] > 0

    # Langleak: NFKC CJK square U+337F and Runic U+16EE
    for stray in ("\u337f", "\u16ee", "\u09ac"):
        r_ll = grade("agency_email", EMAIL_GOOD + f"\n{stray}", brief=EMAIL_BRIEF)
        assert r_ll["langleak_ok"] is False and r_ll["passed"] is False

    # Required email via required_cta
    req_addr = "intake" + "@" + "sunnyside-pt.example"
    r_cta = grade("agency_email", EMAIL_GOOD, brief=EMAIL_BRIEF, required_cta=f"Reply to {req_addr}")
    assert r_cta["gate6_cta_ok"] is False and req_addr in r_cta["cta_details"]["missing_emails"]


def test_social_gates_catch_violations() -> None:
    # Gate 2: URL spoofing + Unicode promo boundary
    for bad_url in (
        "quarrygrid.example.evil/buffer",
        "quarrygrid.example/buffer?dest=x",
        "https://quarrygrid.example@evil.example/buffer",
        "https://else.invalid/?dest=https://quarrygrid.example/buffer",
    ):
        r2 = grade("agency_social", SOCIAL_GOOD.replace("quarrygrid.example/buffer", bad_url), brief=SOCIAL_BRIEF)
        assert r2["gate2_fact_lock_ok"] is False and r2["gate5_cta_ok"] is False

    r_promo = grade("agency_social", SOCIAL_GOOD.replace("TRACE20", "TRACE20\u00e9"), brief=SOCIAL_BRIEF)
    assert r_promo["gate2_fact_lock_ok"] is False and "TRACE20" in r_promo["missing_codes"]

    # Gate 4: hashtag on LinkedIn forbidden
    r4 = grade("agency_social", SOCIAL_GOOD + " #observability", brief=SOCIAL_BRIEF)
    assert r4["gate4_slop_emoji_hashtag_ok"] is False

    # Gate 8: langleak catches CJK square and Bengali
    for stray in ("\u337f", "\u09ac", "\u16ee"):
        r8 = grade("agency_social", SOCIAL_GOOD + f" {stray}", brief=SOCIAL_BRIEF)
        assert r8["gate8_langleak_ok"] is False and r8["passed"] is False


def test_corpus_fail_closed_validation_and_secondary_field_indexing(tmp_path: Path) -> None:
    drafts_p = tmp_path / "drafts.jsonl"
    drafts_p.write_text(
        json.dumps({"id": "e1", "format": "welcome", "brief": EMAIL_BRIEF, "draft": EMAIL_GOOD}) + "\n",
        encoding="utf-8",
    )

    # Missing corpus raises FileNotFoundError
    with pytest.raises(FileNotFoundError):
        grade_file("agency_email", drafts_p, train_corpus_path=tmp_path / "missing.jsonl")

    # Empty, wrong-schema, non-string, blank, and malformed-secondary files all fail closed
    bad_cases = [
        ("empty.jsonl", ""),
        ("wrong_schema.jsonl", '{"foo": "bar"}\n'),
        ("non_string.jsonl", '{"target": ["a", "b"]}\n'),
        ("blank.jsonl", '{"target": "   "}\n'),
        (
            "bad_secondary.jsonl",
            '{"target": "one two three four five six seven eight nine", "chosen": []}\n',
        ),
        (
            "blank_secondary.jsonl",
            '{"target": "one two three four five six seven eight nine", "draft": "   "}\n',
        ),
    ]
    for fname, content in bad_cases:
        bp = tmp_path / fname
        bp.write_text(content, encoding="utf-8")
        for grader_name in ("agency_email", "agency_social", "agency_marketing"):
            with pytest.raises((ValueError, TypeError)):
                grade_file(grader_name, drafts_p, train_corpus_path=bp)

    # Valid secondary `chosen` field MUST be indexed for 8-gram copy detection in BOTH email and social
    sec_email_corpus = tmp_path / "sec_email.jsonl"
    sec_email_corpus.write_text(
        json.dumps(
            {
                "target": "alpha beta gamma delta epsilon zeta eta theta iota",
                "chosen": EMAIL_GOOD,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rep_em = grade_file("agency_email", drafts_p, train_corpus_path=sec_email_corpus)
    assert rep_em["summary"]["total_copied_8grams"] > 0
    assert rep_em["summary"]["all_pass_count"] == 0

    soc_drafts_p = tmp_path / "soc_drafts.jsonl"
    soc_drafts_p.write_text(
        json.dumps({"id": "s1", "platform": "linkedin", "brief": SOCIAL_BRIEF, "draft": SOCIAL_GOOD}) + "\n",
        encoding="utf-8",
    )
    sec_soc_corpus = tmp_path / "sec_soc.jsonl"
    sec_soc_corpus.write_text(
        json.dumps(
            {
                "target": "alpha beta gamma delta epsilon zeta eta theta iota",
                "chosen": SOCIAL_GOOD,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rep_soc = grade_file("agency_social", soc_drafts_p, train_corpus_path=sec_soc_corpus)
    assert rep_soc["summary"]["total_copied_8grams"] > 0
    assert rep_soc["summary"]["all_pass_count"] == 0
