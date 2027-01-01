"""Turn a raw filing into Fact versions: status, number and context fields. No units yet."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from contextaware_esg.audit import AuditLog
from contextaware_esg.indicators import INDICATORS, Indicator
from contextaware_esg.manifest import ManifestEntry
from contextaware_esg.models import (
    Column,
    ContextField,
    DisclosureStatus,
    Evidence,
    FactVersion,
    UnknownReason,
)
from contextaware_esg.numbers import parse_number
from contextaware_esg.xbrl import BOUNDARY_TAG, NIC_TAG, RawFiling, RawValue

_NOT_APPLICABLE = {"na", "n.a.", "n.a", "n/a", "not applicable"}
_NIL_WORDS = {"nil", "zero"}
_BOUNDARIES = {"consolidated basis": "consolidated", "standalone basis": "standalone"}


@dataclass(frozen=True)
class PrintedUnit:
    """The unit as the filing gives it, kept beside the Fact version for the unit resolver."""

    measures: tuple[str, ...]
    text: str | None


def version_id(filing_id: str, column: Column, indicator: str) -> str:
    return f"{filing_id}:{column}:{indicator}"


def make_versions(
    entry: ManifestEntry, raw: RawFiling, log: AuditLog
) -> tuple[list[FactVersion], dict[str, PrintedUnit]]:
    versions, units = [], {}
    shared = _filing_context(entry, raw, log)
    for (column, indicator_id), value in raw.values.items():
        indicator = INDICATORS[indicator_id]
        start, end = raw.periods[column]
        evidence = Evidence(
            filing_id=entry.id,
            filing_sha256=entry.sha256,
            tag=value.tag,
            context=value.context,
            printed_text=" | ".join(value.texts) if value.texts else None,
            unit=value.unit,
        )
        version = FactVersion(
            version_id=version_id(entry.id, column, indicator_id),
            company=entry.company,
            indicator=indicator_id,
            period_start=start,
            period_end=end,
            filing_id=entry.id,
            column=column,
            printed_text=evidence.printed_text,
            printed_unit=value.unit,
            standard_unit=indicator.standard_unit,
            verbatim_evidence=bool(value.texts),
            evidence=evidence,
            context_fields={
                **shared,
                "period_type": _period_type(start, end, evidence),
                **_tag_context(indicator, evidence),
            },
        )
        why = _read_value(version, value)
        log.add(
            "value_read",
            version.version_id,
            f"{indicator.name}: printed {version.printed_text!r}, unit {value.unit!r}",
            why,
            [evidence],
            version.fact_key,
            disclosure_status=version.disclosure_status,
            unknown_reason=version.unknown_reason,
        )
        versions.append(version)
        units[version.version_id] = PrintedUnit(value.measures, value.unit_text)
    return versions, units


def placeholder_versions(
    entry: ManifestEntry, reason: UnknownReason, problem: str, log: AuditLog
) -> list[FactVersion]:
    """A filing that could not be used still says why each Indicator has no value."""
    versions = []
    for indicator in INDICATORS.values():
        if indicator.supporting:
            continue
        version = FactVersion(
            version_id=version_id(entry.id, "current", indicator.id),
            company=entry.company,
            indicator=indicator.id,
            period_start=entry.period_start,
            period_end=entry.period_end,
            filing_id=entry.id,
            column="current",
            standard_unit=indicator.standard_unit,
            unknown_reason=reason,
            evidence=Evidence(filing_id=entry.id, filing_sha256=entry.sha256),
        )
        log.add(
            "value_read",
            version.version_id,
            f"{indicator.name}: no value",
            f"the filing could not be used: {problem}",
            [version.evidence],
            version.fact_key,
            unknown_reason=reason,
        )
        versions.append(version)
    return versions


def mark_dropped(versions: list[FactVersion], log: AuditLog) -> None:
    """An Indicator reported for an earlier year and gone now is dropped, not just blank."""
    reported: dict[tuple[str, str], list[FactVersion]] = {}
    for version in versions:
        if version.disclosure_status in (DisclosureStatus.DISCLOSED, DisclosureStatus.ZERO_NIL):
            reported.setdefault((version.company, version.indicator), []).append(version)
    for version in versions:
        gone = version.disclosure_status is DisclosureStatus.BLANK or (
            version.unknown_reason is UnknownReason.NOT_FOUND and version.evidence.tag
        )
        if not gone or version.column != "current" or version.supporting:
            continue
        earlier = [
            v
            for v in reported.get((version.company, version.indicator), [])
            if v.period_end < version.period_end
        ]
        if earlier:
            last = max(earlier, key=lambda v: (v.period_end, v.column == "current"))
            version.disclosure_status = DisclosureStatus.DROPPED
            log.add(
                "status_decided",
                version.version_id,
                "Disclosure status is dropped",
                f"no value here, but {last.filing_id} reported one for the period "
                f"ending {last.period_end}",
                [version.evidence, last.evidence],
                version.fact_key,
            )


def _read_value(version: FactVersion, value: RawValue) -> str:
    """Fill in number, status and Unknown reason; return why."""
    if not value.texts:
        version.unknown_reason = UnknownReason.NOT_FOUND
        return "the tag is not in this column of the filing"
    if len(value.texts) > 1:
        version.unknown_reason = UnknownReason.SOURCES_CONFLICT
        return "the filing prints this field more than once with different values or units"
    text = value.texts[0].strip()
    if not text:
        version.disclosure_status = DisclosureStatus.BLANK
        version.unknown_reason = UnknownReason.NOT_DISCLOSED
        return "the field is there but empty"
    if text.lower() in _NOT_APPLICABLE:
        version.disclosure_status = DisclosureStatus.NOT_APPLICABLE
        version.unknown_reason = UnknownReason.COMPANY_MARKED_NA
        return "the company wrote that this does not apply"
    number = Decimal(0) if text.lower() in _NIL_WORDS else parse_number(text)
    if number is None:
        version.unknown_reason = UnknownReason.PARSE_FAILED
        return "the text is not a plain number, and it is not guessed at"
    version.printed_value = number
    version.number_parsed = True
    version.precision = _precision(number, value.decimals)
    if number == 0:
        version.disclosure_status = DisclosureStatus.ZERO_NIL
        return "the company reported zero or nil"
    version.disclosure_status = DisclosureStatus.DISCLOSED
    return "a plain number, kept exactly as printed"


def _precision(number: Decimal, decimals: str | None) -> Decimal:
    """One unit of the last digit given; the XBRL `decimals` can say it is less precise."""
    exponent = min(int(number.as_tuple().exponent), 0)
    if decimals and decimals.lstrip("-").isdigit():
        exponent = max(exponent, -int(decimals))
    return Decimal(1).scaleb(exponent)


def _period_type(start: date, end: date, evidence: Evidence) -> ContextField:
    days = ((start.month, start.day), (end.month, end.day))
    one_year = {((4, 1), (3, 31)): (1, "april_to_march"), ((1, 1), (12, 31)): (0, "calendar_year")}
    years, name = one_year.get(days, (None, "other"))
    value = name if end.year - start.year == years else "other"
    dates = evidence.model_copy(
        update={"tag": "period", "printed_text": f"{start} to {end}", "unit": None}
    )
    return ContextField(value=value, evidence=dates)


def _tag_context(indicator: Indicator, evidence: Evidence) -> dict[str, ContextField]:
    by_tag = evidence.model_copy(update={"printed_text": None, "unit": None})
    note = "fixed by the BRSR field"
    fields = {"metric_form": ContextField(value=indicator.metric_form, evidence=by_tag, note=note)}
    if indicator.ghg_scope:
        fields["ghg_scope"] = ContextField(value=indicator.ghg_scope, evidence=by_tag, note=note)
    return fields


def _filing_context(entry: ManifestEntry, raw: RawFiling, log: AuditLog) -> dict[str, ContextField]:
    """Context fields that hold for every value in the filing."""

    def evidence(**where: str | None) -> Evidence:
        return Evidence(filing_id=entry.id, filing_sha256=entry.sha256, **where)

    fields = {
        "format_version": ContextField(
            value=raw.taxonomy, evidence=evidence(tag="xmlns", printed_text=raw.namespace)
        )
    }

    boundary = (raw.boundary or "").strip()
    current = raw.contexts["current"]
    fields["boundary"] = ContextField(
        value=_BOUNDARIES.get(boundary.lower(), boundary) or None,
        evidence=evidence(tag=BOUNDARY_TAG, context=current, printed_text=raw.boundary),
        note="stated once per filing, so it is used for both columns"
        if boundary
        else "the filing does not state its reporting boundary",
    )
    log.add(
        "context_read",
        entry.id,
        f"reporting boundary: {fields['boundary'].value}",
        fields["boundary"].note or "",
        [fields["boundary"].evidence],
    )

    code, context, why = _main_activity(raw)
    fields["nic_code"] = ContextField(
        value=code,
        evidence=evidence(tag=NIC_TAG, context=context, printed_text=code),
        note=why,
    )
    log.add(
        "context_read",
        entry.id,
        f"NIC code of the main activity: {code}",
        why,
        [fields["nic_code"].evidence],
        products=[[p.nic_code, p.share] for p in raw.products],
    )
    return fields


def _main_activity(raw: RawFiling) -> tuple[str | None, str | None, str]:
    if not raw.products:
        return None, None, "the filing lists no products with a NIC code"
    shares = [parse_number(product.share or "") for product in raw.products]
    if any(share is None for share in shares):
        return None, None, "a product has no readable turnover share, so the largest is unknown"
    largest = max(share for share in shares if share is not None)
    top = [p for p, share in zip(raw.products, shares, strict=True) if share == largest]
    codes = list(dict.fromkeys(p.nic_code for p in top))
    why = f"largest share of turnover ({top[0].share}) among {len(shares)} products"
    if len(codes) > 1:
        why += f"; tie between {', '.join(codes)}: the first one listed is used"
    return codes[0] or None, top[0].context, why
