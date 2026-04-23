"""Token counting.

Uses tiktoken (the cl100k_base BPE that Anthropic/OpenAI report in billing)
for exact counts. Falls back to a character-density heuristic if tiktoken
is unavailable, so the pipeline still runs in constrained environments —
budgets and savings reports drift 5-15% under the fallback.
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache

log = logging.getLogger(__name__)

try:
    import tiktoken  # type: ignore
    _HAVE_TIKTOKEN = True
except ImportError:
    tiktoken = None  # type: ignore
    _HAVE_TIKTOKEN = False


_HEURISTIC_RATIOS = {
    "python": 3.6,
    "java": 3.4,
    "text": 4.0,
}


@lru_cache(maxsize=1)
def _encoder():
    if not _HAVE_TIKTOKEN:
        return None
    try:
        return tiktoken.get_encoding("cl100k_base")
    except Exception as e:
        log.warning("tiktoken encoder unavailable (%s); using heuristic", e)
        return None


def count(text: str, language: str = "text") -> int:
    if not text:
        return 0
    enc = _encoder()
    if enc is not None:
        return len(enc.encode(text, disallowed_special=()))
    # Heuristic fallback: density + one token per newline.
    ratio = _HEURISTIC_RATIOS.get(language, _HEURISTIC_RATIOS["text"])
    newlines = text.count("\n")
    non_nl = len(text) - newlines
    return int(round(non_nl / ratio + newlines))


_SUSPICIOUS_LONG_LINE = re.compile(r"^.{400,}$", re.MULTILINE)


def looks_minified(text: str) -> bool:
    return bool(_SUSPICIOUS_LONG_LINE.search(text))


def using_tiktoken() -> bool:
    return _encoder() is not None
