"""The backend keeps the frontend's limit on function length (ESLint max-lines-per-function: 60).
ruff has no rule for it, so this test is the check. Complexity and argument counts are ruff's (C90, PLR0913)."""

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
MAX_LINES = 60


def test_no_function_is_longer_than_60_lines():
    too_long = []
    for path in sorted(APP.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                lines = node.end_lineno - node.lineno + 1
                if lines > MAX_LINES:
                    too_long.append(f"{path.name}:{node.lineno} {node.name} ({lines} lines)")
    assert too_long == []
