"""INVENTED TEST DATA. Writes small made-up BRSR filings; no company or number here is real.

`Filing` holds one filing. Values are printed exactly as given. For each Indicator pass
`(current, previous)`; use ABSENT to leave the tag out and NIL for `xsi:nil="true"`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

ABSENT = object()
NIL = object()
FORMATS = ("2021-09-30", "2023-06-30", "2024-04-30", "2025-05-31", "2026-02-28")
OLD_FORMATS = FORMATS[:2]

TAGS = {
    "energy_renewable": "TotalEnergyConsumedFromRenewableSources",
    "energy_non_renewable": "TotalEnergyConsumedFromNonRenewableSources",
    "energy_total": "TotalEnergyConsumedFromRenewableAndNonRenewableSources",
    "energy_intensity": "EnergyIntensityPerRupeeOfTurnover",
    "water_withdrawal": "TotalVolumeOfWaterWithdrawal",
    "water_consumption": "TotalVolumeOfWaterConsumption",
    "water_intensity": "WaterIntensityPerRupeeOfTurnover",
    "scope1": "TotalScope1Emissions",
    "scope2": "TotalScope2Emissions",
    "ghg_intensity": "TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnover",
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
    "revenue_from_operations": "RevenueFromOperations",
}
OLD_TAGS = {
    "energy_total": "TotalEnergyConsumption",
    "ghg_intensity": "TotalScope1AndScope2EmissionsPerRupeeOfTurnover",
}
UNIT_TEXT_TAGS = {
    "scope1": "UnitOfTotalScope1Emissions",
    "scope2": "UnitOfTotalScope2Emissions",
    "ghg_intensity": "UnitOfTotalScope1AndScope2EmissionsPerRupeeOfTurnover",
}
MEASURES = {
    "Gigajoule": "Non-SI:GJ",
    "Terajoule": "Non-SI:TJ",
    "Kiloliters": "in-capmkt-types:kl",
    "Tonne": "Non-SI:t",
    "tCO2e": "Non-SI:tCO2e",
    "MtCO2e": "Non-SI:MtCO2e",
    "INR": "iso4217:INR",
    "pure": "xbrli:pure",
    "Bushel": "Non-SI:bu",
}
DEFAULT_VALUES = {
    "energy_renewable": ("400", "300"),
    "energy_non_renewable": ("600", "600"),
    "energy_total": ("1000", "900"),
    "energy_intensity": ("0.0000000500", "0.0000000500"),
    "water_withdrawal": ("5000", "4500"),
    "water_consumption": ("4000", "3600"),
    "water_intensity": ("0.0000002000", "0.0000002000"),
    "scope1": ("120", "110"),
    "scope2": ("80", "70"),
    "ghg_intensity": ("0.0000000100", "0.0000000100"),
    "waste_plastic": ("1.5", "1.0"),
    "waste_e_waste": ("2.5", "2.0"),
    "waste_biomedical": ("0", "0"),
    "waste_construction": ("10", "9"),
    "waste_battery": ("1", "1"),
    "waste_radioactive": ("0", "0"),
    "waste_other_hazardous": ("5", "5"),
    "waste_other_non_hazardous": ("30", "32"),
    "waste_total": ("50", "50"),
    "turnover": ("20000000000", ABSENT),
    "revenue_from_operations": ("20000000000", "18000000000"),
}


@dataclass
class Filing:
    symbol: str
    year: int  # the year the period ends
    format: str = "2024-04-30"
    values: dict = field(default_factory=dict)
    units: dict = field(default_factory=dict)  # Indicator -> unit id
    unit_texts: dict = field(default_factory=dict)  # old formats only
    boundary: str | None = "Standalone basis"
    calendar_year: bool = False
    products: tuple = (("9999", "0.7"), ("1111", "0.3"))
    extra: str = ""  # raw XML put before the closing tag

    @property
    def id(self) -> str:
        return f"{self.symbol}_{self.year}"

    def period(self, back: int = 0) -> tuple[str, str]:
        year = self.year - back
        if self.calendar_year:
            return f"{year}-01-01", f"{year}-12-31"
        return f"{year - 1}-04-01", f"{year}-03-31"

    def _unit(self, indicator: str) -> str:
        if indicator in self.units:
            return self.units[indicator]
        if indicator in ("turnover", "revenue_from_operations"):
            return "INR"
        if self.format in OLD_FORMATS:
            return "pure"
        family = indicator.split("_")[0]
        base = {"energy": "Gigajoule", "water": "Kiloliters", "waste": "Tonne"}.get(family, "tCO2e")
        return base + "PerINR" if indicator.endswith("intensity") else base

    def xml(self) -> str:
        old = self.format in OLD_FORMATS
        values = {**DEFAULT_VALUES, **self.values}
        if old:
            values["revenue_from_operations"] = (ABSENT, ABSENT)
        facts, used = [], {"pure"}
        texts = {"scope1": "tCO2e", "scope2": "tCO2e", "ghg_intensity": "0", **self.unit_texts}
        for name, columns in values.items():
            tag = (OLD_TAGS.get(name) if old else None) or TAGS[name]
            unit = self._unit(name)
            for context, value in zip(("DCYMain", "DPYMain"), columns, strict=True):
                if value is ABSENT:
                    continue
                used.add(unit)
                attrs = f'contextRef="{context}" unitRef="{unit}"'
                if value is NIL:
                    facts.append(f'<in-capmkt:{tag} {attrs} xsi:nil="true"/>')
                else:
                    facts.append(
                        f'<in-capmkt:{tag} {attrs} decimals="INF">{escape(value)}</in-capmkt:{tag}>'
                    )
                if old and texts.get(name) is not None and name in UNIT_TEXT_TAGS:
                    text_tag = UNIT_TEXT_TAGS[name]
                    facts.append(
                        f'<in-capmkt:{text_tag} contextRef="{context}">'
                        f"{escape(texts[name])}</in-capmkt:{text_tag}>"
                    )
        if self.boundary is not None:
            facts.insert(
                0,
                '<in-capmkt:ReportingBoundary contextRef="DCYMain">'
                f"{self.boundary}</in-capmkt:ReportingBoundary>",
            )
        for number, (code, share) in enumerate(self.products, 1):
            ctx = f'contextRef="D_ProductServiceSold{number}"'
            facts.append(
                f"<in-capmkt:NICCodeOfProductOrServiceSoldByTheEntity {ctx}>{code}"
                "</in-capmkt:NICCodeOfProductOrServiceSoldByTheEntity>"
            )
            if share is not None:
                facts.append(
                    f"<in-capmkt:PercentageOfTotalTurnoverForProductOrServiceSold {ctx} "
                    f'unitRef="pure" decimals="INF">{share}'
                    "</in-capmkt:PercentageOfTotalTurnoverForProductOrServiceSold>"
                )
        contexts = [("DCYMain", *self.period()), ("DPYMain", *self.period(1))]
        contexts += [
            (f"D_ProductServiceSold{n}", *self.period()) for n in range(1, len(self.products) + 1)
        ]
        context_xml = "\n".join(
            f'<xbrli:context id="{name}"><xbrli:entity><xbrli:identifier scheme="invented">'
            f"INVENTED-{self.symbol}</xbrli:identifier></xbrli:entity><xbrli:period>"
            f"<xbrli:startDate>{start}</xbrli:startDate><xbrli:endDate>{end}</xbrli:endDate>"
            "</xbrli:period></xbrli:context>"
            for name, start, end in contexts
        )
        body = "\n".join(facts)
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- INVENTED TEST DATA: this company and all its numbers are made up. -->
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
 xmlns:Non-SI="http://www.xbrl.org/2009/utr" xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
 xmlns:in-capmkt="https://www.sebi.gov.in/xbrl/{self.format}/in-capmkt"
 xmlns:in-capmkt-types="https://www.sebi.gov.in/xbrl/{self.format}/in-capmkt-types">
{context_xml}
{chr(10).join(_unit_xml(unit) for unit in sorted(used))}
{body}
{self.extra}
</xbrli:xbrl>
"""


