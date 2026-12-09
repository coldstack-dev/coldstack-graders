"""Blind-Download Stranger Test: does a model just work out of the box?

One pass per prompt, empty system prompt, fixed sampling, deterministic gates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .anti_slop import FORMULAIC_OPENER_CLOSER_RE, PREAMBLE_RE, direct_tells_hits, evaluate_anti_slop
from .fact_lock import evaluate_fact_lock, extract_fact_tokens
from .langleak import evaluate_langleak

HF_BASE = "https://huggingface.co"
SAMPLING = {"temperature": 0.75, "top_p": 0.95, "cache_prompt": False}
SHA_RE = re.compile(r"\A[0-9a-f]{40}\Z")
THINK_RE = re.compile(r"<think>(.*?)(?:</think>|\Z)", re.DOTALL)
AI_DISCLAIMER_RE = re.compile(r"(?i)\bas an ai\b|\bas a (?:large )?language model\b")

TASK_PROMPTS: dict[str, list[str]] = {
    "general": [
        "what's a good way to keep basil alive on a windowsill?",
        "explain in a few sentences why the sky looks blue",
        "my bike ride is 12 miles and I ride at 10 mph, how long will it take?",
    ],
    "email": [
        "write a short newsletter email for a bakery: 20% off sourdough this Saturday, doors open at 7 am",
        "draft a quick email telling our book club the next meeting moved to Thursday at 6 pm",
    ],
    "social": [
        "write an instagram caption for a dog grooming shop, first bath is $25 this month",
        "linkedin post announcing our coffee roastery just hired 3 new baristas",
    ],
    "rewrite": [
        "rewrite this plainly: Our robust, seamless platform empowers teams to unlock 40% faster onboarding.",
        "make this sound human: We are thrilled to announce that our store will be closed on May 3.",
    ],
    "compactor": [
        "shorten this to one sentence: The team met on Monday, reviewed 14 open bugs, fixed 9, and planned the rest for next week.",
        "summarize in under 20 words: The garden club meets every second Tuesday at 7 pm in the library annex.",
    ],
    "ui": [
        "write a simple html hero section for a plant shop with one button that says Shop plants",
        "give me the html for a small pricing card: Basic plan, $9 per month",
    ],
}


def load_prompts(task: str, prompts_jsonl: Path | None) -> list[dict[str, str]]:
    if prompts_jsonl is None:
        return [{"id": f"{task}_{i + 1}", "prompt": p} for i, p in enumerate(TASK_PROMPTS[task])]
    out = []
    for n, line in enumerate(prompts_jsonl.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        prompt = row.get("prompt") if isinstance(row, dict) else None
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError(f"{prompts_jsonl} line {n}: need an object with a non-empty string \"prompt\"")
        out.append({"id": str(row.get("id") or f"prompt_{len(out) + 1}"), "prompt": prompt})
    return out


def _words(text: str) -> int:
    return len((text or "").split())


def split_think(content: str) -> tuple[str, str]:
    """Return (visible, thinking) with inline <think> blocks, unclosed ones, and text before a stray </think> moved out."""
    thinking: list[str] = []

    def take(m: re.Match[str]) -> str:
        thinking.append(m.group(1))
        return ""

    visible = THINK_RE.sub(take, content)
    if "</think>" in visible:
        head, _, visible = visible.rpartition("</think>")
        thinking.append(head)
    return visible, " ".join(thinking)


def slop_hits(text: str) -> int:
    slop = evaluate_anti_slop(draft=text, mode="direct")
    preamble = PREAMBLE_RE.search(text)
    return (
        slop["slop_hits"]
        + slop["antithesis_hits"]
        + sum(direct_tells_hits(text).values())
        + len(FORMULAIC_OPENER_CLOSER_RE.findall(text))
        + len(AI_DISCLAIMER_RE.findall(text))
        + int(bool(preamble) and "```" not in preamble.group(0))
    )


def score_response(prompt: str, resp: dict[str, Any], *, min_words: int, max_thinking_words: int) -> dict[str, Any]:
    choice = (resp.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    raw = msg.get("content") or ""
    content, inline_thinking = split_think(raw)
    reasoning = f"{msg.get('reasoning_content') or ''} {inline_thinking}"
    usage = resp.get("usage") or {}
    metrics = {
        "visible_words": _words(content),
        "reasoning_words": _words(reasoning),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "finish_reason": choice.get("finish_reason"),
        "em_dash_count": content.count("\u2014"),
        "slop_hits": slop_hits(content),
    }
    gates = {
        "non_empty_visible": metrics["visible_words"] >= min_words,
        "zero_think_leak": "<think>" not in raw and "</think>" not in raw,
        "max_thinking_words": metrics["reasoning_words"] <= max_thinking_words,
        "clean_stop": metrics["finish_reason"] == "stop",
        "zero_em_dash": metrics["em_dash_count"] == 0,
        "zero_langleak": evaluate_langleak(draft=content, brief=prompt)["passed"],
        "zero_ai_slop": metrics["slop_hits"] == 0,
    }
    if extract_fact_tokens(prompt):
        fl = evaluate_fact_lock(brief=prompt, draft=content, respect_brief_sections=False)
        gates["exact_numbers_preserved"] = not fl["missing_nums"] and not fl["invented_nums"]
        metrics["missing_nums"] = fl["missing_nums"]
        metrics["invented_nums"] = fl["invented_nums"]
    return {"passed": all(gates.values()), "gates": gates, "metrics": metrics, "content": content}


def chat(endpoint: str, prompt: str, *, max_tokens: int, model: str | None, timeout: float) -> dict[str, Any]:
    body: dict[str, Any] = {"messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens, **SAMPLING}
    if model:
        body["model"] = model
    req = urllib.request.Request(
        endpoint, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _host_allowed(url: str, base: str) -> bool:
    u, b = urlparse(url), urlparse(base)
    if (u.scheme, u.netloc) == (b.scheme, b.netloc):
        return True
    host = u.hostname or ""
    return u.scheme == "https" and (
        host in ("huggingface.co", "hf.co") or host.endswith((".huggingface.co", ".hf.co"))
    )


def _opener(base: str) -> urllib.request.OpenerDirector:
    class Guard(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if not _host_allowed(newurl, base):
                raise urllib.error.URLError(f"refusing redirect to untrusted host: {newurl}")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    return urllib.request.build_opener(Guard)


def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def resolve_revision(repo: str, *, base: str | None = None) -> str:
    """Pin the repo's current commit SHA from the Hugging Face model API. Fails closed."""
    base = base or HF_BASE
    with _opener(base).open(f"{base}/api/models/{repo}", timeout=60) as r:
        sha = json.loads(r.read().decode("utf-8")).get("sha")
    if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
        raise ValueError(f"could not pin {repo}: API returned no valid 40-character commit SHA")
    return sha


