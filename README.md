# ColdStack Graders (Open Starter Pack)

Deterministic, zero-LLM-judge Python verifiers used to evaluate and train ColdStack's open specialist cartridges.

- **Pure Python standard library core**: zero heavy runtime dependencies, instant offline execution, and bit-for-bit reproducible scoring.
- **5 flagship graders**: `fact_lock`, `langleak`, `agency_marketing` (`agency_email` + `agency_social`), `anti_slop`, and `web_design_taste`.
- **RFC-2606 synthetic starter suites**: 38 clean `.example` / `555-555-01xx` tasks across all graders with zero customer data and zero overlap with sealed holdouts.
- **Prime Intellect Verifiers Hub ready**: 6 pre-packaged `verifiers` environments under `prime_intellect/environments/`.
- **Apache-2.0 licensed**: commercial-safe with ColdStack `LICENSE` and `NOTICE`.

## Included Graders

| Grader | CLI Name | What It Verifies |
| --- | --- | --- |
| **Fact-Lock Verifier** | `fact_lock` | Exact numbers, prices, percentages, times, month+day dates, Unicode-bounded promo codes, RFC-3986 host-case-folded URLs (rejecting `.evil`, `@` userinfo, nested `?dest=`, and path case drift), handles, emails, and zero invented figures. |
| **Language-Drift Gate** | `langleak` | NFKC-first `L*` and `Nl` Unicode non-Latin script detector catching stray CJK, Cyrillic, Arabic, Bengali, Devanagari, Thai, Hebrew, Greek, Tamil, Runic (`U+16EE`), and CJK square symbols (`U+337F`), while passing `café`, `U+02B0`, `U+212A`, and `U+2163`. |
| **Agency Marketing Rubric** | `agency_marketing` (`agency_email`, `agency_social`) | 8-gate agency email/newsletter rubric (`Subject:`/`Preview:`/body structure, fact-lock, zero em-dashes, zero AI slop/sales cliches/emojis, word bands, single clean CTA, rhythm + fail-closed 8-gram copy check, `langleak`) and 8-gate social caption rubric across LinkedIn, X, Instagram, and Facebook. |
| **Anti-Slop Scorer** | `anti_slop` | 9-gate plain-English rewrite and direct-writing evaluator enforcing numeric retention, zero em-dashes, zero AI slop/antithesis, zero chat preamble, concise length bands, 100% inline-code backtick lock, 100% quantitative qualifier lock, natural sentence rhythm, and fail-closed 8-gram copy checking. |
| **Web Design Taste Judge** | `web_design_taste` | 8-Smell HTML/CSS/copy linter (`valid_html_css` plus monospace eyebrows, context leakage, fake telemetry, purple aurora monoculture, card inception, emoji icons, marketing slop, and tasteful-AI monoculture) combined with static WCAG contrast, `:focus-visible`, `prefers-reduced-motion`, direction-spec checks, and optional live Playwright Chromium rendering. |

## Install

```bash
pip install -e .
```

Optional extras:

```bash
# Live headless Chromium rendering for web_design_taste (--render)
pip install -e ".[playwright]"

# Prime Intellect Verifiers Hub integration
pip install -e ".[verifiers]"

# Development and test tooling
pip install -e ".[dev]"
```

## Quickstart: Unified CLI (`coldstack-grade`)

List all registered graders:

```bash
coldstack-grade --list-graders
```

Grade the bundled RFC-2606 starter suites:

```bash
coldstack-grade --grader fact_lock --drafts starter_suites/fact_lock_starter.jsonl
coldstack-grade --grader langleak --drafts starter_suites/langleak_starter.jsonl
coldstack-grade --grader agency_email --drafts starter_suites/agency_email_starter.jsonl --train-corpus starter_suites/sample_train_corpus.jsonl
coldstack-grade --grader agency_social --drafts starter_suites/agency_social_starter.jsonl --train-corpus starter_suites/sample_train_corpus.jsonl
coldstack-grade --grader anti_slop --drafts starter_suites/anti_slop_starter.jsonl --train-corpus starter_suites/sample_train_corpus.jsonl
coldstack-grade --grader web_design_taste --drafts starter_suites/web_design_taste_starter.jsonl
```

