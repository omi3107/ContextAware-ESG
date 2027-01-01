"""Read raw values from a BRSR XBRL filing, with one adapter per taxonomy version."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from lxml import etree

from contextaware_esg.models import Column, UnknownReason

_XBRLI = "{http://www.xbrl.org/2003/instance}"
_NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"
_TAXONOMY = re.compile(r"https?://www\.sebi\.gov\.in/xbrl/(\d{4}-\d{2}-\d{2})/in-capmkt")

BOUNDARY_TAG = "ReportingBoundary"
NIC_TAG = "NICCodeOfProductOrServiceSoldByTheEntity"
NIC_SHARE_TAG = "PercentageOfTotalTurnoverForProductOrServiceSold"


class UnreadableFiling(Exception):
    """The whole filing cannot be used. `reason` is recorded for each of its Indicators."""

    def __init__(self, message: str, reason: UnknownReason):
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class Adapter:
    """Where one taxonomy version keeps each value."""

    tags: dict[str, str]
    unit_text_tags: dict[str, str] = field(default_factory=dict)
    contexts: tuple[tuple[Column, str], ...] = (("current", "DCYMain"), ("previous", "DPYMain"))
    current_only: frozenset[str] = frozenset({"turnover"})


_COMMON_TAGS = {
    "energy_renewable": "TotalEnergyConsumedFromRenewableSources",
    "energy_non_renewable": "TotalEnergyConsumedFromNonRenewableSources",
    "energy_intensity": "EnergyIntensityPerRupeeOfTurnover",
    "water_withdrawal": "TotalVolumeOfWaterWithdrawal",
    "water_consumption": "TotalVolumeOfWaterConsumption",
    "water_intensity": "WaterIntensityPerRupeeOfTurnover",
    "scope1": "TotalScope1Emissions",
    "scope2": "TotalScope2Emissions",
    "waste_plastic": "PlasticWaste",
    "waste_e_waste": "EWaste",
    "waste_biomedical": "BioMedicalWaste",
    "waste_construction": "ConstructionAndDemolitionWaste",
    "waste_battery": "BatteryWaste",
    "waste_radioactive": "RadioactiveWaste",
    "waste_other_hazardous": "OtherHazardousWaste",
    "waste_other_non_hazardous": "OtherNonHazardousWasteGenerated",
    "waste_total": "TotalWasteGenerated",
    "turnover": "Turnover",
}
# FY22-23: no units on the values (`pure`), and no revenue from operations
_WITHOUT_UNITS = Adapter(
    tags={
        **_COMMON_TAGS,
        "energy_total": "TotalEnergyConsumption",
        "ghg_intensity": "TotalScope1AndScope2EmissionsPerRupeeOfTurnover",
    },
    unit_text_tags={
        "scope1": "UnitOfTotalScope1Emissions",
        "scope2": "UnitOfTotalScope2Emissions",
        "ghg_intensity": "UnitOfTotalScope1AndScope2EmissionsPerRupeeOfTurnover",
    },
)
_WITH_UNITS = Adapter(
    tags={
        **_COMMON_TAGS,
        "energy_total": "TotalEnergyConsumedFromRenewableAndNonRenewableSources",
        "ghg_intensity": "TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnover",
        "revenue_from_operations": "RevenueFromOperations",
    }
)
# Checked against the real files: versions that share an adapter use the same tags. A version
# that differs gets its own Adapter here; an unlisted version stops the filing.
ADAPTERS: dict[str, Adapter] = {
    "2021-09-30": _WITHOUT_UNITS,
    "2023-06-30": _WITHOUT_UNITS,
    "2024-04-30": _WITH_UNITS,
    "2025-05-31": _WITH_UNITS,
    "2026-02-28": _WITH_UNITS,
}


@dataclass(frozen=True)
class RawValue:
    """What one column prints for one tag, before anything is interpreted."""

    tag: str
    context: str
    texts: tuple[str, ...]  # empty: tag absent; several: the filing prints different values
    unit: str | None = None  # the unit as printed: its label, or the separate text field
    measures: tuple[str, ...] = ()  # e.g. ("GJ",) or ("GJ", "INR") for GJ per INR
    unit_text: str | None = None  # only where the format has a separate unit field
    decimals: str | None = None


@dataclass(frozen=True)
class Product:
    context: str
    nic_code: str
    share: str | None


@dataclass(frozen=True)
class RawFiling:
    taxonomy: str
    namespace: str
    contexts: dict[Column, str]
    periods: dict[Column, tuple[date, date]]
    values: dict[tuple[Column, str], RawValue]
    boundary: str | None
    products: list[Product]


def read_filing(content: bytes) -> RawFiling:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        root = etree.fromstring(content, parser)
    except etree.XMLSyntaxError as error:
        raise UnreadableFiling(
            f"damaged file, not valid XML: {error}", UnknownReason.PARSE_FAILED
        ) from error
    namespace, taxonomy = _find_taxonomy(root)
    adapter = ADAPTERS.get(taxonomy)
    if adapter is None:
        raise UnreadableFiling(
            f"unknown taxonomy version {taxonomy}: no adapter, so it was not read",
            UnknownReason.NOT_FOUND,
        )
    contexts = dict(adapter.contexts)
    periods = _find_periods(root, contexts)
    if "current" not in periods:
        raise UnreadableFiling(
            f"damaged file: no {contexts['current']} context with start and end dates",
            UnknownReason.PARSE_FAILED,
        )

    elements: dict[tuple[str, str | None], list[etree._Element]] = {}
    for element in root.iterchildren(f"{{{namespace}}}*"):
        key = (etree.QName(element).localname, element.get("contextRef"))
        elements.setdefault(key, []).append(element)
    units = {
        unit.get("id"): tuple(
            (measure.text or "").strip().split(":")[-1] for measure in unit.iter(f"{_XBRLI}measure")
        )
        for unit in root.iterchildren(f"{_XBRLI}unit")
    }

    def text(tag: str, context: str) -> str | None:
        found = elements.get((tag, context))
        return (found[0].text or "") if found else None

    values = {
        (column, indicator): _raw_value(
            tag,
            contexts[column],
            elements.get((tag, contexts[column]), []),
            units,
            text(adapter.unit_text_tags[indicator], contexts[column])
            if indicator in adapter.unit_text_tags
            else None,
        )
        for column in periods
        for indicator, tag in adapter.tags.items()
        if column == "current" or indicator not in adapter.current_only
    }
    products = [
        Product(context, (found[0].text or "").strip(), text(NIC_SHARE_TAG, context))
        for (tag, context), found in elements.items()
        if tag == NIC_TAG and context
    ]
    return RawFiling(
        taxonomy=taxonomy,
        namespace=namespace,
        contexts=contexts,
        periods=periods,
        values=values,
        boundary=text(BOUNDARY_TAG, contexts["current"]),
        products=products,
    )


def _find_taxonomy(root: etree._Element) -> tuple[str, str]:
    found = {
        uri: match.group(1)
        for uri in root.nsmap.values()
        if uri and (match := _TAXONOMY.fullmatch(uri))
    }
    if len(found) != 1:
        raise UnreadableFiling(
            f"expected one BRSR taxonomy version, found {sorted(found.values()) or 'none'}",
            UnknownReason.NOT_FOUND,
        )
    return next(iter(found.items()))


def _find_periods(
    root: etree._Element, contexts: dict[Column, str]
) -> dict[Column, tuple[date, date]]:
    periods: dict[Column, tuple[date, date]] = {}
    for context in root.iterchildren(f"{_XBRLI}context"):
        for column, name in contexts.items():
            if context.get("id") != name:
                continue
            start = context.findtext(f"{_XBRLI}period/{_XBRLI}startDate")
            end = context.findtext(f"{_XBRLI}period/{_XBRLI}endDate")
            try:
                periods[column] = (
                    date.fromisoformat((start or "").strip()),
                    date.fromisoformat((end or "").strip()),
                )
            except ValueError:
                continue
    return periods


def _raw_value(
    tag: str,
    context: str,
    elements: list[etree._Element],
    units: dict[str | None, tuple[str, ...]],
    unit_text: str | None,
) -> RawValue:
    if not elements:
        return RawValue(tag, context, ())
    texts = tuple("" if e.get(_NIL) in ("true", "1") else "".join(e.itertext()) for e in elements)
    first = elements[0]
    unit_ref = first.get("unitRef")
    same = len(set(texts)) == 1 and len({e.get("unitRef") for e in elements}) == 1
    return RawValue(
        tag=tag,
        context=context,
        texts=texts[:1] if same else texts,
        unit=unit_text if unit_text is not None else unit_ref,
        measures=units.get(unit_ref, ()),
        unit_text=unit_text,
        decimals=first.get("decimals"),
    )
