"""The table printed after each build: coverage and problems by company and year."""

from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal

from contextaware_esg.models import CheckName, CheckResult, FactVersion, Outcome, UnknownReason
from contextaware_esg.numbers import show
from contextaware_esg.store import FactStore

_HEADINGS = ("company", "year", "format", "values", "no value", "unit?", "label", "total",
             "intens.", "zero*", "jump", "peer", "restated")  # fmt: skip


def summarise(store: FactStore) -> str:
    versions: dict[str, list[FactVersion]] = defaultdict(list)
    for version in store.versions():
        if not version.supporting:
            versions[version.filing_id].append(version)
    all_versions = {v.version_id: v for v in store.versions()}
    checks: dict[str, list[CheckResult]] = defaultdict(list)
    for check in store.checks():
        checks[all_versions[check.version_id].filing_id].append(check)
    small = Counter(
        all_versions[r.version_id].filing_id for r in store.restatements() if r.band == "below_5"
    )
    corrected = {c.version_id for c in store.corrections()}

    rows, problems = [_HEADINGS], []
    for filing in store.filings():
        own = versions[filing.id]
        current = [v for v in own if v.column == "current"]
        failed = Counter(c.name for c in checks[filing.id] if c.outcome is Outcome.FAILED)
        restated = failed[CheckName.RESTATEMENT]
        rows.append(
            (
                filing.company,
                str(filing.period_end.year),
                filing.taxonomy or "not read",
                f"{sum(v.printed_value is not None for v in current)}/{len(current)}",
                _count(sum(v.printed_value is None for v in own)),
                _count(sum(v.unknown_reason is UnknownReason.UNIT_CHECK_FAILED for v in own)),
                _count(failed[CheckName.UNIT_LABEL]),
                _count(failed[CheckName.TOTALS]),
                _count(failed[CheckName.INTENSITY_REBUILD]),
                _count(failed[CheckName.ROUNDED_AWAY]),
                _count(failed[CheckName.YEARLY_JUMP]),
                _count(failed[CheckName.PEER_SIZE]),
                f"{restated} ({restated - small[filing.id]})" if restated else "-",
            )
        )
        problems += _problems(filing.id, filing.problem, own, checks[filing.id], corrected)
    widths = [max(len(row[i]) for row in rows) for i in range(len(_HEADINGS))]
    table = ["  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip() for r in rows]
    outcomes = Counter(check.outcome for own in checks.values() for check in own)
    counts = ", ".join(f"{outcomes[o]} {o.replace('_', ' ')}" for o in Outcome)
    return "\n".join(
        [
            *table,
            "",
            "values: Indicators with a printed value for the filing's own year. "
            "The other columns count both years:",
            "no value = nothing usable was printed, unit? = UNIT_CHECK_FAILED, label = printed "
            "unit label is wrong, total = disagrees with parts,",
            "intens. = differs from the rebuilt intensity, zero* = rounded away to zero, "
            "jump and peer = size flags,",
            "restated = past values changed (of which 5% or more).",
            "",
            f"Checks: {counts}. A failed check is a flag to look at; "
            "printed values are never changed.",
            "",
            "Problems",
            *(problems or ["  none"]),
        ]
    )


def _count(number: int) -> str:
    return str(number) if number else "-"


def _problems(
    filing_id: str,
    problem: str | None,
    versions: list[FactVersion],
    checks: list[CheckResult],
    corrected: set[str],
) -> list[str]:
    lines = [f"  {filing_id}: {problem}"] if problem else []
    if problem and not checks:
        return lines
    for version in versions:
        if version.unknown_reason:
            status = f" ({version.disclosure_status})" if version.disclosure_status else ""
            lines.append(f"  {version.version_id}: {version.unknown_reason}{status}")
    for check in checks:
        if check.outcome is not Outcome.FAILED or check.name is CheckName.SCALE_CHANGE:
            continue
        if check.name is CheckName.RESTATEMENT:
            percent = check.data["percent"]
            if check.data["band"] == "below_5":
                continue
            sign = "" if percent is None or percent.startswith("-") else "+"
            size = f"{sign}{show(round(Decimal(percent), 2))}%" if percent else "from zero"
            line = f"restated {size}: {check.reason}"
        else:
            line = f"{check.name}: {check.reason}"
        if check.name is CheckName.TOTALS and check.version_id in corrected:
            line += " (Correction stored)"
        lines.append(f"  {check.version_id}: {line}")
    return lines
