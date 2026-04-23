"""CodeSieve — context-token reduction pipeline for coding LLMs.

Four-stage pipeline:
  1. AST-aware structural pruning
  2. Dependency-graph injection
  3. Safe lexical normalization
  4. Diff-based session caching
"""

from .pipeline import Pipeline, PipelineConfig, PipelineResult  # noqa: F401

__version__ = "0.1.0"
