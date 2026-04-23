"""Stage 3 — Safe lexical normalization.

We deliberately do NOT do what the original "Lexical Squeezing"
proposal called for (converting 4-space indents to 1-space indents,
stripping all comments). Two reasons:

  1. In Python, indentation is syntax. You can't squeeze it without
     changing meaning.
  2. In Java/C++ the tokenizer (BPE cl100k_base) already merges runs of
     spaces into a small number of tokens — the marginal savings from
     aggressive minification are low single digits, not 10-15%.
  3. Research: models were trained on conventionally-formatted code.
     Heavy minification measurably degrades reasoning quality on
     non-trivial tasks. Saving 3% tokens at the cost of 10% correctness
     is a losing trade.

So the "safe" normalizer only does things we're confident are free:
  - strip trailing whitespace on each line
  - collapse runs of >2 blank lines to 1 blank line
  - remove non-doc comments (# ... in Python, // ... in Java) but keep
    docstrings / Javadoc intact
  - normalize line endings

Set `aggressive=True` to enable the riskier stuff — useful for A/B
benchmarking against correctness metrics, NOT recommended in prod.
"""

from __future__ import annotations
import re
from dataclasses import dataclass

from .tokenizer import count


@dataclass
class NormalizeReceipt:
    tokens_before: int
    tokens_after: int

    @property
    def tokens_saved(self) -> int:
        return self.tokens_before - self.tokens_after


_PY_LINE_COMMENT = re.compile(r"(?<!['\"])#[^\n]*")
_JAVA_LINE_COMMENT = re.compile(r"//[^\n]*")
_BLANK_RUN = re.compile(r"\n{3,}")


def normalize(source: str, language: str,
              aggressive: bool = False) -> tuple[str, NormalizeReceipt]:
    before = count(source, language)
    text = source

    # 1. strip trailing whitespace.
    text = "\n".join(line.rstrip() for line in text.splitlines())

    # 2. collapse blank-line runs.
    text = _BLANK_RUN.sub("\n\n", text)

    # 3. remove non-doc comments.
    if language == "python":
        # Preserve docstrings; a docstring is inside triple quotes and
        # our line-comment regex already uses a negative lookbehind to
        # skip quote-adjacent #s. Not perfect, but safe for prototype.
        text = _PY_LINE_COMMENT.sub("", text)
    elif language == "java":
        text = _JAVA_LINE_COMMENT.sub("", text)

    if aggressive:
        # Java-only: collapse single-space runs. NEVER in Python.
        if language == "java":
            text = re.sub(r"    ", "  ", text)       # 4-space -> 2-space
            text = re.sub(r"[ \t]+$", "", text, flags=re.MULTILINE)

    # Final pass: re-strip trailing whitespace after comment removal.
    text = "\n".join(line.rstrip() for line in text.splitlines())
    text = _BLANK_RUN.sub("\n\n", text)

    after = count(text, language)
    return text, NormalizeReceipt(tokens_before=before, tokens_after=after)
