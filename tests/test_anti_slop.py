"""Tests for `coldstack_graders.anti_slop` 9-gate evaluator."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from coldstack_graders import grade, grade_file

SRC = (
    "In today's ever-evolving software landscape, it is worth noting that calling "
    "`flush_wal()` in early stages enforces a maximum timeout of 25 seconds and "
    "requires at least 3 retries before emitting `TimeoutError`. This is not just a "
    "minor detail, it's a pivotal safeguard when preliminary builds handle "
    "up to 400 requests per second at all-time peak load."
)

GOOD = (
    "Early builds call `flush_wal()` with a strict ceiling. "
    "It enforces a maximum 25-second timeout and at least 3 retries before raising `TimeoutError`. "
    "That matters under pressure. "
    "During preliminary testing, services often handle up to 400 requests per second at all-time peak traffic without dropping active connections."
)


def test_anti_slop_passes_clean_rewrite() -> None:
    res = grade("anti_slop", GOOD, brief=SRC)
    assert res["passed"] is True
    assert res["v2_all_pass"] is True
    assert res["score"] == 1.0


def test_anti_slop_enforces_backticks_qualifiers_dashes_and_rhythm() -> None:
    # Dropped backtick fails Gate 7
    r_bt = grade("anti_slop", GOOD.replace("`flush_wal()`", "flush_wal()"), brief=SRC)
    assert r_bt["backtick_lock_ok"] is False and r_bt["passed"] is False

    # Dropped qualifier fails Gate 8
    r_q = grade("anti_slop", GOOD.replace("maximum ", ""), brief=SRC)
    assert r_q["qualifier_lock_ok"] is False and "maximum" in r_q["missing_qualifiers"]

    # Em-dash fails Gate 3; spaced en-dash fails Gate 9
    r_em = grade("anti_slop", GOOD.replace("without dropping", "\u2014 without dropping"), brief=SRC)
    assert r_em["em_count"] == 1 and r_em["passed"] is False

    r_en = grade("anti_slop", GOOD.replace("without dropping", "\u2013 without dropping"), brief=SRC)
    assert r_en["spaced_en_dash_count"] == 1 and r_en["gate9_ok"] is False

    # Formulaic opener and closer fail Gate 9
    r_open = grade("anti_slop", "Here's the thing: " + GOOD, brief=SRC)
    assert r_open["formulaic_opener_closer_hits"] >= 1 and r_open["gate9_ok"] is False

    r_close = grade("anti_slop", GOOD + " Please let me know if you have any questions.", brief=SRC)
    assert r_close["formulaic_opener_closer_hits"] >= 1 and r_close["gate9_ok"] is False

    # Monotone sentence lengths fail rhythm check
    monotone = (
        "Early builds call `flush_wal()` with a maximum 25 second timeout here. "
        "The system waits for at least 3 retries before throwing `TimeoutError`. "
        "Preliminary runs still handle up to 400 requests each single second. "
        "All-time traffic spikes stay steady across every active server node today."
    )
    r_mono = grade("anti_slop", monotone, brief=SRC)
    assert r_mono["rhythm_ok"] is False and r_mono["gate9_ok"] is False


def test_anti_slop_direct_mode_and_fail_closed_corpus(tmp_path: Path) -> None:
    direct_email = (
        "Thursday at 2pm works.\n\n"
        "I reviewed the vendor quote and flagged two duplicate line items under staging hosting and archive storage. "
        "Finance checked the prior invoice and confirmed we only owe for the primary cluster through October. "
        "Once they clear the revised total, we can sign the renewal before Friday afternoon and avoid the rollover clause.\n\n"
        "Send the updated PDF whenever you have it.\n\n"
        "- Operations Team"
    )
    res = grade(
        "anti_slop",
        direct_email,
        brief="Confirm Thursday 2pm and flag duplicate quote items.",
        mode="direct",
        register="email",
    )
    assert res["passed"] is True
    assert res["direct_tells"] == {}

    drafts_p = tmp_path / "drafts.jsonl"
    drafts_p.write_text(json.dumps({"id": "a1", "input": SRC, "draft": GOOD}) + "\n", encoding="utf-8")

    bad_corpus = tmp_path / "bad_corpus.jsonl"
    bad_corpus.write_text('{"human_text": "one two three four five six seven eight", "target": []}\n', encoding="utf-8")
    with pytest.raises(TypeError):
        grade_file("anti_slop", drafts_p, train_corpus_path=bad_corpus)

    valid_sec = tmp_path / "sec_corpus.jsonl"
    valid_sec.write_text(
        json.dumps(
            {
                "human_text": "alpha beta gamma delta epsilon zeta eta theta iota",
                "target": GOOD,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rep = grade_file("anti_slop", drafts_p, train_corpus_path=valid_sec)
    assert rep["items"][0]["copied_8grams"] > 0
    assert rep["summary"]["all_pass_count"] == 0
