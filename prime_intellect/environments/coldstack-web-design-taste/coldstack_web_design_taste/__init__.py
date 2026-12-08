"""Prime Intellect Verifiers v1 environment for ColdStack `web_design_taste`."""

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

SYSTEM_PROMPT = 'Output a single self-contained HTML5 document with an embedded <style> block and :root design tokens. Match the requested industry domain cleanly with >= 4.5:1 WCAG contrast, :focus-visible styles, reduced-motion support, and zero markdown fences, emojis, purple aurora gradients, or AI marketing slop.'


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
            "domain": row.get("domain"),
            "mode": row.get("mode"),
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
    result = grade("web_design_taste", text, domain=info.get('domain'), mode=info.get('mode', 'page'))
    return 1.0 if result["passed"] else 0.0


def gate_score(completion: Any, info: dict[str, Any] | None = None, **_: Any) -> float:
    """Diagnostic continuous metric reporting the fraction of gates passed (0.0 to 1.0)."""
    info = info or {}
    text = _completion_to_text(completion)
    result = grade("web_design_taste", text, domain=info.get('domain'), mode=info.get('mode', 'page'))
    return float(result["score"])

if vf is not None:

    class WebDesignTasteTaskData(vf.TaskData):
        """Wire task payload for `coldstack-web-design-taste`."""

        brief: str
        reference_draft: str = ""
        domain: str | None = None
        mode: str = 'page'

    class WebDesignTasteTask(vf.Task[WebDesignTasteTaskData]):
        """Deterministic `verifiers.v1` task wrapping ColdStack `web_design_taste`."""

        @vf.reward(weight=1.0)
        async def all_gates_pass(self, trace: vf.Trace) -> float:
            text = _completion_to_text(trace)
            result = grade("web_design_taste", text, domain=self.data.domain, mode=self.data.mode)
            return 1.0 if result["passed"] else 0.0

        @vf.metric
        async def gate_score(self, trace: vf.Trace) -> float:
            text = _completion_to_text(trace)
            result = grade("web_design_taste", text, domain=self.data.domain, mode=self.data.mode)
            return float(result["score"])

    class WebDesignTasteTasksetConfig(vf.TasksetConfig):
        """Configuration for `coldstack-web-design-taste` taskset."""

        dataset_path: str | None = None

    class WebDesignTasteTaskset(vf.Taskset[WebDesignTasteTask, WebDesignTasteTasksetConfig]):
        """`verifiers.v1` Taskset yielding ColdStack `web_design_taste` starter tasks."""

        def load(self) -> Iterable[WebDesignTasteTask]:
            for row in load_starter_rows(self.config.dataset_path):
                info = row["info"]
                data = WebDesignTasteTaskData(
                    id=info["id"],
                    prompt=info["brief"],
                    system_prompt=SYSTEM_PROMPT,
                    brief=info["brief"],
                    reference_draft=row["answer"],
                    domain=info.get("domain"), mode=info.get("mode") or "page", 
                )
                yield WebDesignTasteTask(data)

    __all__ = [
        "WebDesignTasteTask",
        "WebDesignTasteTaskData",
        "WebDesignTasteTaskset",
        "WebDesignTasteTasksetConfig",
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
        taskset=WebDesignTasteTasksetConfig(id="coldstack-web-design-taste", dataset_path=dataset_path),
        **kwargs,
    )
    return vf.load_environment(env_config)
