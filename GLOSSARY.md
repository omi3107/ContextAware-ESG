# ContextAware-ESG

Decides whether two ESG values from Indian BRSR filings can be fairly compared, and explains why with evidence.

## Facts

**Indicator**:
The thing being measured, as defined by the BRSR format (e.g. Scope 1 emissions, total water withdrawal).
_Avoid_: Metric, KPI, figure

**Fact**:
One value of one Indicator, for one company and one period.
_Avoid_: Figure, data point, number

**Fact key**:
The identity of a Fact: company + Indicator + period.
_Avoid_: Fact ID

**Fact version**:
A Fact as printed in one specific filing, with its own context (boundary, unit, method and so on).
_Avoid_: Revision, copy

**As-reported version**:
The Fact version printed in the filing for that same period.
_Avoid_: Original value

**Restated version**:
The Fact version printed later, in a following year's previous-year column or a stated restatement.
_Avoid_: Revised value, updated value

**Context field**:
A property of a Fact version that decides comparability, such as boundary, coverage, method, GHG scope or baseline.
_Avoid_: Metadata, attribute

**Disclosure status**:
What the company said about a value: disclosed, zero/nil, not applicable, blank, dropped or redefined.
_Avoid_: Missing (on its own)

**Extraction confidence**:
How sure the system is that it read a Fact version correctly from the filing. This is separate from Disclosure status.
_Avoid_: Kappa, κ

**Evidence**:
The exact quote, page and source filing that a value or decision rests on.
_Avoid_: Source, reference (on their own)

## Comparison

**Pair**:
Two Fact versions being compared.
_Avoid_: Comparison item

**Scenario**:
The kind of Pair: S1 different companies and industries, S2 different companies in the same industry, S4 same company in different years. (S3, across frameworks, is out of the pilot.)

**Verdict**:
The answer for a Pair: directly comparable, comparable after normalisation, not comparable, or unknown.
_Avoid_: Label, result, decision

**Reason dimension**:
The context field that caused the Verdict: the first one, in the fixed check order, that decided it.
_Avoid_: Delta, δ (in prose), failure reason

**Rationale**:
The explanation of a Verdict, built from the logged checks and their Evidence.
_Avoid_: Rho, ρ (in prose), justification

**Normalisation**:
An allowed conversion that makes a Pair comparable: unit conversion, summing Scope 1 and Scope 2, or rebuilding an intensity from its parts, all using values from the filings only.
_Avoid_: Adjustment, transformation

**Flag**:
A note attached next to a Verdict, without changing it, such as sector-sensitive or restated x%.
_Avoid_: Warning, tag

**Sector-sensitive**:
A Flag meaning that the two companies' industries make the comparison measurable but possibly unfair.

**Stated**:
A Flag meaning the filing itself gives this context field, with a quote as Evidence.

**Assumed**:
A Flag meaning the filing is silent on this context field, so a default was used.

**Unknown reason**:
The stated cause behind every unknown Verdict or low Extraction confidence.

## Errors and history

**Restatement**:
The company itself changed a value it had published earlier.
_Avoid_: Correction, revision

**Label error**:
A printed unit or label in a filing that is wrong, such as MtCO2e printed where tCO2e is meant.
_Avoid_: Typo, unit bug

**Correction**:
A replacement value that we accept for a Label error, under the conservative correction policy. The original value is always kept.
_Avoid_: Fix, restatement

**View**:
Which Fact versions a comparison may use: the as-reported view (no later filings) or the latest-restated view.

## Evaluation

**Track**:
What input the systems get. The oracle track gives everyone human-checked Facts; the end-to-end track gives everyone the same filing text.

**Random Pair**:
A Pair drawn by chance, showing how systems do on ordinary comparisons.

**Hard Pair**:
A Pair chosen by criteria frozen before seeing the data, such as differing boundaries or a Restatement.

**Contrast Pair**:
A Pair in which a human changed one context field so that the Verdict flips.

**Gold label**:
A Verdict, Reason dimension or context field assigned by human annotators who saw no system output.
_Avoid_: Ground truth (from the system), auto-label
