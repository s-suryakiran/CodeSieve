---
name: codesieve
description: Use before reading or explaining code spread across multiple files in a repo. Calls the codesieve MCP tool to compress context (focal file kept intact, sibling function bodies stubbed, non-load-bearing files omitted), cutting tokens by 40-95% without losing reasoning quality. Trigger when a task touches a function plus its dependencies — "explain this function", "refactor this handler", "why does X call Y", "add tests for Z". Skip for single-file reads or tiny repos under ~2k tokens.
---

# CodeSieve: compress repo context before reading many files

## When to use

Use this skill as your **default** path for any task where you would otherwise read 3+ related source files. In particular:

- The user names a function/class and asks you to explain, refactor, extend, or debug it.
- You need to understand how a symbol is used across the repo.
- You're about to grep for dependencies, then open each one in turn.
- The session has already loaded one file and now needs neighbors.

Do **not** use it for:

- Reading a single file the user has already pinned in the chat.
- Tiny repos (< ~2,000 tokens total) — the overhead isn't worth it.
- Non-code files (Markdown, JSON config, etc.).
- Tasks where the user explicitly asks to see full source.

## How to use

Call the MCP tool `compress_context` with:

- `repo_root` — absolute path to the repo's top-level directory.
- `focal_path` — absolute path to the file holding the function(s) in question.
- `focal_symbols` — the name(s) of the function/method/class the user is asking about. Keep this **narrow**: one or two symbols, not a list of everything in the file. Empty = keep the whole focal file intact.
- `session_id` — a stable string per conversation (e.g., a hash of the repo path). Including this unlocks the diff cache, which drops token use by another 80-95% on turns 2+.
- `dep_hops` — default 1. Raise to 2 only if the user is asking about transitive callers (rarely needed).
- `dep_token_budget` — default 8000. Lower it for very large repos.

The tool returns a rendered context blob. **Use that blob as your working view of the code** — do not then also Read every dep file individually; that defeats the point.

## Example

User: "Explain why `place_order` in `orders/service.py` is failing on Friday payments."

Good call:

```json
{
  "repo_root": "/Users/dev/acme-backend",
  "focal_path": "/Users/dev/acme-backend/orders/service.py",
  "focal_symbols": ["place_order"],
  "session_id": "acme-backend-session"
}
```

What you get back: `service.py` with `place_order` kept verbatim, every other function in the file reduced to signature + docstring, plus the 2-3 files `service.py` actually imports (also pruned). Irrelevant files like `reports.py` are dropped entirely.

## What it does *not* do

- Does not resolve reflection / duck-typed calls (static graph only).
- Does not compress non-Python / non-Java files — they pass through untouched.
- Does not rewrite the focal symbol; it's preserved byte-for-byte.

## On failure

If the tool returns `isError: true`, the message will explain (missing path, parse failure, etc.). Fall back to reading the focal file directly with `Read` and proceed normally — CodeSieve is an optimization, not a requirement.
