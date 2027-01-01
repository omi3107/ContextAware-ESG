"""Decide the scale of every printed value and convert it to the standard unit.

A label with one meaning (GJ, kl, t, tCO2e) or a unit in words decides by itself. Everything else
(`MtCO2e`, `INR`, no unit at all) is decided by evidence from the company's own filings, or left
unresolved with UNIT_CHECK_FAILED. Other companies' values are never used here.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from contextaware_esg.audit import AuditLog
from contextaware_esg.facts import PrintedUnit
from contextaware_esg.indicators import INDICATORS
from contextaware_esg.intensity import rebuild
from contextaware_esg.models import Evidence, FactVersion, Outcome, UnknownReason
from contextaware_esg.numbers import (
    divide,
    multiply,
    ratio_within,
    same_after_rounding,
    show,
    total,
    within,
)
from contextaware_esg.settings import Settings
from contextaware_esg.unit_text import (
    CRORE,
    LAKH,
    MILLION,
    ONE,
    PHYSICAL_SCALES,
    THOUSAND,
    mentions_scale,
    parse_emission_text,
    parse_intensity_text,
    squash,
)

# label -> (family, scale to the standard unit)
_CLEAR_LABELS = {
    "MJ": ("energy", Decimal("0.001")),
    "GJ": ("energy", ONE),
    "TJ": ("energy", THOUSAND),
    "PJ": ("energy", MILLION),
    "kl": ("water", ONE),
    "kg": ("waste", Decimal("0.001")),
    "t": ("waste", ONE),
    "kt": ("waste", THOUSAND),
    "tCO2e": ("emissions", ONE),
    "ktCO2e": ("emissions", THOUSAND),
}
# The XBRL Units Registry defines MtCO2e as million tonnes, but filers also use it for metric
# tonnes, so the label alone never decides.
_UNCLEAR_LABEL, _UNCLEAR_LABEL_MEANS = "MtCO2e", MILLION
_MONEY_SCALES = (ONE, LAKH, MILLION, CRORE)
_SCALE_WORDS = {ONE: "", THOUSAND: "thousand ", LAKH: "lakh ", MILLION: "million ", CRORE: "crore "}

LABEL = "a unit label with one meaning"
WORDS = "a unit written out in the same filing"
SAME_PERIOD = "the same period in another field or filing"
NEIGHBOUR = "a neighbouring year"
REBUILT = "the intensity rebuilt from its parts"
SIZE = "the largest amount a company can have"


@dataclass(frozen=True)
class Vote:
    """One piece of evidence for the scale of one value."""

    about: str  # the Fact version whose scale it speaks for
    kind: str
    scale: Decimal
    sources: tuple[FactVersion, ...]
    detail: str
    same_number: bool = True  # both filings print the same digits, not only a believable size


@dataclass
class Item:
    version: FactVersion
    group: tuple[str, ...]  # versions that share one printed unit are decided together
    options: tuple[Decimal, ...]  # the scales the printed unit could mean
    label_scale: Decimal | None = None  # what the label says, if read literally
    known: Decimal | None = None  # the scale, when the filing itself settles it
    known_by: str = ""

    @property
    def value(self) -> Decimal:
        assert self.version.printed_value is not None
        return self.version.printed_value


Voter = Callable[[Item, dict[str, Decimal]], Iterable[Vote]]


class UnitResolver:
    def __init__(
        self,
        versions: list[FactVersion],
        printed_units: dict[str, PrintedUnit],
        settings: Settings,
        log: AuditLog,
    ):
        self.settings = settings
        self.log = log
        self.printed_units = printed_units
        self.by_id = {v.version_id: v for v in versions}
        self.filing_end = {v.filing_id: v.period_end for v in versions if v.column == "current"}
        self.by_company: dict[str, list[FactVersion]] = defaultdict(list)
        readable = [v for v in versions if v.printed_value is not None]
        for version in readable:
            self.by_company[version.company].append(version)
        self.amounts = [v for v in readable if not INDICATORS[v.indicator].numerator]
        self.intensities = [v for v in readable if INDICATORS[v.indicator].numerator]
        self.label_scales: dict[str, Decimal] = {}
        # The end of the latest filing that helped to decide a scale, directly or not
        self.latest_evidence: dict[str, date] = {}

    def run(self) -> dict[str, Decimal]:
        """Fill in scale and standard value; return what each unclear label says literally."""
        self._settle([self._amount_item(v) for v in self.amounts], self._amount_votes)
        self._settle([self._intensity_item(v) for v in self.intensities], self._intensity_votes)
        return self.label_scales

    # --- what the filing itself says ---

    def _amount_item(self, version: FactVersion) -> Item:
        family = INDICATORS[version.indicator].family
        unit = self.printed_units[version.version_id]
        label = unit.measures[0] if len(unit.measures) == 1 else None
        item = Item(version, (version.version_id,), ())
        if family == "money":
            if label == "INR":
                item.options, item.label_scale = _MONEY_SCALES, ONE
                if multiply(abs(item.value), LAKH) >= self.settings.max_company_rupees:
                    item.known, item.known_by = ONE, SIZE
        elif unit.text is not None:
            item.known, item.options = parse_emission_text(unit.text)
            item.known_by = WORDS
            if squash(unit.text) == _UNCLEAR_LABEL.lower():
                item.label_scale = _UNCLEAR_LABEL_MEANS
        elif label == "pure":
            item.options = PHYSICAL_SCALES
            # one BRSR table, one unit: its rows add up to its total
            item.group = (version.filing_id, version.column, family)
        elif label == _UNCLEAR_LABEL and family == "emissions":
            item.options, item.label_scale = (ONE, MILLION), _UNCLEAR_LABEL_MEANS
        elif label in _CLEAR_LABELS and _CLEAR_LABELS[label][0] == family:
            item.known, item.known_by = _CLEAR_LABELS[label][1], LABEL
            item.options = (*PHYSICAL_SCALES, item.known)
        return item

    def _intensity_item(self, version: FactVersion) -> Item:
        family = INDICATORS[version.indicator].family
        unit = self.printed_units[version.version_id]
        item = Item(version, (version.version_id,), ())
        above = None
        if len(unit.measures) == 2 and unit.measures[1] == "INR":
            label = unit.measures[0]
            if label == _UNCLEAR_LABEL and family == "emissions":
                item.label_scale = _UNCLEAR_LABEL_MEANS
                parts = [p for p in rebuild(version, self.by_id).numerators if p.printed_value]
                scales = {p.scale for p in parts}
                above = scales.pop() if len(scales) == 1 else None
            elif label in _CLEAR_LABELS and _CLEAR_LABELS[label][0] == family:
                item.label_scale = above = _CLEAR_LABELS[label][1]
            if above is not None:
                item.options = tuple(divide(above, below) for below in _MONEY_SCALES)
        elif unit.measures == ("pure",):
            if unit.text is not None:
                item.known, item.known_by = parse_intensity_text(unit.text), WORDS
            item.options = tuple(
                dict.fromkeys(
                    divide(top, below)
                    for top in (ONE, THOUSAND, LAKH, MILLION)
                    for below in _MONEY_SCALES
                )
            )
        return item

    # --- evidence from the company's other values ---

    def _amount_votes(self, item: Item, scales: dict[str, Decimal]) -> Iterable[Vote]:
        version = item.version
        family = INDICATORS[version.indicator].family
        money = family == "money"
        limit = self.settings.believable_money_ratio if money else self.settings.believable_ratio
        for other in self.by_company[version.company]:
            other_scale = scales.get(other.version_id)
            if other is version or other_scale is None or not other.printed_value:
                continue
            other_unit = self.printed_units[other.version_id]
            if (
                family == INDICATORS[other.indicator].family == "emissions"
                and other.filing_id == version.filing_id
                and other_unit.text is not None
                and not mentions_scale(self.printed_units[version.version_id].text or "")
                and parse_emission_text(other_unit.text)[0] == other_scale
                and other_scale in item.options
            ):
                yield Vote(
                    version.version_id,
                    WORDS,
                    other_scale,
                    (other,),
                    f"it says {other_unit.text!r}",
                )
            if other.indicator != version.indicator and not (
                money and INDICATORS[other.indicator].family == "money"
            ):
                continue
            if _same_period(version, other):
                kind = SAME_PERIOD
            elif _neighbours(version, other):
                kind = NEIGHBOUR
            else:
                continue
            reference = multiply(other.printed_value, other_scale)
            fits = [
                s
                for s in set(item.options)
                if ratio_within(multiply(item.value, s), reference, limit)
            ]
            if len(fits) == 1:
                ratio = divide(multiply(item.value, fits[0]), reference)
                yield Vote(
                    version.version_id,
                    kind,
                    fits[0],
                    (other,),
                    f"{show(item.value)} x {show(fits[0])} is {show(ratio, 3)} times its "
                    f"{show(reference)}; no other scale is within {show(limit)} times",
                    same_number=item.value == other.printed_value,
                )

    def _intensity_votes(self, item: Item, scales: dict[str, Decimal]) -> Iterable[Vote]:
        version = item.version
        precision = version.precision or ONE

        def matching(reference: Decimal, reference_precision: Decimal) -> Decimal | None:
            fits = [
                s
                for s in item.options
                if same_after_rounding(
                    multiply(item.value, s), reference, multiply(precision, s), reference_precision
                )
                or within(multiply(item.value, s), reference, self.settings.rebuild_tolerance)
            ]
            return fits[0] if len(fits) == 1 else None

        rebuilt = rebuild(version, self.by_id)
        if rebuilt.value and rebuilt.denominator:
            scale = matching(rebuilt.value, Decimal(0))
            if scale is not None:
                yield Vote(
                    version.version_id,
                    REBUILT,
                    scale,
                    tuple(rebuilt.sources),
                    f"the parts give {show(rebuilt.value, 6)} {version.standard_unit}",
                )
        for other in self.by_company[version.company]:
            other_scale = scales.get(other.version_id)
            if (
                other is version
                or other.indicator != version.indicator
                or other_scale is None
                or not other.printed_value
                or other.precision is None
            ):
                continue
            reference = multiply(other.printed_value, other_scale)
            if _same_period(version, other):
                scale = matching(reference, multiply(other.precision, other_scale))
                if scale is not None:
                    yield Vote(
                        version.version_id,
                        SAME_PERIOD,
                        scale,
                        (other,),
                        f"it equals {show(reference, 6)}",
                    )
            elif (
                other.filing_id == version.filing_id
                and other_scale in item.options
                and ratio_within(
                    multiply(item.value, other_scale),
                    reference,
                    self.settings.believable_money_ratio,
                )
            ):
                yield Vote(
                    version.version_id,
                    NEIGHBOUR,
                    other_scale,
                    (other,),
                    "the same row, with a believable yearly change",
                )

    # --- deciding ---

    def _settle(self, items: list[Item], voter: Voter) -> None:
        """Spread decisions outwards until nothing changes. A decision that later evidence
        contradicts is withdrawn, and everything is decided again without it."""
        groups: dict[tuple[str, ...], list[Item]] = defaultdict(list)
        for item in items:
            groups[item.group].append(item)
        contested: dict[tuple[str, ...], list[Vote]] = {}
        while True:
            scales = {
                i.version.version_id: i.known
                for i in items
                if i.known is not None and i.group not in contested
            }
            settled_by_filing = set(scales)
            deciding: dict[tuple[str, ...], list[Vote]] = {}  # in the order of decision
            while True:
                found: dict[str, Decimal] = {}
                for key, members in groups.items():
                    if key in contested or members[0].version.version_id in scales:
                        continue
                    votes = _that_count(members, self._votes(members, voter, scales))
                    if len({v.scale for v in votes}) == 1:
                        deciding[key] = votes
                        found |= {m.version.version_id: votes[0].scale for m in members}
                if not found:
                    break
                scales |= found
            withdrawn = {}
            for key, members in groups.items():
                own = scales.get(members[0].version.version_id)
                if own is None:
                    continue
                votes = _that_count(members, self._votes(members, voter, scales))
                if members[0].known is not None:
                    # Only the same number under another stated unit contradicts a stated unit.
                    # A different number is a Restatement or a jump, not a unit problem.
                    votes = [
                        v
                        for v in votes
                        if v.kind == REBUILT
                        or (
                            v.kind == SAME_PERIOD
                            and v.same_number
                            and v.sources[0].version_id in settled_by_filing
                        )
                    ]
                if any(v.scale != own for v in votes):
                    withdrawn[key] = votes
            if not withdrawn:
                break
            contested |= withdrawn
        for key, votes in deciding.items():
            latest = max(self._latest(source) for vote in votes for source in vote.sources)
            for member in groups[key]:
                self.latest_evidence[member.version.version_id] = latest
        for key, members in groups.items():
            votes = contested.get(key) or self._votes(members, voter, scales)
            for item in members:
                scale = scales.get(item.version.version_id)
                self._apply(item, scale, deciding.get(key, []), votes, key in contested)

    def _latest(self, source: FactVersion) -> date:
        own = self.filing_end[source.filing_id]
        return max(own, self.latest_evidence.get(source.version_id, own))

    @staticmethod
    def _votes(members: list[Item], voter: Voter, scales: dict[str, Decimal]) -> list[Vote]:
        return [
            vote for item in members if item.value and item.options for vote in voter(item, scales)
        ]

    def _apply(
        self,
        item: Item,
        scale: Decimal | None,
        deciding: list[Vote],
        votes: list[Vote],
        contested: bool,
    ) -> None:
        """Store the decision and log it. `deciding` settled the scale; `votes` is all there is."""
        version = item.version
        name = version.version_id
        if item.label_scale is not None and item.value:
            self.label_scales[name] = item.label_scale
        used: list[Vote] = []
        if scale is not None:
            version.scale = scale
            version.standard_value = multiply(item.value, scale)
            version.resolved_unit = describe_unit(version, scale)
            version.unit_check = Outcome.PASSED
            what = f"scale {show(scale)}: the printed value is in {version.resolved_unit}"
            if item.known is not None:
                why = f"decided by {item.known_by}"
            else:
                used = deciding
                own = [v for v in used if v.about == name]
                why = "decided by " + _reasons(own or used)
                if own and len(own) < len(used):
                    why += "; the other rows of this table show the same scale"
                aside = [v for v in votes if v.about == name and v.scale != scale]
                if aside:
                    why += (
                        "; the rows of this table add up to their total, so they share its unit, "
                        "and this was set aside: " + _reasons(aside)
                    )
        elif item.value == 0:
            version.standard_value = Decimal(0)
            what, why = "no scale needed", "zero is zero in every unit"
        else:
            version.unknown_reason = UnknownReason.UNIT_CHECK_FAILED
            version.unit_check = Outcome.FAILED
            what = "unit not resolved"
            used = votes
            if contested or len({v.scale for v in votes}) > 1:
                why = "the evidence disagrees: " + _reasons(votes)
            elif not item.options:
                why = f"the unit {version.printed_unit!r} is unknown or unusable for this field"
            else:
                why = "no other value of this company shows which scale is meant"
        sources = [source for vote in used for source in vote.sources]
        evidence: list[Evidence] = [version.evidence]
        for source in sources:
            if source.evidence not in evidence:
                evidence.append(source.evidence)
        end = self.filing_end[version.filing_id]
        self.log.add(
            "unit_resolved",
            name,
            what,
            why,
            evidence,
            version.fact_key,
            printed_unit=version.printed_unit,
            scale=show(scale),
            standard_value=show(version.standard_value),
            standard_unit=version.standard_unit,
            used_later_filing=any(self._latest(source) > end for source in sources),
        )


def _that_count(members: list[Item], votes: list[Vote]) -> list[Vote]:
    """Where a table provably shares one unit, only the evidence about its total counts."""
    proven = _proven_total(members)
    about_total = [v for v in votes if proven and v.about == proven.version.version_id]
    return about_total or votes


def _proven_total(members: list[Item]) -> Item | None:
    """The total of a table whose rows add up to it, if that proves the rows share one unit.

    Then a small row that really changed a lot between two years cannot block the whole table.
    A row too small to show in the rounded total proves nothing, so there must be none.
    """
    rows = {m.version.indicator: m for m in members}
    for name, item in rows.items():
        parts = INDICATORS[name].parts
        if not item.value or not parts or any(part not in rows for part in parts):
            continue
        values = [rows[part].value for part in parts]
        summed, precision = total(values), item.version.precision or ONE

        def adds_up(amount: Decimal, item: Item = item, precision: Decimal = precision) -> bool:
            return same_after_rounding(item.value, amount, precision, Decimal(0))

        if adds_up(summed) and not any(v and adds_up(summed - v) for v in values):
            return item
    return None


def _reasons(votes: list[Vote]) -> str:
    return "; ".join(
        dict.fromkeys(
            f"{v.kind} ({', '.join(s.version_id for s in v.sources)}) gives {show(v.scale)}: "
            f"{v.detail}"
            for v in votes
        )
    )


def _same_period(a: FactVersion, b: FactVersion) -> bool:
    return (a.period_start, a.period_end) == (b.period_start, b.period_end)


def _neighbours(a: FactVersion, b: FactVersion) -> bool:
    day = timedelta(days=1)
    return a.period_end + day == b.period_start or b.period_end + day == a.period_start


def describe_unit(version: FactVersion, scale: Decimal) -> str:
    """A readable name for `scale` x the standard unit, e.g. "TJ per crore INR"."""
    indicator = INDICATORS[version.indicator]
    unit, _, per = indicator.standard_unit.partition("/")
    if not per:
        return _name(unit, scale) or f"{show(scale)} {unit}"
    for top in (ONE, THOUSAND, MILLION, LAKH):
        for below in _MONEY_SCALES:
            if divide(top, below) == scale:
                return f"{_name(unit, top)} per {_SCALE_WORDS[below]}INR"
    return f"{show(scale)} {indicator.standard_unit}"


def _name(unit: str, scale: Decimal) -> str | None:
    if unit == "GJ":
        for label, (family, factor) in _CLEAR_LABELS.items():
            if family == "energy" and factor == scale:
                return label
    return f"{_SCALE_WORDS[scale]}{unit}" if scale in _SCALE_WORDS else None
