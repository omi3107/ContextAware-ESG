"""Tickets 01, 03, 04: reading, contexts, missing values and bad files. All data is invented."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from invented import ABSENT, DEFAULT_VALUES, FORMATS, NIL, OLD_FORMATS, Filing, write_filings

from contextaware_esg.cli import main
from contextaware_esg.indicators import INDICATORS
from contextaware_esg.models import UnknownReason

DATA = Path(__file__).parent / "data" / "invented"


def test_first_fact_keeps_value_unit_period_boundary_and_evidence(build):
    built = build(Filing("ACME", 2024, values={"scope1": ("120.50", "110")}))
    fact = built.version("ACME_2024", "scope1")
    assert fact.fact_key == "ACME|scope1|2023-04-01|2024-03-31"
    assert (fact.printed_text, fact.printed_value) == ("120.50", Decimal("120.50"))
    assert str(fact.printed_value) == "120.50"
    assert fact.printed_unit == "tCO2e"
    assert fact.standard_value == Decimal("120.5")
    assert fact.standard_unit == "tCO2e"
    assert fact.boundary == "standalone"
    assert fact.evidence.tag == "TotalScope1Emissions"
    assert fact.evidence.context == "DCYMain"
    assert fact.evidence.printed_text == "120.50"
    assert len(fact.evidence.filing_sha256) == 64


def test_every_log_entry_says_what_why_and_evidence(build):
    log = build(Filing("ACME", 2024)).log()
    assert log[0]["event"] == "run_started"
    assert log[-1]["event"] == "run_finished"
    assert all(e["what"] and e["why"] and e["evidence"] and e["run_id"] for e in log)
    assert [e["seq"] for e in log] == list(range(1, len(log) + 1))


def test_run_is_recorded_and_earlier_logs_are_kept(build):
    first = build(Filing("ACME", 2024))
    old_log, old_text = first.store.log_path, first.store.log_path.read_text(encoding="utf-8")
    run = first.store.run()
    assert run.run_id and run.code_version and len(run.manifest_sha256) == 64
    assert run.settings["rebuild_tolerance"] == "0.005"
    second = build(Filing("ACME", 2024))
    assert second.store.run().run_id != run.run_id
    assert old_log.read_text(encoding="utf-8") == old_text


def test_building_twice_gives_the_same_facts_and_checks(build):
    filings = [Filing("ACME", 2023, "2023-06-30"), Filing("ACME", 2024)]
    assert build(*filings).store.dump() == build(*filings).store.dump()


@pytest.mark.parametrize("taxonomy", FORMATS)
def test_each_format_is_read_in_both_columns(taxonomy, tmp_path, capsys):
    name = f"INVENTED_{taxonomy}"
    out = tmp_path / "out"
    args = ["--manifest", str(DATA / "manifest.json"), "--filings", str(DATA), "--out", str(out)]
    assert main(["build", *args]) == 1  # the same folder also holds an unknown format
    from contextaware_esg.store import FactStore

    store = FactStore(out / "facts.sqlite")
    filing = next(f for f in store.filings() if f.taxonomy == taxonomy)
    assert filing.id.startswith("INVENTED"), name
    for indicator, (current, previous) in DEFAULT_VALUES.items():
        for column, printed in (("current", current), ("previous", previous)):
            fact = store.version(f"{filing.id}:{column}:{indicator}")
            missing_in_old = indicator == "revenue_from_operations" and taxonomy in OLD_FORMATS
            if printed is ABSENT or missing_in_old:
                assert fact is None
            else:
                assert fact.printed_text == printed


def test_committed_invented_files_match_the_generator():
    for year, taxonomy in enumerate(FORMATS, 2022):
        text = (DATA / f"INVENTED{year}_{year}.xml").read_text(encoding="utf-8")
        assert "INVENTED TEST DATA" in text
        assert text == Filing(f"INVENTED{year}", year, taxonomy).xml()


def test_indicators_and_supporting_values_are_kept_apart(build):
    built = build(Filing("ACME", 2024))
    supporting = {i.id for i in INDICATORS.values() if i.supporting}
    assert supporting == {"turnover", "revenue_from_operations"}
    assert len(INDICATORS) - len(supporting) == 19
    assert built.version("ACME_2024", "turnover").supporting
    assert not built.version("ACME_2024", "scope1").supporting


def test_unknown_format_stops_only_that_filing(build):
    built = build(Filing("ACME", 2024), Filing("NEWCO", 2024, "2031-01-01"))
    assert built.exit_code == 1
    bad = built.store.filing("NEWCO_2024")
    assert bad.status == "failed" and "2031-01-01" in bad.problem
    assert "2031-01-01" in built.printed
    assert built.version("NEWCO_2024", "scope1").unknown_reason == UnknownReason.NOT_FOUND
    assert built.version("ACME_2024", "scope1").standard_value == 120


def test_calendar_year_keeps_real_dates(build):
    fact = build(Filing("CALCO", 2024, calendar_year=True)).version("CALCO_2024", "scope1")
    assert (str(fact.period_start), str(fact.period_end)) == ("2024-01-01", "2024-12-31")
    assert fact.context("period_type").value == "calendar_year"


def test_context_fields_are_stored_with_evidence(build):
    built = build(Filing("ACME", 2024))
    fact = built.version("ACME_2024", "ghg_intensity")
    values = {name: field.value for name, field in fact.context_fields.items()}
    assert values == {
        "format_version": "2024-04-30",
        "period_type": "april_to_march",
        "boundary": "standalone",
        "metric_form": "intensity",
        "ghg_scope": "scope1+scope2",
        "denominator_tag": "RevenueFromOperations",
        "nic_code": "9999",
    }
    assert fact.context("nic_code").evidence.printed_text == "9999"
    assert fact.context("denominator_tag").evidence.printed_text == "20000000000"
    assert built.version("ACME_2024", "scope1").context("ghg_scope").value == "scope1"
    assert built.version("ACME_2024", "scope1").context("metric_form").value == "absolute"


def test_nic_code_is_raw_and_a_tie_is_logged(build):
    built = build(Filing("ACME", 2024, products=(("06201", "0.5"), ("620", "0.5"))))
    assert built.version("ACME_2024", "scope1").context("nic_code").value == "06201"
    entry = next(e for e in built.log() if e["event"] == "context_read" and "NIC" in e["what"])
    assert "tie" in entry["why"].lower() and "620" in entry["why"]


def test_missing_nic_share_or_boundary_is_not_guessed(build):
    built = build(Filing("ACME", 2024, boundary=None, products=(("1", None), ("2", "0.4"))))
    fact = built.version("ACME_2024", "scope1")
    assert fact.context("nic_code").value is None
    assert fact.boundary is None


def test_zero_not_applicable_and_blank_stay_apart(build):
    built = build(
        Filing(
            "ACME",
            2024,
            values={
                "waste_battery": ("0", "1"),
                "waste_plastic": ("Nil", "1"),
                "waste_radioactive": ("Not Applicable", "NA"),
                "waste_construction": ("  ", ""),
                "waste_e_waste": (NIL, NIL),
            },
        )
    )

    def status(indicator):
        fact = built.version("ACME_2024", indicator, "previous")
        return fact.disclosure_status, fact.unknown_reason, fact.standard_value

    assert status("waste_radioactive") == ("not_applicable", "COMPANY_MARKED_NA", None)
    assert status("waste_construction") == ("blank", "NOT_DISCLOSED", None)
    assert status("waste_e_waste") == ("blank", "NOT_DISCLOSED", None)
    for indicator in ("waste_battery", "waste_plastic"):
        fact = built.version("ACME_2024", indicator)
        assert (fact.disclosure_status, fact.standard_value) == ("zero_nil", 0)


@pytest.mark.parametrize("gone", [ABSENT, NIL, ""])
def test_indicator_reported_then_gone_is_dropped(build, gone):
    built = build(
        Filing("ACME", 2024),
        Filing("ACME", 2025, "2025-05-31", values={"scope2": (gone, "80")}),
        Filing("ACME", 2026, "2026-02-28", values={"scope2": (gone, gone)}),
    )
    for year in (2025, 2026):
        assert built.version(f"ACME_{year}", "scope2").disclosure_status == "dropped"
    entry = next(e for e in built.log() if e["event"] == "status_decided")
    assert "ACME_2024" in str(entry["evidence"])


def test_a_later_reprint_does_not_hide_that_a_value_was_dropped(build):
    built = build(
        Filing("ACME", 2023, "2023-06-30"),
        Filing("ACME", 2024, values={"scope2": ("", "70")}),
        Filing("ACME", 2025, "2025-05-31", values={"scope2": ("90", "80")}),
    )
    assert built.version("ACME_2024", "scope2").disclosure_status == "dropped"


def test_never_reported_is_not_called_dropped(build):
    fact = build(Filing("ACME", 2024, values={"scope2": (ABSENT, ABSENT)})).version(
        "ACME_2024", "scope2"
    )
    assert (fact.disclosure_status, fact.unknown_reason) == (None, "NOT_FOUND")


def test_a_failed_filing_does_not_make_indicators_dropped(build):
    built = build(Filing("ACME", 2024), Filing("ACME", 2025, "2031-01-01"))
    assert built.version("ACME_2025", "scope1").disclosure_status is None


@pytest.mark.parametrize("text", ["12..5", "about 100", "1,234", "NaN", "Infinity", "-"])
def test_unreadable_value_is_parse_failed_and_the_rest_is_kept(build, text):
    built = build(Filing("ACME", 2024, values={"scope1": (text, "110")}))
    fact = built.version("ACME_2024", "scope1")
    assert (fact.unknown_reason, fact.printed_text) == ("PARSE_FAILED", text)
    assert fact.printed_value is None and fact.standard_value is None
    assert built.version("ACME_2024", "scope2").standard_value == 80


def test_two_different_values_for_one_field_are_not_chosen_between(build):
    extra = '<in-capmkt:TotalScope1Emissions contextRef="DCYMain" unitRef="tCO2e">999</in-capmkt:TotalScope1Emissions>'  # noqa: E501
    fact = build(Filing("ACME", 2024, extra=extra)).version("ACME_2024", "scope1")
    assert (fact.unknown_reason, fact.standard_value) == ("SOURCES_CONFLICT", None)
    assert "120" in fact.printed_text and "999" in fact.printed_text


def test_damaged_changed_and_missing_files_do_not_stop_the_build(build):
    def spoil(folder):
        (folder / "CHANGED_2024.xml").write_bytes(b"<other/>")
        (folder / "GONE_2024.xml").unlink()

    built = build(Filing("ACME", 2024), Filing("CHANGED", 2024), Filing("GONE", 2024), before=spoil)
    assert built.exit_code == 1
    assert "hash" in built.store.filing("CHANGED_2024").problem
    assert "not in the folder" in built.store.filing("GONE_2024").problem
    assert built.version("CHANGED_2024", "scope1").unknown_reason == "NOT_FOUND"
    assert built.version("ACME_2024", "scope1").standard_value == 120


def test_a_damaged_file_with_the_listed_hash_is_parse_failed(tmp_path, capsys):
    import hashlib

    from contextaware_esg.store import FactStore

    manifest = write_filings(tmp_path, Filing("ACME", 2024), Filing("BROKEN", 2024))
    path = tmp_path / "filings" / "BROKEN_2024.xml"
    path.write_bytes(path.read_bytes()[:900])
    data = json.loads(manifest.read_text())
    data["filings"][1]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(data))
    out = tmp_path / "o"
    args = ["--manifest", str(manifest), "--filings", str(path.parent), "--out", str(out)]
    assert main(["build", *args]) == 1
    store = FactStore(tmp_path / "o" / "facts.sqlite")
    assert "damaged" in store.filing("BROKEN_2024").problem
    assert store.version("BROKEN_2024:current:scope1").unknown_reason == "PARSE_FAILED"
    assert store.version("ACME_2024:current:scope1").standard_value == 120


def test_a_filing_for_another_period_than_listed_is_not_used(tmp_path, capsys):
    from contextaware_esg.store import FactStore

    manifest = write_filings(tmp_path, Filing("ACME", 2024))
    data = json.loads(manifest.read_text())
    data["filings"][0]["period_end"] = "2025-03-31"
    data["filings"][0]["period_start"] = "2024-04-01"
    manifest.write_text(json.dumps(data))
    args = ["--manifest", str(manifest), "--filings", str(tmp_path / "filings")]
    assert main(["build", *args, "--out", str(tmp_path / "o")]) == 1
    store = FactStore(tmp_path / "o" / "facts.sqlite")
    assert "period" in store.filing("ACME_2024").problem
    fact = store.version("ACME_2024:current:scope1")
    assert fact.unknown_reason == "ROW_OR_YEAR_MISMATCH"


def test_every_indicator_ends_with_a_value_status_or_reason(build):
    built = build(
        Filing("ACME", 2024, values={"scope1": (ABSENT, "x"), "water_intensity": ("NA", "")}),
        Filing("NEWCO", 2024, "2031-01-01"),
    )
    for filing in built.store.filings():
        for indicator in (i for i in INDICATORS.values() if not i.supporting):
            fact = built.store.version(f"{filing.id}:current:{indicator.id}")
            assert fact.standard_value is not None or fact.disclosure_status or fact.unknown_reason


def test_summary_shows_coverage_by_company_and_year(build):
    built = build(Filing("ACME", 2024, values={"scope1": (ABSENT, "110")}), Filing("BETA", 2023))
    row = next(line for line in built.printed.splitlines() if line.startswith("ACME"))
    assert "2024" in row and "18/19" in row
    assert (built.out / "summary.txt").read_text(encoding="utf-8").strip() in built.printed
