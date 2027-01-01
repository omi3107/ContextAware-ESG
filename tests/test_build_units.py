"""Ticket 05: units and scales. All data is invented."""

from decimal import Decimal

import pytest
from invented import ABSENT, DEFAULT_VALUES, Filing

MT = {"scope1": "MtCO2e", "scope2": "MtCO2e", "ghg_intensity": "MtCO2ePerINR"}


def old(symbol, text, scope1, scope2=("80", "70"), **kwargs):
    texts = {"scope1": text, "scope2": text}
    values = {"scope1": scope1, "scope2": scope2}
    return Filing(symbol, 2023, "2023-06-30", values=values, unit_texts=texts, **kwargs)


def test_mtco2e_means_tonnes_in_one_company_and_million_tonnes_in_another(build):
    built = build(
        old("SMALL", "Metric tonnes of CO2\nequivalent", ("8593", "8000")),
        Filing("SMALL", 2024, units=MT, values={"scope1": ("7150", "8593")}),
        old("LARGE", "Million tonnes of CO2\nequivalent", ("75.7", "75"), ("5", "5")),
        Filing("LARGE", 2024, units=MT, values={"scope1": ("56", "55"), "scope2": ("7", "6")}),
    )
    small, large = built.version("SMALL_2024", "scope1"), built.version("LARGE_2024", "scope1")
    assert (small.scale, small.standard_value) == (1, 7150)
    assert (large.scale, large.standard_value) == (10**6, 56 * 10**6)
    assert small.printed_unit == large.printed_unit == "MtCO2e"
    assert (small.printed_text, large.printed_text) == ("7150", "56")
    # the XBRL Units Registry defines MtCO2e as million tonnes, so SMALL's label is wrong
    assert built.check("SMALL_2024", "scope1", "unit_label").outcome == "failed"
    assert built.check("LARGE_2024", "scope1", "unit_label").outcome == "passed"


def test_deciding_evidence_and_use_of_a_later_filing_are_logged(build):
    built = build(
        Filing("ACME", 2024, units=MT, values={"scope1": ("7150", "7000")}),
        Filing("ACME", 2025, "2025-05-31", values={"scope1": ("7300", "7150")}),
    )
    entries = [
        e
        for e in built.log()
        if e["event"] == "unit_resolved" and e["subject"] == "ACME_2024:current:scope1"
    ]
    assert len(entries) == 1
    assert "same period" in entries[0]["why"]
    assert entries[0]["data"]["used_later_filing"] is True
    assert any(e.get("filing_id") == "ACME_2025" for e in entries[0]["evidence"])


def test_mtco2e_without_other_evidence_is_unit_check_failed(build):
    built = build(Filing("ALONE", 2024, units=MT))
    for indicator in ("scope1", "scope2", "ghg_intensity"):
        fact = built.version("ALONE_2024", indicator)
        assert (fact.unknown_reason, fact.standard_value, fact.scale) == (
            "UNIT_CHECK_FAILED",
            None,
            None,
        )
        assert fact.printed_value is not None
        assert fact.disclosure_status == "disclosed"


def test_a_matching_intensity_is_not_evidence_for_the_emission_scale(build):
    # 200 / 20,000,000,000 = 0.00000001 fits perfectly, yet it uses the same unclear label
    built = build(Filing("ALONE", 2024, units=MT), Filing("OTHER", 2024))
    assert built.version("ALONE_2024", "scope1").unknown_reason == "UNIT_CHECK_FAILED"


def test_conflicting_evidence_is_unit_check_failed(build):
    # The same period elsewhere says tonnes; the neighbouring year only fits million tonnes.
    built = build(
        old("ACME", "tCO2e", ("50", "50")),
        Filing("ACME", 2024, units=MT, values={"scope1": ("60", "50")}),
        Filing("ACME", 2025, "2025-05-31", values={"scope1": ("61000000", "60000000")}),
    )
    fact = built.version("ACME_2024", "scope1", "previous")
    assert fact.unknown_reason == "UNIT_CHECK_FAILED"
    entry = next(
        e for e in built.log() if e["event"] == "unit_resolved" and e["subject"] == fact.version_id
    )
    assert "disagree" in entry["why"]


def test_words_in_the_other_scope_field_decide_an_unclear_text(build):
    filing = old("ACME", "Metric tonnes of CO2", ("500", "400"))
    filing.unit_texts["scope2"] = "MtCO2e"
    fact = build(filing).version("ACME_2023", "scope2")
    assert (fact.scale, fact.printed_unit) == (1, "MtCO2e")


