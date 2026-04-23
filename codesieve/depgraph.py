"""Stage 2 — Dependency-graph injection.

Builds a static import/reference graph across a repo and, given a focal
file, returns the 1-hop (and optionally N-hop) set of files the focal
file actually depends on. Those files are what we *also* prune and hand
to the LLM, instead of keyword-similarity neighbors.

Caveats we already flagged to the user:
  - N > 2 explodes token cost; default is 1.
  - Duck-typed / reflection-heavy call sites are invisible here.
  - This is static; a hybrid (static + embedding) would catch more.

The public entry point is `build_graph(root)` and `load_bearing_deps`.
"""

from __future__ import annotations
import os
from collections import defaultdict
from dataclasses import dataclass, field

from .parsers import parser_for
from .parsers.base import ParsedFile


@dataclass
class RepoGraph:
    # path -> ParsedFile
    files: dict[str, ParsedFile] = field(default_factory=dict)
    # path -> set of paths this file imports
    imports: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    # declaration_name -> set of paths declaring it (for cross-file resolution)
    declarers: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))

    def neighbors(self, path: str, hops: int = 1) -> list[str]:
        seen: set[str] = set()
        frontier: set[str] = {path}
        for _ in range(hops):
            next_frontier: set[str] = set()
            for p in frontier:
                for dep in self.imports.get(p, ()):
                    if dep not in seen and dep != path:
                        next_frontier.add(dep)
                        seen.add(dep)
            frontier = next_frontier
            if not frontier:
                break
        return sorted(seen)


def build_graph(root: str) -> RepoGraph:
    """Walk `root`, parse every .py and .java file, and link imports."""
    g = RepoGraph()
    paths: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        # Skip noise directories.
        dirnames[:] = [d for d in dirnames
                       if d not in (".git", "__pycache__", "target", "build",
                                    "node_modules", ".venv", "dist")]
        for fn in filenames:
            if fn.endswith((".py", ".java")):
                paths.append(os.path.join(dirpath, fn))

    # First pass: parse files, collect declarations.
    for p in paths:
        parser = parser_for(p)
        if not parser:
            continue
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                src = f.read()
        except OSError:
            continue
        pf = parser.parse(p, src)
        g.files[p] = pf
        for sym in pf.symbols:
            for name in sym.declarations or {sym.name.split(".")[-1]}:
                g.declarers[name].add(p)

    # Second pass: resolve imports into edges.
    for path, pf in g.files.items():
        for imp in pf.imports:
            targets = _resolve_import(imp.name, pf, g, root)
            for t in targets:
                if t != path:
                    g.imports[path].add(t)

    return g


def load_bearing_deps(graph: RepoGraph, focal_path: str,
                      hops: int = 1, token_budget: int | None = None) -> list[str]:
    """Pick which dep files to actually include. Ranked by:
      1. direct imports first (hop 1)
      2. files whose declared symbols are referenced in the focal file
      3. size (smaller first, so we can fit more within a budget)
    """
    from .tokenizer import count

    focal_pf = graph.files.get(focal_path)
    if not focal_pf:
        return []

    # 1. direct import edges (graph walk).
    candidates = set(graph.neighbors(focal_path, hops=hops))

    # 2. Reference-based augmentation. For every identifier the focal
    # file references, include any file that declares it.
    all_refs: set[str] = set()
    for s in focal_pf.symbols:
        all_refs |= s.references
    for imp in focal_pf.imports:
        all_refs |= imp.references
    for name in all_refs:
        for p in graph.declarers.get(name, ()):
            if p != focal_path:
                candidates.add(p)

    # 3. Rank by size, then apply budget if provided.
    ranked = sorted(
        candidates,
        key=lambda p: count(graph.files[p].source, graph.files[p].language),
    )

    if token_budget is None:
        return ranked

    chosen: list[str] = []
    spent = 0
    for p in ranked:
        t = count(graph.files[p].source, graph.files[p].language)
        if spent + t > token_budget:
            continue
        chosen.append(p)
        spent += t
    return chosen


# -------------------- import resolution --------------------------------


def _resolve_import(name: str, pf: ParsedFile, g: RepoGraph, root: str) -> list[str]:
    """Map a raw import string to concrete file paths in the repo."""
    if pf.language == "python":
        return _resolve_python(name, g, root)
    if pf.language == "java":
        return _resolve_java(name, g, root)
    return []


def _resolve_python(name: str, g: RepoGraph, root: str) -> list[str]:
    # name is formatted as either "pkg.mod" or "pkg.mod:a,b,c" by the
    # python parser. Strip to the module part.
    mod = name.split(":", 1)[0]
    parts = mod.split(".")
    # Try to resolve against repo layout.
    candidates: list[str] = []
    if parts:
        rel_py = os.path.join(*parts) + ".py"
        rel_pkg = os.path.join(*parts, "__init__.py")
        for rel in (rel_py, rel_pkg):
            full = os.path.join(root, rel)
            if full in g.files:
                candidates.append(full)
    # If the imported names are also declared somewhere else in the repo,
    # fall back to that.
    if not candidates:
        imported_names = name.split(":", 1)[1].split(",") if ":" in name else []
        for n in imported_names:
            n = n.strip()
            for p in g.declarers.get(n, ()):
                candidates.append(p)
    return candidates


def _resolve_java(name: str, g: RepoGraph, root: str) -> list[str]:
    # Java imports look like "com.example.Foo" or "com.example.*".
    parts = name.rstrip(".*").split(".")
    if not parts:
        return []
    # Prefer a file whose path ends with the fully-qualified class name.
    target = "/".join(parts) + ".java"
    hits = [p for p in g.files if p.endswith(target)]
    if hits:
        return hits
    # Fallback: class-name match.
    last = parts[-1]
    return [p for p in g.declarers.get(last, set())]
