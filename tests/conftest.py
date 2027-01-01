from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from invented import Filing, write_filings

from contextaware_esg.cli import main
from contextaware_esg.store import FactStore


@dataclass
class Built:
    out: Path
    store: FactStore
    exit_code: int
    printed: str

    def version(self, filing: str, indicator: str, column: str = "current"):
        return self.store.version(f"{filing}:{column}:{indicator}")

    def check(self, filing: str, indicator: str, name: str, column: str = "current"):
        found = [c for c in self.store.checks(f"{filing}:{column}:{indicator}") if c.name == name]
        assert len(found) == 1, f"expected one {name} check, got {found}"
        return found[0]

    def log(self) -> list[dict]:
        text = self.store.log_path.read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines()]


@pytest.fixture
def build(tmp_path, capsys):
    """Run the real build command on invented filings."""

    def run(*filings: Filing, before=None, args=()) -> Built:
        manifest = write_filings(tmp_path, *filings)
        if before:
            before(tmp_path / "filings")
        out = tmp_path / "out"
        capsys.readouterr()
        code = main(
            ["build", "--manifest", str(manifest), "--filings", str(tmp_path / "filings"),
             "--out", str(out), *args]
        )  # fmt: skip
        return Built(out, FactStore(out / "facts.sqlite"), code, capsys.readouterr().out)

    return run
