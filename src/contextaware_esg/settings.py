"""Every limit the build uses. Written to the store and the audit log of each run."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from contextaware_esg.numbers import show


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    # Agreed for a rebuilt intensity; also used for a total rebuilt from its parts (a build
    # default, see docs/DECISIONS.md)
    rebuild_tolerance: Decimal = Decimal("0.005")
    restatement_limit_percent: Decimal = Decimal(5)
    # A year-on-year change of more than this many times is flagged
    jump_limit: Decimal = Decimal(2)
    # A scale is "believable" if it brings two values within this many times of each other.
    # Money scales sit only 10 times apart (million, crore), so their limit must stay below
    # the square root of 10 for at most one scale to fit.
    believable_ratio: Decimal = Decimal(10)
    believable_money_ratio: Decimal = Decimal(3)
    # Above this many rupees (about a third of India's GDP) no company turnover is possible
    max_company_rupees: Decimal = Decimal(10) ** 14
    # Flag a value this many times away from the median of the other companies
    peer_limit: Decimal = Decimal(10000)
    min_peers: int = 3

    def as_text(self) -> dict[str, str]:
        return {
            name: show(value) if isinstance(value, Decimal) else str(value) for name, value in self
        }
