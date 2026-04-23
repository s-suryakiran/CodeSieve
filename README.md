# CodeSieve

A token-reduction pipeline for coding LLMs. Takes a repo and a focal file, returns a compressed context blob with sibling function bodies stubbed and non-load-bearing files omitted. Ships as an **MCP server** + a **Claude skill** so Claude Code / Claude Desktop use it automatically — no slash commands, no manual invocation.

Typical results on the bundled fixtures (measured with `tiktoken` cl100k_base):

| Repo | Baseline | Cold compress | Hot (diff cache) |
|------|---------:|--------------:|-----------------:|
| Python (orders service) | 1,988 tok | 1,091 tok (−45%) | 126 tok (−94%) |
| Java (TradeProcessor) | 1,643 tok | 854 tok (−48%) | 233 tok (−86%) |

Run `python3 benchmark.py` to reproduce.

## Why

Naive RAG chunks code at 500-char boundaries, cuts functions in half, and pulls in keyword-similar but logically unrelated files. CodeSieve replaces that with structural cuts:

| Stage | What it does | Typical reduction |
|-------|--------------|-------------------|
| 1. Dep graph filter | Keep only files the focal file actually imports / references | 10-40% |
| 2. AST structural pruning | Keep focal symbol(s) intact; stub other function bodies | 30-50% |
| 3. Lexical normalization | Strip trailing whitespace, collapse blank runs, drop non-doc comments | 1-3% |
| 4. Diff cache | In-session: replace unchanged files with a one-line reference | 80-95% on turn 2+ |

## Install

```bash
pip install -e .
```

This installs the `codesieve` CLI and the `codesieve.mcp_server` module. Requires Python 3.10+ and [`tiktoken`](https://github.com/openai/tiktoken) (declared as a dep).

## Use with Claude Code

**1. Register the MCP server** — add to `~/.claude/mcp.json`:

```json
{
  "mcpServers": {
    "codesieve": {
      "command": "codesieve",
      "args": ["mcp"]
    }
  }
}
```

**2. Install the skill** so Claude calls it automatically:

```bash
mkdir -p ~/.claude/skills/codesieve
cp skill/SKILL.md ~/.claude/skills/codesieve/
```

**3. Restart Claude Code.** The `compress_context` tool will appear, and Claude will invoke it automatically on multi-file tasks. See [`skill/SKILL.md`](skill/SKILL.md) for the trigger rules.

## Use with Claude Desktop

Same as above, but edit `~/Library/Application Support/Claude/claude_desktop_config.json` instead of `~/.claude/mcp.json`. Skills are not supported in Desktop, so Claude won't call the tool on its own — you have to ask it to.

## CLI

```bash
codesieve compress ./myrepo ./myrepo/pkg/service.py \
    --symbol place_order --session my-session
```

Flags: `--hops`, `--dep-budget`, `--aggressive`, `--json`, `--show-context`. See `codesieve compress --help`.

## How it works

`Pipeline.compress(focal_path, focal_symbols, session_id)` runs the four stages in order:

1. **Dep graph** ([`depgraph.py`](codesieve/depgraph.py)): `os.walk` the repo, parse every `.py`/`.java`, resolve imports to file paths, walk N hops from the focal file, rank by size, apply a token budget.
2. **AST pruning** ([`pruner.py`](codesieve/pruner.py)): for each kept file, keep class declarations, fields, imports, and focal symbols in full; stub every other function body to `signature + docstring + ...`.
3. **Normalize** ([`normalize.py`](codesieve/normalize.py)): strip trailing whitespace, collapse blank runs, drop line comments. Whitespace-safe by default; `--aggressive` enables risky Java minification.
4. **Diff cache** ([`diff_cache.py`](codesieve/diff_cache.py)): SHA-256 manifest per `session_id` in `.codesieve-cache/`. On turn 2+, unchanged files become a one-line reference.

Parsers live in [`codesieve/parsers/`](codesieve/parsers/). The Python parser uses `ast`; the Java parser is a pragmatic brace-matcher — good enough for standard code, not a full grammar. Swap in `javalang` or `tree-sitter-java` if you hit edge cases.

## Tests

```bash
pip install -e '.[dev]'
pytest
```

16 tests cover the pipeline end-to-end on both fixtures, config validation, the diff cache, and the MCP JSON-RPC handler.

## Known limitations

- **Python & Java only.** Other languages pass through untouched.
- **Static import resolution.** Duck-typed / reflection calls are invisible.
- **Java parser is brace-matching.** Sealed classes, text blocks, and multi-line annotation arrays aren't handled.
- **No Windows CI.** Path handling uses `pathlib`/`os.path` but hasn't been verified on Windows.

## License

MIT. See [LICENSE](LICENSE).
