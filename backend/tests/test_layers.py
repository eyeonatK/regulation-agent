from __future__ import annotations

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"

OURS = "app"


def _top_level_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.append(node.module)
    return names


def _py_files(layer: str) -> list[Path]:
    folder = APP / layer
    if not folder.is_dir():
        return []
    return sorted(folder.rglob("*.py"))


def _is(name: str, prefix: str) -> bool:
    return name == prefix or name.startswith(prefix + ".")


def _violations(
    layer: str,
    forbidden: tuple[str, ...],
    allowed: tuple[str, ...] = (),
) -> list[str]:
    found: list[str] = []
    for path in _py_files(layer):
        for name in _top_level_imports(path):
            if not _is(name, OURS):
                continue
            if any(_is(name, ok) for ok in allowed):
                continue
            if any(_is(name, bad) for bad in forbidden):
                found.append(f"{path.relative_to(APP)} → {name}")
    return found


def test_models_import_nothing_but_models() -> None:
    offenders = _violations("models", forbidden=(OURS,), allowed=("app.models",))
    assert not offenders, (
        "models 가 다른 계층을 import 합니다. 모델은 맨 아래층이라 아무도 올려다보지 "
        "않습니다. 필요한 값은 인자로 받고, 규칙은 services 로 올리세요:\n  "
        + "\n  ".join(offenders)
    )


def test_api_does_not_import_repositories_or_models() -> None:
    offenders = _violations("api/v1", forbidden=("app.repositories", "app.models"))
    assert not offenders, (
        "라우터가 repositories/models 를 직접 import 합니다. 그 호출을 services 의 "
        "함수로 옮기고 라우터는 그 함수만 부르세요:\n  " + "\n  ".join(offenders)
    )


def test_services_do_not_import_api() -> None:
    offenders = _violations("services", forbidden=("app.api",))
    assert not offenders, (
        "services 가 api 를 import 합니다. 의존이 거꾸로 섰습니다. 필요한 값은 "
        "라우터가 인자로 내려 주게 바꾸세요:\n  " + "\n  ".join(offenders)
    )


def test_repositories_do_not_import_services_or_api() -> None:
    offenders = _violations("repositories", forbidden=("app.services", "app.api"))
    assert not offenders, (
        "repositories 가 services/api 를 import 합니다. 판단은 services 에 두고 "
        "리포지토리는 값만 돌려주세요:\n  " + "\n  ".join(offenders)
    )


def test_services_reach_integrations_only_through_factory() -> None:
    offenders = _violations(
        "services",
        forbidden=("app.integrations",),
        allowed=("app.integrations.factory",),
    )
    assert not offenders, (
        "services 가 어댑터를 직접 import 합니다. integrations/factory.py 를 거쳐 "
        "Protocol 타입으로만 받으세요:\n  " + "\n  ".join(offenders)
    )


def test_tools_do_not_import_each_other() -> None:
    offenders = _violations("tools", forbidden=("app.tools", "app.services", "app.api"),
                            allowed=("app.tools.registry",))
    assert not offenders, (
        "도구가 다른 도구나 위층을 import 합니다. 공통 로직은 rag/ 나 services/ 로 "
        "내리고 도구는 그것을 부르세요:\n  " + "\n  ".join(offenders)
    )
