"""Rebuild an intensity from its parts in the same column of the same filing."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from contextaware_esg.facts import version_id
from contextaware_esg.indicators import INDICATORS
from contextaware_esg.models import FactVersion
from contextaware_esg.numbers import divide, total


@dataclass(frozen=True)
class Rebuild:
    numerators: list[FactVersion]
    denominator: FactVersion | None
    value: Decimal | None  # in the Indicator's standard unit
    problem: str | None  # why there is no value

    @property
    def sources(self) -> list[FactVersion]:
        return self.numerators + ([self.denominator] if self.denominator else [])


def rebuild(version: FactVersion, by_id: dict[str, FactVersion]) -> Rebuild:
    def sibling(indicator: str) -> FactVersion | None:
        return by_id.get(version_id(version.filing_id, version.column, indicator))

    found = [sibling(name) for name in INDICATORS[version.indicator].numerator]
    numerators = [part for part in found if part and part.printed_value is not None]
    denominator = next(
        (
            money
            for name in ("revenue_from_operations", "turnover")
            if (money := sibling(name)) and money.printed_value
        ),
        None,
    )
    problem = None
    if len(numerators) < len(found):
        problem = "a value above the line is missing"
    elif denominator is None:
        problem = "neither revenue from operations nor turnover is filed for this column"
    elif any(part.standard_value is None for part in [*numerators, denominator]):
        problem = "the unit of a part is unresolved"
    if problem or denominator is None or not denominator.standard_value:
        return Rebuild(numerators, denominator, None, problem or "the denominator is zero")
    above = total([part.standard_value or Decimal(0) for part in numerators])
    return Rebuild(numerators, denominator, divide(above, denominator.standard_value), None)
