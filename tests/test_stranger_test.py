from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from coldstack_graders import stranger_test as st

GOOD = "Keep basil in bright light, water when the top inch of soil is dry, and pinch off flower buds early."


def _resp(content: str, *, reasoning: str = "", finish: str = "stop") -> dict:
    return {
        "choices": [{"message": {"content": content, "reasoning_content": reasoning}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 20, "completion_tokens": 40},
    }


class _Server:
    def __init__(self, routes: dict[str, tuple[int, dict[str, str], bytes]]):
        self.routes = routes
        self.requests: list[dict] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self):
                status, headers, body = outer.routes.get(self.path, (404, {}, b"missing"))
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._reply()

            def do_POST(self):
                outer.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self._reply()

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def chat_server():
    servers: list[_Server] = []

    def make(resp: dict) -> _Server:
        s = _Server({"/v1/chat/completions": (200, {"Content-Type": "application/json"}, json.dumps(resp).encode())})
        servers.append(s)
        return s

    yield make
    for s in servers:
        s.close()


def _write_prompt(tmp_path: Path, prompt: str) -> Path:
    p = tmp_path / "prompts.jsonl"
    p.write_text(json.dumps({"id": "p1", "prompt": prompt}) + "\n", encoding="utf-8")
    return p


def _run(server: _Server, tmp_path: Path, prompt: str) -> tuple[int, dict]:
    out = tmp_path / "report.json"
    code = st.main(
        [
            "--endpoint", f"{server.base}/v1/chat/completions",
            "--prompts-jsonl", str(_write_prompt(tmp_path, prompt)),
            "--out", str(out),
        ]
    )
    return code, json.loads(out.read_text(encoding="utf-8"))


def test_good_response_passes_with_stranger_defaults(chat_server, tmp_path, capsys):
    server = chat_server(_resp(GOOD))
    code, report = _run(server, tmp_path, "how do I keep basil alive?")
    assert code == 0
    assert report["passed"] is True and report["n_passed"] == 1
    sent = server.requests[0]
    assert sent["messages"] == [{"role": "user", "content": "how do I keep basil alive?"}]
    assert (sent["temperature"], sent["top_p"], sent["cache_prompt"]) == (0.75, 0.95, False)
    assert "Stranger Test: PASS" in capsys.readouterr().out


def test_blank_thinking_loop_fails(chat_server, tmp_path):
    server = chat_server(_resp("", reasoning="hmm " * 400, finish="length"))
    code, report = _run(server, tmp_path, "how do I keep basil alive?")
    assert code == 1
    r = report["results"][0]
    assert r["metrics"]["reasoning_words"] == 400 and r["metrics"]["visible_words"] == 0
    failed = {g for g, ok in r["gates"].items() if not ok}
    assert {"non_empty_visible", "max_thinking_words", "clean_stop"} <= failed


@pytest.mark.parametrize(
    ("content", "prompt", "gate"),
    [
        ("</think> " + GOOD, "how do I keep basil alive?", "zero_think_leak"),
        (GOOD.replace(", and", " \u2014 and"), "how do I keep basil alive?", "zero_em_dash"),
        (GOOD + " \u4f60\u597d", "how do I keep basil alive?", "zero_langleak"),
        ("We delve into a rich tapestry of basil care tips for your window.", "how do I keep basil alive?", "zero_ai_slop"),
        ("At 10 mph a 12 mile ride takes about 75 minutes.", "12 miles at 10 mph, how long?", "exact_numbers_preserved"),
    ],
)
def test_bad_responses_fail_their_gate(chat_server, tmp_path, content, prompt, gate):
    code, report = _run(chat_server(_resp(content)), tmp_path, prompt)
    assert code == 1
    assert report["results"][0]["gates"][gate] is False


def test_numbers_preserved_passes_when_kept(chat_server, tmp_path):
    code, _ = _run(chat_server(_resp("At 10 mph your 12 mile ride takes a little over an hour.")), tmp_path, "12 miles at 10 mph?")
    assert code == 0


def test_builtin_prompt_sets_are_public_and_one_line():
    for task, prompts in st.TASK_PROMPTS.items():
        assert prompts, task
        for p in prompts:
            assert "\n" not in p and "\u2014" not in p


