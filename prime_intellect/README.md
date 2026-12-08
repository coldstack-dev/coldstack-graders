# Prime Intellect Verifiers v1 Environments

Six namespaced Prime Intellect `verifiers.v1` (`verifiers>=0.5.0`) environment packages wrapping ColdStack's deterministic pure-Python graders (`coldstack-graders`) and synthetic RFC-2606 starter suites.

## Included Environments

| Directory | Package & Taskset Export | Wrapped Grader | Default Copy Check | Starter Tasks |
| --- | --- | --- | :---: | ---: |
| `environments/coldstack-fact-lock/` | `coldstack_fact_lock:FactLockTaskset` | `fact_lock` | n/a | 6 |
| `environments/coldstack-langleak/` | `coldstack_langleak:LangleakTaskset` | `langleak` | n/a | 6 |
| `environments/coldstack-agency-email/` | `coldstack_agency_email:AgencyEmailTaskset` | `agency_email` | Active (bundled corpus) | 6 |
| `environments/coldstack-agency-social/` | `coldstack_agency_social:AgencySocialTaskset` | `agency_social` | Active (bundled corpus) | 8 |
| `environments/coldstack-anti-slop/` | `coldstack_anti_slop:AntiSlopTaskset` | `anti_slop` | Active (bundled corpus) | 6 |
| `environments/coldstack-web-design-taste/` | `coldstack_web_design_taste:WebDesignTasteTaskset` | `web_design_taste` | n/a | 6 |

## Local Installation & Verification

All six wheels use isolated Python package namespaces (`<module>/data/starter.jsonl` loaded via `importlib.resources`) and can be installed together in one environment with zero file collisions:

```bash
uv pip install .
uv pip install prime_intellect/environments/*
```

```python
import coldstack_fact_lock

env = coldstack_fact_lock.load_environment()
tasks = list(env.taskset)
```

## Task Scoring Design

Each `vf.Task` subclass registers deterministic, zero-LLM-judge scoring hooks:

- **Primary binary pass reward (`@vf.reward(weight=1.0)` `all_gates_pass`)**: returns `1.0` only when every deterministic gate passes, `0.0` otherwise.
- **Diagnostic continuous metric (`@vf.metric` `gate_score`)**: records the fraction of individual gates passed (`0.0` to `1.0`) without distorting binary RLVR optimization.

All environments ship with Apache-2.0 RFC-2606 starter suites only. Larger private-holdout evaluation suites are described in ColdStack's proposed Sealed Pro Grader Catalog specification.
