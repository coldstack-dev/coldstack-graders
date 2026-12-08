"""Command-line interface for `coldstack-grade`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .api import GRADERS, grade_file, resolve_grader_name


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for `coldstack-grade`."""
    ap = argparse.ArgumentParser(
        prog="coldstack-grade",
        description="Deterministic pure-Python verifier CLI for ColdStack Open Starter Graders.",
    )
    ap.add_argument(
        "--list-graders",
        action="store_true",
        help="List all available graders and exit.",
    )
    ap.add_argument(
        "--grader",
        type=str,
        default=None,
        help="Grader name (fact_lock, langleak, agency_marketing, agency_email, agency_social, anti_slop, web_design_taste).",
    )
    ap.add_argument(
        "--drafts",
        type=Path,
        default=None,
        help="Path to JSONL file of candidate drafts.",
    )
    ap.add_argument(
        "--train-corpus",
        type=Path,
        default=None,
        help="Path to reference training JSONL for 8-gram copy detection (required for copy-checked graders unless --allow-no-train-corpus is set).",
    )
    ap.add_argument(
        "--allow-no-train-corpus",
        action="store_true",
        help="Explicitly disable 8-gram copy checking for copy-checked graders.",
    )
    ap.add_argument(
        "--channel",
        choices=("auto", "email", "social"),
        default="auto",
        help="Channel override for `agency_marketing` (default: auto).",
    )
    ap.add_argument(
        "--mode",
        type=str,
        default=None,
        help="Optional mode override (`rewrite`/`direct` for `anti_slop`; `page`/`direction`/`smells_only`/`rendered` for `web_design_taste`).",
    )
    ap.add_argument(
        "--min-rhythm-cv",
        type=float,
        default=None,
        help="Override minimum sentence-length CV threshold for marketing/anti_slop graders.",
    )
    ap.add_argument(
        "--no-static-gate",
        action="store_true",
        help="For `web_design_taste`, run only the 8-Smell linter without static WCAG/focus checks.",
    )
    ap.add_argument(
        "--render",
        action="store_true",
        help="For `web_design_taste`, run live Playwright Chromium audits (requires optional `playwright`).",
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional path to write full JSON evaluation report (summary + per-item diagnostics).",
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `coldstack-grade`."""
    ap = build_parser()
    args = ap.parse_args(argv)

    if args.list_graders:
        payload = {
            name: {
                "title": meta["title"],
                "requires_train_corpus": meta["requires_train_corpus"],
                "summary": meta["summary"],
            }
            for name, meta in GRADERS.items()
        }
        print(json.dumps(payload, indent=2))
        return 0

    if not args.grader:
        ap.error("--grader is required unless --list-graders is passed")
    if args.drafts is None:
        ap.error("--drafts is required unless --list-graders is passed")

    try:
        canonical = resolve_grader_name(args.grader)
    except ValueError as exc:
        ap.error(str(exc))

    meta = GRADERS[canonical]
    if meta["requires_train_corpus"] and args.train_corpus is None and not args.allow_no_train_corpus:
        ap.error(
            f"--train-corpus is required for grader {canonical!r} "
            "(or pass --allow-no-train-corpus explicitly)"
        )

    kwargs: dict[str, Any] = {}
    if canonical == "agency_marketing" and args.channel != "auto":
        kwargs["channel"] = args.channel
    if canonical in ("agency_marketing", "agency_email", "agency_social", "anti_slop") and args.min_rhythm_cv is not None:
        kwargs["min_rhythm_cv"] = args.min_rhythm_cv
    if canonical == "anti_slop" and args.mode is not None:
        kwargs["mode"] = args.mode
    if canonical == "web_design_taste":
        if args.mode is not None:
            kwargs["mode"] = args.mode
        if args.no_static_gate:
            kwargs["include_static_gate"] = False
        if args.render:
            kwargs["render"] = True

    try:
        report = grade_file(
            canonical,
            args.drafts,
            train_corpus_path=args.train_corpus,
            **kwargs,
        )
    except (FileNotFoundError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
