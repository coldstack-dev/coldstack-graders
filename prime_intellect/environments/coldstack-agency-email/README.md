# `coldstack-agency-email`

Deterministic 8-gate + langleak Prime Intellect Verifiers v1 environment for structured agency email and newsletter drafts with default 8-gram copy checking.

## Overview

- **Verifiers API**: Native `verifiers.v1` (`verifiers>=0.5.0`, exporting `AgencyEmailTaskset` + `load_environment`)
- **Core Verifier**: `coldstack_graders` (`grader="agency_email"`)
- **Starter Dataset**: Bundled RFC-2606 synthetic starter suite (`coldstack_agency_email/data/starter.jsonl`, Apache-2.0)
- **Default Copy-Check Corpus**: Bundled `coldstack_agency_email/data/sample_train_corpus.jsonl` loaded automatically via `importlib.resources`; pass `train_corpus_path=...` to override (fails closed if missing or malformed).
- **Judge Type**: 100% deterministic pure-Python stdlib (zero LLM judge calls)

## Quickstart (`verifiers.v1`)

```bash
uv pip install ../../.. .
```

```python
import coldstack_agency_email

env = coldstack_agency_email.load_environment()
tasks = list(env.taskset)
```

## Task Scoring

| Decorator | Function | Weight | Meaning |
| --- | --- | ---: | --- |
| `@vf.reward` | `all_gates_pass` | `1.0` | Strict binary pass (`1.0` when all gates pass, `0.0` otherwise) |
| `@vf.metric` | `gate_score` | diagnostic | Fraction of passing gates (`0.0` to `1.0`) |

## License

Apache-2.0. See the repository `LICENSE` and `NOTICE` files for ColdStack attribution terms.
