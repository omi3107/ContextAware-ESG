# Build tracker

Updated by each build session when it finishes work. Decisions live in [DECISIONS.md](DECISIONS.md).

| Spec | What it delivers | Status | PR | Checked by |
|---|---|---|---|---|
| 1. Filings to Facts | XBRL filings to a checked, traceable Fact store | Done | [PR 1](https://github.com/omi3107/ContextAware-ESG/pull/1) | Main session: 122 tests, ruff, code read, known values compared with raw XBRL |
| 2. Context from PDFs | Coverage, method, baseline and definition, with quotes | Not started | - | - |
| 3. Pairs and annotation | Sampled Pairs, blind sheets, agreement, Gold import | Not started | - | - |
| 4. Gate and evaluation | Verdicts, baseline systems, scoring, findings report | Not started | - | - |

## Not done here
- Real AI model runs, local embedding and reranker runs, and human labelling. The code for them is tested with fakes.

## Notes for the next session

### From Spec 1, for Spec 2
**Commands:** see "How to Run" in the [README](../README.md). A build of the 40 filings takes about 4 seconds.

**Package** (`src/contextaware_esg/`)

| Module | Job |
|---|---|
| `cli`, `build` | Commands; `build()` runs all steps in order |
| `manifest`, `download` | Filing list, fetching, hashes |
| `xbrl`, `facts` | One adapter per format; raw values to Fact versions |
| `unit_text`, `units` | Read written units; decide the scale from evidence |
| `intensity`, `checks` | Rebuild intensities; checks, Corrections, Restatements |
| `store`, `audit`, `summary` | SQLite store and queries; JSONL log; printed table |
| `indicators`, `models`, `numbers`, `settings` | Indicator list, records, exact decimals, limits |

**Reading Facts:** use `FactStore(Path("data/build/facts.sqlite"))`, not SQL.
- `fact(key, view)`, `facts(view, company=, indicator=)`; Views are `as_reported` and `latest_restated`
- `versions(...)`, `checks(version_id)`, `corrections(version_id)`, `restatements()`, `filings()`, `history(key)`
- Fact key: `INFY|scope1|2023-04-01|2024-03-31`. Version ID: `INFY_2024:current:scope1`

**For Spec 2**
- New context fields go in `FactVersion.context_fields[name]` as a `ContextField` (value, Evidence, note). Already there: format version, boundary, period type, metric form, GHG scope, NIC code, denominator tag.
- `verbatim_evidence`, `number_parsed` and `unit_check` are the Extraction confidence inputs.
- New limits go in `Settings`; they are stored and logged with each run.
- Tests: describe a filing with `Filing(...)` in `tests/invented.py`, and build it with the `build` fixture.

**Gotchas**
- `standard_value` can be empty while `printed_value` is there: unit unresolved, or `rounded_away`. Use the resolved scale, never the printed label.
- Views do not apply Corrections. CRISIL 2022 energy reads 1,095.77 in `latest_restated`; the Correction (21,848.42) is beside it.
- `revenue_from_operations` and `turnover` are supporting values, so filter on `supporting` when listing Indicators.
- The boundary is stated once per filing and is used for both columns.
- Six real values have no scale, both years of each: CRISIL 2022 and Tata Steel FY22-23 water intensity, Sun Pharma FY22-23 energy intensity.
- Changing `tests/invented.py` can make the files in `tests/data/invented/` stale; a test tells you.

**Not done:** a full download of all 40 filings. Two were fetched from NSE and matched their hashes.
