# BRSR-Comp: design decisions

Recorded 2026-11-26. Source: team response to the system design review.
Status: **Agreed** = team decided. **Proposed** = suggested fix, not yet agreed. **Open** = needs discussion.

## Dataset
| Item | Status | Decision |
|---|---|---|
| Annotators | Agreed | 2 people |
| Source | Agreed | NSE XBRL first; use the PDF when a value is missing or doubtful |
| Pilot | Agreed | 10 firms, FY22-23 to FY25-26, expand where filings exist |
| Downloads | Agreed | Subagent may download BRSR files from NSE/BSE |
| Annotators are authors | Agreed | Yes, both are authors (state in Limitations) |
| Tie-breaker | Agreed | Faculty advisor |
| Repository | Agreed | https://github.com/omi3107/ContextAware-ESG |
| Pilot firms | Agreed | Tata Steel, Hindalco, UltraTech Cement, Reliance, NTPC, Maruti Suzuki, Sun Pharma, Hindustan Unilever, Infosys, CRISIL (check FY22-23 to FY25-26 filings exist) |
| B4 in pilot | Agreed | Skip until the dataset grows |
| CDP data | Deferred | Skip in pilot; revisit when the dataset grows |
| Dataset size | Agreed | About 3,000 pairs; at least 400 per verdict; at least 100 per delta class in training, rare classes merged for B4 only; test set at least 100 per verdict |
| Context fields on the test set | Agreed | Humans fill them without seeing an AI draft |
| Error discovery | Agreed | Script checks everything, plus a blind human pass on a random sample |

## Critical
| ID | Status | Decision |
|---|---|---|
| C-1 | Agreed | Human-only blind labels; random, hard and contrast sets reported separately |
| C-2 | Agreed | Oracle track and end-to-end track, equal inputs |
| C-3 | Agreed | One schema. Logical order (sets delta = first failing): concept, definition, metric form, GHG scope, coverage, boundary, method, baseline, period, denominator, unit. Run order (efficiency, industry-style): deterministic rule checks first, all logged; definition check (retrieval + LLM + code-verified quote) runs last and only when rules don't decide. Delta always follows the logical order |
| C-4 | Agreed | Period split into type and instance. Two separate, labelled views: as-reported (no later filings) and latest-restated |

