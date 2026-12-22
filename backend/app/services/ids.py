from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Run

RUN_START = 8821


def next_run_id(session: Session) -> str:
    used = session.scalars(select(Run.id)).all()

    numbers = [RUN_START - 1]
    for run_id in used:
        tail = run_id.removeprefix("RUN-")
        if tail.isdigit():
            numbers.append(int(tail))

    return f"RUN-{max(numbers) + 1:04d}"
