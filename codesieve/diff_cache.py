"""Stage 4 — Diff-based session cache.

In a typical coding agent session, 80-95% of the context doesn't change
between turns. Re-sending it wastes tokens and model cache warmth.

This stage maintains a per-session manifest of file content hashes. On
the second and subsequent calls within a session, it emits:

  - full text for files that are new or whose hash changed
  - a "digest line" for unchanged files: `// [unchanged] path (hash)`
    which the LLM can recognize as a stable reference to earlier context

The cache is file-backed (JSON) so it survives across CLI invocations.
It's keyed by session_id, which in an LSP deployment would be the
editor's workspace/document-version pair.

NOTE: for prompt-caching APIs (Anthropic/OpenAI), this stage is
complementary — they cache by prefix hash, and we deliberately emit a
stable, byte-identical prefix for unchanged files so those caches hit.
"""

from __future__ import annotations
import hashlib
import json
import os
from dataclasses import dataclass


@dataclass
class DiffReceipt:
    session_id: str
    unchanged_files: list[str]
    changed_files: list[str]
    tokens_before: int
    tokens_after: int

    @property
    def tokens_saved(self) -> int:
        return self.tokens_before - self.tokens_after


class DiffCache:
    """Persistent per-session file-hash manifest."""

    def __init__(self, cache_dir: str = ".codesieve-cache"):
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)

    def _manifest_path(self, session_id: str) -> str:
        safe = "".join(c if c.isalnum() else "_" for c in session_id)
        return os.path.join(self.cache_dir, f"{safe}.json")

    def _load(self, session_id: str) -> dict[str, str]:
        p = self._manifest_path(session_id)
        if not os.path.exists(p):
            return {}
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            return {}

    def _save(self, session_id: str, manifest: dict[str, str]) -> None:
        with open(self._manifest_path(session_id), "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, sort_keys=True)

    def apply(self, session_id: str,
              files: dict[str, str]) -> tuple[dict[str, str], DiffReceipt]:
        """Given {path: source}, return {path: rendered_source} with
        unchanged files replaced by a short reference line. Updates the
        manifest."""
        from .tokenizer import count

        manifest = self._load(session_id)
        out: dict[str, str] = {}
        unchanged: list[str] = []
        changed: list[str] = []
        tokens_before = 0
        tokens_after = 0
        new_manifest: dict[str, str] = {}

        for path, source in files.items():
            h = _hash(source)
            language = _lang_for(path)
            t_full = count(source, language)
            tokens_before += t_full

            if manifest.get(path) == h:
                ref = _reference_line(path, h, language)
                out[path] = ref
                unchanged.append(path)
                tokens_after += count(ref, language)
            else:
                out[path] = source
                changed.append(path)
                tokens_after += t_full
            new_manifest[path] = h

        self._save(session_id, new_manifest)
        return out, DiffReceipt(
            session_id=session_id,
            unchanged_files=unchanged,
            changed_files=changed,
            tokens_before=tokens_before,
            tokens_after=tokens_after,
        )


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _lang_for(path: str) -> str:
    if path.endswith(".py"):
        return "python"
    if path.endswith(".java"):
        return "java"
    return "text"


def _reference_line(path: str, h: str, language: str) -> str:
    prefix = "# " if language == "python" else "// "
    return f"{prefix}[codesieve:unchanged] {path} @ {h}"
