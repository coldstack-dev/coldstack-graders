"""Tests for `coldstack_graders.web_design_taste` (8-Smell linter + static WCAG/focus + direction spec)."""

from __future__ import annotations

from coldstack_graders import grade
from coldstack_graders.web_design_taste import gate_direction_spec, gate_html_static, lint_ui_smells

CLEAN_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Northport Logistics Dispatch</title>
  <style>
    :root {
      --bg: #f7f9fb;
      --surface: #ffffff;
      --ink: #14202b;
      --accent: #0f5a8a;
      --border: #d5dee6;
    }
    body { margin: 0; background: var(--bg); color: var(--ink); font-family: system-ui, sans-serif; font-size: 16px; }
    main { max-width: 960px; margin: 0 auto; padding: 24px 20px; }
    .cta { display: inline-block; background: var(--accent); color: #ffffff; padding: 10px 16px; border-radius: 6px; }
    .cta:focus-visible, a:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
  </style>
</head>
<body>
  <main>
    <h1>Dock Maintenance Dispatch</h1>
    <p>Track scheduled bay inspections, lift battery swaps, and door seal repairs across every regional depot in one table.</p>
    <a class="cta" href="#queue">Open bay queue</a>
  </main>
</body>
</html>"""


def test_clean_page_passes_both_smells_and_static_gate() -> None:
    res = grade("web_design_taste", CLEAN_HTML, domain="enterprise_ops")
    assert res["passed"] is True
    assert res["smells_clean"] == 8
    assert res["static_gate"]["passed"] is True
    assert res["static_gate"]["static_contrast"] >= 4.5


def test_all_eight_ui_smells_are_caught() -> None:
    # Smell 1: monospace tactical eyebrow
    s1 = CLEAN_HTML.replace("<h1>", '<p class="eyebrow">01 // OPERATIONS</p><h1>')
    assert lint_ui_smells(s1, domain="enterprise_ops")["gates"]["smell_1_mono_eyebrow"] is False

    # Smell 2: context leakage
    s2 = CLEAN_HTML.replace("regional depot", "regional depot, 100% client-side built with React")
    assert lint_ui_smells(s2, domain="enterprise_ops")["gates"]["smell_2_context_leakage"] is False

    # Smell 3: fake telemetry
    s3 = CLEAN_HTML.replace("<h1>", '<span class="badge">SYSTEM ONLINE</span><h1>')
    assert lint_ui_smells(s3, domain="enterprise_ops")["gates"]["smell_3_fake_telemetry"] is False

    # Smell 4: purple/aurora monoculture
    s4 = CLEAN_HTML.replace("--accent: #0f5a8a;", "--accent: #6366f1;")
    assert lint_ui_smells(s4, domain="enterprise_ops")["gates"]["smell_4_purple_aurora"] is False

    # Smell 5: card inception
    s5 = CLEAN_HTML.replace(
        "</style>",
        ".card { border: 1px solid #ccc; border-radius: 8px; padding: 12px; }</style>",
    ).replace(
        "</main>",
        '<div class="card"><div class="card"><p>Nested box</p></div></div></main>',
    )
    assert lint_ui_smells(s5, domain="enterprise_ops")["gates"]["smell_5_card_inception"] is False

    # Smell 6: emoji decoration
    s6 = CLEAN_HTML.replace("Dock Maintenance", "\U0001f680 Dock Maintenance")
    assert lint_ui_smells(s6, domain="enterprise_ops")["gates"]["smell_6_emoji_decoration"] is False

    # Smell 7: marketing slop + em-dash
    s7 = CLEAN_HTML.replace("regional depot", "regional depot to supercharge seamless workflows \u2014 fast")
    assert lint_ui_smells(s7, domain="enterprise_ops")["gates"]["smell_7_marketing_slop"] is False

    # Smell 8: tasteful AI trap on non-magazine domain (warm oatmeal + editorial serif + terracotta)
    s8 = (
        CLEAN_HTML.replace("--bg: #f7f9fb;", "--bg: #fbf9f5;")
        .replace("--accent: #0f5a8a;", "--accent: #c25e3a;")
        .replace("system-ui, sans-serif", "Fraunces, Georgia, serif")
    )
    assert lint_ui_smells(s8, domain="enterprise_ops")["gates"]["smell_8_tasteful_ai_trap"] is False
    # Magazine domain allows warm paper + editorial serif without tactical // slashes
    assert lint_ui_smells(s8, domain="editorial_magazine")["gates"]["smell_8_tasteful_ai_trap"] is True


def test_static_gate_catches_wcag_focus_and_overflow_smells() -> None:
    low_contrast = CLEAN_HTML.replace("--ink: #14202b;", "--ink: #d0d4d8;")
    r_wcag = gate_html_static(low_contrast)
    assert r_wcag["passed"] is False

    no_focus = CLEAN_HTML.replace(":focus-visible", ":hover")
    r_focus = gate_html_static(no_focus)
    assert r_focus["passed"] is False

    bad_vw = CLEAN_HTML.replace("max-width: 960px;", "width: 100vw;")
    r_vw = gate_html_static(bad_vw)
    assert r_vw["passed"] is False


def test_direction_spec_mode() -> None:
    good_spec = (
        "Palette: paper surface #f8fafc, primary ink #0f172a (WCAG > 15:1), accent #0f5a8a, border #cbd5e1. "
        "Typography: clean geometric sans display heading paired with system sans body at 16px base scale. "
        "Layout: single-column 960px grid with clear vertical spacing rhythm and scannable section hierarchy."
    )
    res = grade("web_design_taste", good_spec, mode="direction")
    assert res["passed"] is True
    assert gate_direction_spec("Too short")["passed"] is False
