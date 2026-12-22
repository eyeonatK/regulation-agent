from __future__ import annotations

from collections.abc import Callable

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy, interrupt

from app.agent.state import ApprovalState, ChatState, SearchState

Step = Callable[[dict], dict]

MAX_REWRITES = 2


def build_search_graph(search: Step, fix: Step, routes: dict[str, Step], pick: Callable[[dict], str], *,
                       search_retry: RetryPolicy | None = None):
    g = StateGraph(SearchState)
    g.add_node("search", search, retry_policy=search_retry)
    g.add_node("fix", fix)
    for name, step in routes.items():
        g.add_node(name, step)
        g.add_edge(name, END)
    g.add_edge(START, "search")
    g.add_conditional_edges("search", pick, {"fix": "fix", **{name: name for name in routes}})
    g.add_edge("fix", "search")
    return g.compile()


def build_supervisor_graph(workers: dict[str, Step], pick: Callable[[dict], str]):
    def supervisor(state: dict) -> dict:
        return {"next": pick(state), "turns": state.get("turns", 0) + 1}

    g = StateGraph(ChatState)
    g.add_node("supervisor", supervisor)
    for name, step in workers.items():
        g.add_node(name, step)
        g.add_edge(name, "supervisor")
    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", lambda s: s["next"], {**{n: n for n in workers}, "finish": END})
    return g.compile()


def _gate(state: dict) -> dict:
    return {"decision": interrupt({"text": state["text"]})}


def build_approval_graph(draft: Step, send: Step, *, checkpointer, rewrite: Step | None = None):
    if checkpointer is None:
        raise ValueError("승인 그래프는 checkpointer 가 있어야 멈췄다 이어 갈 수 있습니다")
    g = StateGraph(ApprovalState)
    g.add_node("draft", draft)
    g.add_node("gate", _gate)
    g.add_node("send", send)
    g.add_edge(START, "draft")
    g.add_edge("draft", "gate")

    def pick(state: dict) -> str:
        if state["decision"].get("approved"):
            return "send"
        return "rewrite" if rewrite is not None and state.get("rewrites", 0) < MAX_REWRITES else "end"

    routes = {"send": "send", "end": END}
    if rewrite is not None:
        g.add_node("rewrite", rewrite)
        g.add_edge("rewrite", "gate")
        routes["rewrite"] = "rewrite"
    g.add_conditional_edges("gate", pick, routes)
    g.add_edge("send", END)
    return g.compile(checkpointer=checkpointer)
