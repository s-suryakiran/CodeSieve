"""Pipeline orchestrator.

Usage:
    from codesieve import Pipeline, PipelineConfig
    p = Pipeline(PipelineConfig(repo_root="./myrepo"))
    result = p.compress(focal_path="./myrepo/pkg/mod.py",
                        focal_symbols={"handle_request"},
                        session_id="vscode-buffer-42")
    print(result.rendered)
    print(result.stats_table())
"""

from __future__ import annotations
from dataclasses import dataclass, field

from . import depgraph, normalize, diff_cache
from .pruner import prune, PruneReceipt
from .tokenizer import count


@dataclass
class PipelineConfig:
    repo_root: str
    dep_hops: int = 1
    dep_token_budget: int = 8000          # max raw tokens of dep context
    normalize_aggressive: bool = False
    cache_dir: str = ".codesieve-cache"

    def __post_init__(self):
        if not self.repo_root:
            raise ValueError("repo_root must be set")
        if self.dep_hops < 0 or self.dep_hops > 3:
            raise ValueError(f"dep_hops must be 0..3 (got {self.dep_hops})")
        if self.dep_token_budget < 0:
            raise ValueError("dep_token_budget must be >= 0")


@dataclass
class StageStats:
    name: str
    tokens_in: int
    tokens_out: int

    @property
    def saved(self) -> int:
        return self.tokens_in - self.tokens_out

    @property
    def pct(self) -> float:
        if self.tokens_in == 0:
            return 0.0
        return 100.0 * self.saved / self.tokens_in


@dataclass
class PipelineResult:
    rendered: str
    stages: list[StageStats] = field(default_factory=list)
    focal_path: str = ""
    focal_symbols: set[str] = field(default_factory=set)
    dep_paths: list[str] = field(default_factory=list)
    prune_receipts: list[PruneReceipt] = field(default_factory=list)

    @property
    def total_tokens_in(self) -> int:
        return self.stages[0].tokens_in if self.stages else 0

    @property
    def total_tokens_out(self) -> int:
        return self.stages[-1].tokens_out if self.stages else 0

    @property
    def total_saved_pct(self) -> float:
        if not self.total_tokens_in:
            return 0.0
        return 100.0 * (self.total_tokens_in - self.total_tokens_out) / self.total_tokens_in

    def stats_table(self) -> str:
        rows = [
            f"{'Stage':<30} {'In':>8} {'Out':>8} {'Saved':>8} {'%':>6}",
            "-" * 62,
        ]
        for s in self.stages:
            rows.append(f"{s.name:<30} {s.tokens_in:>8} {s.tokens_out:>8} "
                        f"{s.saved:>8} {s.pct:>5.1f}%")
        rows.append("-" * 62)
        rows.append(f"{'TOTAL':<30} {self.total_tokens_in:>8} "
                    f"{self.total_tokens_out:>8} "
                    f"{self.total_tokens_in - self.total_tokens_out:>8} "
                    f"{self.total_saved_pct:>5.1f}%")
        return "\n".join(rows)


class Pipeline:
    def __init__(self, config: PipelineConfig):
        self.config = config
        self._graph = None
        self._cache = diff_cache.DiffCache(config.cache_dir)

    def _ensure_graph(self):
        if self._graph is None:
            self._graph = depgraph.build_graph(self.config.repo_root)
        return self._graph

    def compress(self, focal_path: str, focal_symbols: set[str],
                 session_id: str | None = None) -> PipelineResult:
        graph = self._ensure_graph()

        focal_pf = graph.files.get(focal_path)
        if focal_pf is None:
            raise FileNotFoundError(f"{focal_path} not in parsed graph")

        # ---- Baseline: size of focal + naive "whole repo" context.
        all_paths = sorted(graph.files.keys())
        baseline_tokens = sum(
            count(graph.files[p].source, graph.files[p].language)
            for p in all_paths
        )

        # ---- Stage 2 (run first so Stage 1 can focus only on load-bearing files).
        dep_paths = depgraph.load_bearing_deps(
            graph, focal_path,
            hops=self.config.dep_hops,
            token_budget=self.config.dep_token_budget,
        )
        selected_paths = [focal_path] + [p for p in dep_paths if p != focal_path]
        selected_tokens = sum(
            count(graph.files[p].source, graph.files[p].language)
            for p in selected_paths
        )
        stage_dep = StageStats("2. Dep graph filter",
                               tokens_in=baseline_tokens,
                               tokens_out=selected_tokens)

        # ---- Stage 1: per-file AST pruning.
        pruned_files: dict[str, str] = {}
        prune_receipts: list[PruneReceipt] = []
        stage1_in = 0
        stage1_out = 0
        for p in selected_paths:
            pf = graph.files[p]
            stage1_in += count(pf.source, pf.language)
            # Focal file keeps the focal symbols; dep files stub *all*
            # their function bodies (we want signatures, not code).
            focal_for_file = focal_symbols if p == focal_path else set()
            src, receipt = prune(pf, focal_for_file)
            pruned_files[p] = src
            prune_receipts.append(receipt)
            stage1_out += receipt.tokens_after
        stage_prune = StageStats("1. AST structural pruning",
                                 tokens_in=stage1_in,
                                 tokens_out=stage1_out)

        # ---- Stage 3: safe normalization.
        normalized_files: dict[str, str] = {}
        stage3_in = 0
        stage3_out = 0
        for p, src in pruned_files.items():
            pf = graph.files[p]
            stage3_in += count(src, pf.language)
            out, rec = normalize.normalize(src, pf.language,
                                           aggressive=self.config.normalize_aggressive)
            normalized_files[p] = out
            stage3_out += rec.tokens_after
        stage_norm = StageStats("3. Lexical normalization",
                                tokens_in=stage3_in,
                                tokens_out=stage3_out)

        # ---- Stage 4: diff cache (optional, needs session_id).
        if session_id:
            diffed, diff_rec = self._cache.apply(session_id, normalized_files)
            stage_diff = StageStats("4. Diff cache",
                                    tokens_in=diff_rec.tokens_before,
                                    tokens_out=diff_rec.tokens_after)
            final_files = diffed
        else:
            stage_diff = StageStats("4. Diff cache (skipped)",
                                    tokens_in=stage3_out,
                                    tokens_out=stage3_out)
            final_files = normalized_files

        # ---- Render to a single context blob.
        rendered = _render(focal_path, selected_paths, final_files)

        return PipelineResult(
            rendered=rendered,
            stages=[stage_dep, stage_prune, stage_norm, stage_diff],
            focal_path=focal_path,
            focal_symbols=focal_symbols,
            dep_paths=[p for p in selected_paths if p != focal_path],
            prune_receipts=prune_receipts,
        )


def _render(focal: str, paths: list[str], files: dict[str, str]) -> str:
    """Join the final file contents into one context string suitable for
    dropping into a prompt. Focal file first, then deps ordered by name."""
    parts: list[str] = []
    order = [focal] + sorted(p for p in paths if p != focal)
    for p in order:
        if p not in files:
            continue
        tag = "FOCAL" if p == focal else "DEP"
        parts.append(f"===== [{tag}] {p} =====\n{files[p].rstrip()}\n")
    return "\n".join(parts)
