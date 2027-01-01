"""Command line: make-manifest, download, build, facts, history."""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from urllib.request import Request

from pydantic import ValidationError

from contextaware_esg import download as downloader
from contextaware_esg.build import build
from contextaware_esg.manifest import load_manifest, manifest_from_listing
from contextaware_esg.numbers import parse_number, show
from contextaware_esg.settings import Settings
from contextaware_esg.store import FactStore, UnknownFact

MANIFEST = Path("manifest/pilot.json")
FILINGS = Path("data/filings/xbrl")
OUT = Path("data/build")


def main(
    argv: list[str] | None = None,
    open_url: Callable[[Request], bytes] = downloader.open_url,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Exit code: 0 done, 1 done but a filing failed, 2 could not run."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # the rupee sign breaks the Windows default
    args = _parser().parse_args(argv)
    try:
        return _run(args, open_url, sleep)
    except (FileNotFoundError, ValidationError) as error:
        print(f"error: {error}", file=sys.stderr)
    except UnknownFact as error:
        print(f"error: no Fact with key {error}", file=sys.stderr)
    return 2


def _run(
    args: argparse.Namespace,
    open_url: Callable[[Request], bytes],
    sleep: Callable[[float], None],
) -> int:
    if args.command == "make-manifest":
        manifest = manifest_from_listing(args.listing, args.filings)
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        text = manifest.model_dump_json(indent=2) + "\n"
        args.manifest.write_text(text, encoding="utf-8", newline="\n")
        print(f"{len(manifest.filings)} filings listed in {args.manifest}")
        return 0
    if args.command == "download":
        manifest, _ = load_manifest(args.manifest)
        return 1 if downloader.download(manifest, args.filings, open_url, sleep) else 0
    if args.command == "build":
        store = build(args.manifest, args.filings, args.out, Settings(jump_limit=args.jump_limit))
        print((args.out / "summary.txt").read_text(encoding="utf-8"))
        print(f"Fact store: {store.path}\nAudit log: {store.log_path}")
        return 1 if any(f.status == "failed" for f in store.filings()) else 0
    store = FactStore(args.store)
    if args.command == "history":
        for entry in store.history(args.key):
            print(f"{entry['seq']:>6} {entry['event']} [{entry['subject']}]")
            print(f"       what: {entry['what']}\n       why:  {entry['why']}")
            for item in entry["evidence"]:
                print("       evidence: " + ", ".join(f"{k}={v}" for k, v in item.items()))
        return 0
    corrections = {c.version_id: c for c in store.corrections()}
    for fact in store.facts(args.view, company=args.company, indicator=args.indicator):
        value = show(fact.standard_value)
        detail = value if value is not None else fact.unknown_reason or "rounded away to zero"
        correction = corrections.get(fact.version_id)
        beside = (
            f"  Correction: {show(correction.corrected_value)} {correction.unit}"
            if correction
            else ""
        )
        print(
            f"{fact.fact_key}  {detail} {fact.standard_unit}  "
            f"[{fact.filing_id}: {fact.printed_text!r} {fact.printed_unit!r}, {fact.boundary}]"
            f"{beside}"
        )
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="contextaware-esg", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name: str, help_text: str, *, inputs: bool) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help_text)
        if inputs:
            sub.add_argument("--manifest", type=Path, default=MANIFEST)
            sub.add_argument("--filings", type=Path, default=FILINGS)
        else:
            sub.add_argument("--store", type=Path, default=OUT / "facts.sqlite")
        return sub

    sub = command("make-manifest", "list local filings with NSE's details and hashes", inputs=True)
    sub.add_argument("--listing", type=Path, default=Path("data/reference/nse_list.json"))
    command("download", "fetch the filings in the manifest and check their hashes", inputs=True)
    sub = command("build", "turn the filings into a Fact store, audit log and summary", inputs=True)
    sub.add_argument("--out", type=Path, default=OUT)
    sub.add_argument(
        "--jump-limit",
        type=_limit,
        default=Settings().jump_limit,
        help="flag a yearly change of more than this many times (default: %(default)s)",
    )
    sub = command("facts", "list Facts in one View", inputs=False)
    sub.add_argument("--view", choices=("as_reported", "latest_restated"), default="as_reported")
    sub.add_argument("--company")
    sub.add_argument("--indicator")
    sub = command("history", "every logged event behind one Fact", inputs=False)
    sub.add_argument("key", help='"company|indicator|start|end", as printed by the facts command')
    return parser


def _limit(text: str) -> Decimal:
    number = parse_number(text)
    if number is None or number < 1:
        raise argparse.ArgumentTypeError("must be a number of at least 1")
    return number


if __name__ == "__main__":
    sys.exit(main())
