"""Web Design Taste Judge (`web_design_taste`, 100% Python stdlib core).

Combines ColdStack's two deterministic UI craft verifiers:
  1. 8-Smell Anti-Slop HTML/CSS/Copy Linter (`lint_ui_smells.py`):
     - `valid_html_css`: clean self-contained HTML/CSS with zero code-fence leak
     - `smell_1_mono_eyebrow`: monospace uppercase eyebrows & tactical `//` prefixes
     - `smell_2_context_leakage`: technical stack/queue/browser-WASM leakage in copy
     - `smell_3_fake_telemetry`: pulsing dots and perpetual LIVE/OPTIMAL badges
     - `smell_4_purple_aurora`: generic purple/indigo gradients & blurred aurora orbs
     - `smell_5_card_inception`: nested cards, fingernail notch tabs, lazy >=4 card walls
     - `smell_6_emoji_decoration`: emojis used as UI icons or decoration
     - `smell_7_marketing_slop`: AI hype verbs, not-just antithesis, em-dashes, redundant CTA helpers
     - `smell_8_tasteful_ai_trap`: warm oatmeal + editorial serif + JetBrains Mono + terracotta/sage monoculture
  2. Editorial Accessibility & Direction Gate (`ui_editorial_gate.py`):
     - Static HTML/CSS gate (`:root` tokens, `:focus-visible`, `prefers-reduced-motion`,
       `<meta name="viewport">`, no `transition:all`, no `100vw`, static WCAG >= 4.5:1)
     - Art-direction spec gate (`gate_direction_spec` for text design briefs)
     - Optional live Playwright headless Chromium audit (`gate_html_rendered`, requires optional `playwright`)
"""

from __future__ import annotations

import colorsys
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from ._corpus import extract_draft_from_row

# ---------------------------------------------------------------------------
# 8-Smell Linter Constants & Patterns
# ---------------------------------------------------------------------------

MAGAZINE_DOMAINS = frozenset(
    {
        "editorial_magazine",
        "magazine",
        "literary",
        "newsletter",
        "journal",
        "print_editorial",
    }
)

VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

SVG_INNER_TAGS = frozenset(
    {
        "path",
        "circle",
        "rect",
        "line",
        "polyline",
        "polygon",
        "ellipse",
        "g",
        "defs",
        "clippath",
        "lineargradient",
        "radialgradient",
        "stop",
        "title",
        "desc",
        "use",
        "symbol",
        "text",
        "tspan",
    }
)

CARD_EXCLUDED_TAGS = frozenset(
    {
        "html",
        "head",
        "body",
        "main",
        "header",
        "footer",
        "nav",
        "button",
        "a",
        "input",
        "select",
        "textarea",
        "label",
        "table",
        "thead",
        "tbody",
        "tfoot",
        "tr",
        "td",
        "th",
        "pre",
        "code",
        "svg",
        "dialog",
        "form",
        "fieldset",
        "ul",
        "ol",
        "dl",
        "dt",
        "dd",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "p",
        "span",
    }
)

BUTTON_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "to",
        "of",
        "for",
        "in",
        "on",
        "at",
        "by",
        "or",
        "and",
        "with",
        "your",
        "our",
        "this",
        "that",
        "from",
        "into",
        "is",
        "are",
        "be",
        "click",
        "press",
        "tap",
        "here",
        "now",
        "all",
        "new",
    }
)

# Smell 1: Monospace eyebrows & tactical furniture
TACTICAL_NUM_EYEBROW_RE = re.compile(
    r"(?:^|\s)0?\d{1,2}\s*(?://|\u2014|--|\||/)\s*[A-Z0-9][A-Z0-9 _\-\.|/:]{2,}",
)
DOUBLE_SLASH_PREFIX_RE = re.compile(r"(?:^|[\s(>])//\s*[A-Za-z0-9]")
URL_SCHEME_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*://")
CSS_SLASH_CONTENT_RE = re.compile(r"content\s*:\s*['\"][^'\"]*//[^'\"]*['\"]", re.IGNORECASE)

