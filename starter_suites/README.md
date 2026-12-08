# ColdStack Open Starter Suites

Synthetic, Apache-2.0 sample suites designed for quick local testing and verification of every grader in `coldstack-graders`.

## Hygiene & Provenance Guarantees

- **100% synthetic RFC-2606 domains only** (`.example` domains exclusively).
- **Fictional phone numbers only** (`555-555-01xx` NANP reserved range).
- **Zero email addresses**, zero customer data, zero private notes, zero Claude outputs.
- **Zero em-dashes (`U+2014`)**.
- **Zero 8-gram overlap** with ColdStack's public `cold-cartridges` evaluation splits or sealed Pro holdout suites.

## Files

| Suite File | Grader | Tasks | Notes |
| --- | --- | ---: | --- |
| `fact_lock_starter.jsonl` | `fact_lock` | 6 | Prices, percentages, times, dates, promo codes, handles, RFC-2606 URLs |
| `langleak_starter.jsonl` | `langleak` | 6 | Clean English plus Latin NFKC cases (`café`, `U+212A`, `U+02B0`, `U+2163`) and brief-quoted CJK |
| `agency_email_starter.jsonl` | `agency_email` / `agency_marketing` | 6 | Covers `welcome`, `nurture`, `announcement`, and `re_engagement` |
| `agency_social_starter.jsonl` | `agency_social` / `agency_marketing` | 8 | Covers `linkedin`, `x`, `instagram`, `facebook` across all 4 voices |
| `anti_slop_starter.jsonl` | `anti_slop` | 6 | Covers `rewrite` (with backticks and qualifiers) and `direct` (`email`, `slack`, `social`) |
| `web_design_taste_starter.jsonl` | `web_design_taste` | 6 | Clean multi-domain HTML/CSS pages (`enterprise_ops`, `healthcare`, `developer_tool`, `finance`, `civic_form`, `editorial_magazine`) |
| `sample_train_corpus.jsonl` | (reference corpus) | 4 | Disjoint synthetic reference corpus for 8-gram copy detection |

## Quick Run

```bash
coldstack-grade --grader fact_lock --drafts starter_suites/fact_lock_starter.jsonl
coldstack-grade --grader langleak --drafts starter_suites/langleak_starter.jsonl
coldstack-grade --grader agency_email --drafts starter_suites/agency_email_starter.jsonl --train-corpus starter_suites/sample_train_corpus.jsonl
coldstack-grade --grader agency_social --drafts starter_suites/agency_social_starter.jsonl --train-corpus starter_suites/sample_train_corpus.jsonl
coldstack-grade --grader anti_slop --drafts starter_suites/anti_slop_starter.jsonl --train-corpus starter_suites/sample_train_corpus.jsonl
coldstack-grade --grader web_design_taste --drafts starter_suites/web_design_taste_starter.jsonl
```