def download_hf(
    repo: str, revision: str, dest: Path, *, filename: str | None = None, base: str | None = None
) -> Path:
    """Download one .gguf at a pinned commit and verify it against the repo's SHA256SUMS. Fails closed."""
    base = base or HF_BASE
    if not SHA_RE.fullmatch(revision):
        raise ValueError("--revision must be a full 40-character commit SHA")
    opener = _opener(base)
    root = f"{base}/{repo}/resolve/{revision}"
    with opener.open(f"{root}/SHA256SUMS", timeout=60) as r:
        sums_text = r.read().decode("utf-8")
    sums = {}
    for line in sums_text.splitlines():
        parts = line.split()
        if len(parts) == 2:
            name, digest_hex = parts[1].lstrip("*"), parts[0].lower()
            if sums.get(name, digest_hex) != digest_hex:
                raise ValueError(f"SHA256SUMS has conflicting entries for {name}")
            sums[name] = digest_hex
    if filename is None:
        ggufs = [n for n in sums if n.endswith(".gguf")]
        if len(ggufs) != 1:
            raise ValueError(f"SHA256SUMS lists {len(ggufs)} .gguf files; pass --gguf to pick one")
        filename = ggufs[0]
    expected = sums.get(filename)
    if not expected:
        raise ValueError(f"{filename} has no SHA256SUMS entry")
    if Path(filename).name != filename:
        raise ValueError(f"unsafe file name in SHA256SUMS: {filename}")
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / filename
    if out.is_file() and _sha256(out) == expected:
        return out
    part = out.with_suffix(out.suffix + ".part")
    digest = hashlib.sha256()
    with opener.open(f"{root}/{filename}", timeout=60) as r, part.open("wb") as f:
        while chunk := r.read(1 << 20):
            digest.update(chunk)
            f.write(chunk)
    if digest.hexdigest() != expected:
        part.unlink()
        raise ValueError(f"SHA-256 mismatch for {filename}: got {digest.hexdigest()}, expected {expected}")
    part.replace(out)
    return out


def llama_server_cmd(binary: str, gguf: Path, base_model: Path | None, port: int) -> list[str]:
    model = ["-m", str(base_model), "--lora", str(gguf)] if base_model else ["-m", str(gguf)]
    return [binary, *model, "--host", "127.0.0.1", "--port", str(port), "--jinja"]


def stop_server(proc: subprocess.Popen, grace: float = 5.0) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _start_llama_server(binary: str, gguf: Path, base_model: Path | None) -> tuple[subprocess.Popen, str]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(llama_server_cmd(binary, gguf, base_model, port))
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(600):
            if proc.poll() is not None:
                raise RuntimeError(f"llama-server exited with code {proc.returncode}")
            try:
                with urllib.request.urlopen(f"{base}/health", timeout=2) as r:
                    if r.status == 200:
                        return proc, f"{base}/v1/chat/completions"
            except (urllib.error.URLError, ConnectionError):
                time.sleep(1)
        raise RuntimeError("llama-server did not become healthy in 600 s")
    except BaseException:
        stop_server(proc)
        raise


