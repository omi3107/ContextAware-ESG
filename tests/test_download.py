"""Ticket 02: the download command, with a fake website. All data is invented."""

import json
from urllib.error import URLError

import pytest
from invented import Filing, write_filings

from contextaware_esg.cli import main


class FakeSite:
    def __init__(self, pages):
        self.pages, self.requests, self.waits = pages, [], []

    def open(self, request):
        self.requests.append(request)
        page = self.pages[request.full_url]
        if isinstance(page, Exception):
            raise page
        return page


@pytest.fixture
def site(tmp_path):
    manifest = write_filings(tmp_path, *(Filing(n, 2024) for n in ("AAA", "BBB", "CCC")))
    pages = {
        f"https://invented.example/{p.stem}.xml": p.read_bytes()
        for p in (tmp_path / "filings").iterdir()
    }
    fake = FakeSite(pages)
    fake.folder = tmp_path / "downloaded"

    def run():
        args = ["download", "--manifest", str(manifest), "--filings", str(fake.folder)]
        return main(args, open_url=fake.open, sleep=fake.waits.append)

    fake.run = run
    return fake


def test_downloads_all_then_skips_files_already_there(site, capsys):
    assert site.run() == 0
    assert sorted(p.name for p in site.folder.iterdir()) == [
        "AAA_2024.xml", "BBB_2024.xml", "CCC_2024.xml"]  # fmt: skip
    assert len(site.requests) == 3
    assert site.run() == 0
    assert len(site.requests) == 3
    assert "3 already there" in capsys.readouterr().out


def test_hash_mismatch_is_reported_and_not_saved(site, capsys):
    site.pages["https://invented.example/BBB_2024.xml"] = b"changed"
    assert site.run() == 1
    assert not (site.folder / "BBB_2024.xml").exists()
    assert (site.folder / "CCC_2024.xml").exists()
    assert "BBB_2024" in capsys.readouterr().out


def test_a_damaged_local_file_is_fetched_again(site):
    site.folder.mkdir()
    (site.folder / "AAA_2024.xml").write_bytes(b"damaged")
    assert site.run() == 0
    assert (site.folder / "AAA_2024.xml").read_bytes() != b"damaged"


def test_one_failure_does_not_stop_the_others_and_can_be_retried(site, capsys):
    url = "https://invented.example/AAA_2024.xml"
    good, site.pages[url] = site.pages[url], URLError("offline")
    assert site.run() == 1
    assert "offline" in capsys.readouterr().out
    assert len(list(site.folder.iterdir())) == 2
    site.pages[url] = good
    assert site.run() == 0
    assert len(site.requests) == 4


def test_requests_are_spaced_out_and_carry_no_personal_details(site):
    site.run()
    assert len(site.waits) == 2 and all(w >= 1 for w in site.waits)
    for request in site.requests:
        assert {k.lower() for k in request.headers} <= {"user-agent", "accept"}
        assert "@" not in str(request.headers)


def test_only_https_sources_are_accepted(tmp_path, capsys):
    manifest = write_filings(tmp_path, Filing("AAA", 2024))
    data = json.loads(manifest.read_text())
    data["filings"][0]["source_url"] = "file:///C:/secret.xml"
    manifest.write_text(json.dumps(data))
    args = ["download", "--manifest", str(manifest), "--filings", str(tmp_path / "x")]
    assert main(args, open_url=lambda r: b"") == 2
    assert "https" in capsys.readouterr().err


@pytest.mark.parametrize("bad_id", ["../evil", "a/b", ""])
def test_a_filing_id_cannot_leave_the_folder(tmp_path, bad_id, capsys):
    manifest = write_filings(tmp_path, Filing("AAA", 2024))
    data = json.loads(manifest.read_text())
    data["filings"][0]["id"] = bad_id
    manifest.write_text(json.dumps(data))
    args = ["download", "--manifest", str(manifest), "--filings", str(tmp_path / "x")]
    assert main(args, open_url=lambda r: b"") == 2


def test_make_manifest_from_a_listing(tmp_path):
    write_filings(tmp_path, Filing("AAA", 2024), Filing("CAL", 2023, calendar_year=True))
    base = {"xbrlFile": "https://invented.example/a.xml", "submissionDate": "05-Jul-2024"}
    listing = [
        {**base, "symbol": "AAA", "companyName": "Aaa Limited", "fyFrom": 2023, "fyTo": 2024,
         "revisionDate": "-"},
        {**base, "symbol": "CAL", "companyName": "Cal Limited", "fyFrom": 2023, "fyTo": 2023,
         "revisionDate": "09-Aug-2024"},
    ]  # fmt: skip
    (tmp_path / "list.json").write_text(json.dumps(listing))
    out = tmp_path / "new.json"
    args = ["--listing", str(tmp_path / "list.json"), "--filings", str(tmp_path / "filings")]
    assert main(["make-manifest", *args, "--manifest", str(out)]) == 0
    first, second = json.loads(out.read_text())["filings"]
    assert (first["id"], first["period_start"], first["period_end"]) == (
        "AAA_2024", "2023-04-01", "2024-03-31")  # fmt: skip
    assert (first["submission_date"], first["revision_date"]) == ("2024-07-05", None)
    assert (second["period_start"], second["revision_date"]) == ("2023-01-01", "2024-08-09")
