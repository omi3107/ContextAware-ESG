"""Checks on values. They flag and explain; only a proven wrong total gets a Correction."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from statistics import median

from contextaware_esg.audit import AuditLog
from contextaware_esg.facts import version_id
from contextaware_esg.indicators import INDICATORS
from contextaware_esg.intensity import Rebuild, rebuild
from contextaware_esg.models import (
    CheckName,
    CheckResult,
    ContextField,
    Correction,
    DisclosureStatus,
    FactVersion,
    Outcome,
    Restatement,
)
from contextaware_esg.numbers import (
    CONTEXT,
    divide,
    multiply,
    ratio_within,
    same_after_rounding,
    show,
    total,
    within,
)
from contextaware_esg.settings import Settings


class Checker:
    def __init__(
        self,
        versions: list[FactVersion],
        label_scales: dict[str, Decimal],
        settings: Settings,
        log: AuditLog,
    ):
        self.versions = versions
        self.label_scales = label_scales
        self.settings = settings
        self.log = log
        self.by_id = {v.version_id: v for v in versions}
        self.checks: list[CheckResult] = []
        self.corrections: list[Correction] = []
        self.restatements: list[Restatement] = []
        self.failed_totals: set[str] = set()

    def run(self) -> None:
        for version in self.versions:
            indicator = INDICATORS[version.indicator]
            if version.version_id in self.label_scales:
                self._unit_label(version, self.label_scales[version.version_id])
            if indicator.parts:
                self._totals(version, indicator.parts)
            if indicator.numerator:
                self._intensity(version)
        self._correct_totals()
        for version in self.versions:
            if version.column == "current":
                self._yearly_jump(version)
        self._peer_size()
        current = {v.fact_key: v for v in self.versions if v.column == "current"}
        for version in self.versions:
            if version.column == "previous":
                self._restatement(version, current.get(version.fact_key))

    def _record(
        self,
        version: FactVersion,
        name: CheckName,
        outcome: Outcome,
        reason: str,
        others: list[FactVersion] | None = None,
        **data: str | None,
    ) -> None:
        check = CheckResult(
            version_id=version.version_id,
            name=name,
            outcome=outcome,
            reason=reason,
            data=data,
            evidence=[version.evidence, *(o.evidence for o in others or [])],
        )
        self.checks.append(check)
        self.log.add(
            "check",
            version.version_id,
            f"{name}: {outcome}",
            reason,
            check.evidence,
            version.fact_key,
            check=name,
            outcome=outcome,
            **data,
        )

    # --- units ---

    def _unit_label(self, version: FactVersion, label_scale: Decimal) -> None:
        data = {"label_scale": show(label_scale), "scale": show(version.scale)}
        if version.scale is None:
            outcome, reason = Outcome.NOT_RUN, "the scale is unresolved"
        elif version.scale == label_scale:
            outcome, reason = Outcome.PASSED, f"{version.printed_unit!r} means what it says"
        else:
            outcome = Outcome.FAILED
            reason = (
                f"Label error: printed as {version.printed_unit!r}, "
                f"but the value is in {version.resolved_unit}"
            )
        self._record(version, CheckName.UNIT_LABEL, outcome, reason, **data)

    # --- totals ---

    def _parts(self, version: FactVersion, names: tuple[str, ...]) -> list[FactVersion]:
        ids = [version_id(version.filing_id, version.column, name) for name in names]
        return [self.by_id[i] for i in ids if i in self.by_id]

    def _totals(self, version: FactVersion, names: tuple[str, ...]) -> None:
        parts = self._parts(version, names)
        rows = [version, *parts]
        missing = [v.indicator for v in rows if v.printed_value is None]
        if missing or not parts:
            reason = f"no usable value for {', '.join(missing or names)}"
            self._record(version, CheckName.TOTALS, Outcome.NOT_RUN, reason, parts)
            return
        if len({v.printed_unit for v in rows}) == 1:  # one unit, so its scale does not matter
            values = [v.printed_value or Decimal(0) for v in rows]
            precision = total([v.precision or Decimal(0) for v in rows])
            unit = version.printed_unit
        elif all(v.standard_value is not None for v in rows):
            values = [v.standard_value or Decimal(0) for v in rows]
            precision = total([v.standard_precision or Decimal(0) for v in rows])
            unit = version.standard_unit
        else:
            reason = "the rows use different units and not all are resolved"
            self._record(version, CheckName.TOTALS, Outcome.NOT_RUN, reason, parts)
            return
        printed, summed = values[0], total(values[1:])
        data = {"total": show(printed), "sum_of_parts": show(summed), "unit": unit}
        if same_after_rounding(printed, summed, precision, Decimal(0)):
            self._record(
                version,
                CheckName.TOTALS,
                Outcome.PASSED,
                "the parts add up to the total",
                parts,
                **data,
            )
        elif within(printed, summed, self.settings.rebuild_tolerance):
            reason = f"the total is {_percent(printed, summed)} from its parts, within the limit"
            self._record(version, CheckName.TOTALS, Outcome.PASSED, reason, parts, **data)
        else:
            self.failed_totals.add(version.version_id)
            reason = f"the total {show(printed)} disagrees with its parts, {show(summed)}"
            self._record(version, CheckName.TOTALS, Outcome.FAILED, reason, parts, **data)

    def _correct_totals(self) -> None:
        """Correct a total only when another filing prints what the parts add up to."""
        for version in self.versions:
            if version.version_id not in self.failed_totals or version.standard_value is None:
                continue
            parts = self._parts(version, INDICATORS[version.indicator].parts)
            if any(p.standard_value is None for p in parts):
                continue
            summed = total([p.standard_value or Decimal(0) for p in parts])
            precision = total([p.standard_precision or Decimal(0) for p in parts])
            for other in self.versions:
                if (
                    other.fact_key == version.fact_key
                    and other.filing_id != version.filing_id
                    and other.version_id not in self.failed_totals
                    and other.standard_value is not None
                    and other.standard_precision is not None
                    and same_after_rounding(
                        other.standard_value, summed, other.standard_precision, precision
                    )
                ):
                    self._correct(version, other, parts)
                    break

    def _correct(self, version: FactVersion, other: FactVersion, parts: list[FactVersion]) -> None:
        assert version.standard_value is not None and other.standard_value is not None
        correction = Correction(
            version_id=version.version_id,
            fact_key=version.fact_key,
            original_value=version.standard_value,
            corrected_value=other.standard_value,
            unit=version.standard_unit,
            reason=f"the parts in {version.filing_id} add up to {show(other.standard_value)}, "
            f"and {other.filing_id} prints that total for the same period",
            evidence=[v.evidence for v in (version, *parts, other)],
        )
        self.corrections.append(correction)
        self.log.add(
            "correction",
            version.version_id,
            f"Correction: {show(correction.original_value)} to "
            f"{show(correction.corrected_value)} {correction.unit}; the original is kept",
            correction.reason,
            correction.evidence,
            version.fact_key,
        )

    # --- intensities ---

    def _intensity(self, version: FactVersion) -> None:
        rebuilt = rebuild(version, self.by_id)
        self._store_denominator(version, rebuilt)
        if version.printed_value == 0:
            self._rounded_away(version, rebuilt)
        tag = rebuilt.denominator.evidence.tag if rebuilt.denominator else None
        data = {
            "denominator_tag": tag,
            "rebuilt": show(rebuilt.value, 12),
            "filed": show(version.standard_value),
        }
        problem = rebuilt.problem
        if version.rounded_away:
            problem = "the filed intensity was rounded away to zero"
        elif version.printed_value is None:
            problem = "there is no filed intensity to compare"
        elif version.standard_value is None:
            problem = "the unit of the filed intensity is unresolved"
        if problem or rebuilt.value is None or version.standard_value is None:
            outcome, reason = Outcome.NOT_RUN, problem or ""
        else:
            precision = version.standard_precision or Decimal(0)
            same = same_after_rounding(
                version.standard_value, rebuilt.value, precision, Decimal(0)
            ) or within(version.standard_value, rebuilt.value, self.settings.rebuild_tolerance)
            outcome = Outcome.PASSED if same else Outcome.FAILED
            difference = _percent(version.standard_value, rebuilt.value)
            reason = f"the filed intensity is {difference} from the one rebuilt with {tag}"
        self._record(version, CheckName.INTENSITY_REBUILD, outcome, reason, rebuilt.sources, **data)

    def _store_denominator(self, version: FactVersion, rebuilt: Rebuild) -> None:
        money = rebuilt.denominator
        version.context_fields["denominator_tag"] = ContextField(
            value=money.evidence.tag if money else None,
            evidence=money.evidence if money else version.evidence,
            note="revenue from operations when filed, otherwise turnover"
            if money
            else "neither revenue from operations nor turnover is filed for this column",
        )

    def _rounded_away(self, version: FactVersion, rebuilt: Rebuild) -> None:
        above = [p for p in rebuilt.numerators if p.printed_value]
        if above:
            version.rounded_away = True
            version.disclosure_status = DisclosureStatus.DISCLOSED
            version.standard_value = None
            outcome = Outcome.FAILED
            reason = "filed as zero while its parts are above zero: rounded away, not a true zero"
        elif len(rebuilt.numerators) == len(INDICATORS[version.indicator].numerator):
            outcome, reason = Outcome.PASSED, "its parts are zero too"
        else:
            outcome, reason = Outcome.NOT_RUN, "a value above the line is missing"
        self._record(version, CheckName.ROUNDED_AWAY, outcome, reason, rebuilt.numerators)

    # --- size ---

    def _yearly_jump(self, version: FactVersion) -> None:
        before = self.by_id.get(version_id(version.filing_id, "previous", version.indicator))
        if before is None:
            return  # the format has no previous-year column for this field
        limit = self.settings.jump_limit
        now, then = version.standard_value, before.standard_value
        if not now or not then:
            reason = "a year has no resolved value above zero"
            self._record(version, CheckName.YEARLY_JUMP, Outcome.NOT_RUN, reason, [before])
            return
        inside = ratio_within(now, then, limit)
        self._record(
            version,
            CheckName.YEARLY_JUMP,
            Outcome.PASSED if inside else Outcome.FAILED,
            f"{show(divide(now, then), 4)} times the previous year; the limit is {show(limit)} "
            "times either way",
            [before],
            limit=show(limit),
            value=show(now),
            previous_value=show(then),
        )

    def _peer_size(self) -> None:
        """Compare with other companies. This can raise a flag and decides nothing."""
        groups: dict[tuple[str, int], list[FactVersion]] = defaultdict(list)
        for version in self.versions:
            if version.column == "current" and version.standard_value:
                groups[version.indicator, version.period_end.year].append(version)
        limit = self.settings.peer_limit
        for group in groups.values():
            for version in group:
                peers = [v for v in group if v.company != version.company]
                if len(peers) < self.settings.min_peers:
                    reason = f"fewer than {self.settings.min_peers} other companies to compare"
                    self._record(version, CheckName.PEER_SIZE, Outcome.NOT_RUN, reason)
                    continue
                middle = median(v.standard_value or Decimal(0) for v in peers)
                inside = ratio_within(version.standard_value or Decimal(0), middle, limit)
                self._record(
                    version,
                    CheckName.PEER_SIZE,
                    Outcome.PASSED if inside else Outcome.FAILED,
                    f"compared with the median of {len(peers)} other companies, {show(middle, 6)}; "
                    f"the limit is {show(limit)} times either way",
                    peers,
                    median=show(middle, 12),
                    limit=show(limit),
                )

    # --- changes to past values ---

    def _restatement(self, version: FactVersion, earlier: FactVersion | None) -> None:
        def not_run(reason: str) -> None:
            others = [earlier] if earlier else []
            self._record(version, CheckName.RESTATEMENT, Outcome.NOT_RUN, reason, others)

        if earlier is None:
            return not_run("not checked: no filing for that period is in the store")
        self._scale_change(version, earlier)
        for each in (earlier, version):
            if each.version_id in self.failed_totals:
                return not_run(
                    f"not checked: the total in {each.filing_id} disagrees with its own parts, "
                    "so a difference would not show a Restatement"
                )
            if each.rounded_away:
                return not_run(f"not checked: {each.filing_id} rounded the value away to zero")
            if each.printed_value is None:
                return not_run(f"not checked: {each.filing_id} has no usable value")
            if each.standard_value is None:
                return not_run(f"not checked: the unit in {each.filing_id} is unresolved")
        assert version.standard_value is not None and earlier.standard_value is not None
        new, old = version.standard_value, earlier.standard_value
        precision = [v.standard_precision or Decimal(0) for v in (version, earlier)]
        data = {
            "earlier_value": show(old),
            "value": show(new),
            "earlier_boundary": earlier.boundary,
            "boundary": version.boundary,
        }
        if same_after_rounding(new, old, *precision):
            reason = f"equal to {earlier.filing_id} at the precision of the less precise value"
            self._record(version, CheckName.RESTATEMENT, Outcome.PASSED, reason, [earlier], **data)
            return
        percent = (
            multiply(divide(CONTEXT.subtract(new, old), abs(old)), Decimal(100)) if old else None
        )
        large = percent is None or abs(percent) >= self.settings.restatement_limit_percent
        restatement = Restatement(
            version_id=version.version_id,
            earlier_version_id=earlier.version_id,
            fact_key=version.fact_key,
            earlier_value=old,
            value=new,
            unit=version.standard_unit,
            percent=round(percent, 6) if percent is not None else None,
            band="5_or_more" if large else "below_5",
            earlier_boundary=earlier.boundary,
            boundary=version.boundary,
        )
        self.restatements.append(restatement)
        size = f"{show(restatement.percent)}%" if old else "no percentage, it was zero"
        reason = f"{earlier.filing_id} printed {show(old)}, {version.filing_id} prints {show(new)}"
        if restatement.boundary_changed:
            reason += f"; the boundary changed from {earlier.boundary} to {version.boundary}"
        data |= {"percent": show(restatement.percent), "band": restatement.band}
        self._record(version, CheckName.RESTATEMENT, Outcome.FAILED, reason, [earlier], **data)
        self.log.add(
            "restatement",
            version.version_id,
            f"Restatement of {size} ({restatement.band})",
            reason,
            [earlier.evidence, version.evidence],
            version.fact_key,
        )

    def _scale_change(self, version: FactVersion, earlier: FactVersion) -> None:
        if version.scale is None or earlier.scale is None:
            return
        same = version.scale == earlier.scale
        self._record(
            version,
            CheckName.SCALE_CHANGE,
            Outcome.PASSED if same else Outcome.FAILED,
            "both filings print the same scale"
            if same
            else f"printed in {earlier.resolved_unit} before and in {version.resolved_unit} now; "
            "this alone is not a Restatement",
            [earlier],
            earlier_scale=show(earlier.scale),
            scale=show(version.scale),
        )


def _percent(value: Decimal, reference: Decimal) -> str:
    if not reference:
        return "an undefined share"
    share = divide(abs(CONTEXT.subtract(value, reference)), abs(reference))
    return f"{show(multiply(share, Decimal(100)), 3)}%"
