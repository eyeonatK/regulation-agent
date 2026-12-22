from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from app.core.config import get_settings


def _conn_string() -> str:
    return get_settings().database_url.replace("postgresql+psycopg://", "postgresql://", 1)


@contextmanager
def open_checkpointer() -> Iterator[object]:
    from langgraph.checkpoint.postgres import PostgresSaver

    with PostgresSaver.from_conn_string(_conn_string()) as cp:
        yield cp


def prepare_tables() -> None:
    if not get_settings().database_url.startswith("postgresql"):
        return
    with open_checkpointer() as cp:
        cp.setup()
