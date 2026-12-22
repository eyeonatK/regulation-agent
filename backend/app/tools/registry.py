from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from app.core.exceptions import ApprovalRequired


class SideEffect(str, Enum):
    NONE = "none"
    INTERNAL = "internal"
    EXTERNAL = "external"


@dataclass
class Tool:
    name: str
    description: str
    side_effect: SideEffect
    fn: Callable
    schema: dict
    reversible: bool = True

    def run(self, **kwargs) -> dict:
        if self.side_effect is SideEffect.EXTERNAL:
            raise ApprovalRequired(f"'{self.name}' 은 승인 없이 실행할 수 없습니다",
                                   detail="approval_service.approve() 를 통해서만 실행됩니다")
        return self.fn(**kwargs)


_REGISTRY: dict[str, Tool] = {}


def register(tool: Tool) -> Tool:
    tool.side_effect = SideEffect(tool.side_effect)
    _REGISTRY[tool.name] = tool
    return tool


def get(name: str) -> Tool:
    if name not in _REGISTRY:
        raise KeyError(f"등록되지 않은 도구: {name}")
    return _REGISTRY[name]


def all_tools() -> list[Tool]:
    return list(_REGISTRY.values())


def load_all() -> None:
    from app.tools import create_draft, search_documents

    for m in (search_documents, create_draft):
        register(Tool(name=m.NAME, description=m.SCHEMA["description"],
                      side_effect=m.SIDE_EFFECT, fn=m.run, schema=m.SCHEMA))
    from app.tools import send_slack
    from app.tools import get_document_versions
