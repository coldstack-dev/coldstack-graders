# `coldstack-agency-social`

Deterministic 8-gate Prime Intellect Verifiers v1 environment for LinkedIn, X, Instagram, and Facebook agency copy with default 8-gram copy checking.

## Overview

- **Verifiers API**: Native `verifiers.v1` (`verifiers>=0.5.0`, exporting `AgencySocialTaskset` + `load_environment`)
- **Core Verifier**: `coldstack_graders` (`grader="agency_social"`)
- **Starter Dataset**: Bundled RFC-2606 synthetic starter suite (`coldstack_agency_social/data/starter.jsonl`, Apache-2.0)
- **Default Copy-Check Corpus**: Bundled `coldstack_agency_social/data/sample_train_corpus.jsonl` loaded automatically via `importlib.resources`; pass `train_corpus_path=...` to override (fails closed if missing or malformed).
- **Judge Type**: 100% deterministic pure-Python stdlib (zero LLM judge calls)

## Quickstart (`verifiers.v1`)

```bash
uv pip install ../../.. .
```

```python
import coldstack_agency_social

env = coldstack_agency_social.load_environment()
tasks = list(env.taskset)
```

## Task Scoring

| Decorator | Function | Weight | Meaning |
| --- | --- | ---: | --- |
| `@vf.reward` | `all_gates_pass` | `1.0` | Strict binary pass (`1.0` when all gates pass, `0.0` otherwise) |
| `@vf.metric` | `gate_score` | diagnostic | Fraction of passing gates (`0.0` to `1.0`) |

## License

Apache-2.0. See the repository `LICENSE` and `NOTICE` files for ColdStack attribution terms.
