import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"


def _where(test) -> list[str]:
    found = []
    for path in APP.rglob("*.py"):
        rel = path.relative_to(APP).as_posix()
        if rel == "tools/registry.py":
            continue
        if any(test(n) for n in ast.walk(ast.parse(path.read_text(encoding="utf-8")))):
            found.append(rel)
    return sorted(found)


def test_only_approval_service_reaches_slack() -> None:
    assert _where(lambda n: isinstance(n, ast.Attribute) and n.attr == "fn") == ["services/approval_service.py"]
    assert _where(lambda n: isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get"
                  and any(isinstance(a, ast.Constant) and a.value == "send_slack" for a in n.args)) == ["services/approval_service.py"]
    assert _where(lambda n: isinstance(n, ast.ImportFrom) and n.module == "app.integrations.slack") == ["integrations/factory.py"]
