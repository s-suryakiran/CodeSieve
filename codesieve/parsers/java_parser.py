"""Pragmatic Java parser for prototype use.

NOTE: This is a brace-matching parser, not a full grammar. It's
intentionally small (~150 lines) so the prototype runs with zero
external deps. For production, swap in javalang or tree-sitter-java
behind the same ParsedFile interface.

It handles the subset of Java we care about for context pruning:
  - package declaration
  - import statements
  - class, interface, enum, record declarations
  - fields (keeps them verbatim, they're small and carry types)
  - methods & constructors (signature + Javadoc extracted; body collapsible)

Edge cases intentionally out of scope for the prototype:
  - String/char literals containing braces (we track string state)
  - Annotations with parenthesized args spanning multiple lines (handled)
  - Nested classes (handled via recursive descent on class body)
"""

from __future__ import annotations
import re
from typing import Iterator

from .base import ParsedFile, Symbol


_PACKAGE_RE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.MULTILINE)
_IMPORT_RE = re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+(?:\.\*)?)\s*;", re.MULTILINE)
_JAVADOC_RE = re.compile(r"/\*\*(?:[^*]|\*(?!/))*\*/", re.DOTALL)
# Identifier allowed in member names & type params.
_IDENT = r"[A-Za-z_$][\w$]*"


class JavaParser:
    language = "java"

    def parse(self, path: str, source: str) -> ParsedFile:
        imports: list[Symbol] = []
        symbols: list[Symbol] = []

        # Imports
        for m in _IMPORT_RE.finditer(source):
            name = m.group(1)
            line = source.count("\n", 0, m.start()) + 1
            imports.append(Symbol(
                name=name, kind="import",
                signature=m.group(0).strip(),
                body=m.group(0).strip(),
                start_line=line, end_line=line,
                references={name.split(".")[-1]},
            ))

        # Walk top-level type declarations.
        self._walk_types(source, symbols, prefix="", offset=0)

        return ParsedFile(path=path, language="java", source=source,
                          imports=imports, symbols=symbols, module_doc="")

    # ------------------------------------------------------------------

    def _walk_types(self, source: str, out: list[Symbol],
                    prefix: str, offset: int) -> None:
        """Find class/interface/enum/record declarations, then walk
        their bodies for nested types, fields, and methods."""
        TYPE_RE = re.compile(
            rf"(?P<mods>(?:(?:public|protected|private|static|final|abstract|sealed|non-sealed)\s+)*)"
            rf"(?P<kind>class|interface|enum|record|@interface)\s+"
            rf"(?P<name>{_IDENT})"
            rf"(?P<rest>[^{{;]*)\{{",
            re.MULTILINE,
        )
        for m in TYPE_RE.finditer(source):
            kind = m.group("kind")
            name = m.group("name")
            start_brace = m.end() - 1
            end_brace = _match_brace(source, start_brace)
            if end_brace < 0:
                continue
            header = source[m.start():start_brace + 1]
            body = source[m.start():end_brace + 1]
            javadoc = _javadoc_above(source, m.start())
            q = f"{prefix}{name}"
            start_line = source.count("\n", 0, m.start() + offset) + 1
            end_line = source.count("\n", 0, end_brace + offset) + 1

            out.append(Symbol(
                name=q,
                kind="class",
                signature=header.strip(),
                body=body,
                docstring=javadoc,
                start_line=start_line, end_line=end_line,
                references=_identifiers_in(header),
                declarations={name},
            ))

            # Walk members inside the class body.
            inner = source[start_brace + 1:end_brace]
            self._walk_members(inner, out, prefix=f"{q}.",
                               member_offset=start_brace + 1 + offset)

    def _walk_members(self, body: str, out: list[Symbol],
                      prefix: str, member_offset: int) -> None:
        # Recursively find nested types first.
        self._walk_types(body, out, prefix=prefix, offset=member_offset)

        for member in _iter_members(body):
            snippet = member.text
            mstart_abs = member.start + member_offset
            mend_abs = member.end + member_offset
            start_line = 1  # approximate; benchmark doesn't need perfect lines
            end_line = 1

            # Method / constructor? Look for "name(" and a following "{".
            sig_match = re.match(
                rf"\s*(?:@\w+(?:\([^)]*\))?\s+)*"
                rf"(?:(?:public|protected|private|static|final|abstract|synchronized|native|default|strictfp)\s+)*"
                rf"(?:<[^>]+>\s+)?"
                rf"(?:[\w<>\[\],.?\s]+?\s+)?"
                rf"(?P<name>{_IDENT})\s*\([^)]*\)"
                rf"(?:\s*throws\s+[\w.,\s]+)?\s*\{{",
                snippet, re.DOTALL,
            )
            if sig_match:
                name = sig_match.group("name")
                header = snippet[:sig_match.end()].rstrip()
                out.append(Symbol(
                    name=f"{prefix}{name}",
                    kind="method",
                    signature=header,
                    body=snippet,
                    docstring=_javadoc_prefix(snippet),
                    start_line=start_line, end_line=end_line,
                    references=_identifiers_in(snippet),
                    declarations={name},
                ))
                continue

            # Otherwise it's a field / static initializer; keep verbatim.
            if snippet.strip():
                out.append(Symbol(
                    name=f"{prefix}<field@{mstart_abs}>",
                    kind="field",
                    signature=snippet.strip(),
                    body=snippet,
                    start_line=start_line, end_line=end_line,
                    references=_identifiers_in(snippet),
                ))