## Major
| ID | Status | Decision |
|---|---|---|
| M-1 | Agreed | Expected disclosure becomes a separate small task with its own labels and metric. Labels: disclosed, zero/nil, not applicable, blank, dropped, redefined ("never disclosed" = history note on blank) |
| M-2 | Agreed | Fixed value lists for context fields |
| M-3 | Agreed | High confidence needs verbatim evidence, parsed number, unit check. Every "unknown" carries a reason. Threshold tuned on dev and reported. Renamed from kappa to "extraction confidence c" (avoids clash with Cohen's kappa) |
| M-3 add-on | Agreed | Add a row/column/year match check and use a graded score, so there is something to tune |
| M-4 | Agreed | More years; previous-year column check |
| M-5 | Agreed | Coverage field |
| M-6 | Agreed | Hybrid: fixed definition list for same BRSR field and format version; otherwise retrieval + LLM with a code-verified quote; no valid quote means unknown with reason |
| M-6 sources | Agreed | Pilot uses only BRSR (SEBI) and GHG Protocol. GRI, ISSB, ESRS are future work |
| M-6 retrieval | Agreed | Structure-aware chunks with metadata; known-location lookup first, then hybrid BM25 + embeddings scoped to company and year; reranker; neighbour and footnote expansion; LLM returns value + chunk ID + exact quote; code verifies; full log. Same retriever for B2, B3, B6. Retrieval scored by Recall@k and MRR; answers by citation precision and faithfulness scores |
| M-6 models | Agreed | Local Qwen3-Embedding-0.6B + BM25 + Qwen3-Reranker-0.6B (fallback: bge-m3 + bge-reranker-v2-m3); all versions pinned |
| LLMs | Superseded | See grilling round 2 for models, temperature and run rules |
| LLM selection | Agreed | Pick primary on dev set only. Report all 3 separately on test. Fallback only on outage/error; log which model answered each item |
| M-7 | Agreed | Separate "sector-sensitive" flag next to the verdict, set by rules from BRSR NIC codes, with evidence |
| M-8 | Agreed | Size-plausibility and cross-document checks. Keep the original value, correct only on clear evidence, prefer official corrections, never guess, keep an audit trail, explain every correction or unknown |
| M-9 | Agreed | Explainability and Audit Trail Layer across all components; keep rho; component metrics |
| M-9 limit | Agreed | Normal run: checkpoints report "checks passed/failed" with evidence, never "correct". Evaluation: score each component against gold, then swap in gold outputs one component at a time to find which one caused a wrong verdict |

## Minor
| # | Status | Decision |
|---|---|---|
| 1 | Agreed | C5 is not a module (absorbed by the audit layer) |
| 2 | Agreed | Keep target tracking and commitment-disclosure gaps |
| 2 add-on | Agreed | Evaluate them inside the M-1 task |
| 3 | Agreed | Keep 5%; justify per metric; define its use |
| 3 add-on | Agreed | 5% cited (SBTi) for GHG base-year recalculation only. Energy, water, waste: our own stated convention, tested at 1/2/5/10%. Pair mixing original and restated values with change >=5% -> not comparable (reason + both values); below 5% -> comparable with a "restated x%" flag. Paper cites GRI 2-4 and ESRS 1 (require disclosure, set no %) and notes SEBI BRSR sets none; GHG Protocol revision may adopt 5% (draft only) |
| 4 | Agreed | Add scope summing and PPP handling (PPP deferred past the pilot, see round 1) |
| 5 | Agreed | Format version field; generalised parsing |
| 5 add-on | Agreed | Hybrid: generalised parser for common structures and layouts; LLM for changing labels, descriptions and meaning; one standardised schema; validation rules catch wrong values, units and mappings |
| 6 | Agreed | Fact key = company, concept, period |
| 7 | Agreed | XBRL first, PDF backup |
| 8 | Deferred | Fig. 1 and implementation text after the build |
| 9 | Agreed | Grow the dataset for B4 (target in Dataset table); firm-grouped splits; learning curve at 25/50/75/100% of training data |

## Grilling round 1 (2026-11-26)
| Item | Status | Decision |
|---|---|---|
| Docs location | Agreed | Repo cloned; DECISIONS/HANDOFF in `docs/`, terms in `GLOSSARY.md`, ADRs in `docs/adr/` |
| Scenarios in pilot | Agreed | S1, S2, S4. S3 (cross-framework) is future work; README to be updated |
| Cross-document check | Agreed | Kept; second source = the firm's own annual/ESG report |
| Indicators | Agreed | BRSR Principle 6 essential indicators only: energy (total, renewable/non-renewable, intensity), water (withdrawal, consumption, intensity), Scope 1, Scope 2, GHG intensity, waste (total, by type). Scope 3 is future work |
| Terms | Agreed | See GLOSSARY.md (Indicator, Fact, Fact version, Pair, Verdict, Reason dimension, Rationale, Flag, Restatement vs Label error vs Correction) |
| Fact key | Agreed | Key = company + Indicator + period; boundary belongs to the Fact version, so a boundary switch is a gate mismatch, not a duplicate |
| Verdict precedence | Agreed | 1) any confirmed blocker -> not comparable; 2) else any unknown -> unknown; 3) else any normalisation needed -> comparable after normalisation; 4) else directly comparable. Reason dimension = first dimension in logical order that caused the final Verdict |
| Normalisations | Agreed | Unit conversion (fixed table), Scope 1+2 summing, intensity rebuilt from its parts; filing values only, plus a rounding tolerance (see round 2). PPP/currency: not in pilot, later |
| Pilot labels | Agreed | Pilot pairs are dev data only; test set built after guidelines freeze |
| Data policy | Agreed | ADR 0001: manifest + download script only; no labels in the public repo until release; keys in gitignored `.env` |
| Stack | Agreed | Python 3.12 (uv), pydantic, SQLite fact store, append-only JSONL audit log, pytest (TDD), pdfplumber for PDFs |
| LLMs (revised) | Superseded | Confirmed as Groq, not Grok. See round 2 |
| Labelling tool | Agreed | One CSV per annotator (evidence + page links, no system output) and an import validator |