def _hf_server(gguf: bytes, listed_sha: str) -> tuple[_Server, str]:
    rev = "a" * 40
    root = f"/org/model/resolve/{rev}"
    server = _Server(
        {
            f"{root}/SHA256SUMS": (200, {}, f"{listed_sha}  model.gguf\n".encode()),
            f"{root}/model.gguf": (302, {"Location": "/blob/model.gguf"}, b""),
            "/blob/model.gguf": (200, {}, gguf),
        }
    )
    return server, rev


def test_hf_download_verifies_sha256(tmp_path):
    data = b"GGUF fake weights"
    server, rev = _hf_server(data, hashlib.sha256(data).hexdigest())
    try:
        out = st.download_hf("org/model", rev, tmp_path, base=server.base)
    finally:
        server.close()
    assert out.read_bytes() == data


def test_hf_download_mismatch_fails_closed(tmp_path):
    server, rev = _hf_server(b"tampered", "0" * 64)
    try:
        with pytest.raises(ValueError, match="SHA-256 mismatch"):
            st.download_hf("org/model", rev, tmp_path, base=server.base)
    finally:
        server.close()
    assert list(tmp_path.iterdir()) == []


def test_hf_download_rejects_unpinned_revision_and_untrusted_redirect(tmp_path):
    with pytest.raises(ValueError, match="40-character"):
        st.download_hf("org/model", "main", tmp_path)
    assert st._host_allowed("https://cdn-lfs.huggingface.co/x", st.HF_BASE)
    assert st._host_allowed("https://cas-bridge.xethub.hf.co/x", st.HF_BASE)
    assert not st._host_allowed("https://huggingface.co.evil.example/x", st.HF_BASE)
    assert not st._host_allowed("http://cdn-lfs.huggingface.co/x", st.HF_BASE)


def test_cli_requires_endpoint_or_hf_repo():
    with pytest.raises(SystemExit):
        st.main([])


def test_unclosed_inline_think_counts_as_reasoning_not_visible():
    r = st.score_response("hi", _resp("<think>" + "hmm " * 400, finish="length"), min_words=3, max_thinking_words=300)
    assert r["metrics"]["visible_words"] == 0 and r["metrics"]["reasoning_words"] == 400
    failed = {g for g, ok in r["gates"].items() if not ok}
    assert {"non_empty_visible", "max_thinking_words", "zero_think_leak"} <= failed


def test_closed_inline_think_is_stripped_but_still_a_leak():
    r = st.score_response("hi", _resp("<think>plan the answer</think>" + GOOD), min_words=3, max_thinking_words=300)
    assert r["metrics"]["visible_words"] == len(GOOD.split())
    assert r["metrics"]["reasoning_words"] == 3
    assert r["gates"]["zero_think_leak"] is False


@pytest.mark.parametrize(
    "content",
    [
        "As an AI, I can help you water basil every few days in bright light.",
        "I hope this email finds you well. Our bakery has fresh bread on Saturday.",
        "Sure! Here is a quick plan for keeping basil alive on the sill.",
    ],
)
def test_direct_writing_tells_fail_zero_ai_slop(content):
    r = st.score_response("hi", _resp(content), min_words=3, max_thinking_words=300)
    assert r["gates"]["zero_ai_slop"] is False


def test_fenced_html_reply_is_not_counted_as_preamble():
    r = st.score_response("hi", _resp("```html\n<section><h1>Plants</h1></section>\n```"), min_words=1, max_thinking_words=300)
    assert r["gates"]["zero_ai_slop"] is True


@pytest.mark.parametrize("line", ["null", "[]", "5", '"text"', "{}", '{"prompt": null}', '{"prompt": "  "}', '{"prompt": 3}'])
def test_bad_jsonl_rows_exit_2(tmp_path, capsys, line):
    p = tmp_path / "prompts.jsonl"
    p.write_text(line + "\n", encoding="utf-8")
    assert st.main(["--endpoint", "http://127.0.0.1:9/v1/chat/completions", "--prompts-jsonl", str(p)]) == 2
    assert "non-empty string" in capsys.readouterr().err


