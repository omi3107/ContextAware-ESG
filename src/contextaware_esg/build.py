"""Filings in; Fact store, audit log and summary out."""

from __future__ import annotations

import hashlib
import secrets
import subprocess
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

from pydantic import BaseModel

from contextaware_esg import __version__
from contextaware_esg.audit import AuditLog
from contextaware_esg.checks import Checker
from contextaware_esg.facts import (
    PrintedUnit,
    make_versions,
    mark_dropped,
    placeholder_versions,
)
from contextaware_esg.manifest import ManifestEntry, file_hash, load_manifest
from contextaware_esg.models import Evidence, FactVersion, FilingRecord, RunRecord, UnknownReason
from contextaware_esg.numbers import show
from contextaware_esg.settings import Settings
from contextaware_esg.store import FactStore, write_store
from contextaware_esg.summary import summarise
from contextaware_esg.units import UnitResolver
from contextaware_esg.xbrl import RawFiling, UnreadableFiling, read_filing


def build(manifest_path: Path, folder: Path, out: Path, settings: Settings) -> FactStore:
    manifest, manifest_hash = load_manifest(manifest_path)
    run_id = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}"
    log_path = Path("logs") / f"{run_id}.jsonl"
    run = RunRecord(
        run_id=run_id,
        code_version=code_version(),
        manifest_sha256=manifest_hash,
        settings=settings.as_text(),
        log_path=log_path.as_posix(),
    )
    log = AuditLog(out / log_path, run_id)
    try:
        records = _build(manifest.filings, folder, settings, log, run)
        write_store(out / "facts.sqlite", records)
        log.add(
            "run_finished",
            "run",
            f"stored {len(records) - 1} records",
            "every filing in the manifest was processed",
            [{"manifest_sha256": manifest_hash}],
        )
    finally:
        log.close()
    store = FactStore(out / "facts.sqlite")
    (out / "summary.txt").write_text(summarise(store) + "\n", encoding="utf-8")
    return store


def _build(
    entries: list[ManifestEntry], folder: Path, settings: Settings, log: AuditLog, run: RunRecord
) -> list[BaseModel]:
    log.add(
        "run_started",
        "run",
        f"build of {len(entries)} filings",
        "the build command was run",
        [{"manifest_sha256": run.manifest_sha256}],
        code_version=run.code_version,
        settings=run.settings,
    )
    filings: list[FilingRecord] = []
    versions: list[FactVersion] = []
    units: dict[str, PrintedUnit] = {}
    for entry in entries:
        shown = entry.model_dump()
        try:
            raw = _open(entry, folder, log)
        except UnreadableFiling as error:
            log.add(
                "filing_failed", entry.id, "filing not used", str(error), [_file_evidence(entry)]
            )
            filings.append(FilingRecord(**shown, status="failed", problem=str(error)))
            versions += placeholder_versions(entry, error.reason, str(error), log)
            continue
        problem = None
        if "previous" not in raw.periods:
            problem = "no previous-year context with dates: only the current year was read"
            log.add("filing_partly_read", entry.id, "no previous-year column", problem,
                    [_file_evidence(entry)])  # fmt: skip
        filings.append(FilingRecord(**shown, status="read", problem=problem, taxonomy=raw.taxonomy))
        made, made_units = make_versions(entry, raw, log)
        versions += made
        units |= made_units
    mark_dropped(versions, log)
    label_scales = UnitResolver(versions, units, settings, log).run()
    checker = Checker(versions, label_scales, settings, log)
    checker.run()
    for version in versions:
        value = show(version.standard_value)
        log.add(
            "stored",
            version.version_id,
            f"Fact version stored: {value} {version.standard_unit}"
            if value is not None
            else "Fact version stored without a standard value",
            f"Disclosure status {version.disclosure_status}, "
            f"Unknown reason {version.unknown_reason}, rounded away {version.rounded_away}",
            [version.evidence],
            version.fact_key,
        )
    return [
        run, *filings, *versions, *checker.checks, *checker.corrections, *checker.restatements
    ]  # fmt: skip


def _open(entry: ManifestEntry, folder: Path, log: AuditLog) -> RawFiling:
    path = folder / entry.file_name
    if not path.is_file():
        raise UnreadableFiling(
            f"{entry.file_name} is not in the folder; run the download command",
            UnknownReason.NOT_FOUND,
        )
    content = path.read_bytes()
    actual = file_hash(content)
    if actual != entry.sha256:
        raise UnreadableFiling(
            f"the file's hash {actual[:12]}... differs from the manifest: changed or damaged",
            UnknownReason.NOT_FOUND,
        )
    evidence = [_file_evidence(entry)]
    log.add("filing_checked", entry.id, "file hash matches", "it is the listed file", evidence)
    raw = read_filing(content)
    start, end = raw.periods["current"]
    if (start, end) != (entry.period_start, entry.period_end):
        raise UnreadableFiling(
            f"the filing covers the period {start} to {end}, but the manifest lists "
            f"{entry.period_start} to {entry.period_end}",
            UnknownReason.ROW_OR_YEAR_MISMATCH,
        )
    log.add(
        "filing_opened",
        entry.id,
        f"read with the adapter for {raw.taxonomy}, period {start} to {end}",
        "the version is in the filing's namespace, and the period matches the manifest",
        [evidence[0].model_copy(update={"tag": "xmlns", "printed_text": raw.namespace})],
    )
    return raw


def _file_evidence(entry: ManifestEntry) -> Evidence:
    return Evidence(filing_id=entry.id, filing_sha256=entry.sha256)


@cache
def code_version() -> str:
    """Package version, a hash of its source, and the git commit when there is one."""
    package = Path(__file__).parent
    source = b"".join(
        path.name.encode() + path.read_bytes().replace(b"\r\n", b"\n")
        for path in sorted(package.glob("*.py"))
    )
    version = f"{__version__}+src.{hashlib.sha256(source).hexdigest()[:12]}"
    try:
        commit = subprocess.run(
            ["git", "describe", "--always", "--dirty"],
            cwd=package, capture_output=True, text=True, timeout=10, check=True,
        ).stdout.strip()  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return version
    return f"{version}.git.{commit}"