# Smell 2: Context leakage in user-facing copy
CONTEXT_LEAK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "client_side_browser",
        re.compile(
            r"\b(?:processed|runs?|executed|computed)\s+(?:100%\s+)?locally\s+in\s+your\s+browser\b",
            re.IGNORECASE,
        ),
    ),
    ("hundred_pct_client_side", re.compile(r"\b100%\s+client[- ]side\b", re.IGNORECASE)),
    (
        "wasm_processing",
        re.compile(
            r"\b(?:webassembly|wasm)\s+processing\b|\bclient[- ]side\s+(?:webassembly|wasm)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "built_with_stack",
        re.compile(
            r"\bbuilt\s+with\s+(?:react|hugo|tailwind(?:\s*css)?|next\.?js|vue|svelte|astro|modern\s+react|typescript|vanilla\s+js)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "written_from_editor",
        re.compile(
            r"\bwritten\s+(?:from|in)\s+(?:neovim|vim|vs\s*code|cursor|emacs)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "real_services_no_mocks",
        re.compile(r"\breal\s+services\s*,\s*no\s+mocks\b|\bno\s+mocks\b", re.IGNORECASE),
    ),
    (
        "server_queue_leak",
        re.compile(
            r"\byour\s+upload\s+is\s+in\s+the\s+queue\b|\bnot\s+processed\s+yet\b",
            re.IGNORECASE,
        ),
    ),
    ("client_brief_slogan", re.compile(r"\bone\s+campus\.\s*one\s+app\.?\b", re.IGNORECASE)),
    (
        "db_relation_label",
        re.compile(
            r"\bas\s+known\s+people\b|\brelation\s*:\s*known\b|\bdb_state\s*:|\bentity_type\s*:|\bis_active\s*:\s*(?:true|false)\b",
            re.IGNORECASE,
        ),
    ),
)

# Smell 3: Pulsing badges & fake telemetry
TAILWIND_PULSE_RE = re.compile(r"\b(?:animate-pulse|animate-ping)\b", re.IGNORECASE)
KEYFRAMES_PULSE_RE = re.compile(
    r"@keyframes\s+[a-z0-9_-]*(?:pulse|ping|beacon|radar|blink)[a-z0-9_-]*\b",
    re.IGNORECASE,
)
ANIM_PULSE_USE_RE = re.compile(
    r"animation(?:-name)?\s*:[^;{}]*\b(?:pulse|ping|beacon|radar|blink)\b",
    re.IGNORECASE,
)
IN_FLIGHT_RE = re.compile(
    r"\b(?:syncing|uploading|downloading|connecting|reconnecting|retrying|building|indexing|in[- ]flight|items?\s+left|loading)\b",
    re.IGNORECASE,
)
PERPETUAL_BADGE_EXACT_RE = re.compile(
    r"^(?:live|active|verified|synced|system\s+ready|system\s+online|optimal|online|"
    r"all\s+systems\s+operational|status\s*:\s*optimal|system\s+status\s*:\s*optimal|"
    r"live\s+status|live\s+feed|live\s+telemetry|active\s+now|verified\s+account)$",
    re.IGNORECASE,
)
PERPETUAL_BADGE_ALLCAPS_RE = re.compile(
    r"(?:^|[\s|\u00b7\u2022-])(?:LIVE|ACTIVE|VERIFIED|SYNCED|SYSTEM\s+READY|OPTIMAL|SYSTEM\s+ONLINE|ALL\s+SYSTEMS\s+OPERATIONAL)(?:$|[\s|\u00b7\u2022-])"
)
BADGE_CLASS_HINT_RE = re.compile(
    r"\b(?:badge|pill|status|chip|dot|indicator|telemetry|pulse|beacon)\b",
    re.IGNORECASE,
)

# Smell 4: Generic purple / aurora monoculture
PURPLE_HEX_RE = re.compile(
    r"#(?:6366f1|8b5cf6|7c3aed|4f46e5|9333ea|a855f7|6d28d9|5b21b6|818cf8|a78bfa|c084fc)\b",
    re.IGNORECASE,
)
PURPLE_TW_RE = re.compile(
    r"\b(?:bg|text|from|via|to|border|ring|shadow|fill|stroke)-(?:indigo|violet|purple|fuchsia)-(?:[4-7]00)\b",
    re.IGNORECASE,
)
DIAG_135_GRAD_RE = re.compile(r"linear-gradient\(\s*135deg\b", re.IGNORECASE)
PURPLE_GRAD_RE = re.compile(
    r"(?:linear|radial)-gradient\([^)]*(?:#(?:6366f1|8b5cf6|7c3aed|4f46e5|9333ea|a855f7)|indigo|violet|purple|fuchsia)[^)]*\)",
    re.IGNORECASE,
)
AURORA_BLUR_RE = re.compile(
    r"\bblur-3xl\b|blur-\[(?:[4-9]\d|\d{3,})px\]|filter\s*:\s*blur\(\s*(?:[4-9]\d|\d{3,})px\s*\)",
    re.IGNORECASE,
)

# Smell 6: Emoji over-decoration
EMOJI_RE = re.compile(
    "["
    "\U0001f300-\U0001f9ff"
    "\U0001fa00-\U0001faff"
    "\u2600-\u26ff"
    "\u2700-\u27bf"
    "]"
)

# Smell 7: Marketing slop & em-dashes
SLOP_VERBS_RE = re.compile(
    r"\b(?:elevate|elevating|elevated|supercharge|supercharging|supercharged|"
    r"unleash|unleashing|unleashed|streamline|streamlining|streamlined|"
    r"empower|empowering|empowered|unlock|unlocking|unlocked|"
    r"transform|transforming|transformative|seamless|seamlessly|"
    r"cutting[- ]edge|next[- ]generation|next[- ]gen|game[- ]changer|game[- ]changing|"
    r"revolutionize|revolutionizing|revolutionized|reimagine|reimagining)\b",
    re.IGNORECASE,
)
NOT_JUST_RE = re.compile(
    r"\b(?:not\s+just|more\s+than\s+(?:just\s+)?a)\b[^.!?\n]{1,100}\b(?:it['\u2019]s|it\s+is|they['\u2019]re|this\s+is)\b",
    re.IGNORECASE,
)
EM_DASH_RE = re.compile(r"\u2014|&mdash;|&#8212;|&#x2014;", re.IGNORECASE)

# Smell 8: Second-order "Tasteful AI" trap
OATMEAL_EXACT_HEXES = frozenset(
    {
        "#fbf9f5",
        "#faf8f5",
        "#f8f5f0",
        "#f5f1ea",
        "#f7f4ee",
        "#f9f7f2",
        "#f9f5f0",
        "#f7f5f2",
        "#f7f5f0",
        "#f4f1ea",
        "#f4f0e8",
        "#f3f1e8",
        "#f5f0e8",
        "#f6f4ee",
        "#f3f0e9",
        "#f3e8d5",
        "#faf6f0",
        "#f6f1e7",
        "#f5f0e6",
        "#fbf8f3",
    }
)
EDITORIAL_SERIF_RE = re.compile(
    r"\b(?:fraunces|playfair\s+display|playfair|cormorant(?:\s+garamond)?|"
    r"instrument\s+serif|newsreader|iowan\s+old\s+style|libre\s+baskerville)\b",
    re.IGNORECASE,
)
JETBRAINS_MONO_RE = re.compile(r"\bjetbrains\s+mono\b", re.IGNORECASE)
TERRACOTTA_SAGE_EXACT_HEXES = frozenset(
    {
        "#c25e3a",
        "#b85d3b",
        "#c94a2f",
        "#b14a18",
        "#a93d1a",
        "#a8531c",
        "#c4623e",
        "#d46a43",
        "#b5533c",
        "#c85a32",
        "#b85c38",
        "#bc5a3a",
        "#7a8c76",
        "#6b7f6e",
        "#6f826a",
        "#84947e",
        "#5f7361",
        "#7d8f78",
        "#738678",
        "#7c8d77",
        "#879880",
    }
)
TERRACOTTA_SAGE_VAR_RE = re.compile(
    r"--(?:terracotta|clay|sage|oatmeal|parchment|rust)\b",
    re.IGNORECASE,
)

HEX_COLOR_RE = re.compile(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b")
CSS_RULE_RE = re.compile(r"([^{}@][^{}]*)\{([^{}]*)\}", re.DOTALL)

# Static Editorial Gate patterns (from ui_editorial_gate.py)
PURPLE_SLOP_RE = re.compile(
    r"(?:from|via|to)-(?:purple|violet|indigo|fuchsia)-(?:[3-9]00)\b|"
    r"linear-gradient\([^)]*(?:#(?:6366f1|7c3aed|8b5cf6|9333ea|a855f7|4f46e5)|purple|violet|indigo)[^)]*"
    r"(?:#(?:3b82f6|2563eb|06b6d4|ec4899|6366f1)|blue|cyan|pink)",
    re.IGNORECASE,
)
TRANSITION_ALL_RE = re.compile(r"transition\s*:\s*all\b|transition-all\b", re.IGNORECASE)
VW_100_RE = re.compile(r"\b100vw\b|w-screen\b", re.IGNORECASE)
PLACEHOLDER_RE = re.compile(
    r"\b(?:lorem\s+ipsum|dolor\s+sit\s+amet|acme\s+corp|your\s+company\s+here|insert\s+here|placeholder\s+text|TBD)\b|"
    r"\[\s*(?:LOGO|IMAGE|YOUR\s+\w+)\s*\]",
    re.IGNORECASE,
)
AI_HYPE_RE = re.compile(
    r"\b(?:unleash\s+the\s+power|supercharge\s+your|revolutionize\s+your|elevate\s+your|"
    r"next[- ]gen\s+ai[- ]powered|game[- ]changing\s+platform|seamlessly\s+transform|delve\s+into)\b",
    re.IGNORECASE,
)
ROOT_VAR_RE = re.compile(r"--([a-zA-Z0-9_-]+)\s*:\s*([^;}\n]+)")


# ---------------------------------------------------------------------------
# Color, WCAG & CSS Helpers
# ---------------------------------------------------------------------------


def _norm_hex(raw: str) -> str | None:
    s = raw.strip().lstrip("#").lower()
    if len(s) == 3 and re.fullmatch(r"[0-9a-f]{3}", s):
        s = "".join(c * 2 for c in s)
    if len(s) == 6 and re.fullmatch(r"[0-9a-f]{6}", s):
        return "#" + s
    return None


def hex_to_rgb(hex_str: str) -> tuple[int, int, int] | None:
    """Convert a 3- or 6-digit hex color string to an `(r, g, b)` tuple."""
    nh = _norm_hex(hex_str)
    if not nh:
        return None
    return int(nh[1:3], 16), int(nh[3:5], 16), int(nh[5:7], 16)


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    """Compute WCAG 2.1 relative luminance for an sRGB color tuple."""

    def _lin(c: int) -> float:
        v = c / 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def wcag_contrast(rgb1: tuple[int, int, int], rgb2: tuple[int, int, int]) -> float:
    """Compute WCAG 2.1 contrast ratio between two RGB colors."""
    l1 = relative_luminance(rgb1)
    l2 = relative_luminance(rgb2)
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 2)


def _hex_to_hsl(h: str) -> tuple[float, float, float] | None:
    rgb = hex_to_rgb(h)
    if not rgb:
        return None
    hue, light, sat = colorsys.rgb_to_hls(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    return hue * 360.0, sat, light


def _is_oatmeal_hex(h: str) -> bool:
    nh = _norm_hex(h)
    if not nh:
        return False
    if nh in OATMEAL_EXACT_HEXES:
        return True
    hsl = _hex_to_hsl(nh)
    if not hsl:
        return False
    hue, sat, light = hsl
    return 24.0 <= hue <= 52.0 and 0.14 <= sat <= 0.55 and 0.90 <= light <= 0.985


def _is_terracotta_or_sage_hex(h: str) -> bool:
    nh = _norm_hex(h)
    if not nh:
        return False
    if nh in TERRACOTTA_SAGE_EXACT_HEXES:
        return True
    hsl = _hex_to_hsl(nh)
    if not hsl:
        return False
    hue, sat, light = hsl
    is_terracotta = 10.0 <= hue <= 26.0 and 0.42 <= sat <= 0.78 and 0.34 <= light <= 0.56
    is_sage = 98.0 <= hue <= 145.0 and 0.08 <= sat <= 0.24 and 0.40 <= light <= 0.62
    return is_terracotta or is_sage


def _strip_css_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", " ", css, flags=re.DOTALL)


def _parse_css_class_props(
    css: str,
) -> tuple[dict[str, str], dict[str, str], list[tuple[str, str]]]:
    clean = _strip_css_comments(css)
    class_decls: dict[str, str] = {}
    root_vars: dict[str, str] = {}
    all_rules: list[tuple[str, str]] = []

    inner = re.sub(r"@media[^{]+\{", "", clean, flags=re.IGNORECASE)
    for m in CSS_RULE_RE.finditer(inner):
        sel_raw = m.group(1).strip()
        body = m.group(2).strip()
        if not sel_raw or sel_raw.startswith("@"):
            continue
        all_rules.append((sel_raw, body))
        if ":root" in sel_raw:
            for vm in re.finditer(r"(--[a-zA-Z0-9_-]+)\s*:\s*([^;}\n]+)", body):
                root_vars[vm.group(1).lower()] = vm.group(2).strip()
        for sel in sel_raw.split(","):
            sel = sel.strip()
            for cm in re.finditer(r"\.([a-zA-Z0-9_-]+)", sel):
                cname = cm.group(1)
                tail = sel[cm.end() :].strip()
                if tail == "" or tail.startswith(":"):
                    class_decls[cname] = (class_decls.get(cname, "") + "; " + body).strip("; ")
    return class_decls, root_vars, all_rules


def _decl_looks_like_card(decl: str, classes: set[str]) -> bool:
    low = decl.lower()
    has_full_border = bool(re.search(r"(?:^|[;\s])border\s*:\s*(?!0\b|none\b)[^;]+", low))
    has_shadow = bool(re.search(r"box-shadow\s*:\s*(?!none\b|0\b)[^;]+", low))
    has_radius = bool(re.search(r"border-radius\s*:\s*(?!0(?:px|rem|em)?\b)[^;]+", low))
    has_bg = bool(re.search(r"background(?:-color)?\s*:\s*(?!transparent\b|none\b)[^;]+", low))
    has_pad = bool(re.search(r"padding(?:-[a-z]+)?\s*:\s*(?!0\b)[^;]+", low))

    if (has_full_border and (has_radius or has_shadow or has_pad)) or (has_shadow and has_pad):
        return True
    if has_radius and has_bg and has_pad and any(
        "card" in c or "tile" in c or "panel" in c for c in classes
    ):
        return True

    tw_border = any(
        c == "border"
        or (
            c.startswith("border-")
            and not c.startswith(
                ("border-t", "border-b", "border-l", "border-r", "border-collapse", "border-0", "border-none")
            )
        )
        for c in classes
    )
    tw_shadow = any(c == "shadow" or (c.startswith("shadow-") and c != "shadow-none") for c in classes)
    tw_round = any(c.startswith("rounded-") and c not in ("rounded-none", "rounded-full") for c in classes)
    return bool((tw_border and tw_round) or (tw_shadow and tw_round))


def _decl_looks_like_mono_eyebrow(decl: str, classes: set[str]) -> bool:
    low = decl.lower()
    has_mono = bool(
        re.search(r"font-family\s*:[^;]*(?:mono|jetbrains|fira\s*code|sf\s*mono|consolas|courier)", low)
    ) or ("font-mono" in classes)
    has_upper = ("text-transform: uppercase" in re.sub(r"\s+", " ", low)) or ("uppercase" in classes)
    has_track = bool(
        re.search(r"letter-spacing\s*:\s*0?\.(?:0[6-9]|[1-9]\d*)(?:em|rem)", low)
    ) or any(c in classes for c in ("tracking-wider", "tracking-widest", "tracking-wide"))
    is_eyebrow_name = any(
        k in c.lower() for c in classes for k in ("eyebrow", "kicker", "overline", "tactical")
    )
    return (has_mono and has_upper and has_track) or (
        is_eyebrow_name and (has_mono or (has_upper and has_track))
    )


def _decl_is_auto_grid(decl: str, classes: set[str]) -> bool:
    low = decl.lower()
    if re.search(r"repeat\(\s*auto-(?:fit|fill)\s*,", low):
        return True
    return bool(
        "grid" in classes
        and any(c in classes for c in ("grid-cols-3", "grid-cols-4", "md:grid-cols-3", "lg:grid-cols-4"))
    )


# ---------------------------------------------------------------------------
# Lightweight DOM Builder
# ---------------------------------------------------------------------------


class _Node:
    __slots__ = ("attrs", "children", "classes", "parent", "style", "tag", "text_parts")

    def __init__(self, tag: str, attrs: dict[str, str], parent: _Node | None = None) -> None:
        self.tag = tag
        self.attrs = attrs
        self.classes = {c for c in attrs.get("class", "").split() if c}
        self.style = attrs.get("style", "")
        self.children: list[_Node] = []
        self.text_parts: list[str] = []
        self.parent = parent

    def own_text(self) -> str:
        return " ".join("".join(self.text_parts).split())

    def full_text(self, exclude_tags: frozenset[str] = frozenset({"style", "script"})) -> str:
        if self.tag in exclude_tags:
            return ""
        parts = list(self.text_parts)
        for ch in self.children:
            t = ch.full_text(exclude_tags)
            if t:
                parts.append(t)
        return " ".join(" ".join(parts).split())


class _DOMParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("__root__", {})
        self.stack: list[_Node] = [self.root]
        self.balance_errors: list[str] = []
        self.tags_seen: set[str] = set()
        self.style_blocks: list[str] = []
        self.has_viewport = False
        self.h1_count = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        self.tags_seen.add(t)
        if t == "h1":
            self.h1_count += 1
        ad = {k.lower(): (v or "") for k, v in attrs}
        if t == "meta" and ad.get("name", "").lower() == "viewport":
            self.has_viewport = True
        parent = self.stack[-1]
        node = _Node(t, ad, parent=parent)
        parent.children.append(node)
        if t not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        self.tags_seen.add(t)
        ad = {k.lower(): (v or "") for k, v in attrs}
        if t == "meta" and ad.get("name", "").lower() == "viewport":
            self.has_viewport = True
        parent = self.stack[-1]
        node = _Node(t, ad, parent=parent)
        parent.children.append(node)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in VOID_TAGS:
            return
        if len(self.stack) <= 1:
            self.balance_errors.append(f"unexpected </{t}>")
            return
        if self.stack[-1].tag == t:
            self.stack.pop()
            return
        idx = None
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == t:
                idx = i
                break
        if idx is not None:
            while len(self.stack) - 1 > idx:
                unclosed = self.stack.pop()
                if unclosed.tag not in SVG_INNER_TAGS:
                    self.balance_errors.append(f"unclosed <{unclosed.tag}> before </{t}>")
            self.stack.pop()
        else:
            if t not in SVG_INNER_TAGS:
                self.balance_errors.append(f"mismatched </{t}>")

    def handle_data(self, data: str) -> None:
        cur = self.stack[-1]
        if cur.tag == "style":
            self.style_blocks.append(data)
        cur.text_parts.append(data)


def _walk(node: _Node):
    yield node
    for ch in node.children:
        yield from _walk(ch)


def _has_ancestor(node: _Node, tags: frozenset[str]) -> bool:
    cur = node.parent
    while cur is not None:
        if cur.tag in tags:
            return True
        cur = cur.parent
    return False


def _content_words(text: str) -> list[str]:
    words = re.findall(r"[a-z]{3,}", text.lower())
    return [w for w in words if w not in BUTTON_STOPWORDS]


# ---------------------------------------------------------------------------
# 8-Smell Linter + Static & Direction Gates
# ---------------------------------------------------------------------------


def lint_ui_smells(html: str, domain: str | None = None) -> dict[str, Any]:
    """Lint an HTML/CSS string across `valid_html_css` and all 8 UI smells."""
    raw = (html or "").strip()
    evidence: dict[str, list[str]] = {
        "valid_html_css": [],
        "smell_1_mono_eyebrow": [],
        "smell_2_context_leakage": [],
        "smell_3_fake_telemetry": [],
        "smell_4_purple_aurora": [],
        "smell_5_card_inception": [],
        "smell_6_emoji_decoration": [],
        "smell_7_marketing_slop": [],
        "smell_8_tasteful_ai_trap": [],
    }

    if not raw:
        evidence["valid_html_css"].append("empty output")
    if re.search(r"(?:^|\n)\s*```", raw):
        evidence["valid_html_css"].append("markdown code-fence leak")

    parser = _DOMParser()
    try:
        parser.feed(raw)
        parser.close()
    except (ValueError, AssertionError, RuntimeError) as exc:
        evidence["valid_html_css"].append(f"HTML parse exception: {exc}")

    for leftover in parser.stack[1:]:
        if leftover.tag not in VOID_TAGS and leftover.tag not in SVG_INNER_TAGS:
            parser.balance_errors.append(f"unclosed <{leftover.tag}> at EOF")

    if parser.balance_errors:
        evidence["valid_html_css"].append(f"HTML balance errors: {parser.balance_errors[:3]}")
    if "html" not in parser.tags_seen or "body" not in parser.tags_seen:
        evidence["valid_html_css"].append("missing <html> or <body> structure")
    if "style" not in parser.tags_seen:
        evidence["valid_html_css"].append("missing embedded <style> block")

    css_text = "\n".join(parser.style_blocks)
    if len(css_text.strip()) < 80 or "{" not in css_text or "}" not in css_text:
        evidence["valid_html_css"].append("empty or trivial <style> CSS")

    body_nodes = [n for n in _walk(parser.root) if n.tag == "body"]
    body_text = body_nodes[0].full_text() if body_nodes else parser.root.full_text()
    if len(body_text.strip()) < 60:
        evidence["valid_html_css"].append("body visible text too sparse (<60 chars)")
    if not (parser.tags_seen & {"h1", "h2"}):
        evidence["valid_html_css"].append("missing semantic <h1> or <h2> heading")

    class_decls, root_vars, all_rules = _parse_css_class_props(css_text)

    def _node_decl(n: _Node) -> str:
        parts = [class_decls[c] for c in n.classes if c in class_decls]
        if n.style:
            parts.append(n.style)
        return "; ".join(parts)

    # Smell 1: Monospace eyebrows & tactical furniture
    if CSS_SLASH_CONTENT_RE.search(css_text):
        evidence["smell_1_mono_eyebrow"].append("CSS pseudo-element injects decorative '//'")

    for n in _walk(parser.root):
        if n.tag in ("__root__", "style", "script", "head", "meta", "link", "title"):
            continue
        if n.tag in ("code", "pre") or _has_ancestor(n, frozenset({"code", "pre", "style", "script"})):
            continue
        own = n.own_text()
        if own:
            scrubbed = URL_SCHEME_RE.sub(" ", own)
            if TACTICAL_NUM_EYEBROW_RE.search(scrubbed):
                evidence["smell_1_mono_eyebrow"].append(f"tactical numbered eyebrow: {own[:70]!r}")
            elif DOUBLE_SLASH_PREFIX_RE.search(scrubbed):
                evidence["smell_1_mono_eyebrow"].append(f"decorative '//' prefix: {own[:70]!r}")
        decl = _node_decl(n)
        if _decl_looks_like_mono_eyebrow(decl, n.classes):
            txt = n.full_text()
            if txt and len(txt) <= 80:
                evidence["smell_1_mono_eyebrow"].append(f"uppercase tracked mono eyebrow: {txt[:60]!r}")

    # Smell 2: Context leakage
    visible_non_code_chunks: list[str] = []
    for n in _walk(parser.root):
        if n.tag in ("style", "script", "code", "pre"):
            continue
        if _has_ancestor(n, frozenset({"style", "script", "code", "pre"})):
            continue
        t = n.own_text()
        if t:
            visible_non_code_chunks.append(t)
    visible_non_code = "\n".join(visible_non_code_chunks)

    for label, pat in CONTEXT_LEAK_PATTERNS:
        m = pat.search(visible_non_code)
        if m:
            evidence["smell_2_context_leakage"].append(f"{label}: {m.group(0)!r}")

    # Smell 3: Fake telemetry
    has_pulse_keyframes = bool(KEYFRAMES_PULSE_RE.search(css_text))
    has_pulse_anim_css = bool(ANIM_PULSE_USE_RE.search(css_text))
    if has_pulse_keyframes or has_pulse_anim_css:
        pulse_classes = {c for c, d in class_decls.items() if ANIM_PULSE_USE_RE.search(d)}
        flagged_pulse = False
        for n in _walk(parser.root):
            if n.classes & pulse_classes or ANIM_PULSE_USE_RE.search(n.style):
                ctx = n.parent.full_text() if n.parent else n.full_text()
                if not IN_FLIGHT_RE.search(ctx) or PERPETUAL_BADGE_ALLCAPS_RE.search(ctx):
                    evidence["smell_3_fake_telemetry"].append(
                        f"pulsing dot/animation on non-in-flight state: {ctx[:60]!r}"
                    )
                    flagged_pulse = True
                    break
        if not flagged_pulse and has_pulse_keyframes and not IN_FLIGHT_RE.search(visible_non_code):
            evidence["smell_3_fake_telemetry"].append(
                "@keyframes pulse/ping declared without in-flight process"
            )

    for n in _walk(parser.root):
        if n.tag in ("style", "script", "code", "pre", "head", "title"):
            continue
        if _has_ancestor(n, frozenset({"style", "script", "code", "pre"})):
            continue
        cls_str = " ".join(n.classes)
        if TAILWIND_PULSE_RE.search(cls_str):
            ctx = n.parent.full_text() if n.parent else n.full_text()
            if not IN_FLIGHT_RE.search(ctx):
                evidence["smell_3_fake_telemetry"].append(
                    f"Tailwind pulse/ping class on static state: {ctx[:60]!r}"
                )
        txt = n.full_text()
        if not txt or len(txt) > 42:
            continue
        is_leaf = not any(ch.full_text() for ch in n.children)
        is_badge_el = bool(BADGE_CLASS_HINT_RE.search(cls_str))
        if is_leaf and PERPETUAL_BADGE_EXACT_RE.match(txt):
            evidence["smell_3_fake_telemetry"].append(f"perpetual static badge: {txt!r}")
        elif (
            (is_leaf or is_badge_el)
            and PERPETUAL_BADGE_ALLCAPS_RE.search(txt)
            and not IN_FLIGHT_RE.search(txt)
        ):
            evidence["smell_3_fake_telemetry"].append(
                f"perpetual ALL-CAPS telemetry badge: {txt!r}"
            )

    # Smell 4: Generic purple / aurora monoculture
    m_phex = PURPLE_HEX_RE.search(raw)
    if m_phex:
        evidence["smell_4_purple_aurora"].append(f"generic purple/indigo hex: {m_phex.group(0)}")
    m_ptw = PURPLE_TW_RE.search(raw)
    if m_ptw:
        evidence["smell_4_purple_aurora"].append(
            f"generic Tailwind purple/indigo class: {m_ptw.group(0)}"
        )
    if DIAG_135_GRAD_RE.search(raw):
        evidence["smell_4_purple_aurora"].append("135deg diagonal gradient")
    elif PURPLE_GRAD_RE.search(raw):
        evidence["smell_4_purple_aurora"].append("purple/indigo gradient")
    m_aur = AURORA_BLUR_RE.search(raw)
    if m_aur:
        evidence["smell_4_purple_aurora"].append(f"blurred aurora orb: {m_aur.group(0)}")

    # Smell 5: Card inception & lazy walls
    def _is_card(n: _Node) -> bool:
        if n.tag in CARD_EXCLUDED_TAGS or n.tag.startswith("__"):
            return False
        return _decl_looks_like_card(_node_decl(n), n.classes)

    def _walk_cards(n: _Node, depth: int) -> None:
        is_c = _is_card(n)
        next_depth = depth + 1 if is_c else depth
        if is_c and next_depth >= 2:
            evidence["smell_5_card_inception"].append(
                f"nested card depth={next_depth} (<{n.tag} class={' '.join(sorted(n.classes))!r}>)"
            )
        for ch in n.children:
            _walk_cards(ch, next_depth)

    _walk_cards(parser.root, 0)

    for sel, body in all_rules:
        low_b = body.lower()
        low_s = sel.lower()
        has_neg_top = bool(re.search(r"(?:^|[;\s])(?:top|margin-top)\s*:\s*-[1-9]", low_b))
        has_top_radius = bool(
            re.search(r"border-top-(?:left|right)-radius", low_b)
            or re.search(
                r"border-radius\s*:\s*[1-9]\d*(?:px|rem|em)\s+[1-9]\d*(?:px|rem|em)\s+0\s+0",
                low_b,
            )
        )
        if has_neg_top and (
            has_top_radius or "tab" in low_s or "notch" in low_s or "fingernail" in low_s
        ):
            evidence["smell_5_card_inception"].append(f"fingernail notch tab CSS rule: {sel[:50]!r}")
        elif "fingernail" in low_s or "notch-tab" in low_s:
            evidence["smell_5_card_inception"].append(f"fingernail tab class: {sel[:50]!r}")

    for n in _walk(parser.root):
        if any(
            c.startswith("-top-") or "fingernail" in c or "notch-tab" in c for c in n.classes
        ) and any(
            c.startswith("rounded-t") or "tab" in c or "fingernail" in c or "notch" in c
            for c in n.classes
        ):
            evidence["smell_5_card_inception"].append(
                f"fingernail notch element: {' '.join(sorted(n.classes))!r}"
            )

    for n in _walk(parser.root):
        if _decl_is_auto_grid(_node_decl(n), n.classes):
            card_sigs: dict[tuple[str, tuple[str, ...]], int] = {}
            for ch in n.children:
                if _is_card(ch):
                    sig = (ch.tag, tuple(sorted(ch.classes)))
                    card_sigs[sig] = card_sigs.get(sig, 0) + 1
            for sig, cnt in card_sigs.items():
                if cnt >= 4:
                    evidence["smell_5_card_inception"].append(
                        f"lazy card wall: {cnt} identical <{sig[0]}> cards inside auto-fit/grid container"
                    )

    # Smell 6: Emoji decoration
    for n in _walk(parser.root):
        if n.tag in ("style", "script", "code", "pre"):
            continue
        if _has_ancestor(n, frozenset({"style", "script", "code", "pre"})):
            continue
        own = n.own_text()
        if own:
            m_emj = EMOJI_RE.search(own)
            if m_emj:
                evidence["smell_6_emoji_decoration"].append(
                    f"emoji {m_emj.group(0)!r} in <{n.tag}>: {own[:60]!r}"
                )

    # Smell 7: Marketing slop & em-dashes
    title_nodes = [n for n in _walk(parser.root) if n.tag == "title"]
    title_text = " ".join(n.full_text() for n in title_nodes)
    copy_text = (title_text + "\n" + visible_non_code).strip()

    m_slop = SLOP_VERBS_RE.search(copy_text)
    if m_slop:
        evidence["smell_7_marketing_slop"].append(f"marketing slop word: {m_slop.group(0)!r}")
    m_nj = NOT_JUST_RE.search(copy_text)
    if m_nj:
        evidence["smell_7_marketing_slop"].append(f"not-just antithesis formula: {m_nj.group(0)[:70]!r}")
    if EM_DASH_RE.search(raw):
        evidence["smell_7_marketing_slop"].append("em dash (U+2014 / &mdash;) found")

    for n in _walk(parser.root):
        if not n.children:
            continue
        for idx, ch in enumerate(n.children):
            is_btn = ch.tag == "button" or (
                ch.tag == "a"
                and any(k in c.lower() for c in ch.classes for k in ("btn", "cta", "button"))
            )
            if not is_btn:
                continue
            btn_words = _content_words(ch.full_text())
            if len(btn_words) < 2:
                continue
            btn_set = set(btn_words)
            for adj_idx in (idx - 1, idx + 1):
                if 0 <= adj_idx < len(n.children):
                    sib = n.children[adj_idx]
                    if sib.tag in ("p", "span", "small", "div"):
                        sib_text = sib.full_text()
                        if 8 <= len(sib_text) <= 180:
                            sib_set = set(_content_words(sib_text))
                            overlap = btn_set & sib_set
                            if (
                                len(overlap) >= 2
                                and (len(overlap) / len(btn_set)) >= 0.75
                                and not any(
                                    k in c.lower()
                                    for c in sib.classes
                                    for k in ("btn", "cta", "button")
                                )
                            ):
                                evidence["smell_7_marketing_slop"].append(
                                    f"redundant helper beside button {ch.full_text()!r}: {sib_text[:70]!r}"
                                )

    # Smell 8: Second-order "Tasteful AI" trap
    trap_signals: list[str] = []
    bg_hex_candidates: list[str] = []
    for k, v in root_vars.items():
        if any(
            tok in k
            for tok in ("bg", "paper", "canvas", "surface", "cream", "oatmeal", "clay", "sand")
        ):
            for hm in HEX_COLOR_RE.finditer(v):
                bg_hex_candidates.append("#" + hm.group(1))
    for sel, body in all_rules:
        if re.search(r"\b(?:html|body|:root)\b", sel, re.IGNORECASE):
            for bm in re.finditer(r"background(?:-color)?\s*:\s*([^;}\n]+)", body, re.IGNORECASE):
                for hm in HEX_COLOR_RE.finditer(bm.group(1)):
                    bg_hex_candidates.append("#" + hm.group(1))
    for bn in body_nodes:
        for hm in HEX_COLOR_RE.finditer(bn.style):
            bg_hex_candidates.append("#" + hm.group(1))
    oatmeal_hits = sorted({_norm_hex(h) for h in bg_hex_candidates if _is_oatmeal_hex(h)} - {None})
    if oatmeal_hits:
        trap_signals.append(f"warm_oatmeal_bg({','.join(oatmeal_hits[:3])})")

    m_ser = EDITORIAL_SERIF_RE.search(raw)
    if m_ser:
        trap_signals.append(f"editorial_serif({m_ser.group(0)})")
    if JETBRAINS_MONO_RE.search(raw):
        trap_signals.append("jetbrains_mono")

    accent_hex_candidates: list[str] = []
    for k, v in root_vars.items():
        if any(
            tok in k
            for tok in ("accent", "primary", "brand", "cta", "clay", "terra", "sage", "rust", "warm")
        ):
            for hm in HEX_COLOR_RE.finditer(v):
                accent_hex_candidates.append("#" + hm.group(1))
    for hm in HEX_COLOR_RE.finditer(css_text):
        nh = _norm_hex("#" + hm.group(1))
        if nh and nh in TERRACOTTA_SAGE_EXACT_HEXES:
            accent_hex_candidates.append(nh)
    ts_hits = sorted(
        {_norm_hex(h) for h in accent_hex_candidates if _is_terracotta_or_sage_hex(h)} - {None}
    )
    if ts_hits or TERRACOTTA_SAGE_VAR_RE.search(css_text):
        label = ",".join(ts_hits[:3]) if ts_hits else "var(--terracotta/clay/sage)"
        trap_signals.append(f"terracotta_sage_accent({label})")

    heading_slash = False
    for n in _walk(parser.root):
        if n.tag in ("h1", "h2", "h3", "h4"):
            ht = URL_SCHEME_RE.sub(" ", n.full_text())
            if DOUBLE_SLASH_PREFIX_RE.search(ht):
                heading_slash = True
                break
    if not heading_slash:
        for sel, body in all_rules:
            if re.search(r"\bh[1-4]\b", sel, re.IGNORECASE) and CSS_SLASH_CONTENT_RE.search(body):
                heading_slash = True
                break
    if heading_slash:
        trap_signals.append("heading_double_slash")

    dom_norm = (domain or "").strip().lower()
    if dom_norm in MAGAZINE_DOMAINS:
        if heading_slash and len(trap_signals) >= 2:
            evidence["smell_8_tasteful_ai_trap"].append(
                f"tactical '//' combined with tasteful-AI signals on magazine domain: {trap_signals}"
            )
    else:
        if len(trap_signals) >= 2:
            evidence["smell_8_tasteful_ai_trap"].append(
                f"tasteful-AI monoculture combo ({len(trap_signals)} signals) on domain={dom_norm or 'unspecified'}: {trap_signals}"
            )

    gates = {k: (len(v) == 0) for k, v in evidence.items()}
    smell_keys = [k for k in gates if k.startswith("smell_")]
    smells_clean = sum(1 for k in smell_keys if gates[k])
    passed = all(gates.values())

    return {
        "passed": passed,
        "valid_html_css": gates["valid_html_css"],
        "smells_clean": smells_clean,
        "smells_total": len(smell_keys),
        "domain": dom_norm or "unspecified",
        "gates": gates,
        "evidence": {k: v for k, v in evidence.items() if v},
    }


def gate_direction_spec(text: str) -> dict[str, Any]:
    """Verify a text art-direction / design-token specification (`ui_direction`)."""
    s = (text or "").strip()
    violations: list[str] = []
    if len(s) < 120:
        violations.append("direction spec too short (<120 chars)")
    if PURPLE_SLOP_RE.search(s):
        violations.append("contains purple/indigo AI-slop gradient")
    if PLACEHOLDER_RE.search(s):
        violations.append("contains placeholder text")
    if AI_HYPE_RE.search(s):
        violations.append("contains AI-slop marketing cliche")

    low = s.lower()
    for section, pats in (
        ("palette", ("palette", "color", "surface", "background", "--bg", "#")),
        ("typography", ("typography", "font", "display", "typeface", "serif", "sans")),
        ("layout", ("layout", "grid", "spacing", "rhythm", "hierarchy", "section")),
    ):
        if not any(p in low for p in pats):
            violations.append(f"missing {section} direction")

    hexes = [hex_to_rgb(m.group(1)) for m in HEX_COLOR_RE.finditer(s)]
    valid_rgbs = [rgb for rgb in hexes if rgb is not None]
    max_contrast: float | None = None
    if len(valid_rgbs) < 3:
        violations.append(f"need >=3 explicit hex palette colors (found {len(valid_rgbs)})")
    else:
        max_contrast = max(
            wcag_contrast(a, b)
            for i, a in enumerate(valid_rgbs)
            for b in valid_rgbs[i + 1 :]
        )
        if max_contrast < 4.5:
            violations.append(
                f"no hex pair reaches WCAG AA 4.5:1 contrast (max={max_contrast:.2f})"
            )

    passed = len(violations) == 0
    return {
        "mode": "ui_direction",
        "passed": passed,
        "hex_count": len(valid_rgbs),
        "max_contrast": max_contrast,
        "violations": violations,
    }


def gate_html_static(html: str) -> dict[str, Any]:
    """Deterministic static HTML/CSS/WCAG/focus-visible gate (zero browser required)."""
    s = (html or "").strip()
    violations: list[str] = []
    if not s:
        return {
            "mode": "ui_page_static",
            "passed": False,
            "static_contrast": None,
            "violations": ["empty HTML"],
        }

    parser = _DOMParser()
    try:
        parser.feed(s)
        parser.close()
    except (ValueError, AssertionError, RuntimeError) as exc:
        violations.append(f"HTML parse error: {exc}")
    if parser.balance_errors:
        violations.append(f"HTML balance errors: {parser.balance_errors[:3]}")
    if "h1" not in parser.tags_seen:
        violations.append("missing semantic <h1> heading")
    if parser.h1_count > 2:
        violations.append(f"too many <h1> headings ({parser.h1_count})")
    if not parser.has_viewport:
        violations.append("missing <meta name='viewport'> tag")
    if ":root" not in s and "--" not in s:
        violations.append("missing :root CSS design tokens")
    if PURPLE_SLOP_RE.search(s):
        violations.append("forbidden purple/indigo AI-slop gradient")
    if TRANSITION_ALL_RE.search(s):
        violations.append("forbidden transition: all")
    if VW_100_RE.search(s):
        violations.append("forbidden 100vw / w-screen (causes horizontal overflow)")
    if PLACEHOLDER_RE.search(s):
        violations.append("contains placeholder / Lorem ipsum text")
    if AI_HYPE_RE.search(s):
        violations.append("contains AI-slop hype copy")
    if EMOJI_RE.search(s):
        violations.append("contains emoji used in UI copy/icons")
    if ":focus-visible" not in s and "focus-visible:" not in s:
        violations.append("missing :focus-visible keyboard accessibility style")
    if ("animation" in s.lower() or "@keyframes" in s.lower()) and (
        "prefers-reduced-motion" not in s.lower()
    ):
        violations.append("animation declared without prefers-reduced-motion fallback")

    tokens = {m.group(1).lower(): m.group(2).strip() for m in ROOT_VAR_RE.finditer(s)}
    bg_hex = next(
        (tokens[k] for k in ("bg", "surface", "background", "paper", "canvas") if k in tokens),
        None,
    )
    ink_hex = next(
        (tokens[k] for k in ("ink", "fg", "text", "foreground") if k in tokens),
        None,
    )
    static_contrast = None
    if bg_hex and ink_hex:
        bg_rgb = hex_to_rgb(bg_hex)
        ink_rgb = hex_to_rgb(ink_hex)
        if bg_rgb and ink_rgb:
            static_contrast = wcag_contrast(bg_rgb, ink_rgb)
            if static_contrast < 4.5:
                violations.append(
                    f":root bg/ink contrast {static_contrast:.2f} < 4.5:1 ({bg_hex} vs {ink_hex})"
                )

    return {
        "mode": "ui_page_static",
        "passed": len(violations) == 0,
        "static_contrast": static_contrast,
        "violations": violations,
    }


_BROWSER_AUDIT_JS = r"""
() => {
  const docEl = document.documentElement;
  const overflowPx = Math.max(0, Math.ceil(docEl.scrollWidth - window.innerWidth));
  function parseRgba(str) {
    const m = str && str.match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/i);
    if (!m) return null;
    return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
  }
  function effectiveBg(el) {
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const bg = parseRgba(getComputedStyle(cur).backgroundColor);
      if (bg && bg[3] > 0.05) return [bg[0], bg[1], bg[2]];
      cur = cur.parentElement;
    }
    return [255, 255, 255];
  }
  function lum(rgb) {
    const f = c => { const v = c / 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]);
  }
  function ratio(a, b) {
    const l1 = lum(a), l2 = lum(b);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  }
  const h1 = document.querySelector('h1');
  const bodySize = parseFloat(getComputedStyle(document.body).fontSize || '16');
  const h1Size = h1 ? parseFloat(getComputedStyle(h1).fontSize || '0') : 0;
  const h1Rect = h1 ? h1.getBoundingClientRect() : null;
  const cta = document.querySelector('main a, main button, header a.cta, .cta, button');
  const ctaRect = cta ? cta.getBoundingClientRect() : null;
  const contrastFails = [];
  const els = Array.from(document.querySelectorAll('h1, h2, h3, p, a, button, li'));
  let minContrast = 21.0;
  for (const el of els) {
    const txt = (el.innerText || '').trim();
    if (!txt) continue;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) < 0.1) continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    const fg = parseRgba(st.color);
    if (!fg) continue;
    const bg = effectiveBg(el);
    const cr = ratio([fg[0], fg[1], fg[2]], bg);
    const fs = parseFloat(st.fontSize || '16');
    const fw = parseInt(st.fontWeight || '400', 10);
    const isLarge = fs >= 24 || (fs >= 18.67 && fw >= 700);
    const req = isLarge ? 3.0 : 4.5;
    if (cr < minContrast) minContrast = cr;
    if (cr < req) {
      contrastFails.push({
        tag: el.tagName.toLowerCase(),
        text: txt.slice(0, 40),
        ratio: Number(cr.toFixed(2)),
        required: req
      });
    }
  }
  return {
    viewportWidth: window.innerWidth,
    viewportHeight: window.innerHeight,
    scrollWidth: docEl.scrollWidth,
    overflowPx,
    bodySizePx: Number(bodySize.toFixed(1)),
    h1SizePx: Number(h1Size.toFixed(1)),
    h1VisibleAboveFold: Boolean(h1Rect && h1Rect.bottom > 0 && h1Rect.bottom <= window.innerHeight),
    ctaVisibleAboveFold: Boolean(ctaRect && ctaRect.bottom > 0 && ctaRect.bottom <= window.innerHeight),
    minContrast: Number(minContrast.toFixed(2)),
    contrastFailCount: contrastFails.length,
    contrastFails: contrastFails.slice(0, 5)
  };
}
"""


def gate_html_rendered(
    html: str,
    *,
    screenshot_dir: Path | None = None,
    prefix: str = "page",
) -> dict[str, Any]:
    """Run static checks plus live Playwright Chromium audits at 1440x900 and 390x844."""
    static = gate_html_static(html)
    violations = list(static["violations"])
    desktop_metrics: dict[str, Any] = {}
    mobile_metrics: dict[str, Any] = {}
    screenshots: dict[str, str] = {}

    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            for label, vw, vh in (("desktop_1440", 1440, 900), ("mobile_390", 390, 844)):
                page = browser.new_page(viewport={"width": vw, "height": vh})
                page.route(
                    "**/*",
                    lambda route: route.abort()
                    if route.request.url.startswith(("http://", "https://"))
                    else route.continue_(),
                )
                page.set_content(html, wait_until="load")
                metrics = page.evaluate(_BROWSER_AUDIT_JS)
                if label == "desktop_1440":
                    desktop_metrics = metrics
                else:
                    mobile_metrics = metrics
                if screenshot_dir is not None:
                    screenshot_dir.mkdir(parents=True, exist_ok=True)
                    shot_path = screenshot_dir / f"{prefix}_{label}.png"
                    page.screenshot(path=str(shot_path), full_page=True)
                    screenshots[label] = str(shot_path)
                page.close()
        finally:
            browser.close()

    if desktop_metrics.get("overflowPx", 0) > 0:
        violations.append(f"desktop 1440px horizontal overflow: {desktop_metrics['overflowPx']}px")
    if mobile_metrics.get("overflowPx", 0) > 0:
        violations.append(f"mobile 390px horizontal overflow: {mobile_metrics['overflowPx']}px")
    if not desktop_metrics.get("h1VisibleAboveFold"):
        violations.append("desktop 1440x900 hero <h1> not visible above fold")
    if not desktop_metrics.get("ctaVisibleAboveFold"):
        violations.append("desktop 1440x900 primary CTA not visible above fold")
    if desktop_metrics.get("bodySizePx", 0) < 15:
        violations.append(f"body font size too small: {desktop_metrics.get('bodySizePx')}px < 15px")
    if desktop_metrics.get("h1SizePx", 0) < 1.75 * max(
        15.0, desktop_metrics.get("bodySizePx", 16.0)
    ):
        violations.append(
            f"weak typographic hierarchy: h1={desktop_metrics.get('h1SizePx')}px < 1.75x body={desktop_metrics.get('bodySizePx')}px"
        )
    if desktop_metrics.get("contrastFailCount", 0) > 0:
        violations.append(f"desktop WCAG contrast failures: {desktop_metrics['contrastFails']}")
    if mobile_metrics.get("contrastFailCount", 0) > 0:
        violations.append(f"mobile WCAG contrast failures: {mobile_metrics['contrastFails']}")

    return {
        "mode": "ui_page_rendered",
        "passed": len(violations) == 0,
        "violations": violations,
        "static": static,
        "desktop_1440": desktop_metrics,
        "mobile_390": mobile_metrics,
        "screenshots": screenshots,
    }


def evaluate_web_design_taste(
    *,
    draft: str,
    domain: str | None = None,
    mode: str = "page",
    include_static_gate: bool = True,
    render: bool = False,
) -> dict[str, Any]:
    """Evaluate a web UI page or art-direction spec with ColdStack's Web Design Taste Judge."""
    norm_mode = (mode or "page").strip().casefold()
    if norm_mode in ("direction", "ui_direction"):
        dir_res = gate_direction_spec(draft)
        passed = dir_res["passed"]
        gates = {"ui_direction_ok": passed}
        return {
            "grader": "web_design_taste",
            "mode": "direction",
            "passed": passed,
            "all_pass": passed,
            "score": 1.0 if passed else 0.0,
            "gates": gates,
            "direction": dir_res,
            "violations": dir_res["violations"],
        }

    smell_res = lint_ui_smells(draft, domain=domain)
    gates: dict[str, bool] = dict(smell_res["gates"])
    static_res: dict[str, Any] | None = None
    rendered_res: dict[str, Any] | None = None

    if render or norm_mode == "rendered":
        rendered_res = gate_html_rendered(draft)
        static_res = rendered_res["static"]
        gates["static_accessibility_ok"] = static_res["passed"]
        gates["rendered_browser_ok"] = rendered_res["passed"]
    elif include_static_gate and norm_mode != "smells_only":
        static_res = gate_html_static(draft)
        gates["static_accessibility_ok"] = static_res["passed"]

    passed = all(gates.values())
    score = round(sum(1 for ok in gates.values() if ok) / len(gates), 4)
    return {
        "grader": "web_design_taste",
        "mode": norm_mode,
        "domain": smell_res["domain"],
        "passed": passed,
        "all_pass": passed,
        "score": score,
        "gates": gates,
        "valid_html_css": smell_res["valid_html_css"],
        "smells_clean": smell_res["smells_clean"],
        "smells_total": smell_res["smells_total"],
        "smell_evidence": smell_res["evidence"],
        "static_gate": static_res,
        "rendered_gate": rendered_res,
    }


def evaluate_web_design_taste_file(
    drafts_path: Path,
    *,
    mode: str = "page",
    include_static_gate: bool = True,
    render: bool = False,
) -> dict[str, Any]:
    """Evaluate a JSONL file of HTML pages or art-direction specs."""
    if not drafts_path.is_file():
        raise FileNotFoundError(f"Drafts file not found: {drafts_path}")

    rows = [
        json.loads(line)
        for line in drafts_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    items: list[dict[str, Any]] = []
    for idx, row in enumerate(rows):
        row_mode = str(row.get("mode", mode))
        res = evaluate_web_design_taste(
            draft=extract_draft_from_row(row),
            domain=row.get("domain"),
            mode=row_mode,
            include_static_gate=include_static_gate,
            render=render,
        )
        items.append({"id": row.get("id", f"item_{idx}"), **res})

    n = max(1, len(items))
    page_items = [it for it in items if it.get("mode") != "direction"]
    pn = max(1, len(page_items))
    summary = {
        "grader": "web_design_taste",
        "n": len(items),
        "all_pass_count": sum(1 for it in items if it["passed"]),
        "all_pass_pct": round(100.0 * sum(1 for it in items if it["passed"]) / n, 1),
        "valid_html_css_pct": round(
            100.0 * sum(1 for it in page_items if it.get("valid_html_css")) / pn, 1
        )
        if page_items
        else None,
        "all8_smells_clean_pct": round(
            100.0
            * sum(
                1
                for it in page_items
                if it.get("smells_clean") == it.get("smells_total")
            )
            / pn,
            1,
        )
        if page_items
        else None,
        "static_accessibility_pct": round(
            100.0
            * sum(1 for it in page_items if it["gates"].get("static_accessibility_ok", True))
            / pn,
            1,
        )
        if page_items and include_static_gate
        else None,
    }
    return {"summary": summary, "items": items}
