"""Tests for unified Python API (`grade`, `grade_file`) and CLI (`coldstack-grade`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from coldstack_graders import FLAGSHIP_GRADERS, grade_file, list_graders
from coldstack_graders.cli import main

ROOT = Path(__file__).resolve().parent.parent
SUITES = ROOT / "starter_suites"
TRAIN = SUITES / "sample_train_corpus.jsonl"


def test_flagship_graders_registered() -> None:
    names = list_graders(include_subgraders=False)
    assert names == list(FLAGSHIP_GRADERS)
    assert set(FLAGSHIP_GRADERS) == {
        "fact_lock",
        "langleak",
        "agency_marketing",
        "anti_slop",
        "web_design_taste",
    }


@pytest.mark.parametrize(
    ("grader_name", "suite_file", "needs_train"),
    [
        ("fact_lock", "fact_lock_starter.jsonl", False),
        ("langleak", "langleak_starter.jsonl", False),
        ("agency_email", "agency_email_starter.jsonl", True),
        ("agency_social", "agency_social_starter.jsonl", True),
        ("agency_marketing", "agency_email_starter.jsonl", True),
        ("agency_marketing", "agency_social_starter.jsonl", True),
        ("anti_slop", "anti_slop_starter.jsonl", True),
        ("web_design_taste", "web_design_taste_starter.jsonl", False),
    ],
)
def test_all_starter_suites_pass_100_pct_via_api_and_cli(
    grader_name: str,
    suite_file: str,
    needs_train: bool,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    suite_path = SUITES / suite_file
    kwargs = {"train_corpus_path": TRAIN} if needs_train else {}
    rep = grade_file(grader_name, suite_path, **kwargs)
    assert rep["summary"]["n"] >= 5
    assert rep["summary"]["all_pass_count"] == rep["summary"]["n"]
    assert rep["summary"]["all_pass_pct"] == 100.0

    out_json = tmp_path / f"{grader_name}_{suite_file}.json"
    argv = ["--grader", grader_name, "--drafts", str(suite_path), "--out", str(out_json)]
    if needs_train:
        argv += ["--train-corpus", str(TRAIN)]
    rc = main(argv)
    assert rc == 0
    stdout_summary = json.loads(capsys.readouterr().out)
    assert stdout_summary["all_pass_pct"] == 100.0
    written = json.loads(out_json.read_text(encoding="utf-8"))
    assert len(written["items"]) == rep["summary"]["n"]


def test_cli_list_graders_and_fail_closed_train_corpus(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--list-graders"]) == 0
    listed = json.loads(capsys.readouterr().out)
    for g in FLAGSHIP_GRADERS:
        assert g in listed

    # Copy-checked grader without --train-corpus and without --allow-no-train-corpus must fail
    with pytest.raises(SystemExit) as excinfo:
        main(["--grader", "agency_email", "--drafts", str(SUITES / "agency_email_starter.jsonl")])
    assert excinfo.value.code == 2

    # Explicit --allow-no-train-corpus succeeds
    assert (
        main(
            [
                "--grader",
                "agency_email",
                "--drafts",
                str(SUITES / "agency_email_starter.jsonl"),
                "--allow-no-train-corpus",
            ]
        )
        == 0
    )
