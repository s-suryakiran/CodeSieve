from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def python_repo() -> str:
    return str(REPO_ROOT / "fixtures" / "python_repo")


@pytest.fixture
def python_focal(python_repo) -> str:
    return str(Path(python_repo) / "orders" / "service.py")


@pytest.fixture
def java_repo() -> str:
    return str(REPO_ROOT / "fixtures" / "java_repo")


@pytest.fixture
def java_focal(java_repo) -> str:
    return str(Path(java_repo) / "src" / "com" / "example" / "TradeProcessor.java")
