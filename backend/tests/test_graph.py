from __future__ import annotations

import ast
from pathlib import Path

AGENT = Path(__file__).resolve().parents[1] / "app" / "agent"


def test_graph_files_import_only_agent() -> None:
    bad = []
    for name in ("state.py", "graph.py", "question_fix.py", "supervisor.py", "patterns.py"):
        tree = ast.parse((AGENT / name).read_text(encoding="utf-8"))
        mods = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        mods += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        bad += [f"{name} → {m}" for m in mods if m.split(".")[0] == "app" and not m.startswith("app.agent")]
    assert bad == [], f"그래프 파일이 app.agent 밖을 import 합니다: {bad}"


def test_search_graph_loops_back_until_found() -> None:
    from app.agent.graph import build_search_graph
    from app.agent.question_fix import fix_question, route_with_fixes

    seen: list[str] = []

    def search(state):
        q = state.get("query") or state["question"]
        seen.append(q)
        return {"sources": [], "passed": "숙박비" in q, "steps": []}

    g = build_search_graph(search, fix_question, {"found": lambda s: {"versions": {"ok": 1}},
                                                  "insufficient": lambda s: {"versions": {}}}, route_with_fixes)
    out = g.invoke({"question": "호텔비 한도", "user": {}})
    assert seen == ["호텔비 한도", "숙박비 한도"]
    assert out["fixes"] == 1 and out["versions"] == {"ok": 1} and len(out["notes"]) == 1
