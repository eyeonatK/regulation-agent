from types import SimpleNamespace

from app.integrations import llm_claude
from app.integrations.llm_claude import (
    ClaudeLLM,
    _system_blocks,
    _with_moving_breakpoint,
    estimate_cost_krw,
)

MAX_BREAKPOINTS = 4
EPHEMERAL = {"type": "ephemeral"}

KIM = {"name": "김민준", "dept": "인프라사업부 2팀"}
TOOLS = [
    {"name": "search_documents", "description": "사내 문서를 찾는다",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}}},
    {"name": "create_draft", "description": "문서 초안을 만든다",
     "input_schema": {"type": "object", "properties": {"title": {"type": "string"}}}},
]


class _FakeBlock:
    def __init__(self, text: str) -> None:
        self.type = "text"
        self.text = text

    def model_dump(self, exclude_none: bool = False) -> dict:
        return {"type": self.type, "text": self.text}


class _FakeClient:
    def __init__(self, *, input_tok: int = 100, cache_write: int = 0,
                 cache_read: int = 0, output_tok: int = 50) -> None:
        self.calls: list[dict] = []
        self.messages = self
        self._usage = SimpleNamespace(input_tokens=input_tok, output_tokens=output_tok,
                                      cache_creation_input_tokens=cache_write,
                                      cache_read_input_tokens=cache_read)

    def create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(content=[_FakeBlock("답")], usage=self._usage,
                               stop_reason="end_turn")


def _llm(**usage) -> tuple[ClaudeLLM, _FakeClient]:
    llm = ClaudeLLM.__new__(ClaudeLLM)
    fake = _FakeClient(**usage)
    llm._client = fake
    llm._model = "claude-haiku-4-5"
    return llm, fake


def test_answer_sends_system_as_blocks_with_breakpoint():
    llm, fake = _llm()
    llm.answer(question="출장비 한도가 얼마인가요?", contexts=[], user=KIM)

    system = fake.calls[0]["system"]
    assert isinstance(system, list) and len(system) == 1
    assert system[0]["cache_control"] == {"type": "ephemeral"}
    assert system[0]["text"] == llm_claude._load_prompt("answer_system.md")
    assert "출장비 한도" not in system[0]["text"]


def test_breakpoint_sits_before_the_person_line():
    llm, fake = _llm()
    msgs = [{"role": "user", "content": "출장비 규정 찾아 줘"}]
    llm.answer_with_tools(messages=msgs, tools=TOOLS, user=KIM)
    llm.answer_with_tools(messages=msgs, tools=TOOLS, user={"name": "한서영", "dept": "경영지원팀"})

    first, second = fake.calls[0]["system"], fake.calls[1]["system"]
    assert len(first) == 2
    assert first[0]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in first[1] and "김민준" in first[1]["text"]
    assert first[0] == second[0]
    assert all("cache_control" not in t for t in fake.calls[0]["tools"])


def test_cache_read_costs_a_tenth_of_input():
    base = estimate_cost_krw(1_000_000, 0)
    assert estimate_cost_krw(0, 0, cache_read_tok=1_000_000) == round(base * 0.1, 1)
    assert estimate_cost_krw(0, 0, cache_write_tok=1_000_000) == round(base * 1.25, 1)


def test_first_call_that_writes_cache_costs_more():
    plain = estimate_cost_krw(5_100, 50)
    first = estimate_cost_krw(100, 50, cache_write_tok=5_000)
    again = estimate_cost_krw(100, 50, cache_read_tok=5_000)
    assert first > plain > again


def test_cost_splits_terms_when_vendor_reports_cache():
    llm, _ = _llm(input_tok=100, cache_read=5_000, output_tok=50)
    result = llm.answer(question="질문", contexts=[], user=KIM)

    assert result.cost_krw == estimate_cost_krw(100, 50, cache_read_tok=5_000)
    assert result.cost_krw < estimate_cost_krw(5_100, 50)
    assert result.input_tok == 5_100
    assert result.cache_tok == 5_000


