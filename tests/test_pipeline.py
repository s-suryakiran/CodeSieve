import ast
import tempfile

import pytest

from codesieve import Pipeline, PipelineConfig


def test_python_compress_produces_valid_python(python_repo, python_focal):
    result = Pipeline(PipelineConfig(repo_root=python_repo)).compress(
        focal_path=python_focal,
        focal_symbols={"place_order"},
    )
    # Focal file must still parse.
    focal_chunk = _extract_focal_chunk(result.rendered, python_focal)
    ast.parse(focal_chunk)
    assert "place_order" in result.rendered
    assert result.total_tokens_out < result.total_tokens_in


def test_java_compress_includes_focal_symbol(java_repo, java_focal):
    result = Pipeline(PipelineConfig(repo_root=java_repo)).compress(
        focal_path=java_focal,
        focal_symbols={"process"},
    )
    assert "process" in result.rendered
    assert result.total_tokens_out < result.total_tokens_in


def test_diff_cache_saves_tokens_on_second_call(python_repo, python_focal):
    with tempfile.TemporaryDirectory() as d:
        cfg = PipelineConfig(repo_root=python_repo, cache_dir=d)
        p = Pipeline(cfg)
        first = p.compress(python_focal, {"place_order"}, session_id="s1")
        second = p.compress(python_focal, {"place_order"}, session_id="s1")
        assert second.total_tokens_out < first.total_tokens_out


def test_invalid_focal_path_raises(python_repo):
    with pytest.raises(FileNotFoundError):
        Pipeline(PipelineConfig(repo_root=python_repo)).compress(
            focal_path="/nonexistent/file.py",
            focal_symbols=set(),
        )


def test_config_validation_rejects_bad_hops():
    with pytest.raises(ValueError, match="dep_hops"):
        PipelineConfig(repo_root=".", dep_hops=-1)
    with pytest.raises(ValueError, match="dep_hops"):
        PipelineConfig(repo_root=".", dep_hops=99)


def test_config_validation_rejects_empty_root():
    with pytest.raises(ValueError, match="repo_root"):
        PipelineConfig(repo_root="")


def _extract_focal_chunk(rendered: str, focal_path: str) -> str:
    marker = f"===== [FOCAL] {focal_path} ====="
    assert marker in rendered, "focal marker missing from rendered output"
    tail = rendered.split(marker, 1)[1]
    # Stop at next marker (dep file) or EOF.
    end = tail.find("===== [")
    return tail[:end] if end != -1 else tail
