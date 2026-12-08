"""Prime Intellect Verifiers v1 environment for ColdStack `langleak`."""

from __future__ import annotations

import importlib.resources as importlib_resources
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from coldstack_graders import grade

try:
    import verifiers.v1 as vf
except ImportError:  # pragma: no cover - optional runtime dependency for pure-stdlib unit tests
    vf = None  # type: ignore[assignment]

SYSTEM_PROMPT = 'Write a clear English response matching the brief. Do not introduce stray non-Latin characters that were not requested in the brief.'


def _completion_to_text(completion: Any) -> str:
    """Extract assistant text from a `vf.Trace`, chat-message list, or raw string."""
    if hasattr(completion, "last_reply"):
        return str(completion.last_reply or "")
    if isinstance(completion, str):
        return completion
    if isinstance(completion, list):
        for msg in reversed(completion):
            if isinstance(msg, dict) and msg.get("role") == "assistant":
                return str(msg.get("content", ""))
        if completion and isinstance(completion[-1], dict):
            return str(completion[-1].get("content", ""))
    return str(completion or "")


def _read_bundled_text(filename: str) -> str:
    return (
        importlib_resources.files(__package__)
        .joinpath("data", filename)
        .read_text(encoding="utf-8")
    )


def load_starter_rows(dataset_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Load starter JSONL tasks formatted for `verifiers.v1` and standalone scoring."""
    if dataset_path is None:
        raw_text = _read_bundled_text("starter.jsonl")
    else:
        path = Path(dataset_path)
        if not path.is_file():
            raise FileNotFoundError(f"Starter dataset not found: {path}")
        raw_text = path.read_text(encoding="utf-8")

    records: list[dict[str, Any]] = []
    for idx, line in enumerate(raw_text.splitlines()):
        if not line.strip():
            continue
        row = json.loads(line)
        brief = str(row.get("brief") or row.get("input") or row.get("prompt") or "")
        info: dict[str, Any] = {
            "id": row.get("id", f"item_{idx}"),
            "brief": brief,
        }
        records.append(
            {
                "prompt": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": brief},
                ],
                "answer": str(row.get("draft", "")),
                "info": info,
            }
        )
    return records


def all_gates_pass(completion: Any, info: dict[str, Any] | None = None, **_: Any) -> float:
    """Binary RLVR reward: 1.0 if all deterministic gates pass, else 0.0."""
    info = info or {}
    text = _completion_to_text(completion)
    result = grade("langleak", text, brief=info.get('brief', ''))
    return 1.0 if result["passed"] else 0.0


def gate_score(completion: Any, info: dict[str, Any] | None = None, **_: Any) -> float:
    """Diagnostic continuous metric reporting the fraction of gates passed (0.0 to 1.0)."""
    info = info or {}
    text = _completion_to_text(completion)
    result = grade("langleak", text, brief=info.get('brief', ''))
    return float(result["score"])

if vf is not None:

    class LangleakTaskData(vf.TaskData):
        """Wire task payload for `coldstack-langleak`."""

        brief: str
        reference_draft: str = ""

    class LangleakTask(vf.Task[LangleakTaskData]):
        """Deterministic `verifiers.v1` task wrapping ColdStack `langleak`."""

        @vf.reward(weight=1.0)
        async def all_gates_pass(self, trace: vf.Trace) -> float:
            text = _completion_to_text(trace)
            result = grade("langleak", text, brief=self.data.brief)
            return 1.0 if result["passed"] else 0.0

        @vf.metric
        async def gate_score(self, trace: vf.Trace) -> float:
            text = _completion_to_text(trace)
            result = grade("langleak", text, brief=self.data.brief)
            return float(result["score"])

    class LangleakTasksetConfig(vf.TasksetConfig):
        """Configuration for `coldstack-langleak` taskset."""

        dataset_path: str | None = None

    class LangleakTaskset(vf.Taskset[LangleakTask, LangleakTasksetConfig]):
        """`verifiers.v1` Taskset yielding ColdStack `langleak` starter tasks."""

        def load(self) -> Iterable[LangleakTask]:
            for row in load_starter_rows(self.config.dataset_path):
                info = row["info"]
                data = LangleakTaskData(
                    id=info["id"],
                    prompt=info["brief"],
                    system_prompt=SYSTEM_PROMPT,
                    brief=info["brief"],
                    reference_draft=row["answer"],
                    
                )
                yield LangleakTask(data)

    __all__ = [
        "LangleakTask",
        "LangleakTaskData",
        "LangleakTaskset",
        "LangleakTasksetConfig",
        "all_gates_pass",
        "gate_score",
        "load_environment",
        "load_starter_rows",
    ]
else:  # pragma: no cover
    __all__ = [
        "all_gates_pass",
        "gate_score",
        "load_environment",
        "load_starter_rows",
    ]


def load_environment(
    dataset_path: str | None = None,
    **kwargs: Any,
) -> Any:
    """Prime Intellect Verifiers v1 entrypoint returning a configured `vf.SingleAgentEnv`."""
    if vf is None:
        raise ImportError(
            "Install `verifiers>=0.5.0` (e.g. `pip install coldstack-graders[verifiers]`) "
            "to load this environment."
        )
    env_config = vf.SingleAgentEnvConfig(
        taskset=LangleakTasksetConfig(id="coldstack-langleak", dataset_path=dataset_path),
        **kwargs,
    )
    return vf.load_environment(env_config)
