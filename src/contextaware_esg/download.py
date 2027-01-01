"""Fetch the filings in a manifest and check each against its hash."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path
from urllib.request import Request, urlopen

from contextaware_esg.manifest import Manifest, file_hash

# NSE refuses requests that do not look like a browser. Nothing here identifies a person.
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept": "*/*"}
SECONDS_BETWEEN_REQUESTS = 2.0
TIMEOUT_SECONDS = 60


def open_url(request: Request) -> bytes:
    with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read()


def download(
    manifest: Manifest,
    folder: Path,
    open_url: Callable[[Request], bytes] = open_url,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, str]:
    """Return the filings that failed, with the reason. Files with the right hash are skipped."""
    folder.mkdir(parents=True, exist_ok=True)
    failed: dict[str, str] = {}
    fetched = skipped = 0
    for entry in manifest.filings:
        path = folder / entry.file_name
        if path.exists() and file_hash(path.read_bytes()) == entry.sha256:
            skipped += 1
            continue
        if fetched or failed:
            sleep(SECONDS_BETWEEN_REQUESTS)
        try:
            content = open_url(Request(entry.source_url, headers=HEADERS))
        except Exception as error:  # any failure is reported; the other filings still download
            failed[entry.id] = f"download failed: {error}"
            continue
        if file_hash(content) != entry.sha256:
            failed[entry.id] = "hash mismatch: the file differs from the manifest; not saved"
            continue
        part = path.with_suffix(".part")
        part.write_bytes(content)
        os.replace(part, path)
        fetched += 1
    print(f"{fetched} downloaded, {skipped} already there, {len(failed)} failed")
    for filing_id, reason in failed.items():
        print(f"  {filing_id}: {reason}")
    return failed
