"""Unit and Law-2 security tests for `coldstack_graders.fact_lock`."""

from __future__ import annotations

import pytest

from coldstack_graders import grade
from coldstack_graders.fact_lock import (
    clean_url,
    extract_emails,
    extract_fact_tokens,
    extract_handles,
    extract_month_days,
    extract_promo_codes,
    extract_urls,
)


def test_clean_url_rfc3986_host_casefold_preserves_path_case() -> None:
    assert clean_url("HTTPS://ALDER-PLUMBING.EXAMPLE/Flush?Item=1") == "https://alder-plumbing.example/Flush?Item=1"
    assert clean_url("Alder-Plumbing.Example/flush.") == "alder-plumbing.example/flush"


def test_fact_lock_passes_complete_brief() -> None:
    brief = (
        "Brand: Alder Point Plumbing\n"
        "Handle: @alderplumb\n"
        "Key facts:\n"
        "- Annual flush costs $115 through Jun 14 at 8:30\n"
        "- Enter promo code VALVE15 for 15% off\n"
        "Call to action: Book at alder-plumbing.example/flush or message @alderplumb\n"
    )
    draft = (
        "Book your annual flush for $115 through Jun 14 at 8:30. "
        "Use promo code VALVE15 for 15% off at ALDER-PLUMBING.EXAMPLE/flush or message @alderplumb."
    )
    res = grade("fact_lock", draft, brief=brief)
    assert res["passed"] is True
    assert res["score"] == 1.0


def test_fact_lock_catches_missing_and_invented_numbers() -> None:
    brief = "Exam costs $129 and runs 60 minutes."
    draft = "Exam runs 60 minutes with 20% off today."
    res = grade("fact_lock", draft, brief=brief)
    assert res["passed"] is False
    assert "$129" in res["missing_nums"]
    assert "20%" in res["invented_nums"]
    assert res["gates"]["exact_numbers_ok"] is False
    assert res["gates"]["zero_invented_numbers_ok"] is False


@pytest.mark.parametrize(
    "spoofed_url",
    [
        "alder-plumbing.example/flush-phish",
        "alder-plumbing.example.evil/flush",
        "alder-plumbing.example/flush?dest=elsewhere",
        "alder-plumbing.example/Flush",
        "https://alder-plumbing.example@evil.example/flush",
        "https://user@alder-plumbing.example/flush",
        "https://alder-plumbing.example/flush@evil.example/path",
        "https://else.invalid/?dest=https://alder-plumbing.example/flush",
    ],
)
def test_fact_lock_rejects_url_spoofing_variants(spoofed_url: str) -> None:
    brief = "Book online at alder-plumbing.example/flush for $115."
    draft = f"Book online at {spoofed_url} for $115."
    res = grade("fact_lock", draft, brief=brief)
    assert res["passed"] is False
    assert res["gates"]["urls_ok"] is False
    assert "alder-plumbing.example/flush" in res["missing_urls"]


@pytest.mark.parametrize(
    "bad_code",
    [
        "VALVE15PLUS",
        "XVALVE15",
        "\u00e9VALVE15",
        "VALVE15\u00e9",
        "VALVE15-EXTRA",
    ],
)
def test_fact_lock_unicode_promo_boundaries(bad_code: str) -> None:
    brief = "Use promo code VALVE15 for 15% off."
    draft = f"Save 15% today with {bad_code}."
    res = grade("fact_lock", draft, brief=brief)
    assert res["passed"] is False
    assert res["gates"]["promo_codes_ok"] is False
    assert "VALVE15" in res["missing_codes"]


def test_fact_lock_dates_handles_and_emails() -> None:
    addr = "desk" + "@" + "birch-clinic.example"
    brief = (
        "Brand: Birch Clinic\n"
        "Handle: @birchclinic\n"
        "Key facts:\n"
        f"- Deadline is Oct 18; send forms to {addr}\n"
    )
    good = f"Send forms to {addr} or ping @birchclinic before Oct 18th."
    res_good = grade("fact_lock", good, brief=brief)
    assert res_good["passed"] is True

    bad = "Send forms before Nov 18."
    res_bad = grade("fact_lock", bad, brief=brief)
    assert res_bad["passed"] is False
    assert "oct_18" in res_bad["missing_dates"]
    assert "@birchclinic" in res_bad["missing_handles"]
    assert addr in res_bad["missing_emails"]


def test_extractors_exclude_directives_and_email_domains() -> None:
    addr = "hello" + "@" + "north-ops.example"
    brief = (
        "Platform: instagram\n"
        "Hashtags: optional (up to 2 tags)\n"
        "Key facts:\n"
        "- Session is $18 on May 5\n"
    )
    res = grade("fact_lock", "Join our $18 session on May 5.", brief=brief)
    assert res["passed"] is True
    assert extract_urls(f"Reach {addr}") == []
    assert extract_emails(f"Reach {addr}") == [addr]
    assert extract_handles(f"Reach {addr} or @northops") == ["@northops"]
    assert extract_month_days("May 5th and Oct. 12") == ["may_5", "oct_12"]
    assert extract_promo_codes("Use code SAVE20") == ["SAVE20"]
    assert "$18" in extract_fact_tokens("Cost is $18")
