"""Tickets 06, 07 and the history query of 08. All data is invented."""

from decimal import Decimal

import pytest
from invented import ABSENT, Filing

from contextaware_esg.cli import main

CRORE = {
    "revenue_from_operations": ("2000", "1800"),
    "energy_intensity": ("0.5", "0.5"),
    "water_intensity": ("2", "2"),
    "ghg_intensity": ("0.1", "0.1"),
}


def test_totals_pass_and_fail(build):
    built = build(Filing("ACME", 2024, values={"energy_total": ("1500", "900")}))
    failed = built.check("ACME_2024", "energy_total", "totals")
    assert failed.outcome == "failed"
    assert (failed.data["total"], failed.data["sum_of_parts"]) == ("1500", "1000")
    assert built.check("ACME_2024", "energy_total", "totals", "previous").outcome == "passed"
    assert built.check("ACME_2024", "waste_total", "totals").outcome == "passed"
    assert built.version("ACME_2024", "energy_total").standard_value == 1500
    assert built.store.corrections() == []


def test_totals_with_a_missing_part_are_not_run(build):
    built = build(Filing("ACME", 2024, values={"waste_battery": (ABSENT, "1")}))
    check = built.check("ACME_2024", "waste_total", "totals")
    assert check.outcome == "not_run" and "waste_battery" in check.reason


@pytest.mark.parametrize("wrong", ["400", "2"])
def test_correction_needs_a_second_source_that_agrees_with_the_parts(build, wrong, capsys):
    built = build(
        Filing("ACME", 2024),
        Filing("ACME", 2025, "2025-05-31", values={
            "energy_renewable": ("500", "400"),
            "energy_non_renewable": ("600", "600"),
            "energy_total": ("1100", wrong),
        }),
    )  # fmt: skip
    [correction] = built.store.corrections()
    assert correction.version_id == "ACME_2025:previous:energy_total"
    assert (correction.original_value, correction.corrected_value) == (int(wrong), 1000)
    assert {e.filing_id for e in correction.evidence} == {"ACME_2024", "ACME_2025"}
    assert built.version("ACME_2025", "energy_total", "previous").standard_value == int(wrong)
    check = built.check("ACME_2025", "energy_total", "restatement", "previous")
    assert check.outcome == "not_run" and "parts" in check.reason
    assert not [r for r in built.store.restatements() if "energy_total" in r.fact_key]
    # a View keeps the printed value, and the facts command shows the Correction beside it
    assert built.store.corrections(correction.version_id) == [correction]
    args = ["facts", "--store", str(built.store.path), "--indicator", "energy_total"]
    main([*args, "--view", "latest_restated"])
    assert "Correction: 1000 GJ" in capsys.readouterr().out


def test_intensity_rebuild_passes_and_fails(build):
    built = build(Filing("ACME", 2024, values={"water_intensity": ("0.0000003000", "0.0000002")}))
    assert built.check("ACME_2024", "energy_intensity", "intensity_rebuild").outcome == "passed"
    failed = built.check("ACME_2024", "water_intensity", "intensity_rebuild")
    assert failed.outcome == "failed"
    assert failed.data["denominator_tag"] == "RevenueFromOperations"


@pytest.mark.parametrize(
    ("printed", "outcome"), [("0.00000005024", "passed"), ("0.00000005026", "failed")]
)
def test_rebuilt_intensity_may_differ_by_half_a_percent(build, printed, outcome):
    built = build(Filing("ACME", 2024, values={"energy_intensity": (printed, "0.00000005")}))
    assert built.check("ACME_2024", "energy_intensity", "intensity_rebuild").outcome == outcome


def test_turnover_is_used_only_without_revenue_from_operations(build):
    built = build(Filing("ACME", 2024, values={"revenue_from_operations": (ABSENT, ABSENT)}))
    check = built.check("ACME_2024", "energy_intensity", "intensity_rebuild")
    assert (check.outcome, check.data["denominator_tag"]) == ("passed", "Turnover")
    before = built.check("ACME_2024", "energy_intensity", "intensity_rebuild", "previous")
    assert before.outcome == "not_run"


def test_zero_intensity_with_real_parts_is_rounded_away(build):
    built = build(Filing("ACME", 2024, values={"ghg_intensity": ("0", "0.00000001")}))
    fact = built.version("ACME_2024", "ghg_intensity")
    assert built.check("ACME_2024", "ghg_intensity", "rounded_away").outcome == "failed"
    assert (fact.printed_text, fact.standard_value, fact.disclosure_status) == (
        "0",
        None,
        "disclosed",
    )
    assert fact.rounded_away


def test_true_zero_intensity_is_not_rounded_away(build):
    values = {"scope1": ("0", "0"), "scope2": ("0", "0"), "ghg_intensity": ("0", "0")}
    built = build(Filing("ACME", 2024, values=values))
    fact = built.version("ACME_2024", "ghg_intensity")
    assert (fact.disclosure_status, fact.standard_value) == ("zero_nil", 0)
    assert not fact.rounded_away


def test_per_rupee_intensity_that_is_really_per_crore(build):
    built = build(Filing("ACME", 2024, values=CRORE))
    fact = built.version("ACME_2024", "energy_intensity")
    assert fact.scale == Decimal("1E-7")
    assert fact.standard_value == Decimal("5E-8")
    assert "crore" in fact.resolved_unit
    assert fact.printed_unit == "GigajoulePerINR"
    assert built.check("ACME_2024", "energy_intensity", "unit_label").outcome == "failed"