def _unit_xml(unit: str) -> str:
    if unit.endswith("PerINR"):
        top = MEASURES[unit.removesuffix("PerINR")]
        return (
            f'<xbrli:unit id="{unit}"><xbrli:divide><xbrli:unitNumerator><xbrli:measure>{top}'
            "</xbrli:measure></xbrli:unitNumerator><xbrli:unitDenominator><xbrli:measure>"
            "iso4217:INR</xbrli:measure></xbrli:unitDenominator></xbrli:divide></xbrli:unit>"
        )
    measure = MEASURES[unit]
    return f'<xbrli:unit id="{unit}"><xbrli:measure>{measure}</xbrli:measure></xbrli:unit>'


def manifest_entry(filing: Filing, content: bytes) -> dict:
    start, end = filing.period()
    return {
        "id": filing.id,
        "company": filing.symbol,
        "company_name": f"{filing.symbol} (invented)",
        "period_start": start,
        "period_end": end,
        "source_url": f"https://invented.example/{filing.id}.xml",
        "sha256": hashlib.sha256(content).hexdigest(),
        "submission_date": f"{filing.year}-07-01",
        "revision_date": None,
    }


def write_filings(folder: Path, *filings: Filing) -> Path:
    """Write the filings and a matching manifest; return the manifest path."""
    xbrl = folder / "filings"
    xbrl.mkdir(parents=True, exist_ok=True)
    entries = []
    for filing in filings:
        content = filing.xml().encode()
        (xbrl / f"{filing.id}.xml").write_bytes(content)
        entries.append(manifest_entry(filing, content))
    path = folder / "manifest.json"
    path.write_text(json.dumps({"filings": entries}), encoding="utf-8")
    return path
