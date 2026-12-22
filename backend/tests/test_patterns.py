import ast
from pathlib import Path

from app.agent import patterns


def test_route_after_search_three_states() -> None:
    assert patterns.route_after_search({"passed": True}) == "found"
    assert patterns.route_after_search({"passed": False}) == "insufficient"
    assert patterns.route_after_search({}) == "insufficient"


def test_patterns_import_nothing_from_app() -> None:
    tree = ast.parse(Path(patterns.__file__).read_text(encoding="utf-8"))
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    bad = [m for m in names if m.split(".")[0] == "app"]
    assert bad == [], f"patterns.py 가 app 을 import 합니다: {bad} — 걸음은 인자로 받는다"


def test_parallel_keeps_names_and_turns_exception_into_error() -> None:
    def ok(n): return {"v": n}
    def boom(): raise RuntimeError("죽음")
    out = patterns.run_parallel({"ok": (ok, {"n": 1}), "boom": (boom, {})})
    assert set(out) == {"ok", "boom"} and out["ok"] == {"v": 1}
    assert out["boom"]["error"].startswith("RuntimeError")


def test_parallel_reads_versions_per_doc() -> None:
    from app.tools import registry

    registry.load_all()
    tool = registry.get("get_document_versions")
    out = patterns.run_parallel({d: (tool.run, {"doc_id": d}) for d in ("DOC-HR-014", "DOC-XX-999")}, max_workers=2)
    assert [v["version"] for v in out["DOC-HR-014"]["versions"]] == ["v2.0", "v1.1"]
    assert "error" in out["DOC-XX-999"]