def test_cache_write_tokens_ride_in_extras():
    llm, _ = _llm(input_tok=100, cache_write=4_200)
    assert llm.answer(question="질문", contexts=[], user=KIM).extras["cache_write_tok"] == 4_200

    extras = llm.answer_with_tools(messages=[{"role": "user", "content": "질문"}],
                                   tools=TOOLS, user=KIM).extras
    assert extras["cache_write_tok"] == 4_200
    assert {"tool_calls", "stop_reason", "blocks"} <= set(extras)


def test_empty_prompt_makes_no_empty_block(monkeypatch):
    assert _system_blocks("") == []
    assert _system_blocks("   ", tail="## 질문한 사람") == [{"type": "text", "text": "## 질문한 사람"}]

    monkeypatch.setattr(llm_claude, "_load_prompt", lambda name: "")
    llm, fake = _llm()
    llm.answer(question="질문", contexts=[], user=KIM)
    assert fake.calls[0]["system"] == ""


def _count_breakpoints(kw: dict) -> int:
    system = kw.get("system")
    blocks = list(kw.get("tools", [])) + (system if isinstance(system, list) else [])
    for m in kw["messages"]:
        if isinstance(m["content"], list):
            blocks += m["content"]
    return sum("cache_control" in b for b in blocks)


def _next_turn(messages: list[dict], n: int) -> None:
    messages.append({"role": "assistant", "content": [
        {"type": "tool_use", "id": f"toolu_{n}", "name": "search_documents", "input": {"query": "출장비"}}]})
    messages.append({"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": f"toolu_{n}", "content": "(근거 한 건)"}]})


def test_moving_breakpoint_marks_only_the_last_block():
    messages = [{"role": "user", "content": "출장비 규정 찾아 줘"}]
    _next_turn(messages, 1)
    messages[-1]["content"].append({"type": "text", "text": "(덧붙인 글)"})

    out = _with_moving_breakpoint(messages)

    marked = [(i, j) for i, m in enumerate(out) if isinstance(m["content"], list)
              for j, blk in enumerate(m["content"]) if "cache_control" in blk]
    assert marked == [(len(out) - 1, len(out[-1]["content"]) - 1)]
    assert out[-1]["content"][-1]["cache_control"] == EPHEMERAL


def test_moving_breakpoint_leaves_callers_messages_untouched():
    messages = [{"role": "user", "content": "출장비 규정 찾아 줘"}]
    _next_turn(messages, 1)
    before = repr(messages)

    _with_moving_breakpoint(messages)

    assert repr(messages) == before
    assert _with_moving_breakpoint([]) == []


def test_string_content_becomes_a_marked_text_block():
    out = _with_moving_breakpoint([{"role": "user", "content": "출장비 규정 찾아 줘"}])

    assert out[0]["content"] == [
        {"type": "text", "text": "출장비 규정 찾아 줘", "cache_control": EPHEMERAL}]


def test_four_turns_keep_two_breakpoints_per_request():
    llm, fake = _llm()
    messages = [{"role": "user", "content": "출장비 규정 찾아 줘"}]
    for turn in range(1, 5):
        llm.answer_with_tools(messages=messages, tools=TOOLS, user=KIM)
        _next_turn(messages, turn)

    counts = [_count_breakpoints(kw) for kw in fake.calls]
    assert counts == [2, 2, 2, 2]
    assert max(counts) <= MAX_BREAKPOINTS
    assert all("cache_control" not in str(m) for m in messages)


def test_marking_the_original_would_pile_up_breakpoints():
    messages = [{"role": "user", "content": [{"type": "text", "text": "출장비 규정 찾아 줘"}]}]
    counts = []
    for turn in range(1, 5):
        messages[-1]["content"][-1]["cache_control"] = EPHEMERAL
        counts.append(1 + sum("cache_control" in b for m in messages for b in m["content"]))
        _next_turn(messages, turn)

    assert counts == [2, 3, 4, 5]
    assert counts[-1] > MAX_BREAKPOINTS
