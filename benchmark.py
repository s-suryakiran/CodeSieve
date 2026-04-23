#!/usr/bin/env python3
"""End-to-end benchmark + verification for CodeSieve.

For each fixture repo we:
  1. Measure the "naive RAG" baseline (whole repo dumped into the prompt).
  2. Run the pipeline once (cold; no diff cache hit) and record per-stage
     token reduction.
  3. Run the pipeline a second time on the same session (hot cache) and
     record further reduction from Stage 4.
  4. Verify the pruned focal file still parses as valid source.

Prints a summary table and exits non-zero if any verification fails.
"""

from __future__ import annotations
import ast
import os
import sys
import uuid

from codesieve import Pipeline, PipelineConfig
from codesieve.tokenizer import count as token_count

BENCHMARKS = [
    {
        "name": "Python: orders service",
        "repo": "fixtures/python_repo",
        "focal": "fixtures/python_repo/orders/service.py",
        "symbol": "place_order",
        "language": "python",
    },
    {
        "name": "Java: TradeProcessor",
        "repo": "fixtures/java_repo",
        "focal": "fixtures/java_repo/src/com/example/TradeProcessor.java",
        "symbol": "process",
        "language": "java",
    },
]


def _baseline_tokens(repo: str) -> tuple[int, int]:
    """Return (bytes, tokens) of concatenating every source file in repo."""
    total_bytes = 0
    total_tokens = 0
    for dirpath, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "target")]
        for f in files:
            if not f.endswith((".py", ".java")):
                continue
            p = os.path.join(dirpath, f)
            with open(p, encoding="utf-8") as fh:
                src = fh.read()
            total_bytes += len(src)
            lang = "python" if f.endswith(".py") else "java"
            total_tokens += token_count(src, lang)
    return total_bytes, total_tokens


def _verify_python(rendered: str, focal_path: str) -> str | None:
    """Every rendered Python block must parse as valid Python."""
    for path, body in _iter_blocks(rendered):
        try:
            ast.parse(body)
        except SyntaxError as e:
            return f"python block {path} failed to parse: {e}"
    return None


def _verify_java(rendered: str, focal_path: str) -> str | None:
    """For Java we lack a real parser, so do a cheap brace-balance
    check on every block: '{' count must equal '}' count."""
    for path, body in _iter_blocks(rendered):
        sanitized = _strip_java_literals_and_comments(body)
        if sanitized.count("{") != sanitized.count("}"):
            return (f"java brace mismatch in {path}: "
                    f"{sanitized.count('{')} open vs "
                    f"{sanitized.count('}')} close")
    return None


def _iter_blocks(rendered: str):
    """Yield (path, body) for every ===== [TAG] path ===== block."""
    chunks = rendered.split("===== [")
    for chunk in chunks[1:]:
        header, _, body = chunk.partition("=====")
        path = header.split("]", 1)[-1].strip()
        yield path, body


def _extract_focal_block(rendered: str, focal_path: str) -> str:
    marker = f"===== [FOCAL] {focal_path} ====="
    try:
        start = rendered.index(marker) + len(marker)
    except ValueError:
        return rendered
    end = rendered.find("\n=====", start)
    return rendered[start:end] if end != -1 else rendered[start:]


def _strip_java_literals_and_comments(src: str) -> str:
    i, n = 0, len(src)
    out: list[str] = []
    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            while i < n and src[i] != "\n":
                i += 1
        elif c == "/" and nxt == "*":
            end = src.find("*/", i + 2)
            i = (end + 2) if end != -1 else n
        elif c == '"' or c == "'":
            q = c
            i += 1
            while i < n and src[i] != q:
                if src[i] == "\\":
                    i += 1
                i += 1
            i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def run() -> int:
    failures: list[str] = []
    rows: list[list[str]] = []

    # Clear the diff cache for reproducible cold numbers.
    cache_dir = ".codesieve-cache"
    if os.path.isdir(cache_dir):
        for fn in os.listdir(cache_dir):
            try:
                os.remove(os.path.join(cache_dir, fn))
            except OSError:
                pass

    # Unique suffix so "cold" runs never collide with leftover cache.
    run_id = uuid.uuid4().hex[:8]

    for bm in BENCHMARKS:
        repo = bm["repo"]
        focal = bm["focal"]
        session = f"bench-{run_id}-{bm['name'].replace(' ', '-')}"

        _, baseline_tokens = _baseline_tokens(repo)

        pipe = Pipeline(PipelineConfig(repo_root=repo,
                                       cache_dir=".codesieve-cache"))
        cold = pipe.compress(focal_path=focal,
                             focal_symbols={bm["symbol"]},
                             session_id=session)
        hot = pipe.compress(focal_path=focal,
                            focal_symbols={bm["symbol"]},
                            session_id=session)

        # --- verification ---
        verifier = _verify_python if bm["language"] == "python" else _verify_java
        err = verifier(cold.rendered, focal)
        if err:
            failures.append(f"[{bm['name']}] {err}")

        rows.append([bm["name"], "baseline (whole repo)", baseline_tokens,
                     0, 0.0])
        for s in cold.stages:
            rows.append([bm["name"], s.name, s.tokens_in, s.tokens_out,
                         s.pct])
        rows.append([bm["name"], "TOTAL (cold)", baseline_tokens,
                     cold.total_tokens_out,
                     100.0 * (1 - cold.total_tokens_out / baseline_tokens)])
        rows.append([bm["name"], "TOTAL (hot, Stage 4 cached)",
                     baseline_tokens, hot.total_tokens_out,
                     100.0 * (1 - hot.total_tokens_out / baseline_tokens)])

    # --- print table ---
    print(f"{'Benchmark':<28} {'Stage':<32} {'In':>7} {'Out':>7} {'% saved':>9}")
    print("-" * 87)
    last_bm = None
    for r in rows:
        if r[0] != last_bm:
            if last_bm is not None:
                print("-" * 87)
            last_bm = r[0]
        print(f"{r[0][:27]:<28} {r[1][:31]:<32} {r[2]:>7} {r[3]:>7} {r[4]:>8.1f}%")
    print("-" * 87)

    if failures:
        print("\nVERIFICATION FAILURES:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nAll verification checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(run())
