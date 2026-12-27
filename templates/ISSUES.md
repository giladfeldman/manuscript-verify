# Verification report — <project> (<date>)

**Scope:** <files checked>. **Depth:** <quick|standard|deep>, <n> independent plain reads by <models>. **Verdict:** <PASS|FAIL|PARTIAL|INCONCLUSIVE>  <!-- INCONCLUSIVE when no usable reads by two different models ran -->.
**Programs that did not run:** <name: NOT RUN, why | none>.
**Source of truth:** <analysis output path>. **Delivered:** this report + `-AI` tracked-changes copies at <paths> | `--report-only` (report alone).

> Also compared by hand, beyond the counts below: <focal results, number and label, against which output rows; references; reply letter>.

<STAGES.md, copied in unchanged: the stages of this depth, and which were not done and why.>

<COVERAGE.md, copied in unchanged. It is the only place that says what was checked; add no broader claim anywhere else.>

## Tier 1 — MUST FIX (verified errors / inconsistencies)
For each: **location**, what's wrong, **evidence** (code value / quoted cell / page), and **exact
before → after**.

### <Area, e.g. Results / Table 7 / References>
- **<id or short title>** — <document>, <location>.
  - Issue: <one line>.
  - Evidence: <code value @ output line / recomputed % / target PDF quote>.
  - Before: `<verbatim>` → After: `<verbatim>`.
  - Root-cause: <code-bug | transcription | missing-analysis>  <!-- code-bug ⇒ new .Rmd version needed -->
  - verified-by: [primary, <model>:<AGREE|DISAGREE>]  <!-- only for findings that a second model checked; omit otherwise -->

## Tier 2 — SHOULD FIX (real but minor)
- <document, location> — <issue> → <fix>.

## Tier 3 — AUTHORS' DECISIONS (each still ships a provisional best change)
- <a choice only the authors can make, e.g. which composite to report: the change shipped, the alternatives, what decides it>.
- (A model disagreement the evidence settled is NOT listed here: it ships in Tier 1/2 marked ⚖ disputed, positions + resolution in its comment.)
- (Accepted proofs: wording, style and new analyses go to a separate "Not changed at proof" list with no tracked change.)

## Writing & coherence (secondary)
- <overclaim/coherence notes>.

## Checked and CORRECT (no action)
- <only what somebody really compared, with its source — e.g. sample reconciliation, H1–H7 against output rows>.

## Next step
Open the `-AI` copies in Word and accept or reject each tracked change; the authors' originals were not touched.
