"""The pilot Indicators, their standard units, and how totals and intensities are built."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Indicator:
    id: str
    name: str
    family: str  # energy, water, waste, emissions or money
    standard_unit: str
    parts: tuple[str, ...] = ()  # a total: the Indicators that add up to it
    numerator: tuple[str, ...] = ()  # an intensity: the Indicators above the line
    ghg_scope: str | None = None
    supporting: bool = False  # read to rebuild intensities; not an Indicator of the pilot

    @property
    def metric_form(self) -> str:
        return "intensity" if self.numerator else "absolute"


_WASTE = {
    "waste_plastic": "Plastic waste",
    "waste_e_waste": "E-waste",
    "waste_biomedical": "Bio-medical waste",
    "waste_construction": "Construction and demolition waste",
    "waste_battery": "Battery waste",
    "waste_radioactive": "Radioactive waste",
    "waste_other_hazardous": "Other hazardous waste",
    "waste_other_non_hazardous": "Other non-hazardous waste",
}

_ALL = [
    Indicator("energy_renewable", "Energy from renewable sources", "energy", "GJ"),
    Indicator("energy_non_renewable", "Energy from non-renewable sources", "energy", "GJ"),
    Indicator(
        "energy_total",
        "Total energy consumed",
        "energy",
        "GJ",
        parts=("energy_renewable", "energy_non_renewable"),
    ),
    Indicator(
        "energy_intensity",
        "Energy intensity per rupee of turnover",
        "energy",
        "GJ/INR",
        numerator=("energy_total",),
    ),
    Indicator("water_withdrawal", "Total water withdrawal", "water", "kl"),
    Indicator("water_consumption", "Total water consumption", "water", "kl"),
    Indicator(
        "water_intensity",
        "Water intensity per rupee of turnover",
        "water",
        "kl/INR",
        numerator=("water_consumption",),
    ),
    Indicator("scope1", "Scope 1 emissions", "emissions", "tCO2e", ghg_scope="scope1"),
    Indicator("scope2", "Scope 2 emissions", "emissions", "tCO2e", ghg_scope="scope2"),
    Indicator(
        "ghg_intensity",
        "Scope 1 and 2 emission intensity per rupee of turnover",
        "emissions",
        "tCO2e/INR",
        numerator=("scope1", "scope2"),
        ghg_scope="scope1+scope2",
    ),
    *(Indicator(id_, name, "waste", "t") for id_, name in _WASTE.items()),
    Indicator("waste_total", "Total waste generated", "waste", "t", parts=tuple(_WASTE)),
    Indicator("turnover", "Turnover", "money", "INR", supporting=True),
    Indicator(
        "revenue_from_operations", "Revenue from operations", "money", "INR", supporting=True
    ),
]

INDICATORS: dict[str, Indicator] = {indicator.id: indicator for indicator in _ALL}
