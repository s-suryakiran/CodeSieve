"""Model Context Protocol (MCP) server over stdio.

Exposes one tool — `compress_context` — to MCP hosts such as Claude Code
and Claude Desktop. Wire protocol is JSON-RPC 2.0, line-delimited JSON on
stdio. Per MCP spec, all logging goes to stderr so it doesn't corrupt the
stdout framing.

Registration (Claude Code ~/.claude/mcp.json):

    {
      "mcpServers": {
        "codesieve": {"command": "codesieve", "args": ["mcp"]}
      }
    }
"""

from __future__ import annotations

import json
import logging
import os
import sys
import traceback
from typing import Any

from . import __version__
from .pipeline import Pipeline, PipelineConfig

log = logging.getLogger("codesieve.mcp")

PROTOCOL_VERSION = "2024-11-05"


TOOL_SCHEMA = {
    "name": "compress_context",
    "description": (
        "Compress a repo's context around a focal file/symbol. Returns a "
        "rendered blob with sibling function bodies stubbed and "
        "non-load-bearing files omitted. Call this before reading multiple "
        "related source files to cut tokens by 40-95%."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "repo_root": {
                "type": "string",
                "description": "Absolute path to the repo root.",
            },
            "focal_path": {
                "type": "string",
                "description": "Absolute path to the file the user is actively editing.",
            },
            "focal_symbols": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Symbols to preserve in full (e.g. function or method names). Leave empty to keep the whole focal file.",
            },
            "session_id": {
                "type": "string",
                "description": "Stable id to enable the diff cache across turns. Omit for a single-shot compress.",
            },
            "dep_hops": {"type": "integer", "default": 1, "minimum": 0, "maximum": 3},
            "dep_token_budget": {"type": "integer", "default": 8000, "minimum": 0},
        },
        "required": ["repo_root", "focal_path"],
    },
}


_PIPELINES: dict[tuple, Pipeline] = {}


def _pipeline_for(cfg: PipelineConfig) -> Pipeline:
    key = (cfg.repo_root, cfg.dep_hops, cfg.dep_token_budget,
           cfg.normalize_aggressive)
    p = _PIPELINES.get(key)
    if p is None:
        p = Pipeline(cfg)
        _PIPELINES[key] = p
    return p


def _compress(params: dict[str, Any]) -> dict[str, Any]:
    repo_root = params.get("repo_root")
    focal_path = params.get("focal_path")
    if not repo_root:
        raise ValueError("repo_root is required")
    if not focal_path:
        raise ValueError("focal_path is required")
    if not os.path.isdir(repo_root):
        raise FileNotFoundError(f"repo_root does not exist: {repo_root}")
    if not os.path.isfile(focal_path):
        raise FileNotFoundError(f"focal_path does not exist: {focal_path}")

    cfg = PipelineConfig(
        repo_root=repo_root,
        dep_hops=int(params.get("dep_hops", 1)),
        dep_token_budget=int(params.get("dep_token_budget", 8000)),
    )
    pipeline = _pipeline_for(cfg)
    result = pipeline.compress(
        focal_path=focal_path,
        focal_symbols=set(params.get("focal_symbols") or []),
        session_id=params.get("session_id"),
    )
    return {
        "rendered": result.rendered,
        "focal_path": result.focal_path,
        "dep_paths": result.dep_paths,
        "total_tokens_in": result.total_tokens_in,
        "total_tokens_out": result.total_tokens_out,
        "total_saved_pct": round(result.total_saved_pct, 2),
        "stages": [{"name": s.name, "in": s.tokens_in, "out": s.tokens_out,
                    "saved": s.saved, "pct": round(s.pct, 2)}
                   for s in result.stages],
    }


def _handle(req: dict[str, Any]) -> dict[str, Any] | None:
    method = req.get("method")
    params = req.get("params") or {}
    req_id = req.get("id")

    if method == "initialize":
        return _ok(req_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "codesieve", "version": __version__},
        })

    if method in ("initialized", "notifications/initialized"):
        return None

    if method == "tools/list":
        return _ok(req_id, {"tools": [TOOL_SCHEMA]})

    if method == "tools/call":
        name = params.get("name")
        if name != "compress_context":
            return _err(req_id, -32601, f"unknown tool: {name}")
        try:
            res = _compress(params.get("arguments") or {})
        except (ValueError, FileNotFoundError) as e:
            return _ok(req_id, {
                "isError": True,
                "content": [{"type": "text", "text": f"codesieve: {e}"}],
            })
        except Exception as e:
            log.exception("compress failed")
            return _ok(req_id, {
                "isError": True,
                "content": [{"type": "text",
                             "text": f"codesieve internal error: {e}"}],
            })
        summary = (
            f"Compressed {res['focal_path']}: "
            f"{res['total_tokens_in']} -> {res['total_tokens_out']} tokens "
            f"({res['total_saved_pct']}% saved). "
            f"Included {len(res['dep_paths'])} dep files."
        )
        return _ok(req_id, {
            "content": [
                {"type": "text", "text": summary},
                {"type": "text", "text": res["rendered"]},
            ],
        })

    return _err(req_id, -32601, f"unknown method: {method}")


def _ok(req_id, result) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _err(req_id, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id,
            "error": {"code": code, "message": message}}


def serve_mcp(input_stream=None, output_stream=None) -> int:
    stdin = input_stream or sys.stdin
    stdout = output_stream or sys.stdout
    logging.basicConfig(
        level=os.environ.get("CODESIEVE_LOG_LEVEL", "INFO"),
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    log.info("codesieve mcp server starting (version %s)", __version__)

    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as e:
            stdout.write(json.dumps(_err(None, -32700, f"parse error: {e}")) + "\n")
            stdout.flush()
            continue
        try:
            resp = _handle(req)
        except Exception as e:
            log.exception("handler crashed")
            resp = _err(req.get("id"), -32000,
                        f"internal error: {e}\n{traceback.format_exc()}")
        if resp is not None:
            stdout.write(json.dumps(resp) + "\n")
            stdout.flush()
    return 0
