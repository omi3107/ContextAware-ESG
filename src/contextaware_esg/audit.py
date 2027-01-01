"""The audit log: one JSON line per event, one file per run, never rewritten."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from contextaware_esg.models import Evidence


class AuditLog:
    """Each entry says what happened, why, and on what Evidence.

    `subject` is what the event is about: the run, a filing ID or a Fact version ID.
    """

    def __init__(self, path: Path, run_id: str):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self._file = path.open("x", encoding="utf-8", newline="\n")  # "x": never overwrite
        self._seq = 0

    def add(
        self,
        event: str,
        subject: str,
        what: str,
        why: str,
        evidence: list[Evidence] | list[dict[str, Any]],
        fact_key: str | None = None,
        **data: Any,
    ) -> None:
        self._seq += 1
        entry = {
            "run_id": self.run_id,
            "seq": self._seq,
            "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "event": event,
            "subject": subject,
            "fact_key": fact_key,
            "what": what,
            "why": why,
            "evidence": [
                e.model_dump(exclude_none=True) if isinstance(e, Evidence) else e for e in evidence
            ],
            "data": data,
        }
        self._file.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def close(self) -> None:
        self._file.close()


def read_log(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file]
