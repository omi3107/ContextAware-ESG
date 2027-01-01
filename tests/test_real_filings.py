"""Local check on the 40 real filings. They are git-ignored, so it is skipped without them.

Nothing here feeds the build: these are known cases the build has to come out with by itself.
"""

from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest

from contextaware_esg.build import build
from contextaware_esg.indicators import INDICATORS
from contextaware_esg.manifest import load_manifest
from contextaware_esg.settings import Settings

ROOT = Path(__file__).parents[1]
MANIFEST = ROOT / "manifest" / "pilot.json"
FILINGS = ROOT / "data" / "filings" / "xbrl"


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    entries = load_manifest(MANIFEST)[0].filings
    missing = [e.id for e in entries if not (FILINGS / e.file_name).is_file()]
    if missing:
        pytest.skip(f"{len(missing)} of {len(entries)} real filings are missing; run download")
    return build(MANIFEST, FILINGS, tmp_path_factory.mktemp("real"), Settings())


@pytest.fixture(scope="module")
def versions(store):
    return {v.version_id: v for v in store.versions()}


@pytest.fixture(scope="module")
def checks(store):
    return {(c.version_id, c.name): c for c in store.checks()}


@pytest.fixture(scope="module")
def restated(store):
    return {r.version_id: r for r in store.restatements()}


def test_all_40_are_read_and_no_indicator_is_lost(store, versions):
    filings = store.filings()
    assert Counter(f.status for f in filings) == {"read": 40}
    assert len({f.company for f in filings}) == 10
    for filing in filings:
        for name, indicator in INDICATORS.items():
            fact = versions.get(f"{filing.id}:current:{name}")
            if not indicator.supporting:
                assert fact and (fact.disclosure_status or fact.unknown_reason)


def test_unresolved_units(versions):
    unresolved = {
        (v.filing_id, v.indicator)
        for v in versions.values()
        if v.unknown_reason == "UNIT_CHECK_FAILED"
    }
    assert unresolved == {
        ("CRISIL_2022", "water_intensity"),
        ("SUNPHARMA_2023", "energy_intensity"),
        ("TATASTEEL_2023", "water_intensity"),
    }


def test_every_filing_with_an_unclear_emission_unit_is_resolved(versions):
    found = {}
    for version in versions.values():
        if version.printed_unit == "MtCO2e" and version.printed_value:
            found.setdefault(version.filing_id, set()).add(version.scale)
    by_label = {name for name in found if int(name[-4:]) > 2023}
    assert len(by_label) == 14
    assert set(found) - by_label == {"CRISIL_2023"}  # it writes MtCO2e in the unit text field
    million = {name for name, scales in found.items() if scales == {Decimal(10**6)}}
    assert million == {"TATASTEEL_2024", "TATASTEEL_2025", "TATASTEEL_2026", "NTPC_2024"}
    assert all(scales == {1} for name, scales in found.items() if name not in million)


def test_known_changes_to_past_values(restated, versions):
    maruti = restated["MARUTI_2026:previous:scope1"]
    assert (maruti.earlier_value, maruti.value, round(maruti.percent, 1)) == (
        225537,
        250608,
        Decimal("11.1"),
    )
    tata = restated["TATASTEEL_2025:previous:scope1"]
    assert (tata.earlier_value, tata.value, tata.band) == (56 * 10**6, 59 * 10**6, "5_or_more")
    for name in ("TATASTEEL_2024", "NTPC_2025"):
        switch = restated[f"{name}:previous:scope1"]
        assert (switch.earlier_boundary, switch.boundary) == ("consolidated", "standalone")
    sun = restated["SUNPHARMA_2024:previous:scope1"]
    assert (sun.earlier_value, sun.value) == (41174, 122306)
    assert versions["TATASTEEL_2023:current:energy_total"].scale == 10**6
    hindalco = restated["HINDALCO_2024:previous:scope1"]
    assert (hindalco.earlier_value, hindalco.value) == (26860000, 24830000)


def test_wrong_crisil_total_is_not_a_restatement(store, checks, restated):
    wrong = "CRISIL_2023:previous:energy_total"
    assert checks[wrong, "totals"].outcome == "failed"
    assert checks[wrong, "restatement"].outcome == "not_run"
    assert wrong not in restated
    (correction,) = store.corrections()
    assert (correction.version_id, correction.original_value, correction.corrected_value) == (
        wrong,
        Decimal("1095.77"),
        Decimal("21848.42"),
    )
    failed = [key for key, c in checks.items() if key[1] == "totals" and c.outcome == "failed"]
    assert failed == [(wrong, "totals")]


def test_calendar_years_are_kept(versions):
    for name, version in versions.items():
        first_month = version.period_start.month
        assert first_month == (1 if name.startswith("CRISIL") else 4)


def test_six_filings_with_crore_revenue(versions):
    crore = {
        v.filing_id
        for v in versions.values()
        if v.indicator == "revenue_from_operations" and v.scale == 10**7
    }
    assert crore == {
        "HINDUNILVR_2024",
        "HINDUNILVR_2025",
        "HINDUNILVR_2026",
        "MARUTI_2024",
        "ULTRACEMCO_2024",
        "ULTRACEMCO_2025",
    }


def test_energy_intensity_matches_wherever_revenue_from_operations_is_filed(versions, checks):
    with_revenue = {
        v.filing_id
        for v in versions.values()
        if v.indicator == "revenue_from_operations" and v.printed_value is not None
    }
    assert len(with_revenue) == 28
    for name in with_revenue:
        check = checks[f"{name}:current:energy_intensity", "intensity_rebuild"]
        assert (check.outcome, check.data["denominator_tag"]) == (
            "passed",
            "RevenueFromOperations",
        )


def test_building_again_gives_the_same_facts_and_checks(store, tmp_path):
    assert build(MANIFEST, FILINGS, tmp_path, Settings()).dump() == store.dump()