def test_yearly_jump_is_only_flagged_and_the_limit_is_a_setting(build):
    filing = Filing("ACME", 2024, values={"scope1": ("400", "110")})
    built = build(filing)
    assert built.check("ACME_2024", "scope1", "yearly_jump").outcome == "failed"
    assert built.version("ACME_2024", "scope1").standard_value == 400
    built = build(filing, args=["--jump-limit", "5"])
    check = built.check("ACME_2024", "scope1", "yearly_jump")
    assert (check.outcome, check.data["limit"]) == ("passed", "5")
    assert built.log()[0]["data"]["settings"]["jump_limit"] == "5"


def test_no_check_claims_a_value_is_correct(build):
    built = build(Filing("ACME", 2024), Filing("ACME", 2025, "2025-05-31"))
    assert {c.outcome for c in built.store.checks()} <= {"passed", "failed", "not_run"}
    assert "correct" not in built.printed.lower().replace("correction", "")


def two_years(current: str, reprinted: str, **later):
    return (
        Filing("ACME", 2024, values={"scope1": (current, "110")}),
        Filing("ACME", 2025, "2025-05-31", values={"scope1": ("130", reprinted)}, **later),
    )


@pytest.mark.parametrize(
    ("current", "reprinted", "percent", "band"),
    [
        ("120", "123", "2.5", "below_5"),
        ("120", "126", "5", "5_or_more"),
        ("120", "90", "-25", "5_or_more"),
    ],
)
def test_restatement_size_and_band(build, current, reprinted, percent, band):
    built = build(*two_years(current, reprinted))
    [restatement] = [r for r in built.store.restatements() if "scope1" in r.fact_key]
    assert (restatement.percent, restatement.band) == (Decimal(percent), band)
    assert restatement.earlier_version_id == "ACME_2024:current:scope1"
    assert built.check("ACME_2025", "scope1", "restatement", "previous").outcome == "failed"


@pytest.mark.parametrize(("current", "reprinted"), [("120.4", "120"), ("120", "119.5")])
def test_rounding_difference_is_not_a_restatement(build, current, reprinted):
    built = build(*two_years(current, reprinted))
    assert built.check("ACME_2025", "scope1", "restatement", "previous").outcome == "passed"
    assert not [r for r in built.store.restatements() if "scope1" in r.fact_key]


def test_scale_change_and_restatement_are_reported_separately(build):
    built = build(
        Filing("ACME", 2023, "2021-09-30", values={"scope1": ("26.86", "26.55")},
               unit_texts={"scope1": "million tCO2e"}),
        Filing("ACME", 2024, values={"scope1": ("25280000", "24830000")}),
    )  # fmt: skip
    scale = built.check("ACME_2024", "scope1", "scale_change", "previous")
    assert (scale.outcome, scale.data["earlier_scale"], scale.data["scale"]) == (
        "failed",
        "1000000",
        "1",
    )
    [restatement] = [r for r in built.store.restatements() if "scope1" in r.fact_key]
    assert restatement.percent.quantize(Decimal("0.01")) == Decimal("-7.56")


def test_unresolved_units_give_no_restatement(build):
    units = {"scope1": "MtCO2e"}
    built = build(
        Filing("ACME", 2024, units=units, values={"scope1": ("120", "110")}),
        Filing("ACME", 2025, "2025-05-31", units=units, values={"scope1": ("130", "200")}),
    )
    check = built.check("ACME_2025", "scope1", "restatement", "previous")
    assert check.outcome == "not_run" and "unit" in check.reason


def test_boundary_change_is_shown_next_to_the_difference(build):
    built = build(*two_years("120", "60", boundary="Consolidated basis"))
    [restatement] = [r for r in built.store.restatements() if "scope1" in r.fact_key]
    assert (restatement.earlier_boundary, restatement.boundary) == ("standalone", "consolidated")
    assert restatement.boundary_changed


def test_no_earlier_filing_is_not_checked(build):
    check = build(Filing("ACME", 2024)).check("ACME_2024", "scope1", "restatement", "previous")
    assert check.outcome == "not_run" and "no filing" in check.reason


def test_views_never_mix_filings(build):
    store = build(*two_years("120", "126")).store
    key = "ACME|scope1|2023-04-01|2024-03-31"
    assert store.fact(key, "as_reported").printed_text == "120"
    assert store.fact(key, "latest_restated").printed_text == "126"
    first = "ACME|scope1|2022-04-01|2023-03-31"
    assert store.fact(first, "as_reported") is None  # only a later filing prints it
    assert store.fact(first, "latest_restated").printed_text == "110"
    assert all(f.column == "current" for f in store.facts("as_reported"))


def test_latest_view_skips_a_later_blank(build):
    store = build(*two_years("120", "")).store
    key = "ACME|scope1|2023-04-01|2024-03-31"
    assert store.fact(key, "latest_restated").printed_text == "120"


def test_history_returns_every_event_of_one_fact_in_order(build, capsys):
    built = build(*two_years("120", "126"))
    key = "ACME|scope1|2023-04-01|2024-03-31"
    history = built.store.history(key)
    assert [e["seq"] for e in history] == sorted(e["seq"] for e in history)
    events = [e["event"] for e in history]
    for name in ("filing_checked", "filing_opened", "value_read", "unit_resolved", "check",
                 "restatement", "stored"):  # fmt: skip
        assert name in events
    assert events.index("filing_checked") < events.index("value_read") < events.index("stored")
    assert not [e for e in history if e["subject"].endswith("scope2")]
    main(["history", "--store", str(built.out / "facts.sqlite"), key])
    printed = capsys.readouterr().out
    assert "value_read" in printed and "126" in printed


def test_history_of_an_unknown_fact_is_an_error(build, capsys):
    built = build(Filing("ACME", 2024))
    assert main(["history", "--store", str(built.out / "facts.sqlite"), "NOPE|x|y|z"]) == 2


def test_summary_lists_problems(build):
    printed = build(*two_years("120", "126")).printed
    assert "ACME" in printed and "restated +5%" in printed
