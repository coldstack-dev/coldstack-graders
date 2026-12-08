"""Public-safe hygiene, zero-em-dash, cache-cleanliness, and LICENSE/NOTICE integrity tests."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = REPO_ROOT.parent if (REPO_ROOT.parent / "sealed-pro-catalog").is_dir() else REPO_ROOT

EXPECTED_LICENSE_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
EXPECTED_NOTICE_SHA256 = "29b45435ae08f7c527bb4929661e90e95e9d5411bbd5b723d9e9af09e8519f16"

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
REAL_PHONE_RE = re.compile(r"\b(?!555[-.\s]555[-.\s]01\d{2})\d{3}[-.\s]\d{3}[-.\s]\d{4}\b")
ABS_HOST_PATH_RE = re.compile(r"(?:^|[\s\"'`(\[])/(?:mnt|home|Users)/[A-Za-z0-9._-]+")
UNMEASURED_CLAIMS_RE = re.compile(
    r"(?i)\b(?:"
    r"high-conversion|10-second|zero\s+manual\s+sales\s+friction|"
    r"high\s+inbound\s+visibility|highest\s+grant\s+roi|"
    r"easiest,\s+highest-leverage"
    r")\b"
)
PAID_AUDIT_SCORECARD_RE = re.compile(r"(?i)\b(?:paid\s+audit|paid\s+scorecard|buy\s+an?\s+audit)\b")

CACHE_DIR_NAMES = frozenset({"__pycache__", ".pytest_cache", ".ruff_cache", "dist", "build"})
TEXT_SUFFIXES = frozenset({".py", ".md", ".toml", ".json", ".jsonl", ".txt"})


def _iter_workspace_text_files() -> list[Path]:
    out: list[Path] = []
    for p in WORKSPACE_ROOT.rglob("*"):
        if not p.is_file():
            continue
        if any(part in CACHE_DIR_NAMES or part == ".venv" for part in p.parts):
            continue
        if p.suffix in TEXT_SUFFIXES or p.name in ("LICENSE", "NOTICE"):
            out.append(p)
    return sorted(out)


def test_exact_coldstack_license_and_notice_integrity() -> None:
    expected = {
        "LICENSE": EXPECTED_LICENSE_SHA256,
        "NOTICE": EXPECTED_NOTICE_SHA256,
    }
    for fname, expected_sha in expected.items():
        dst = REPO_ROOT / fname
        assert dst.is_file(), f"Missing {fname}"
        dst_hash = hashlib.sha256(dst.read_bytes()).hexdigest()
        assert dst_hash == expected_sha, f"{fname} digest mismatch: {dst_hash}"

    canonical_dir = os.environ.get("COLDSTACK_CANONICAL_LICENSE_DIR")
    if canonical_dir:
        cdir = Path(canonical_dir)
        for fname in ("LICENSE", "NOTICE"):
            src = cdir / fname
            if src.is_file():
                assert (REPO_ROOT / fname).read_bytes() == src.read_bytes()


def test_zero_literal_em_dashes_across_all_workspace_files() -> None:
    offenders: list[str] = []
    for p in _iter_workspace_text_files():
        if "\u2014" in p.read_text(encoding="utf-8"):
            offenders.append(str(p.relative_to(WORKSPACE_ROOT)))
    assert offenders == [], f"Literal em-dash (U+2014) found in: {offenders}"


def test_starter_suites_and_pyproject_zero_emails_and_zero_real_phones() -> None:
    for toml_path in sorted(REPO_ROOT.rglob("pyproject.toml")):
        raw_toml = toml_path.read_text(encoding="utf-8")
        assert EMAIL_RE.search(raw_toml) is None, f"Contact email found in {toml_path}"

    suites_dir = REPO_ROOT / "starter_suites"
    for jf in sorted(suites_dir.glob("*.jsonl")):
        raw = jf.read_text(encoding="utf-8")
        assert EMAIL_RE.search(raw) is None, f"Email address found in starter suite {jf.name}"
        assert REAL_PHONE_RE.search(raw) is None, f"Non-555-555-01xx phone found in {jf.name}"
        for line in raw.splitlines():
            if not line.strip():
                continue
            assert isinstance(json.loads(line), dict)


def test_generic_hygiene_and_optional_external_denylist_without_self_exclusion() -> None:
    # Optional external denylist file for pre-release internal sweeps (keeps public tests clean).
    denylist_terms: list[str] = []
    denylist_env = os.environ.get("COLDSTACK_HYGIENE_DENYLIST_FILE")
    if denylist_env:
        dpath = Path(denylist_env)
        if not dpath.is_file():
            raise FileNotFoundError(f"Denylist file not found: {dpath}")
        denylist_terms = [
            ln.strip().casefold()
            for ln in dpath.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]

    for p in _iter_workspace_text_files():
        txt = p.read_text(encoding="utf-8")
        assert ABS_HOST_PATH_RE.search(txt) is None, f"Hardcoded host path found in {p}"
        if p.suffix != ".py":
            assert UNMEASURED_CLAIMS_RE.search(txt) is None, f"Unmeasured claim in {p}"
            assert PAID_AUDIT_SCORECARD_RE.search(txt) is None, f"Vetoed audit/scorecard offer in {p}"
        if denylist_terms:
            low = txt.casefold()
            for term in denylist_terms:
                assert term not in low, f"External denylist match found in {p}"


def test_sealed_pro_catalog_json_valid_and_explicitly_labeled() -> None:
    cat_path = WORKSPACE_ROOT / "sealed-pro-catalog" / "catalog.json"
    if not cat_path.is_file():
        return
    data = json.loads(cat_path.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert data["pro_specification_status"] == "proposed_specification"
    assert len(data["pro_suites"]) == 6
    assert len(data["proof_index"]) == 6
    for suite in data["pro_suites"]:
        assert suite["status"] == "proposed_specification"
    ids = {row["cartridge_id"] for row in data["proof_index"]}
    assert ids == {
        "email-newsletter-v1-9b",
        "social-captions-v1-9b",
        "anti-slop-editor-v2-9b",
        "ui-editorial-v2-9b",
        "diff-patch-v1-27b",
        "doc-extract-v1-9b",
    }
