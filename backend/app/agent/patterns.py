from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor


def route_after_search(state: dict) -> str:
    return "found" if state.get("passed") else "insufficient"


def run_parallel(calls: dict[str, tuple[Callable[..., dict], dict]], max_workers: int = 4) -> dict[str, dict]:
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {name: ex.submit(fn, **kwargs) for name, (fn, kwargs) in calls.items()}
    out: dict[str, dict] = {}
    for name, f in futures.items():
        try:
            out[name] = f.result()
        except Exception as exc:
            out[name] = {"error": f"{type(exc).__name__}: {exc}"}
    return out
