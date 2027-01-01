"""The manifest: which filings the work rests on, where they came from, and their hashes."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from pathlib import Path

from pydantic import BaseModel, Field, field_validator, model_validator


class ManifestEntry(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9&-]+_\d{4}$")  # <SYMBOL>_<year the period ends>
    company: str
    company_name: str
    period_start: date
    period_end: date
    source_url: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    submission_date: date
    revision_date: date | None

    @property
    def file_name(self) -> str:
        return f"{self.id}.xml"

    @field_validator("source_url")
    @classmethod
    def _https_only(cls, url: str) -> str:
        if not url.startswith("https://"):
            raise ValueError("source_url must start with https://")
        return url


class Manifest(BaseModel):
    filings: list[ManifestEntry]

    @model_validator(mode="after")
    def _one_filing_per_company_and_period(self) -> Manifest:
        for key in (lambda f: f.id, lambda f: (f.company, f.period_end)):
            keys = [key(filing) for filing in self.filings]
            if len(set(keys)) != len(keys):
                raise ValueError("two manifest entries for the same company and period")
        return self


def file_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def load_manifest(path: Path) -> tuple[Manifest, str]:
    """The manifest and the hash of its content (line endings do not matter)."""
    content = path.read_bytes().replace(b"\r\n", b"\n")
    return Manifest.model_validate_json(content), file_hash(content)


def manifest_from_listing(listing_path: Path, folder: Path) -> Manifest:
    """Build a manifest from NSE's listing and the filings already in `folder`."""
    entries = []
    for item in json.loads(listing_path.read_text(encoding="utf-8")):
        start_year, end_year = item["fyFrom"], item["fyTo"]
        # NSE lists a calendar-year company with the same year twice
        calendar = start_year == end_year
        entry_id = f"{item['symbol']}_{end_year}"
        entries.append(
            ManifestEntry(
                id=entry_id,
                company=item["symbol"],
                company_name=item["companyName"],
                period_start=date(start_year, 1, 1) if calendar else date(start_year, 4, 1),
                period_end=date(end_year, 12, 31) if calendar else date(end_year, 3, 31),
                source_url=item["xbrlFile"],
                sha256=file_hash((folder / f"{entry_id}.xml").read_bytes()),
                submission_date=_listing_date(item["submissionDate"]),
                revision_date=_listing_date(item["revisionDate"]),
            )
        )
    return Manifest(filings=sorted(entries, key=lambda e: (e.company, e.period_end)))


def _listing_date(text: str) -> date | None:
    return None if text == "-" else datetime.strptime(text, "%d-%b-%Y").date()
