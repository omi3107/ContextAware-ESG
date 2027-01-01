"""The records kept in the Fact store."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from contextaware_esg.indicators import INDICATORS
from contextaware_esg.manifest import ManifestEntry

Column = Literal["current", "previous"]
View = Literal["as_reported", "latest_restated"]


class DisclosureStatus(StrEnum):
    DISCLOSED = "disclosed"
    ZERO_NIL = "zero_nil"
    NOT_APPLICABLE = "not_applicable"
    BLANK = "blank"
    DROPPED = "dropped"


class UnknownReason(StrEnum):
    """The agreed list in docs/DECISIONS.md. New codes only through that file."""

    NOT_DISCLOSED = "NOT_DISCLOSED"
    COMPANY_MARKED_NA = "COMPANY_MARKED_NA"
    NOT_FOUND = "NOT_FOUND"
    PARSE_FAILED = "PARSE_FAILED"
    UNIT_CHECK_FAILED = "UNIT_CHECK_FAILED"
    ROW_OR_YEAR_MISMATCH = "ROW_OR_YEAR_MISMATCH"
    QUOTE_NOT_VERIFIED = "QUOTE_NOT_VERIFIED"
    SOURCES_CONFLICT = "SOURCES_CONFLICT"
    BELOW_CONFIDENCE_THRESHOLD = "BELOW_CONFIDENCE_THRESHOLD"
    DEFINITION_UNRESOLVED = "DEFINITION_UNRESOLVED"
    MODEL_NOT_RUN = "MODEL_NOT_RUN"


class Outcome(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    NOT_RUN = "not_run"


class CheckName(StrEnum):
    UNIT_LABEL = "unit_label"
    TOTALS = "totals"
    INTENSITY_REBUILD = "intensity_rebuild"
    ROUNDED_AWAY = "rounded_away"
    YEARLY_JUMP = "yearly_jump"
    PEER_SIZE = "peer_size"
    RESTATEMENT = "restatement"
    SCALE_CHANGE = "scale_change"


class Evidence(BaseModel):
    """Where a value or decision rests: the filing (by hash), tag, context and printed text."""

    filing_id: str
    filing_sha256: str
    tag: str | None = None
    context: str | None = None
    printed_text: str | None = None
    unit: str | None = None


class ContextField(BaseModel):
    value: str | None
    evidence: Evidence
    note: str | None = None


class FactVersion(BaseModel):
    """A Fact as printed in one column of one filing.

    `printed_*` is what the company filed. `standard_value` = printed_value x scale, and is None
    when there is no value, its unit is unresolved, or it was rounded away to zero. The first two
    have an `unknown_reason`; the third has `rounded_away` set instead.
    """

    version_id: str
    company: str
    indicator: str
    period_start: date
    period_end: date
    filing_id: str
    column: Column
    printed_text: str | None = None
    printed_value: Decimal | None = None
    printed_unit: str | None = None
    precision: Decimal | None = None  # one unit of the last printed digit, in the printed unit
    resolved_unit: str | None = None
    scale: Decimal | None = None
    standard_value: Decimal | None = None
    standard_unit: str
    disclosure_status: DisclosureStatus | None = None
    unknown_reason: UnknownReason | None = None
    rounded_away: bool = False
    # Extraction confidence inputs; Spec 2 turns them into a score
    verbatim_evidence: bool = False
    number_parsed: bool = False
    unit_check: Outcome = Outcome.NOT_RUN
    evidence: Evidence
    context_fields: dict[str, ContextField] = Field(default_factory=dict)

    @property
    def fact_key(self) -> str:
        return f"{self.company}|{self.indicator}|{self.period_start}|{self.period_end}"

    @property
    def supporting(self) -> bool:
        return INDICATORS[self.indicator].supporting

    @property
    def boundary(self) -> str | None:
        return self.context("boundary").value if "boundary" in self.context_fields else None

    @property
    def standard_precision(self) -> Decimal | None:
        if self.precision is None or self.scale is None:
            return None
        return self.precision * self.scale

    def context(self, name: str) -> ContextField:
        return self.context_fields[name]


class FilingRecord(ManifestEntry):
    status: Literal["read", "failed"]
    problem: str | None = None
    taxonomy: str | None = None


class CheckResult(BaseModel):
    """`failed` means "look at this". A check never changes what was printed."""

    version_id: str
    name: CheckName
    outcome: Outcome
    reason: str
    data: dict[str, str | None] = Field(default_factory=dict)
    evidence: list[Evidence]


class Correction(BaseModel):
    version_id: str
    fact_key: str
    original_value: Decimal
    corrected_value: Decimal
    unit: str
    reason: str
    evidence: list[Evidence]


class Restatement(BaseModel):
    version_id: str
    earlier_version_id: str
    fact_key: str
    earlier_value: Decimal
    value: Decimal
    unit: str
    percent: Decimal | None  # None when the earlier value was zero
    band: Literal["below_5", "5_or_more"]
    earlier_boundary: str | None
    boundary: str | None

    @property
    def boundary_changed(self) -> bool:
        return self.earlier_boundary != self.boundary


class RunRecord(BaseModel):
    run_id: str
    code_version: str
    manifest_sha256: str
    settings: dict[str, str]
    log_path: str  # relative to the store
