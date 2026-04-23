"""Shared data structures for language parsers.

A `Symbol` is any top-level-or-nested entity we might want to prune
individually: a function, method, class, or module-level constant block.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal, Protocol


SymbolKind = Literal["function", "method", "class", "field", "import", "module_doc"]


@dataclass
class Symbol:
    name: str                     # qualified name within the file, e.g. "Foo.bar"
    kind: SymbolKind
    signature: str                # single- or multi-line header to keep when pruning
    body: str                     # full text of the symbol (signature + body)
    docstring: str = ""           # first docstring / javadoc if present
    start_line: int = 0           # 1-indexed, inclusive
    end_line: int = 0             # 1-indexed, inclusive
    # Names this symbol references (best-effort static lookup). Used by the
    # dependency graph to decide which other files/symbols are load-bearing.
    references: set[str] = field(default_factory=set)
    # Names this symbol declares (helps inverse lookup).
    declarations: set[str] = field(default_factory=set)

    def token_cost(self, counter) -> int:
        return counter.count(self.body)


@dataclass
class ParsedFile:
    path: str
    language: Literal["python", "java"]
    source: str
    imports: list[Symbol]
    symbols: list[Symbol]         # ordered by appearance (flat list)
    module_doc: str = ""

    def find(self, qualified_or_simple: str) -> Symbol | None:
        """Return the first symbol matching a simple or qualified name."""
        for s in self.symbols:
            if s.name == qualified_or_simple or s.name.split(".")[-1] == qualified_or_simple:
                return s
        return None


class LanguageParser(Protocol):
    language: str

    def parse(self, path: str, source: str) -> ParsedFile: ...
