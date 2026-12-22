from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class LLMResult:
    text: str
    model: str
    input_tok: int = 0
    cache_tok: int = 0
    output_tok: int = 0
    cost_krw: float = 0.0
    latency_ms: int = 0
    extras: dict = field(default_factory=dict)


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@runtime_checkable
class LLMPort(Protocol):
    def answer(self, *, question: str, contexts: list[dict], user: dict,
               system: str | None = None) -> LLMResult: ...

    def answer_with_tools(
        self, *, messages: list[dict], tools: list[dict], user: dict
    ) -> LLMResult: ...


@dataclass
class ParsedBlock:
    kind: str
    locator: str
    text: str


@dataclass
class ParsedDoc:
    blocks: list[ParsedBlock] = field(default_factory=list)
    page_count: int = 0
    table_count: int = 0


@dataclass
class RetrievalResult:
    sources: list[dict] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    best_score: float = 0.0
    passed: bool = False
    version_note: str | None = None
    threshold: float = 0.55


@runtime_checkable
class ParserPort(Protocol):
    def parse(self, path: str) -> ParsedDoc: ...


@runtime_checkable
class EmbedderPort(Protocol):
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


@runtime_checkable
class RerankerPort(Protocol):
    name: str

    def score_pairs(self, query: str, texts: list[str]) -> list[float]: ...


@dataclass
class SlackResult:
    ok: bool
    channel: str = ""
    ts: str = ""
    error: str | None = None
    simulated: bool = False


@runtime_checkable
class SlackPort(Protocol):
    def post(self, *, channel: str, text: str) -> SlackResult: ...