Copy-checked graders (`agency_marketing`, `agency_email`, `agency_social`, `anti_slop`) fail closed when `--train-corpus` is omitted, missing, empty, or malformed. Pass `--allow-no-train-corpus` explicitly if you want to skip 8-gram training copy checks during local iteration.

## Stranger Test: Does It Just Work Out of the Box? (`coldstack-stranger-test`)

Test any model the way a stranger would: an empty system prompt, a casual one-line user message, and one pass at `temperature=0.75`, `top_p=0.95`, `cache_prompt=false`. No retries, no hidden rules.

Against a running `llama-server` (or any OpenAI-compatible endpoint):

```bash
coldstack-stranger-test --endpoint http://127.0.0.1:8080/v1/chat/completions --task email --out report.json
```

Or download a Hugging Face GGUF, verify it against the repo's `SHA256SUMS`, start `llama-server`, and test it in one command:

```bash
coldstack-stranger-test --hf-repo Coldstack/email-newsletter-v1-9b --download-dir models --task email
```

Without `--revision`, the command pins the repo's current commit SHA and prints it. Pass `--revision <40-character commit SHA>` to reproduce an exact run. If the repo ships a LoRA adapter (`*.adapter.gguf`, or pass `--lora`), add `--base-model <base model GGUF>` and the adapter loads with `llama-server --lora`.

The download fails closed on a missing or mismatched SHA-256 and only follows redirects to `huggingface.co` and `hf.co` hosts over HTTPS.

Built-in prompt sets: `general`, `email`, `social`, `rewrite`, `compactor`, `ui`. Bring your own with `--prompts-jsonl` (one `{"id": ..., "prompt": ...}` per line).

Every response must pass all gates:

| Gate | Fails when |
| --- | --- |
| `non_empty_visible` | Visible reply is shorter than `--min-words` (catches blank thinking loops) |
| `zero_think_leak` | A raw `<think>` or `</think>` tag shows up in the reply |
| `max_thinking_words` | Reasoning runs past `--max-thinking-words` (default 300) |
| `clean_stop` | `finish_reason` is not `stop` (catches cut-off replies) |
| `zero_em_dash` | The reply contains an em dash (U+2014) |
| `zero_langleak` | Stray non-Latin script appears (`langleak`) |
| `zero_ai_slop` | AI slop words, "not X, but Y" phrasing, chat preambles, "As an AI", or stock openers and sign-offs appear (`anti_slop`) |
| `exact_numbers_preserved` | The prompt has numbers and the reply drops or invents any (`fact_lock`) |

The command prints a summary table, writes the full JSON report with `--out`, and exits `0` on PASS, `1` on FAIL, and `2` on errors.

## Quickstart: Python API

```python
from coldstack_graders import grade, grade_file, list_graders

print(list_graders())

result = grade(
    "fact_lock",
    brief="Save 15% with code VALVE15 at alder-plumbing.example/flush through Jun 14.",
    draft="Use code VALVE15 for 15% off at alder-plumbing.example/flush through Jun 14.",
)
assert result["passed"] is True
assert result["score"] == 1.0

report = grade_file("langleak", "starter_suites/langleak_starter.jsonl")
print(report["summary"])
```

## Prime Intellect Verifiers v1 Packaging

Six standalone `verifiers.v1` (`verifiers>=0.5.0`) environment packages live in `prime_intellect/environments/`:

- `coldstack-fact-lock`
- `coldstack-langleak`
- `coldstack-agency-email`
- `coldstack-agency-social`
- `coldstack-anti-slop`
- `coldstack-web-design-taste`

See `prime_intellect/README.md` for local wheel installation and `verifiers.v1` usage.

## Running Tests & Linting

```bash
pytest -v
uvx ruff check .
```

## Need Full Private-Holdout Evaluation Suites?

This open repository ships the deterministic grader engines and small RFC-2606 starter suites under Apache-2.0. Larger sealed private-holdout suites and custom domain-rubric licensing for AI labs and evaluation teams are documented in ColdStack's Sealed Pro Grader Catalog.

## License & Attribution

Licensed under the Apache License, Version 2.0. See `LICENSE` and `NOTICE`.
