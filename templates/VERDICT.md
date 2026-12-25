# VERDICT — <project> (<date>)

**verdict=<PASS|FAIL|PARTIAL|INCONCLUSIVE>**

## One-screen summary
- Blind reads: <n>, by <models>  ·  Programs not run: <names | none>
- Must-fix: <n>  ·  Should-fix: <n>  ·  Flag: <n>  ·  Inconclusive areas: <n>
- Scorecard rollup: must <pass>/<total>, should <pass>/<total>, na <n>, inconclusive <n>.

## Why this verdict
- <e.g. "FAIL: 4 must-level defects (Table 3, column of the control group; N of H2; one interval; one
  missing reference)." No usable reads by two different models ⇒ INCONCLUSIVE. One must-defect ⇒ FAIL; pre-existing is still FAIL.>

## Top must-fix (full detail in ISSUES.md)
1. <…>
2. <…>

## What could not be verified (inconclusive)
- <area> — <why (artifact missing/tool unavailable)> — <how to resolve>.

## Artifacts written
- ISSUES.md · Findings_Comparison_Report.md · scorecard.yaml · reply-reconciliation.md ·
  target-fidelity.md · deviations.md  (all in this Revision dir)