def test_conflicting_sha256sums_entries_fail_closed(tmp_path):
    rev = "b" * 40
    server = _Server({f"/org/model/resolve/{rev}/SHA256SUMS": (200, {}, f"{'1' * 64}  m.gguf\n{'2' * 64}  m.gguf\n".encode())})
    try:
        with pytest.raises(ValueError, match="conflicting"):
            st.download_hf("org/model", rev, tmp_path, base=server.base)
    finally:
        server.close()


@pytest.mark.parametrize(("body", "ok"), [({"sha": "c" * 40}, True), ({"sha": "main"}, False), ({}, False)])
def test_resolve_revision_pins_sha_or_fails_closed(body, ok):
    server = _Server({"/api/models/org/model": (200, {}, json.dumps(body).encode())})
    try:
        if ok:
            assert st.resolve_revision("org/model", base=server.base) == "c" * 40
        else:
            with pytest.raises(ValueError, match="could not pin"):
                st.resolve_revision("org/model", base=server.base)
    finally:
        server.close()


def test_llama_server_cmd_full_model_and_lora():
    assert st.llama_server_cmd("ls", Path("m.gguf"), None, 8)[:3] == ["ls", "-m", "m.gguf"]
    assert st.llama_server_cmd("ls", Path("a.adapter.gguf"), Path("base.gguf"), 8)[:5] == [
        "ls", "-m", "base.gguf", "--lora", "a.adapter.gguf",
    ]


def test_adapter_download_without_base_model_exits_2(tmp_path, monkeypatch, capsys):
    data = b"lora weights"
    rev = "d" * 40
    root = f"/org/model/resolve/{rev}"
    server = _Server(
        {
            "/api/models/org/model": (200, {}, json.dumps({"sha": rev}).encode()),
            f"{root}/SHA256SUMS": (200, {}, f"{hashlib.sha256(data).hexdigest()}  m.adapter.gguf\n".encode()),
            f"{root}/m.adapter.gguf": (200, {}, data),
        }
    )
    monkeypatch.setattr(st, "HF_BASE", server.base)
    try:
        code = st.main(["--hf-repo", "org/model", "--download-dir", str(tmp_path)])
    finally:
        server.close()
    assert code == 2
    assert "--base-model" in capsys.readouterr().err
    assert (tmp_path / "m.adapter.gguf").read_bytes() == data


def _stubborn_binary(tmp_path: Path) -> Path:
    script = tmp_path / "fake-llama-server"
    script.write_text(
        f"#!{sys.executable}\nimport signal, sys, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint('ready', flush=True)\ntime.sleep(60)\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script


def test_stop_server_kills_when_terminate_stalls(tmp_path):
    proc = subprocess.Popen([str(_stubborn_binary(tmp_path))], stdout=subprocess.PIPE)
    proc.stdout.readline()
    st.stop_server(proc, grace=0.2)
    assert proc.poll() is not None
    proc.stdout.close()


def test_startup_interrupt_stops_server(tmp_path, monkeypatch):
    started: list[subprocess.Popen] = []
    real_popen = subprocess.Popen

    def popen(cmd, **kw):
        started.append(real_popen([str(_stubborn_binary(tmp_path))]))
        return started[-1]

    def interrupt(*a, **kw):
        raise KeyboardInterrupt

    monkeypatch.setattr(st.subprocess, "Popen", popen)
    monkeypatch.setattr(st.urllib.request, "urlopen", interrupt)
    with pytest.raises(KeyboardInterrupt):
        st._start_llama_server("llama-server", Path("m.gguf"), None)
    assert started and started[0].poll() is not None


def test_sha_rejects_trailing_newline(tmp_path):
    bad_sha = "a" * 40 + "\n"
    server = _Server({"/api/models/org/model": (200, {}, json.dumps({"sha": bad_sha}).encode())})
    try:
        with pytest.raises(ValueError, match="40-character"):
            st.resolve_revision("org/model", base=server.base)
        with pytest.raises(ValueError, match="40-character"):
            st.download_hf("org/model", bad_sha, tmp_path, base=server.base)
    finally:
        server.close()
