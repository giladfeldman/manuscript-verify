# P8 — Scorecard

A filled scorecard shows at a glance which standards a paper meets, and makes two runs comparable.

## Which rows
Take them from `checks/registry.yaml`: the entries under `post_data_index` that apply to this type of project, plus every entry of `added` that
you really checked. Leave out rows with `optional: house-rule` unless the configuration asks for them.

## Fill each row
```yaml
- id: STAT-CI-01
  dimension: statistical-reporting
  severity: must
  status: pass | fail | partial | na | inconclusive
  evidence: "<quoted value, output value or place that justifies the status>"
  note: "<short why>"
  suggested_fix: "<the repair, for this manuscript>"
```
- `status: na` only when the row really does not apply (a small-telescopes analysis for a new study). Say why.
- `status: inconclusive` when what you needed was missing (no analysis output) or a tool did not run. Never a silent pass.
- `status: pass` needs evidence too. "The program found nothing" is not evidence.

## Verdict
- Any `must` row with `fail` → **FAIL**. "It was there before" is still FAIL.
- All `must` rows pass, some `should` rows fail → **PARTIAL**.
- Rows that decide were skipped or inconclusive → **INCONCLUSIVE**, and name them.

Write `scorecard.yaml` to the run folder, and the counts into VERDICT.md.
