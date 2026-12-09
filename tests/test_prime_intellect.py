"""Tests validating all 6 namespaced Prime Intellect Verifiers v1 packages."""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import inspect
import json
import sys
import tomllib
import types
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
SUITES_DIR = ROOT / "starter_suites"
ENVS_DIR = ROOT / "prime_intellect" / "environments"

EXPECTED_ENVS = [
    ("coldstack-fact-lock", "coldstack_fact_lock", "FactLock", "fact_lock_starter.jsonl", False),
    ("coldstack-langleak", "coldstack_langleak", "Langleak", "langleak_starter.jsonl", False),
    ("coldstack-agency-email", "coldstack_agency_email", "AgencyEmail", "agency_email_starter.jsonl", True),
    ("coldstack-agency-social", "coldstack_agency_social", "AgencySocial", "agency_social_starter.jsonl", True),
    ("coldstack-anti-slop", "coldstack_anti_slop", "AntiSlop", "anti_slop_starter.jsonl", True),
    ("coldstack-web-design-taste", "coldstack_web_design_taste", "WebDesignTaste", "web_design_taste_starter.jsonl", False),
]


def _make_fake_verifiers_v1() -> tuple[types.ModuleType, types.ModuleType]:
    root_mod = types.ModuleType("verifiers")
    v1_mod = types.ModuleType("verifiers.v1")

    class FakeTaskData:
        def __init__(self, **kwargs: Any) -> None:
            for k, v in kwargs.items():
                setattr(self, k, v)

    class FakeTask:
        def __class_getitem__(cls, _item: Any) -> type[FakeTask]:
            return cls

        def __init__(self, data: Any, config: Any = None) -> None:
            self.data = data
            self.config = config

    class FakeTasksetConfig:
        def __init__(self, **kwargs: Any) -> None:
            for k, v in kwargs.items():
                setattr(self, k, v)

    class FakeTaskset:
        def __class_getitem__(cls, _item: Any) -> type[FakeTaskset]:
            return cls

        def __init__(self, config: Any) -> None:
            self.config = config

        def __iter__(self) -> Any:
            return iter(self.load())  # type: ignore[attr-defined]

    class FakeSingleAgentEnvConfig:
        def __init__(self, *, taskset: Any, **kwargs: Any) -> None:
            self.taskset = taskset
            self.kwargs = kwargs

    class FakeSingleAgentEnv:
        def __init__(self, config: Any, taskset: Any) -> None:
            self.config = config
            self.taskset = taskset

    def fake_reward(func: Any = None, *, weight: float = 1.0) -> Any:
        def _dec(fn: Any) -> Any:
            fn._vf_weight = weight
            return fn

        return _dec(func) if func is not None else _dec

    def fake_metric(func: Any) -> Any:
        func._vf_metric = True
        return func

    def fake_load_environment(env_config: Any) -> FakeSingleAgentEnv:
        mod_name = env_config.taskset.id.replace("-", "_")
        mod = importlib.import_module(mod_name)
        ts_cls = next(
            getattr(mod, name)
            for name in mod.__all__
            if isinstance(getattr(mod, name, None), type)
            and issubclass(getattr(mod, name), FakeTaskset)
        )
        return FakeSingleAgentEnv(env_config, ts_cls(env_config.taskset))

    v1_mod.TaskData = FakeTaskData  # type: ignore[attr-defined]
    v1_mod.Task = FakeTask  # type: ignore[attr-defined]
    v1_mod.TasksetConfig = FakeTasksetConfig  # type: ignore[attr-defined]
    v1_mod.Taskset = FakeTaskset  # type: ignore[attr-defined]
    v1_mod.SingleAgentEnvConfig = FakeSingleAgentEnvConfig  # type: ignore[attr-defined]
    v1_mod.SingleAgentEnv = FakeSingleAgentEnv  # type: ignore[attr-defined]
    v1_mod.Trace = object  # type: ignore[attr-defined]
    v1_mod.reward = fake_reward  # type: ignore[attr-defined]
    v1_mod.metric = fake_metric  # type: ignore[attr-defined]
    v1_mod.load_environment = fake_load_environment  # type: ignore[attr-defined]
    root_mod.v1 = v1_mod  # type: ignore[attr-defined]
    return root_mod, v1_mod