## Grilling round 2 (2026-12-31)
| Item | Status | Decision |
|---|---|---|
| Model slots | Agreed | Three slots, each with a main and a backup model, free tiers only (no paid budget) |
| Model picks | Superseded | See round 3 |
| Backup use | Agreed | Backup only when the main model errors or is retired. A rate limit means wait and resume, not switch. No backups in reported benchmark runs: a skipped item is `MODEL_NOT_RUN` |
| Temperature | Agreed | 0 on NVIDIA, Groq and Ollama. `gemini-helium` ignores temperature, so it runs at its default and the paper says so |
| Free-tier limits | Fact (checked 2026-12-31) | Groq, per model: 10 requests/min, 100 requests/day, 8K tokens/min, 200K tokens/day. A Groq prompt plus answer must stay under 8K tokens. Gemini limits show only in the AI Studio account |
| Data use | Fact (checked 2026-12-31) | NVIDIA trial terms (3.3) and the Gemini free tier both let the provider use inputs to improve its products; Groq does not retain inference data by default. Never send Gold labels to any API; state the exposure in Limitations |
| Rounding tolerance | Agreed | Equal if they match at the precision of the less precise value; a rebuilt intensity may differ by up to 0.5%. Larger differences are logged with both values |
| Spec order | Agreed | 1) filings, XBRL reader, Fact store, C1 and C2 checks, audit log, no LLM; 2) retrieval and context fields; 3) Pairs and annotation CSVs; 4) gate (B1), B2 and evaluation |
| Unknown reason codes | Agreed | `NOT_DISCLOSED`, `COMPANY_MARKED_NA`, `NOT_FOUND`, `PARSE_FAILED`, `UNIT_CHECK_FAILED`, `ROW_OR_YEAR_MISMATCH`, `QUOTE_NOT_VERIFIED`, `SOURCES_CONFLICT`, `BELOW_CONFIDENCE_THRESHOLD`, `DEFINITION_UNRESOLVED`, `MODEL_NOT_RUN`. New codes only through this file |
| Pilot sampling | Agreed | About 200 dev Pairs: 100 random, 70 hard, 30 contrast; criteria frozen before looking at data |
| Repeat runs | Superseded | See the run plan in round 3 |

