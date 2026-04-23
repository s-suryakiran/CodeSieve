"""Python parser built on the stdlib `ast` module.

We prefer stdlib `ast` over tree-sitter for Python specifically because:
  - It's exact (same grammar the interpreter uses).
  - `ast.get_source_segment` gives us precise char ranges.
  - No external C dependency to ship.

The parser emits a flat `list[Symbol]` where methods appear as
"ClassName.method_name" so the caller can address them without walking
a tree. Nested functions are emitted as "outer.inner".
"""

from __future__ import annotations
import ast
import textwrap
from typing import Iterable

from .base import ParsedFile, Symbol


class PythonParser:
    language = "python"

    def parse(self, path: str, source: str) -> ParsedFile:
        try:
            tree = ast.parse(source)
        except SyntaxError:
            # Fall back to an empty parse; the pipeline will skip pruning
            # and pass the file through untouched.
            return ParsedFile(path=path, language="python", source=source,
                              imports=[], symbols=[], module_doc="")

        src_lines = source.splitlines(keepends=True)
        module_doc = ast.get_docstring(tree) or ""

        imports: list[Symbol] = []
        symbols: list[Symbol] = []

        def _text(node: ast.AST) -> str:
            seg = ast.get_source_segment(source, node, padded=True)
            if seg is None:
                return ""
            # ast.get_source_segment excludes decorators. Manually prepend
            # them by extending backwards from the first decorator line.
            decorators = getattr(node, "decorator_list", None) or []
            if decorators:
                first_line = min(d.lineno for d in decorators)
                node_line = node.lineno
                if first_line < node_line:
                    prefix_lines = src_lines[first_line - 1:node_line - 1]
                    seg = "".join(prefix_lines) + seg
            return seg

        def _names_referenced(node: ast.AST) -> set[str]:
            refs: set[str] = set()
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name):
                    refs.add(sub.id)
                elif isinstance(sub, ast.Attribute):
                    # Record the rightmost attribute AND the root name, so
                    # `foo.bar.baz()` contributes both "foo" and "baz".
                    refs.add(sub.attr)
                    root = sub
                    while isinstance(root, ast.Attribute):
                        root = root.value
                    if isinstance(root, ast.Name):
                        refs.add(root.id)
            return refs

        def _make_symbol(node: ast.AST, qualname: str, kind: str) -> Symbol:
            body = _text(node)
            doc = ast.get_docstring(node) if isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ) else ""
            doc = doc or ""
            return Symbol(
                name=qualname,
                kind=kind,                      # type: ignore[arg-type]
                signature=_signature_for(node, body),
                body=body,
                docstring=doc,
                start_line=getattr(node, "lineno", 0),
                end_line=getattr(node, "end_lineno", 0),
                references=_names_referenced(node),
                declarations={qualname.split(".")[-1]},
            )

        def _walk_body(nodes: Iterable[ast.AST], prefix: str = "") -> None:
            for node in nodes:
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    # One symbol per import statement (keeps ordering).
                    imports.append(Symbol(
                        name=_import_name(node),
                        kind="import",
                        signature=_text(node),
                        body=_text(node),
                        start_line=node.lineno,
                        end_line=node.end_lineno or node.lineno,
                        references=_imported_names(node),
                    ))
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    q = f"{prefix}{node.name}"
                    kind = "method" if prefix else "function"
                    symbols.append(_make_symbol(node, q, kind))
                elif isinstance(node, ast.ClassDef):
                    q = f"{prefix}{node.name}"
                    symbols.append(_make_symbol(node, q, "class"))
                    _walk_body(node.body, prefix=f"{q}.")
                elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                    # Module- or class-level fields. We keep these whole —
                    # they're typically small and carry type information.
                    targets = _assign_targets(node)
                    if not targets:
                        continue
                    qname = f"{prefix}{targets[0]}"
                    symbols.append(Symbol(
                        name=qname, kind="field",
                        signature=_text(node), body=_text(node),
                        start_line=node.lineno,
                        end_line=node.end_lineno or node.lineno,
                        references=_names_referenced(node),
                        declarations=set(targets),
                    ))

        _walk_body(tree.body)

        return ParsedFile(path=path, language="python", source=source,
                          imports=imports, symbols=symbols,
                          module_doc=module_doc)


# ------------------------- helpers ---------------------------------------


def _signature_for(node: ast.AST, body_text: str) -> str:
    """Return just the header line(s) of a def/class, up to and including
    the trailing colon. For multi-line argument lists we keep all lines
    until the line that ends with ':'. We keep any leading @decorator
    lines that precede the def/class."""
    if not body_text:
        return ""
    lines = body_text.splitlines()
    out = []
    seen_header = False
    for line in lines:
        stripped = line.lstrip()
        # Decorator lines always belong to the header.
        if not seen_header and stripped.startswith("@"):
            out.append(line)
            continue
        out.append(line)
        seen_header = True
        rstripped = line.rstrip()
        if rstripped.endswith(":"):
            break
        # Protocol-style single-line body: `def foo() -> int: ...`
        # — signature is the whole line, and we should NOT later append
        # another body stub. Caller can detect this via `.endswith('...')`.
        if rstripped.endswith("..."):
            break
    return "\n".join(out)


def _import_name(node: ast.AST) -> str:
    if isinstance(node, ast.Import):
        return ", ".join(a.name for a in node.names)
    if isinstance(node, ast.ImportFrom):
        mod = node.module or ""
        return f"{mod}:{','.join(a.name for a in node.names)}"
    return "<import>"


def _imported_names(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Import):
        return {a.asname or a.name.split(".")[0] for a in node.names}
    if isinstance(node, ast.ImportFrom):
        return {a.asname or a.name for a in node.names}
    return set()


def _assign_targets(node: ast.AST) -> list[str]:
    out: list[str] = []
    if isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Name):
                out.append(t.id)
    elif isinstance(node, ast.AnnAssign):
        if isinstance(node.target, ast.Name):
            out.append(node.target.id)
    return out


def render_stub(sym: Symbol) -> str:
    """Render a symbol as its signature + docstring, eliding the body.

    For classes, we also elide method bodies but keep method signatures.
    This is the core move of Stage 1.
    """
    if sym.kind in ("import", "field"):
        return sym.body.rstrip()

    header = sym.signature.rstrip()
    indent = _leading_indent(sym.body.splitlines())

    # If the header already carries its own body (Protocol-style
    # `def foo() -> int: ...`), return it unchanged — appending another
    # `...` on a new indented line would be a SyntaxError.
    if header.endswith("..."):
        return header

    if sym.docstring:
        doc = textwrap.indent(f'"""{sym.docstring}"""', indent + "    ")
        return f"{header}\n{doc}\n{indent}    ..."
    return f"{header}\n{indent}    ..."


def _leading_indent(lines: list[str]) -> str:
    if not lines:
        return ""
    first = lines[0]
    return first[: len(first) - len(first.lstrip())]
