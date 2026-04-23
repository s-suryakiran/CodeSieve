"""Stage 1 — AST-aware structural pruning.

Given a `ParsedFile` and a set of focal symbols (the function(s) the
developer is actively working on), return pruned source where:

  - Focal symbols are kept 100% intact.
  - Other functions/methods are reduced to signature + docstring + `...`.
  - Imports, class declarations, and fields are kept (type info matters).
  - A "prune receipt" is recorded so downstream stages can reason about
    what was dropped.
"""

from __future__ import annotations
from dataclasses import dataclass

from .parsers.base import ParsedFile, Symbol
from .parsers import python_parser, java_parser


@dataclass
class PruneReceipt:
    path: str
    kept_symbols: list[str]
    stubbed_symbols: list[str]
    tokens_before: int
    tokens_after: int

    @property
    def tokens_saved(self) -> int:
        return self.tokens_before - self.tokens_after


def prune(pf: ParsedFile, focal: set[str]) -> tuple[str, PruneReceipt]:
    """Return (pruned_source, receipt). `focal` is a set of simple or
    qualified symbol names to preserve."""
    from .tokenizer import count
    tokens_before = count(pf.source, pf.language)

    # Pick the right stub renderer per language.
    if pf.language == "python":
        renderer = python_parser.render_stub
        joiner = "\n\n"
        top_joiner = "\n"
    elif pf.language == "java":
        renderer = java_parser.render_stub
        joiner = "\n\n"
        top_joiner = "\n"
    else:
        return pf.source, PruneReceipt(pf.path, [], [],
                                       tokens_before, tokens_before)

    kept: list[str] = []
    stubbed: list[str] = []
    chunks: list[str] = []

    # 1. Module docstring (Python only, small, always keep).
    if pf.module_doc:
        chunks.append(f'"""{pf.module_doc}"""')

    # 2. Imports — always kept.
    for imp in pf.imports:
        chunks.append(imp.body.rstrip())
    if pf.imports:
        chunks.append("")  # blank line separator

    # 3. Symbols. For Java, classes contain methods, and those methods
    # are ALSO in the flat symbol list. We need to render each class
    # specially: keep the class header and field declarations, then
    # render its methods either in-full or as stubs.
    if pf.language == "java":
        rendered = _render_java(pf, focal, renderer)
        chunks.append(rendered.source)
        kept.extend(rendered.kept)
        stubbed.extend(rendered.stubbed)
    else:
        # Python: top-level symbols are either kept in full or stubbed.
        # Class symbols recurse into their methods.
        top_level = [s for s in pf.symbols if "." not in s.name]
        for s in top_level:
            if s.kind == "class":
                rendered = _render_python_class(pf, s, focal, renderer)
                chunks.append(rendered.source)
                kept.extend(rendered.kept)
                stubbed.extend(rendered.stubbed)
            elif s.kind == "field":
                chunks.append(s.body.rstrip())
            else:
                if _is_focal(s, focal):
                    chunks.append(s.body.rstrip())
                    kept.append(s.name)
                else:
                    chunks.append(renderer(s))
                    stubbed.append(s.name)

    pruned_source = top_joiner.join(chunks).rstrip() + "\n"
    tokens_after = count(pruned_source, pf.language)
    return pruned_source, PruneReceipt(
        path=pf.path,
        kept_symbols=kept,
        stubbed_symbols=stubbed,
        tokens_before=tokens_before,
        tokens_after=tokens_after,
    )


# ----------------------------- helpers ---------------------------------


@dataclass
class _Render:
    source: str
    kept: list[str]
    stubbed: list[str]


def _is_focal(s: Symbol, focal: set[str]) -> bool:
    simple = s.name.split(".")[-1]
    return s.name in focal or simple in focal


def _render_python_class(pf: ParsedFile, cls: Symbol, focal: set[str],
                         renderer) -> _Render:
    """Render a Python class: keep header; for each method, keep or stub."""
    kept: list[str] = []
    stubbed: list[str] = []

    # The class header is the first line(s) of cls.body ending with ':'.
    header_lines = []
    for line in cls.body.splitlines():
        header_lines.append(line)
        if line.rstrip().endswith(":"):
            break
    header = "\n".join(header_lines)

    # Class docstring (if any)
    indent = "    "
    parts = [header]
    if cls.docstring:
        parts.append(f'{indent}"""{cls.docstring}"""')

    # Emit methods in declared order.
    methods = [s for s in pf.symbols if s.name.startswith(cls.name + ".")]
    for m in methods:
        if _is_focal(m, focal):
            parts.append(_reindent(m.body, base=indent))
            kept.append(m.name)
        else:
            parts.append(_reindent(renderer(m), base=indent))
            stubbed.append(m.name)

    if not methods:
        parts.append(f"{indent}...")

    return _Render(source="\n".join(parts), kept=kept, stubbed=stubbed)


def _reindent(text: str, base: str) -> str:
    """Ensure the text starts at `base` indent level. python_parser gives
    us absolute indentation from the file; we want it nested inside a
    class, so we normalize to exactly `base` (4 spaces) at the shallowest
    non-empty line."""
    lines = text.splitlines()
    non_empty = [l for l in lines if l.strip()]
    if not non_empty:
        return text
    cur = min(len(l) - len(l.lstrip()) for l in non_empty)
    if cur == len(base):
        return text
    delta = len(base) - cur
    if delta > 0:
        pad = " " * delta
        return "\n".join((pad + l) if l.strip() else l for l in lines)
    # dedent
    return "\n".join(l[-delta:] if len(l) >= -delta else l.lstrip() for l in lines)


def _render_java(pf: ParsedFile, focal: set[str], renderer) -> _Render:
    """Render a Java file by walking classes and selectively stubbing
    methods. We rebuild the source around class boundaries so the output
    is still syntactically sensible Java."""
    kept: list[str] = []
    stubbed: list[str] = []

    # Group symbols by "owning class". Top-level classes only for now;
    # nested classes are flattened and rendered at the same level, which
    # isn't perfect Java but preserves information for the LLM.
    classes = [s for s in pf.symbols if s.kind == "class"]
    methods = [s for s in pf.symbols if s.kind == "method"]
    fields = [s for s in pf.symbols if s.kind == "field"]

    if not classes:
        # File with no class? Just concatenate surviving members.
        out = []
        for m in methods:
            if _is_focal(m, focal):
                out.append(m.body); kept.append(m.name)
            else:
                out.append(renderer(m)); stubbed.append(m.name)
        return _Render("\n\n".join(out), kept, stubbed)

    rendered_parts: list[str] = []
    for cls in classes:
        header = cls.signature.rstrip()
        if not header.endswith("{"):
            header = header + " {"
        body_parts: list[str] = []

        # Fields first (small, typed, always kept).
        for f in fields:
            if f.name.startswith(cls.name + "."):
                body_parts.append("    " + f.body.strip())

        # Methods in the class.
        for m in methods:
            if not m.name.startswith(cls.name + "."):
                continue
            if _is_focal(m, focal):
                body_parts.append(_indent_block(m.body.strip(), "    "))
                kept.append(m.name)
            else:
                body_parts.append(_indent_block(renderer(m), "    "))
                stubbed.append(m.name)

        rendered_parts.append(header + "\n" + "\n\n".join(body_parts) + "\n}")

    return _Render(source="\n\n".join(rendered_parts), kept=kept, stubbed=stubbed)


def _indent_block(text: str, pad: str) -> str:
    return "\n".join(pad + line if line.strip() else line for line in text.splitlines())