Sources: [Groq limits](https://console.groq.com/docs/rate-limits), [Groq data](https://console.groq.com/docs/your-data), [Mistral limits](https://docs.mistral.ai/admin/billing-usage/usage-limits), [Gemini pricing](https://aistudio.google.com/docs/pricing), [Gemini deprecations](https://aistudio.google.com/docs/deprecations), [Gemini parameters (Firebase)](https://firebase.google.com/docs/ai-logic/model-parameters.md), [Gemini parameters (Gemini API)](https://ai.google.dev/gemini-api/docs/whats-new-gemini-3.6#sampling-parameter-deprecation)

## Grilling round 3 (2026-12-31)
| Item | Status | Decision |
|---|---|---|
| NVIDIA model | Agreed | Added as a model slot, because temperature 0 works there (API range 0 to 2, `seed` also accepted) |
| Model picks | Agreed | NVIDIA: `nvidia/nemotron-3.5-super-vl-120b-a12b`, backup `nvidia/nemotron-3.5-lightning-30b-a3b`. Groq: `openai/gpt-oss-120b`, backup `openai/gpt-oss-20b`. Ollama: `qwen3.5:4b` (already installed), backup `qwen3:4b` |
| Closed model | Agreed | Gemini is the one closed model: `gemini-helium` at its default temperature; variation measured by the repeat runs. Backup `gemini-3.5-flash-lite`. Rejected: Mistral (docs, 2026-12-31: free mode has no API usage, calls fail with HTTP 402), Cohere Command A+ (Apache 2.0, not closed) |
| Gemini temperature | Fact (checked 2026-12-31) | Gemini API docs: 3.5 Flash, 3.5 Flash-Lite, 3.6, 3.7, 3.8 Flash and all Gemini 4 models silently ignore `temperature` (HTTP 200, no warning), so a successful call proves nothing. 3.1 Flash-Lite is not on that list, but Firebase docs say all 3.x general models ignore it. The sources conflict: test before use. 3.1 Flash-Lite is free, with shutdown listed as 2027-05-07 |
| NVIDIA limits | Reported by users | 40 requests/min, no daily cap mentioned; not confirmed in NVIDIA docs. Trial terms allow testing and evaluation, not production |
| Deadline | Dropped | The 2027-01-01 13:30 target is dropped. Cover as much as possible and report the numbers as early (preliminary) results on dev data |
| Scope | Agreed | Back to the agreed 200 dev Pairs (100 random, 70 hard, 30 contrast) and the 4-spec order. Systems B1, B2 (4 models), B3, B5, B6, plus PDF reading, embeddings and reranker, cross-document check and the M-1 task |
| Run plan | Agreed | Now: 1 run on all 200 Pairs, plus 3 runs in total on a fixed 50-Pair subset. Later: extend the 3 runs to the other 150 Pairs, and use 3 runs on the whole final test set. Context extracted once per Fact version in each run, then reused across Pairs. B2 = 300 calls per model: at least 3 days on Groq (100 requests/day), longer if calls average over 2K tokens (200K tokens/day). B3 and B6 add more |
| Later | Agreed | B4 (needs about 3,000 labelled Pairs), the frozen test set and the final paper results |
| Unstated coverage or method | Agreed | "Stated" Flag with a quote when the filing says it. If it says nothing, use the reporting boundary as coverage and the BRSR default as method, with an "assumed" Flag |

## Verified while grilling (2026-12-31)
- NSE lists an XBRL file for all 10 pilot firms for four years each (40 filings).
- CRISIL's years are one behind the others (filed March to May, calendar year), so its Pairs with other firms differ in period type.
- All 40 files give the reporting boundary, period, and current and previous-year Scope 1.
- **Unit finding:** `MtCO2e` means metric tonnes at Infosys, Reliance, UltraTech and CRISIL (e.g. Infosys 11,483) but million tonnes at Tata Steel (64) and NTPC FY23-24 (352.47). One label, two meanings 10^6 apart. The scale must be decided by checks, never by the label alone.
- FY22-23 files put the unit in a separate free-text field (4 firms checked): "tCO2 e" (Infosys), "Million tonnes of CO2 equivalent" (Tata Steel), "Million Metric tonnes of CO2 equivalent" (NTPC), "MtCO2e" (CRISIL, 2023). The reader must parse that text. The Tata Steel and NTPC wording confirms the million-tonne reading.
- Real hard cases exist: Tata Steel and NTPC switched from consolidated to standalone; previous-year Scope 1 differs from the earlier filing at Maruti FY24-25 (225,537 to 250,608, +11%) and Tata Steel FY23-24 (56 to 59, +5.4%).

## Spec 1 (2027-01-01)
| Item | Status | Decision |
|---|---|---|
| Test point | Agreed | One: the build command (filings in; Facts, check results and audit log out). The downloader is tested at its own command with a fake website |
| Test data | Agreed | Invented XBRL files in the repo; a separate local check on the 40 real, git-ignored filings |
| Deciding an ambiguous scale | Agreed | Evidence order: unit in words, same period in another filing, neighbouring years. Peer size only flags. Conflict -> `UNIT_CHECK_FAILED`. Intensity x turnover was accepted as step 2, then removed (agreed): the intensity uses the same unclear label, so it proves nothing about tonnes vs million tonnes. The other steps can decide all 14 `MtCO2e` filings |
| Intensity denominator | Agreed | `RevenueFromOperations` when filed, else `Turnover`. Its scale is checked, because 6 of 28 filings print crore amounts as `INR` |
| Specs and tickets | Agreed | Local only: `.scratch/` is git-ignored |

## Spec 1 build (2027-01-01)
**Default** = chosen by the build so work can go on, easy to change, the team should confirm it.

| Item | Status | Decision |
|---|---|---|
| `MtCO2e` in the XBRL Units Registry | Fact (checked 2027-01-01) | Entry u00313: "Million metric tonnes of CO2 equivalent" ([registry](https://www.xbrl.org/utr/utr.xml)). So a filer printing metric tonnes under it makes a Label error, stored as a failed `unit_label` check |
| Filings with `MtCO2e` | Fact (40 filings) | 14 use it as the unit label. CRISIL 2023 also writes it in the unit text field, so 15 needed a decision. All are resolved |
| One odd row in a table without units | Default | Exception to "Conflict -> `UNIT_CHECK_FAILED`": if the rows add up to their total, and leaving out any row above zero breaks the sum, they share one unit and only the total's evidence counts. What was set aside is logged. Needed for 9 Infosys FY21-22 waste values, where radioactive waste went from 0.008 to 3.62 |
| When a stated unit can be doubted | Default | Only if another filing prints the same number for that period under another stated unit, or the rebuilt intensity fits only another scale. A different number is a Restatement or a jump |
| Scale words in emission unit text | Default | Read only at the start ("Million tonnes"). Anywhere else ("tonnes, in million") the text decides nothing, and the other Scope's unit text may not decide it either. For intensities, the words after "per" or "/" give the money scale |
| Totals against parts | Default | Equal after rounding, or within 0.5% as for intensities. Needed for NTPC FY22-23 energy, about 277 TJ (under 0.01%) off in both years, and Hindalco FY22-23 energy, 0.02 GJ off. The difference is logged |
| Money scale without another year | Default | A printed amount that would pass 10^14 rupees if it were in lakh must be in rupees. Decides 79 values. Otherwise other years decide, within 3 times |
| Believable yearly change for scales | Default | Within 10 times, and only one scale may fit |
| Flags | Default | Yearly jump: more than 2 times either way (`--jump-limit`). Peer size: more than 10,000 times from the median of at least 3 other companies |
| Intensity rounded away to zero | Default | Status `disclosed`, `rounded_away` set, no standard value and no Unknown reason. **Open:** the agreed list has no code for this; Spec 4 needs one or must read `rounded_away` |
| Views and Corrections | Default | Views return values as printed. A Correction is stored beside the value and never replaces it |
| Water intensity | Default | Rebuilt from water consumption, not withdrawal |
| Unknown taxonomy, missing or changed file | Default | `NOT_FOUND` for each Indicator, with the cause in the log. Damaged XML is `PARSE_FAILED`, a wrong period `ROW_OR_YEAR_MISMATCH` |
| Same field printed twice with different values | Default | `SOURCES_CONFLICT`, no value chosen |
| `make-manifest` command | Default | Added so the manifest can be rebuilt from NSE's listing |
| Test files | Default | `.gitignore` lets through `tests/data/` only (invented filings); `.gitattributes` keeps their line endings, because hashes are checked |

## PDFs checked for Spec 2 (2027-01-01)
- 34 of the 40 filings have a PDF on NSE that downloads, and all 34 contain readable text (no OCR needed on this evidence; table quality not checked).
- No PDF listed on NSE: CRISIL 2022, Infosys FY22-23, Tata Steel FY22-23. Link listed but broken (HTTP 404, tried twice): Hindalco, NTPC and Sun Pharma FY25-26.
- **Agreed, missing PDFs:** try BSE, then the company's own website. If neither has it, use XBRL only and record the reason. The manifest records which source each PDF came from.
- 6 of the 34 are long reports of 350 to 550 pages: CRISIL 2023 and 2025, Infosys FY23-24 to FY25-26, Tata Steel FY24-25.
- **Page-finding test** (34 PDFs x 4 current-year totals: energy, water withdrawal, Scope 1, waste = 136 lookups; keyword search, hits confirmed with the XBRL value, allowing rounding and unit scale): 120 found, always in the top 5 pages. The 6 long PDFs: 22 of 24. Of the 16 misses, 12 are Hindalco, whose PDFs send readers to its Integrated Annual Report for many answers; 4 are waste totals (CRISIL 2025, Infosys FY24-25, Maruti FY23-24, NTPC FY23-24), cause not checked. This is a quick check, not Recall@k on Gold labels.
- **Row-shift risk:** in plain extracted text, labels and numbers can slip by one or more rows. Maruti FY24-25: "Total energy consumed" sits next to 5,054,127, but the real total, 5,410,978, is one line lower. Tested with `pdftotext`; `pdfplumber` not tested yet.
- PDFs can print other units than the XBRL: Tata Steel uses PJ and million litres, NTPC FY22-23 uses MCM (million cubic metres).
- Keyword search only: 17 of the 34 mention the GHG Protocol or ISO 14064 anywhere. The other 17 will probably need the "assumed" Flag for method, unless the method is worded differently.

## Inputs for Spec 2 (2027-01-01)
| Item | Status | Decision |
|---|---|---|
| Row-shift risk | Agreed | Spec 2 must state this risk: a number can sit next to the wrong label in extracted text, and the exact-quote check still passes because the number is in the PDF. Include the Maruti FY24-25 case as a test |
| Missing PDFs | Agreed | BSE, then the company website, else XBRL only with a reason |
| Page finding | Agreed | Keyword search first; embeddings and reranker for text questions such as method and coverage |
| Table reading | Agreed | Rebuild rows from word positions (pdfplumber). Checked: right rows at Maruti, CRISIL and Hindustan Unilever; ready-made table cells often lost the labels |
| PDF number check | Agreed | Compare each PDF number with its parts, and with the XBRL value where there is one |
| Hindalco | Agreed | Add its Integrated Annual Report as an extra source |
| Test point | Agreed | Same build command as Spec 1, with fake AI models |
| AI calls | Agreed | One call per filing per topic (energy, water, GHG, waste): about 160 per model per run |
| Context field value lists | Proposed | First lists are in Spec 2; review when first used |

## Build workflow (2027-01-01)
| Item | Status | Decision |
|---|---|---|
| Order | Agreed | All specs and tickets first, then one spec at a time, each by its own build session |
| Git | Agreed | One branch and one PR per spec; the main session reviews, commits, merges and pushes; no AI co-author lines |
| Choices while building | Agreed | Take the best option for the use case and record it here |
| Not in this build | Agreed | Real API calls, local model runs, human labelling. Code for them is tested with fakes |

## Specs 3 and 4 (2027-01-01)
Settled during a spec review. **Default** = chosen by the build so work can go on, easy to change, the team should confirm it.

| Item | Status | Decision |
|---|---|---|
| Human-checked Facts and hosted models | Default | Never sent to hosted models. On the oracle track B2 and B3 run on local Ollama only |
| Restatement rule | Default | Blocks only when the older side is the original value and the newer filing itself reprints that period with a change of 5% or more. A restated older side only gets the Flag. Reason = period |
| Contrast Pairs | Default | Oracle track only; no page link on them or their originals; writer recorded |
| Method outcomes | Default | Assumed BRSR default matches any Stated standard, with a Flag. Different named standards, measured against estimated, and location against market block. Scope 2 method not stated = unknown |
| Definitions across format versions | Default | Only human-approved "unchanged" rows count as a match, else unknown |
| B3 and B6 models | Default | Can run on all four models, reported separately |
| Value check | Settled | An unusable value gives unknown with its code; "value" is a Reason dimension for unknown Verdicts only |
| Unit check | Settled | Compares the resolved scale, not the label |
| Families | Settled | Scope 1 against Scope 2, and a total against its part, are blockers |
| Coverage field | Settled | Type, geography, share of operations, exclusions. Assumed = whole boundary |
| Same industry | Settled | Same two-digit NIC division of the main activity |
| Views | Settled | Limit values, not the evidence used to decide a unit's scale |
| Real Pair draw | Settled | Locked until a human approves the guidelines version |
| Gold stores | Settled | Gold answers: scorer only. Gold context: also oracle runner and component swaps |
| Main metrics | Settled | Macro-F1 over Verdicts present in Gold; false-comparable rate |

## System-wide requirement (Agreed)
Every output states what happened, why, and the cited evidence, and can be audited later.

## To verify
- Section B targets: text blocks exist in the Infosys FY25-26 XBRL; check whether they are usable as structured targets
- What changed in the BRSR format/XBRL taxonomy for FY23-24. Seen in the files: units moved from `pure` plus text fields to real unit labels, `RevenueFromOperations` was added, and the energy total and GHG intensity tags were renamed. Not checked against SEBI's own notes
- Whether the Tata Steel PJ/GJ error appears in its PDF (its XBRL energy values look right)
