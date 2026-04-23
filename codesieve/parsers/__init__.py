from .base import ParsedFile, Symbol, LanguageParser  # noqa: F401
from .python_parser import PythonParser  # noqa: F401
from .java_parser import JavaParser  # noqa: F401


def parser_for(path: str) -> LanguageParser | None:
    if path.endswith(".py"):
        return PythonParser()
    if path.endswith(".java"):
        return JavaParser()
    return None
