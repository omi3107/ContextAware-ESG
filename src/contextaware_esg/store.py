"""The Fact store: one SQLite file per build output, and the way later specs read it.

store = FactStore(Path("data/build/facts.sqlite"))
store.fact("INFY|scope1|2023-04-01|2024-03-31", "as_reported")
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from contextaware_esg.audit import read_log
from contextaware_esg.models import (
    CheckResult,
    Correction,
    FactVersion,
    FilingRecord,
    Restatement,
    RunRecord,
    View,
)

_TABLES: dict[str, type[BaseModel]] = {
    "run": RunRecord,
    "filings": FilingRecord,
    "fact_versions": FactVersion,
    "checks": CheckResult,
    "corrections": Correction,
    "restatements": Restatement,
}
_KEYS = {"run": "run_id", "filings": "id", "fact_versions": "version_id"}
_JSON_COLUMNS = {"evidence", "context_fields", "data", "settings"}

Record = TypeVar("Record", bound=BaseModel)


class UnknownFact(KeyError):
    pass


def write_store(path: Path, records: Iterable[BaseModel]) -> None:
    """Write a fresh store, then swap it in, so a failed build leaves the old one intact."""
    new = path.with_suffix(".new")
    new.unlink(missing_ok=True)
    table_of = {model: name for name, model in _TABLES.items()}
    with closing(sqlite3.connect(new)) as db, db:
        for name, model in _TABLES.items():
            columns = [
                f'"{c}" TEXT PRIMARY KEY' if _KEYS.get(name) == c else f'"{c}" TEXT'
                for c in _columns(model)
            ]
            db.execute(f"CREATE TABLE {name} ({', '.join(columns)})")
        db.execute("CREATE INDEX fact_versions_key ON fact_versions (fact_key)")
        db.execute("CREATE INDEX checks_version ON checks (version_id)")
        for record in records:
            row = _to_row(record)
            marks = ", ".join("?" * len(row))
            db.execute(f"INSERT INTO {table_of[type(record)]} VALUES ({marks})", row)
    os.replace(new, path)


def _columns(model: type[BaseModel]) -> list[str]:
    extra = ["fact_key"] if model is FactVersion else []
    return [*model.model_fields, *extra]


def _to_row(record: BaseModel) -> list[Any]:
    values = record.model_dump(mode="json")
    if isinstance(record, FactVersion):
        values["fact_key"] = record.fact_key
    return [
        json.dumps(value, ensure_ascii=False) if name in _JSON_COLUMNS else value
        for name, value in values.items()
    ]


class FactStore:
    """Read-only access to one build's Facts, checks and history."""

    def __init__(self, path: Path):
        if not path.is_file():
            raise FileNotFoundError(f"no Fact store at {path}; run the build command first")
        self.path = path

    def _read(self, model: type[Record], where: str = "1", *values: str) -> list[Record]:
        table = next(name for name, known in _TABLES.items() if known is model)
        uri = f"{self.path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(f"SELECT * FROM {table} WHERE {where} ORDER BY rowid", values)
            return [
                model.model_validate(
                    {k: json.loads(row[k]) if k in _JSON_COLUMNS else row[k] for k in row.keys()}  # noqa: SIM118
                )
                for row in rows
            ]

    def run(self) -> RunRecord:
        return self._read(RunRecord)[0]

    @property
    def log_path(self) -> Path:
        return self.path.parent / self.run().log_path

    def filings(self) -> list[FilingRecord]:
        return self._read(FilingRecord)

    def filing(self, filing_id: str) -> FilingRecord:
        found = self._read(FilingRecord, "id = ?", filing_id)
        if not found:
            raise KeyError(filing_id)
        return found[0]

    def version(self, version_id: str) -> FactVersion | None:
        """One Fact version, by "<filing>:<current|previous>:<Indicator>"."""
        found = self._read(FactVersion, "version_id = ?", version_id)
        return found[0] if found else None

    def versions(
        self, *, company: str | None = None, indicator: str | None = None, key: str | None = None
    ) -> list[FactVersion]:
        """Every Fact version, from every filing, that matches."""
        wanted = {"company": company, "indicator": indicator, "fact_key": key}
        given = {column: value for column, value in wanted.items() if value is not None}
        where = " AND ".join(f"{column} = ?" for column in given) or "1"
        return self._read(FactVersion, where, *given.values())

    def fact(self, key: str, view: View) -> FactVersion | None:
        """The version of one Fact that a View may use, or None if the View has none."""
        return _choose(self.versions(key=key), view)

    def facts(
        self, view: View, *, company: str | None = None, indicator: str | None = None
    ) -> list[FactVersion]:
        """One version per Fact, as the View allows."""
        by_key: dict[str, list[FactVersion]] = {}
        for version in self.versions(company=company, indicator=indicator):
            by_key.setdefault(version.fact_key, []).append(version)
        chosen = (_choose(versions, view) for versions in by_key.values())
        return [version for version in chosen if version]

    def checks(self, version_id: str | None = None) -> list[CheckResult]:
        if version_id is None:
            return self._read(CheckResult)
        return self._read(CheckResult, "version_id = ?", version_id)

    def corrections(self, version_id: str | None = None) -> list[Correction]:
        """Views return values as printed; look here for a Correction stored beside one."""
        if version_id is None:
            return self._read(Correction)
        return self._read(Correction, "version_id = ?", version_id)

    def restatements(self) -> list[Restatement]:
        return self._read(Restatement)

    def history(self, key: str) -> list[dict[str, Any]]:
        """Every logged event behind one Fact, in order, from opening the filing to the store."""
        filings = {version.filing_id for version in self.versions(key=key)}
        if not filings:
            raise UnknownFact(key)
        return [
            entry
            for entry in read_log(self.log_path)
            if entry["fact_key"] == key
            or (entry["fact_key"] is None and entry["subject"] in filings)
        ]

    def dump(self) -> dict[str, list[str]]:
        """Everything except the run record, to compare two builds."""
        return {
            name: [record.model_dump_json() for record in self._read(model)]
            for name, model in _TABLES.items()
            if name != "run"
        }


def _choose(versions: list[FactVersion], view: View) -> FactVersion | None:
    own = next((v for v in versions if v.column == "current"), None)
    if view == "as_reported":
        return own
    if view != "latest_restated":
        raise ValueError(f"unknown View {view!r}")
    # The next year's filing is the newest one that can print the period; use it if it does
    later = next((v for v in versions if v.column == "previous"), None)
    return later if later and later.printed_value is not None else own or later