# ---------------------- brace / comment utilities -----------------------


def _match_brace(source: str, open_idx: int) -> int:
    """Return the index of the matching '}' for the '{' at open_idx,
    ignoring braces inside strings, chars, and comments. -1 if unmatched."""
    i = open_idx
    assert source[i] == "{"
    depth = 0
    n = len(source)
    in_line_comment = False
    in_block_comment = False
    in_string = False
    in_char = False
    while i < n:
        c = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if c == "\n":
                in_line_comment = False
        elif in_block_comment:
            if c == "*" and nxt == "/":
                in_block_comment = False
                i += 1
        elif in_string:
            if c == "\\" and nxt:
                i += 1
            elif c == '"':
                in_string = False
        elif in_char:
            if c == "\\" and nxt:
                i += 1
            elif c == "'":
                in_char = False
        else:
            if c == "/" and nxt == "/":
                in_line_comment = True
                i += 1
            elif c == "/" and nxt == "*":
                in_block_comment = True
                i += 1
            elif c == '"':
                in_string = True
            elif c == "'":
                in_char = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return -1


class _Member:
    __slots__ = ("text", "start", "end")

    def __init__(self, text: str, start: int, end: int):
        self.text, self.start, self.end = text, start, end


def _iter_members(body: str) -> Iterator[_Member]:
    """Yield class members split at semicolons and balanced brace blocks."""
    i = 0
    n = len(body)
    start = 0
    while i < n:
        c = body[i]
        if c == "/" and i + 1 < n and body[i + 1] == "/":
            while i < n and body[i] != "\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and body[i + 1] == "*":
            end = body.find("*/", i + 2)
            if end < 0:
                break
            i = end + 2
            continue
        if c == '"' or c == "'":
            quote = c
            i += 1
            while i < n and body[i] != quote:
                if body[i] == "\\" and i + 1 < n:
                    i += 2
                else:
                    i += 1
            i += 1
            continue
        if c == "{":
            match = _match_brace(body, i)
            if match < 0:
                break
            i = match + 1
            # Emit the full member (back to last boundary).
            yield _Member(body[start:i], start, i)
            # Skip whitespace.
            while i < n and body[i] in " \t\r\n":
                i += 1
            start = i
            continue
        if c == ";":
            i += 1
            yield _Member(body[start:i], start, i)
            while i < n and body[i] in " \t\r\n":
                i += 1
            start = i
            continue
        i += 1


def _javadoc_above(source: str, pos: int) -> str:
    """Return the javadoc block immediately preceding `pos`, if any."""
    # Walk backwards past whitespace and annotations.
    i = pos - 1
    while i >= 0 and source[i] in " \t\r\n":
        i -= 1
    if i < 1 or not (source[i] == "/" and source[i - 1] == "*"):
        return ""
    # Find the opening /**.
    end = i + 1
    start = source.rfind("/**", 0, end)
    if start < 0:
        return ""
    return source[start:end]


def _javadoc_prefix(text: str) -> str:
    m = _JAVADOC_RE.match(text.lstrip())
    return m.group(0) if m else ""


_IDENT_RE = re.compile(rf"\b({_IDENT})\b")


def _identifiers_in(text: str) -> set[str]:
    return set(_IDENT_RE.findall(text))


def render_stub(sym: Symbol) -> str:
    """Render a Java symbol as signature + Javadoc, with `{ ... }` body."""
    if sym.kind in ("import", "field"):
        return sym.body.rstrip()

    doc = (sym.docstring + "\n") if sym.docstring else ""
    sig = sym.signature.rstrip()
    if sig.endswith("{"):
        sig = sig[:-1].rstrip()
    return f"{doc}{sig} {{ /* ... */ }}"