@pytest.mark.parametrize(("pkg_dir", "mod_name", "cls_prefix", "suite_file", "uses_corpus"), EXPECTED_ENVS)
def test_prime_intellect_environment_structure_and_rewards(
    pkg_dir: str,
    mod_name: str,
    cls_prefix: str,
    suite_file: str,
    uses_corpus: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_path = ENVS_DIR / pkg_dir
    pkg_path = env_path / mod_name
    assert (env_path / "pyproject.toml").is_file()
    assert (env_path / "README.md").is_file()
    assert (pkg_path / "__init__.py").is_file()
    assert (pkg_path / "data" / "starter.jsonl").is_file()

    # Bundled starter.jsonl must be byte-identical to starter_suites/<suite_file>
    assert (pkg_path / "data" / "starter.jsonl").read_bytes() == (
        SUITES_DIR / suite_file
    ).read_bytes()

    if uses_corpus:
        assert (pkg_path / "data" / "sample_train_corpus.jsonl").read_bytes() == (
            SUITES_DIR / "sample_train_corpus.jsonl"
        ).read_bytes()

    # Validate PEP-621 pyproject.toml and verifiers>=0.5.0 wheel metadata
    meta = tomllib.loads((env_path / "pyproject.toml").read_text(encoding="utf-8"))
    assert meta["project"]["name"] == pkg_dir
    assert meta["project"]["license"]["text"] == "Apache-2.0"
    assert meta["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == [mod_name]
    assert "verifiers>=0.5.0" in meta["project"]["dependencies"]
    assert any(dep.startswith("coldstack-graders") for dep in meta["project"]["dependencies"])

    # Inject fake verifiers.v1 if real verifiers is not installed in the base pure-stdlib test env
    if importlib.util.find_spec("verifiers") is None or importlib.util.find_spec("verifiers.v1") is None:
        fake_root, fake_v1 = _make_fake_verifiers_v1()
        monkeypatch.setitem(sys.modules, "verifiers", fake_root)
        monkeypatch.setitem(sys.modules, "verifiers.v1", fake_v1)

    monkeypatch.syspath_prepend(str(env_path))
    sys.modules.pop(mod_name, None)
    mod = importlib.import_module(mod_name)

    assert f"{cls_prefix}Taskset" in mod.__all__
    rows = mod.load_starter_rows()
    assert len(rows) >= 5
    for row in rows:
        chat_completion = [{"role": "assistant", "content": row["answer"]}]
        assert mod.all_gates_pass(chat_completion, info=row["info"]) == 1.0
        assert mod.gate_score(row["answer"], info=row["info"]) == 1.0

    # Verify load_environment() yields Task instances and scores completions via Task methods
    env = mod.load_environment()
    tasks = list(env.taskset)
    assert len(tasks) == len(rows)

    class _ReplyStub:
        def __init__(self, text: str) -> None:
            self.last_reply = text

    for task, row in zip(tasks, rows, strict=True):
        assert task.data.id == row["info"]["id"]
        assert inspect.iscoroutinefunction(task.all_gates_pass)
        assert inspect.iscoroutinefunction(task.gate_score)
        assert asyncio.run(task.all_gates_pass(_ReplyStub(row["answer"]))) == 1.0
        assert asyncio.run(task.gate_score(_ReplyStub(row["answer"]))) == 1.0

    # Verify default 8-gram copy checking is active AND custom train_corpus_path fails closed
    if uses_corpus:
        copied_snippet = (
            "Granite Fork Bakery starts oven preheating before dawn every Wednesday."
        )
        first_task, first_row = tasks[0], rows[0]
        contaminated = first_row["answer"] + "\n\n" + copied_snippet
        assert asyncio.run(first_task.all_gates_pass(_ReplyStub(contaminated))) == 0.0
        assert mod.all_gates_pass(contaminated, info=first_row["info"]) == 0.0

        with pytest.raises(FileNotFoundError):
            mod.load_environment(train_corpus_path=str(tmp_path / "does_not_exist.jsonl"))

        bad_corpus = tmp_path / "bad_corpus.jsonl"
        bad_corpus.write_text('{"target": []}\n', encoding="utf-8")
        with pytest.raises(TypeError):
            mod.load_environment(train_corpus_path=str(bad_corpus))

        exact_corpus = tmp_path / "exact_corpus.jsonl"
        exact_corpus.write_text(
            json.dumps({"target": first_row["answer"]}) + "\n",
            encoding="utf-8",
        )
        custom_env = mod.load_environment(train_corpus_path=str(exact_corpus))
        custom_tasks = list(custom_env.taskset)
        assert asyncio.run(custom_tasks[0].all_gates_pass(_ReplyStub(first_row["answer"]))) == 0.0
