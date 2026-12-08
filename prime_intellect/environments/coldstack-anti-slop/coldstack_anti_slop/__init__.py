"""Prime Intellect Verifiers v1 environment for ColdStack `anti_slop`."""

from __future__ import annotations

import functools
import importlib.resources as importlib_resources
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from coldstack_graders import grade
from coldstack_graders._corpus import load_train_ngrams

try:
    import verifiers.v1 as vf
except ImportError:  # pragma: no cover - optional runtime dependency for pure-stdlib unit tests
    vf = None  # type: ignore[assignment]

SYSTEM_PROMPT = 'Rewrite or draft plain-English prose matching the prompt. Preserve every number, inline backtick code span, and quantitative qualifier verbatim. Avoid em-dashes, spaced en-dashes, AI cliches, formulaic openers/closers, and chat preambles.'
CORPUS_FIELDS: tuple[str, ...] = ('human_text', 'target', 'chosen', 'draft')


@functools.lru_cache(maxsize=1)
def load_default_train_ngrams() -> set[tuple[str, ...]]:
    """Load and validate the bundled synthetic reference corpus for 8-gram copy checks."""
    resource = importlib_resources.files(__package__).joinpath("data", "sample_train_corpus.jsonl")
    with importlib_resources.as_file(resource) as corpus_path:
        return load_train_ngrams(corpus_path, fields=CORPUS_FIELDS, n=8)


def resolve_train_ngrams(train_corpus_path: str | Path | None = None) -> set[tuple[str, ...]]:
    """Load custom `train_corpus_path` (fail-closed) or return the bundled default index."""
    if train_corpus_path is None:
        return load_default_train_ngrams()
    return load_train_ngrams(Path(train_corpus_path), fields=CORPUS_FIELDS, n=8)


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
            "mode": row.get("mode"),
            "register": row.get("register"),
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


def all_gates_pass(
    completion: Any,
    info: dict[str, Any] | None = None,
    *,
    train_corpus_path: str | Path | None = None,
    **_: Any,
) -> float:
    """Binary RLVR reward: 1.0 if all deterministic gates pass (including 8-gram copy check)."""
    train_ngrams = resolve_train_ngrams(train_corpus_path)
    info = info or {}
    text = _completion_to_text(completion)
    result = grade("anti_slop", text, brief=info.get('brief', ''), mode=info.get('mode', 'rewrite'), register=info.get('register'), train_ngrams=train_ngrams)
    return 1.0 if result["passed"] else 0.0


def gate_score(
    completion: Any,
    info: dict[str, Any] | None = None,
    *,
    train_corpus_path: str | Path | None = None,
    **_: Any,
) -> float:
    """Diagnostic continuous metric reporting the fraction of gates passed (0.0 to 1.0)."""
    train_ngrams = resolve_train_ngrams(train_corpus_path)
    info = info or {}
    text = _completion_to_text(completion)
    result = grade("anti_slop", text, brief=info.get('brief', ''), mode=info.get('mode', 'rewrite'), register=info.get('register'), train_ngrams=train_ngrams)
    return float(result["score"])

if vf is not None:

    class AntiSlopTaskData(vf.TaskData):
        """Wire task payload for `coldstack-anti-slop`."""

        brief: str
        reference_draft: str = ""
        mode: str = 'rewrite'
        writing_register: str | None = None

    class AntiSlopTask(vf.Task[AntiSlopTaskData]):
        """Deterministic `verifiers.v1` task wrapping ColdStack `anti_slop`."""

        def __init__(
            self,
            data: AntiSlopTaskData,
            config: Any = None,
            *,
            train_ngrams: set[tuple[str, ...]] | None = None,
        ) -> None:
            super().__init__(data, config)
            self._train_ngrams = (
                train_ngrams if train_ngrams is not None else load_default_train_ngrams()
            )
        @vf.reward(weight=1.0)
        async def all_gates_pass(self, trace: vf.Trace) -> float:
            text = _completion_to_text(trace)
            result = grade("anti_slop", text, brief=self.data.brief, mode=self.data.mode, register=self.data.writing_register, train_ngrams=self._train_ngrams)
            return 1.0 if result["passed"] else 0.0

        @vf.metric
        async def gate_score(self, trace: vf.Trace) -> float:
            text = _completion_to_text(trace)
            result = grade("anti_slop", text, brief=self.data.brief, mode=self.data.mode, register=self.data.writing_register, train_ngrams=self._train_ngrams)
            return float(result["score"])

    class AntiSlopTasksetConfig(vf.TasksetConfig):
        """Configuration for `coldstack-anti-slop` taskset."""

        dataset_path: str | None = None
        train_corpus_path: str | None = None

    class AntiSlopTaskset(vf.Taskset[AntiSlopTask, AntiSlopTasksetConfig]):
        """`verifiers.v1` Taskset yielding ColdStack `anti_slop` starter tasks."""

        def load(self) -> Iterable[AntiSlopTask]:
            train_ngrams = resolve_train_ngrams(self.config.train_corpus_path)
            for row in load_starter_rows(self.config.dataset_path):
                info = row["info"]
                data = AntiSlopTaskData(
                    id=info["id"],
                    prompt=info["brief"],
                    system_prompt=SYSTEM_PROMPT,
                    brief=info["brief"],
                    reference_draft=row["answer"],
                    mode=info.get("mode") or "rewrite", writing_register=info.get("register"), 
                )
                yield AntiSlopTask(data, train_ngrams=train_ngrams)

    __all__ = [
        "AntiSlopTask",
        "AntiSlopTaskData",
        "AntiSlopTaskset",
        "AntiSlopTasksetConfig",
        "all_gates_pass",
        "gate_score",
        "load_environment",
        "load_starter_rows", "load_default_train_ngrams", "resolve_train_ngrams",
    ]
else:  # pragma: no cover
    __all__ = [
        "all_gates_pass",
        "gate_score",
        "load_environment",
        "load_starter_rows", "load_default_train_ngrams", "resolve_train_ngrams",
    ]


def load_environment(
    dataset_path: str | None = None,
    train_corpus_path: str | None = None,
    **kwargs: Any,
) -> Any:
    """Prime Intellect Verifiers v1 entrypoint returning a configured `vf.SingleAgentEnv`."""
    resolve_train_ngrams(train_corpus_path)
    if vf is None:
        raise ImportError(
            "Install `verifiers>=0.5.0` (e.g. `pip install coldstack-graders[verifiers]`) "
            "to load this environment."
        )
    env_config = vf.SingleAgentEnvConfig(
        taskset=AntiSlopTasksetConfig(id="coldstack-anti-slop", dataset_path=dataset_path, train_corpus_path=train_corpus_path),
        **kwargs,
    )
    return vf.load_environment(env_config)
