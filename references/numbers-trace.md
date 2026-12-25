# P2 — Numbers-trace (the core engine)

The single highest-value check: do the manuscript's numbers match the code that produced them, and do
they agree across the text and every table? Most must-fix errors live here.

**Code does the look-up** (`mv-item-list.md`): `item_list.py make` finds every number with a decimal point that
occurs in no source. What code cannot see is a right number in the wrong row, column or label, and every whole number (N, df,
counts). That is what steps 2 to 5 are for: do them for every focal result and every descriptive table.

## Step 1 — Build the source-of-truth table from the analysis output
The knitted `.html` (or `.Rmd`, or jamovi results) is ground truth. Extract every test's stats.
```bash
HT=$(pandoc "Data analysis/analysis.html" -t plain 2>/dev/null)
# chi-square / test statistics
echo "$HT" | grep -niE "χ²|x-squared|chi-squared|statistic|F\(|t\(|= [0-9]+\.[0-9]" | head -80
# effect sizes + CIs (e.g. effectsize prints 'Cramer's V (adj.) | 95% CI' then 'val | [lo, hi]')
echo "$HT" | grep -n -A2 "95% CI" | grep -E "0\.[0-9]+ +\| +\[|Cramer|Cohen|eta|95% CI"
# the actual N / df used per test, and the software version
echo "$HT" | grep -niE "^\s*##\s*N\b|df|R version|sessionInfo|R Core Team" | head
```
Record, per hypothesis/measure: **test stat, df, p, N, effect size (and whether raw vs adjusted), CI**.
Note the package: `jmv` prints a raw Cramér's V; `effectsize` prints the **adjusted** V + CI — they
differ. Decide which the manuscript reports and hold that convention.

### ⚠️ Source-of-truth caveats (the output is not automatically trustworthy)
- **AI-regenerated or post-dating output.** If the knitted `.html`/`.Rmd` was auto-converted or
  regenerated *after* the manuscript (check its R version / date vs the manuscript), its hand-written
  summary tables and CI settings may be wrong. Prefer the **primary computation cells** (the `jmv` /
  test-block output) and the **legacy scripts**, and treat the report's prose/summary tables as claims
  to verify too — not as ground truth. Triangulate output ↔ legacy script ↔ target PDF.
- **Effect-size CI conventions.** `effectsize::cramers_v` → bias-**adjusted** V (≠ raw jmv V).
  `effectsize::eta_squared` / `cohens_f` → **one-sided** CIs by default (upper = 1.00), which will not
  match a manuscript's two-sided [LL, UL]. Confirm the convention before flagging a CI as "wrong"
  (TRACE-CILEVEL-01).
- **Reliability vs code.** Verify reported Cronbach α / ω against `psych::alpha` (watch `check.keys`) in
  the code, not just internal table-vs-text agreement (TRACE-RELIABILITY-01).

## Step 2 — Trace prose → code (catch hardcoded/divergent numbers)
For every statistic in the Results text, find its match in the source-of-truth table. Flag any number
with no code match, or a mismatch in stat/df/N/ES/CI. (REPRO-INLINE-01, STAT-CI-01, TRACE-CODE-01.)

## Step 3 — Trace code → prose (the Findings-Comparison report)
For every focal analysis in the output, find where it is reported. Produce the per-analysis table in
`templates/Findings_Comparison_Report.md` (match / second-best / gap; with locations). A gap = a planned
or computed analysis not reported (or reported without a code source).

## Step 4 — Descriptive tables, cell-by-cell (TRACE-DESC-01)
This catches the worst silent error: a column that actually holds the **totals** or the **wrong
condition**. For each descriptive cell printed as `count (pct%)`:
- **Recompute the denominator**: `denom = round(count / pct)`. If `denom` ≈ the grand total rather than
  the condition n, the wrong column was pasted. If a single `count` exceeds the condition n, it's wrong.
- **Cross-check against the code's contingency table** (the output prints `Observed` counts per cell with
  a `Total` column — compare the manuscript's condition columns to the code's condition columns, NOT the
  Total column).
- **Column sums** must equal the condition n; rows should reconcile to the reported totals.

Worked example (invented): a table shows, for a condition of 240 people, "No" = `255 (53.13%)`. 255/0.5313 ≈ 480 = the grand
total, and 255 is more than the 240 people of the condition → it was the Total column. The true counts of the condition sum to 240.

## Step 5 — text↔table↔table consistency matrix (TRACE-CONSIST-01, TRACE-N-01)
Build a matrix: rows = each hypothesis/measure; columns = the text + every table that reports it; cells =
(N, df, stat, ES, CI, %). Any disagreement is a finding. Resolve against the source-of-truth table.
Watch for:
- **N mismatches** (e.g. a subset test mislabeled with the full-sample N). Confirm each N against the
  rows the code used.
- **Rounding that crosses a printed digit** (0.78 vs 0.79) — pick the value consistent with the code and
  make text+tables agree.
- **A statistic that differs between a comparison table and a contrast/extension table** for the same test.
- **The same effect with two different CIs** in two places (often two CI methods) — reconcile to one.

## Step 6 — effectcheck (if R is available)
`python <skill>/engine/tools/stats_effectcheck.py --doc M.docx --json effectcheck.json` calls the R package **effectcheck**, which
recomputes p values, effect sizes and intervals from the statistics that the manuscript prints. It complements Steps 2–5 and does not replace them: it cannot see a wrong
row, a wrong N or a wrong table. Not installed: report it as NOT RUN.

## Output
Findings go to `ISSUES.md` (Must-fix) with exact before→after and the code value as evidence, and to
`Findings_Comparison_Report.md`. If there is **no** analysis output, P2 is INCONCLUSIVE — say so and
offer to build one from the raw data (`code-standard.md`).
