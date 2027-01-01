"""Read units that filers wrote as free text, such as "Million tonnes of CO2 equivalent"."""

from __future__ import annotations

import re
from decimal import Decimal

from contextaware_esg.numbers import divide

ONE, THOUSAND = Decimal(1), Decimal(1000)
LAKH, MILLION, CRORE = Decimal(10) ** 5, Decimal(10) ** 6, Decimal(10) ** 7
PHYSICAL_SCALES = (ONE, THOUSAND, MILLION)

_MULTIPLIERS = {"million": MILLION, "lakh": LAKH, "thousand": THOUSAND, "kilo": THOUSAND}
_TONNES = re.compile(r"(metric)?tonnes?|metrictons?|tco2")
_SCALE_WORD = re.compile(
    r"hundred|thousand|lakh|lac|million|mn|crore|billion|kilo|000|10[\^*\d⁰¹²³⁴-⁹]"
)
_RUPEES = re.compile(r"\(?(₹|rs\.?|inr|rupees?)\)?")
_MONEY_WORDS = {"crore": CRORE, "cr": CRORE, "lakh": LAKH, "million": MILLION}


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def mentions_scale(text: str) -> bool:
    return bool(_SCALE_WORD.search(squash(text)))


def parse_emission_text(text: str) -> tuple[Decimal | None, tuple[Decimal, ...]]:
    """The scale a free-text unit states, or None with the scales it could mean."""
    squashed = squash(text)
    scale = ONE
    for word, factor in _MULTIPLIERS.items():
        if squashed.startswith(word):
            scale, squashed = factor, squashed.removeprefix(word)
            break
    else:
        if squashed.startswith("ktco2"):
            scale, squashed = THOUSAND, squashed.removeprefix("k")
    options = tuple(dict.fromkeys((*PHYSICAL_SCALES, scale)))
    if _SCALE_WORD.search(squashed):  # "tonnes (in million)": not a wording we can read
        return None, options
    if _TONNES.match(squashed):
        return scale, options
    if squashed.startswith("mt"):
        return None, (ONE, MILLION)
    return None, PHYSICAL_SCALES


def parse_intensity_text(text: str) -> Decimal | None:
    """The scale of texts such as "Tonnes CO2e/ crore rupee of turnover", or None."""
    above, separator, below = re.sub(r"\bper\b", "/", text, flags=re.I).partition("/")
    above_scale, _ = parse_emission_text(above)
    below = squash(below)
    if not separator or above_scale is None or not _RUPEES.search(below):
        return None
    rest = _RUPEES.sub("", below).removesuffix("ofturnover").strip(".")
    if rest and rest not in _MONEY_WORDS:
        return None
    return divide(above_scale, _MONEY_WORDS.get(rest, ONE))
