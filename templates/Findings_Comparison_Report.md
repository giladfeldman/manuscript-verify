# Findings-comparison: manuscript ↔ analysis output — <project>

Source of truth: `<analysis .html/.Rmd>`. One row per focal analysis. "Match?" ∈ {✅ match, ⚠️ mismatch,
❌ not reported, 🔎 second-best}. For mismatches, give the code value and the manuscript value.

| # | Analysis / hypothesis | Code value (N, stat, df, p, ES [CI]) | Manuscript location | Manuscript value | Match? | Note / fix |
|---|---|---|---|---|---|---|
| 1 | <H1 …> | χ²(2, N=…)=…, V=… [LL,UL] | Results ¶… / Table … | … | ✅ | |
| 2 | <H… > | … | Table … | … | ⚠️ | code says X, ms says Y → use X |

## Code outputs with NO manuscript home (gaps)
- <analysis computed but not reported / reported without a code source>.

## Manuscript numbers with NO code source (hardcoded?)
- <prose statistic not found in the output → confirm or correct>.

## Discrepancy diagnoses
- <for each ⚠️: likely cause (raw vs adjusted ES; wrong N subset; wrong table column; stale value) and the fix>.