@pytest.mark.parametrize(
    ("text", "scale"),
    [
        ("tCO2 e", 1),
        ("Tonnes CO2e", 1),
        ("Metric tonnes of CO2 eq.", 1),
        ("Metric tonne of CO2 equivalent", 1),
        ("million tCO2e", 10**6),
        ("Million Metric tonnes\nof CO2 equivalent", 10**6),
        ("Lakh Metric tonnes of CO2", 10**5),
        ("ktCO2e", 1000),
        ("MtCO2e", None),
        ("MT of CO2e", None),
        ("0", None),
        ("bananas", None),
    ],
)
def test_unit_texts(build, text, scale):
    fact = build(old("ACME", text, ("50", "40"))).version("ACME_2023", "scope1")
    assert fact.scale == scale
    assert fact.printed_unit == text


def test_fields_without_a_unit_use_the_next_filing(build):
    built = build(
        Filing(
            "ACME",
            2023,
            "2021-09-30",
            values={
                "energy_total": ("857", "850"),
                "energy_renewable": ("1", "2"),
                "energy_non_renewable": ("856", "848"),
            },
        ),
        Filing(
            "ACME",
            2024,
            values={
                "energy_total": ("560000000", "857000100"),
                "energy_renewable": ("40000", "1000100"),
                "energy_non_renewable": ("559960000", "856000000"),
            },
        ),
    )
    for column in ("current", "previous"):
        fact = built.version("ACME_2023", "energy_total", column)
        assert (fact.scale, fact.printed_unit) == (10**6, "pure")
    assert built.version("ACME_2023", "energy_total").standard_value == 857 * 10**6


def test_fields_without_a_unit_and_without_evidence_fail(build):
    fact = build(Filing("ACME", 2023, "2021-09-30")).version("ACME_2023", "water_withdrawal")
    assert fact.unknown_reason == "UNIT_CHECK_FAILED"


def test_unknown_unit_label_is_not_guessed(build):
    fact = build(Filing("ACME", 2024, units={"waste_total": "Bushel"})).version(
        "ACME_2024", "waste_total"
    )
    assert (fact.unknown_reason, fact.printed_unit) == ("UNIT_CHECK_FAILED", "Bushel")


def test_terajoules_become_gigajoules(build):
    units = {"energy_total": "Terajoule"}
    fact = build(Filing("ACME", 2024, units=units)).version("ACME_2024", "energy_total")
    assert (fact.standard_value, fact.standard_unit, fact.printed_unit) == (
        10**6,
        "GJ",
        "Terajoule",
    )


@pytest.mark.parametrize(("printed", "scale"), [("2100", 10**7), ("21000", 10**6)])
def test_money_scale_is_decided_from_other_years(build, printed, scale):
    money = {"revenue_from_operations": (printed, "20000000000"), "turnover": (printed, ABSENT)}
    built = build(Filing("ACME", 2024), Filing("ACME", 2025, "2025-05-31", values=money))
    fact = built.version("ACME_2025", "revenue_from_operations")
    assert (fact.scale, fact.standard_value) == (scale, 21 * 10**9)
    assert built.check("ACME_2025", "revenue_from_operations", "unit_label").outcome == "failed"
    clean = built.version("ACME_2024", "revenue_from_operations")
    assert clean.scale == 1


def test_small_revenue_with_no_other_year_is_unit_check_failed(build):
    money = {"revenue_from_operations": ("2100", "2000"), "turnover": ("2100", ABSENT)}
    built = build(Filing("ACME", 2024, values=money))
    assert built.version("ACME_2024", "turnover").unknown_reason == "UNIT_CHECK_FAILED"
    assert built.check("ACME_2024", "energy_intensity", "intensity_rebuild").outcome == "not_run"


def test_zero_needs_no_scale(build):
    fact = build(Filing("ACME", 2024, units=MT, values={"scope2": ("0", "0")})).version(
        "ACME_2024", "scope2"
    )
    assert (fact.standard_value, fact.unknown_reason) == (Decimal(0), None)


def test_other_companies_only_raise_a_flag(build):
    filings = [Filing(name, 2024) for name in ("AAA", "BBB", "CCC")]
    odd = Filing("ODD", 2024, values={"scope1": ("120000000000", "120000000000")})
    built = build(*filings, odd, Filing("LOST", 2024, units=MT))
    check = built.check("ODD_2024", "scope1", "peer_size")
    assert check.outcome == "failed"
    assert built.version("ODD_2024", "scope1").standard_value == 120000000000
    assert built.version("LOST_2024", "scope1").unknown_reason == "UNIT_CHECK_FAILED"
    assert built.check("AAA_2024", "scope1", "peer_size").outcome == "passed"


def waste_table(total):
    """Two years of waste without a unit, where one tiny row grows 450 times."""
    rows = {name: ("0", "0") for name in DEFAULT_VALUES if name.startswith("waste_")}
    rows |= {"waste_plastic": ("130", "120"), "waste_radioactive": ("3.6", "0.008")}
    rows["waste_total"] = ("133.6", total)
    later = {name: (now, now) for name, (now, _) in rows.items()}
    return (
        Filing("ACME", 2023, "2021-09-30", values=rows),
        Filing("ACME", 2024, values=later),
    )


