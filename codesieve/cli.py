"""codesieve CLI — compress and mcp subcommands."""

from __future__ import annotations

import argparse
import json
import sys


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codesieve",
        description="Token-reduction pipeline for coding LLMs.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("compress", help="Compress context for a focal file.")
    c.add_argument("repo_root")
    c.add_argument("focal_file")
    c.add_argument("--symbol", action="append", default=[],
                   help="Focal symbol to keep in full (may be repeated).")
    c.add_argument("--hops", type=int, default=1)
    c.add_argument("--dep-budget", type=int, default=8000)
    c.add_argument("--session", default=None)
    c.add_argument("--aggressive", action="store_true")
    c.add_argument("--show-context", action="store_true")
    c.add_argument("--json", action="store_true")

    sub.add_parser("mcp", help="Run the MCP stdio server.")

    return parser


def _cmd_compress(args) -> int:
    from .pipeline import Pipeline, PipelineConfig
    cfg = PipelineConfig(
        repo_root=args.repo_root,
        dep_hops=args.hops,
        dep_token_budget=args.dep_budget,
        normalize_aggressive=args.aggressive,
    )
    result = Pipeline(cfg).compress(
        focal_path=args.focal_file,
        focal_symbols=set(args.symbol),
        session_id=args.session,
    )
    if args.json:
        print(json.dumps({
            "rendered": result.rendered,
            "stages": [{"name": s.name, "in": s.tokens_in, "out": s.tokens_out,
                        "saved": s.saved, "pct": round(s.pct, 2)}
                       for s in result.stages],
            "total_tokens_in": result.total_tokens_in,
            "total_tokens_out": result.total_tokens_out,
            "total_saved_pct": round(result.total_saved_pct, 2),
            "dep_paths": result.dep_paths,
        }))
        return 0

    print(result.stats_table())
    print()
    print(f"Focal file: {result.focal_path}")
    print(f"Focal symbols: {sorted(result.focal_symbols)}")
    print(f"Dependencies included: {len(result.dep_paths)}")
    for d in result.dep_paths:
        print(f"  - {d}")
    if args.show_context:
        print("\n" + "=" * 62)
        print("RENDERED CONTEXT")
        print("=" * 62)
        print(result.rendered)
    return 0


def _cmd_mcp(_args) -> int:
    from .mcp_server import serve_mcp
    return serve_mcp()


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.cmd == "compress":
        return _cmd_compress(args)
    if args.cmd == "mcp":
        return _cmd_mcp(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