def run(args: argparse.Namespace, endpoint: str) -> dict[str, Any]:
    results = []
    for item in load_prompts(args.task, args.prompts_jsonl):
        resp = chat(endpoint, item["prompt"], max_tokens=args.max_tokens, model=args.model, timeout=args.timeout)
        scored = score_response(
            item["prompt"], resp, min_words=args.min_words, max_thinking_words=args.max_thinking_words
        )
        results.append({"id": item["id"], "prompt": item["prompt"], **scored})
    n_passed = sum(r["passed"] for r in results)
    return {
        "test": "stranger_test",
        "endpoint": endpoint,
        "settings": {"system_prompt": "", "passes": 1, "max_tokens": args.max_tokens, **SAMPLING},
        "passed": bool(results) and n_passed == len(results),
        "n": len(results),
        "n_passed": n_passed,
        "results": results,
    }


def print_summary(report: dict[str, Any]) -> None:
    print(f"{'id':<14} {'result':<6} {'visible':>7} {'think':>6} {'finish':<8} failed gates")
    for r in report["results"]:
        m = r["metrics"]
        failed = ", ".join(g for g, ok in r["gates"].items() if not ok) or "-"
        verdict = "PASS" if r["passed"] else "FAIL"
        print(
            f"{r['id']:<14} {verdict:<6} {m['visible_words']:>7} {m['reasoning_words']:>6} "
            f"{m['finish_reason']!s:<8} {failed}"
        )
    print(f"\nStranger Test: {'PASS' if report['passed'] else 'FAIL'} ({report['n_passed']}/{report['n']} prompts)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="coldstack-stranger-test",
        description="Blind-Download Stranger Test: empty system prompt, one pass, deterministic gates.",
    )
    ap.add_argument("--endpoint", help="OpenAI-compatible chat completions URL, e.g. http://127.0.0.1:8080/v1/chat/completions")
    ap.add_argument("--hf-repo", help="Hugging Face repo to download, e.g. Coldstack/email-newsletter-v1-9b")
    ap.add_argument("--revision", help="40-character commit SHA for --hf-repo (default: pin the repo's current commit)")
    ap.add_argument("--gguf", help="GGUF file name in the repo (default: the only .gguf in SHA256SUMS)")
    ap.add_argument("--download-dir", type=Path, default=Path("models"), help="Where to save the GGUF (default: models)")
    ap.add_argument("--base-model", type=Path, help="Base model GGUF; the downloaded GGUF is then loaded as a LoRA adapter")
    ap.add_argument("--lora", action="store_true", help="Treat the downloaded GGUF as a LoRA adapter (needs --base-model)")
    ap.add_argument("--llama-server", default="llama-server", help="llama-server binary used with --hf-repo when --endpoint is not set")
    ap.add_argument("--task", choices=sorted(TASK_PROMPTS), default="general", help="Built-in prompt set (default: general)")
    ap.add_argument("--prompts-jsonl", type=Path, help="JSONL of {\"id\", \"prompt\"} rows instead of a built-in set")
    ap.add_argument("--model", help="Optional model name sent in the request body")
    ap.add_argument("--max-tokens", type=int, default=1024)
    ap.add_argument("--min-words", type=int, default=3, help="Minimum visible words (default: 3)")
    ap.add_argument("--max-thinking-words", type=int, default=300, help="Reasoning word budget (default: 300)")
    ap.add_argument("--timeout", type=float, default=300.0, help="Per-request timeout in seconds")
    ap.add_argument("--out", type=Path, help="Write the full JSON report here")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if not args.endpoint and not args.hf_repo:
        ap.error("pass --endpoint or --hf-repo")

    proc = None
    try:
        endpoint = args.endpoint
        if args.hf_repo:
            revision = args.revision or resolve_revision(args.hf_repo)
            gguf = download_hf(args.hf_repo, revision, args.download_dir, filename=args.gguf)
            print(f"verified {gguf} at {revision} against SHA256SUMS", file=sys.stderr)
            is_adapter = args.lora or gguf.name.endswith(".adapter.gguf")
            if not endpoint and is_adapter and args.base_model is None:
                raise ValueError(f"{gguf.name} is a LoRA adapter; pass --base-model <base model GGUF> to run it")
            if not endpoint:
                binary = shutil.which(args.llama_server)
                if binary is None:
                    raise RuntimeError(f"{args.llama_server} not found; install llama.cpp or pass --endpoint")
                proc, endpoint = _start_llama_server(binary, gguf, args.base_model)
        report = run(args, endpoint)
    except (OSError, ValueError, RuntimeError, KeyError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        if proc is not None:
            stop_server(proc)

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print_summary(report)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