def test_rows_that_add_up_take_the_unit_their_total_shows(build):
    built = build(*waste_table("120.008"))
    for name in ("waste_radioactive", "waste_plastic", "waste_total"):
        fact = built.version("ACME_2023", name, "previous")
        assert (fact.unknown_reason, fact.scale) == (None, 1)
    entry = next(
        e
        for e in built.log()
        if e["event"] == "unit_resolved" and e["subject"] == "ACME_2023:previous:waste_radioactive"
    )
    assert "add up" in entry["why"]
    assert "set aside" in entry["why"]


def test_conflicting_rows_that_do_not_add_up_stay_unresolved(build):
    built = build(*waste_table("150"))
    fact = built.version("ACME_2023", "waste_radioactive", "previous")
    assert (fact.unknown_reason, fact.standard_value) == ("UNIT_CHECK_FAILED", None)


def unit_event(built, version_id):
    [entry] = [
        e for e in built.log() if e["event"] == "unit_resolved" and e["subject"] == version_id
    ]
    return entry


def test_a_big_restatement_does_not_withdraw_a_clear_unit(build):
    built = build(
        Filing("ACME", 2024, values={"waste_plastic": ("0.008", "1")}),
        Filing("ACME", 2025, "2025-05-31", values={"waste_plastic": ("3", "3.6")}),
    )
    assert built.version("ACME_2024", "waste_plastic").standard_value == Decimal("0.008")
    [restated] = [r for r in built.store.restatements() if "waste_plastic" in r.fact_key]
    assert (restated.percent, restated.band) == (44900, "5_or_more")


@pytest.mark.parametrize(("first", "reprint"), [("1000", "1"), ("2000", "2"), ("2", "2000")])
def test_a_thousandfold_change_under_one_label_is_a_restatement(build, first, reprint):
    built = build(
        Filing("ACME", 2024, values={"waste_plastic": (first, "1")}),
        Filing("ACME", 2025, "2025-05-31", values={"waste_plastic": ("3", reprint)}),
    )
    assert built.version("ACME_2024", "waste_plastic").standard_value == int(first)
    assert built.version("ACME_2025", "waste_plastic", "previous").standard_value == int(reprint)
    assert [r for r in built.store.restatements() if "waste_plastic" in r.fact_key]


def test_the_same_digits_under_another_clear_unit_are_a_conflict(build):
    built = build(
        Filing("ACME", 2024, values={"energy_total": ("857", "850")}),
        Filing(
            "ACME",
            2025,
            "2025-05-31",
            values={"energy_total": ("860", "857")},
            units={"energy_total": "Terajoule"},
        ),
    )
    assert built.version("ACME_2024", "energy_total").unknown_reason == "UNIT_CHECK_FAILED"


@pytest.mark.parametrize(
    "text",
    ["Tonnes of CO2e (in million)", "Metric tonnes in lakhs", "tCO2e in '000", "tCO2e/ 10^6"],
)
def test_a_scale_word_elsewhere_in_the_text_is_not_ignored(build, text):
    fact = build(old("ACME", text, ("50", "40"))).version("ACME_2023", "scope1")
    assert (fact.scale, fact.unknown_reason) == (None, "UNIT_CHECK_FAILED")


def test_the_other_scope_field_cannot_decide_a_text_with_a_scale_word(build):
    filing = old("ACME", "tCO2e", ("75.7", "70"))
    filing.unit_texts["scope1"] = "Tonnes of CO2e (in million)"
    fact = build(filing).version("ACME_2023", "scope1")
    assert (fact.scale, fact.unknown_reason) == (None, "UNIT_CHECK_FAILED")


def test_a_row_lost_in_the_rounding_of_the_total_is_not_proven(build):
    rows = {name: ("0", "0") for name in DEFAULT_VALUES if name.startswith("waste_")}
    first = rows | {
        "waste_plastic": ("120", "120"),
        "waste_radioactive": ("0.4", "0.4"),
        "waste_total": ("120", "120"),
    }
    second = first | {"waste_radioactive": ("400", "400"), "waste_total": ("520", "520")}
    built = build(
        Filing("ACME", 2023, "2021-09-30", values=first), Filing("ACME", 2024, values=second)
    )
    fact = built.version("ACME_2023", "waste_radioactive")
    assert fact.unknown_reason == "UNIT_CHECK_FAILED"


def test_use_of_a_later_filing_is_logged_only_when_it_decided(build):
    built = build(
        Filing("ACME", 2023, "2021-09-30"),
        Filing("ACME", 2024, values={"energy_total": ("1000", "1000")}),
    )
    # a clear label decides by itself, although a later filing agrees
    assert not unit_event(built, "ACME_2023:current:scope1")["data"]["used_later_filing"]
    # its own parts decide the intensity, but their scale came from the next filing
    entry = unit_event(built, "ACME_2023:current:energy_intensity")
    assert entry["data"]["used_later_filing"]
    tags = {e.get("tag") for e in entry["evidence"]}
    assert {"TotalEnergyConsumption", "Turnover"} <= tags
