# `coldstack-web-design-taste`

Deterministic 8-Smell HTML/CSS/copy linter and static WCAG/focus-visible Prime Intellect Verifiers v1 environment.

## Overview

- **Verifiers API**: Native `verifiers.v1` (`verifiers>=0.5.0`, exporting `WebDesignTasteTaskset` + `load_environment`)
- **Core Verifier**: `coldstack_graders` (`grader="web_design_taste"`)
- **Starter Dataset**: Bundled RFC-2606 synthetic starter suite (`coldstack_web_design_taste/data/starter.jsonl`, Apache-2.0)
- **Judge Type**: 100% deterministic pure-Python stdlib (zero LLM judge calls)

## Quickstart (`verifiers.v1`)

```bash
uv pip install ../../.. .
```

```python
import coldstack_web_design_taste

env = coldstack_web_design_taste.load_environment()
tasks = list(env.taskset)
```

## Task Scoring

| Decorator | Function | Weight | Meaning |
| --- | --- | ---: | --- |
| `@vf.reward` | `all_gates_pass` | `1.0` | Strict binary pass (`1.0` when all gates pass, `0.0` otherwise) |
| `@vf.metric` | `gate_score` | diagnostic | Fraction of passing gates (`0.0` to `1.0`) |

## License

Apache-2.0. See the repository `LICENSE` and `NOTICE` files for ColdStack attribution terms.
