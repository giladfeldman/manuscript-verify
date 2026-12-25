# P3 — Internal & cross-document consistency

## Sample-size reconciliation
- Recruited − (sum of exclusions) = analysed; condition ns sum to the analysed total; demographic
  breakdowns (e.g. females + males + other) sum to N. Recompute every one.
- The achieved N matches the power/sensitivity target's intent (POWER-JUSTIFY-01).
- Each test's N matches its analysed subset (ties to TRACE-N-01).

## Cross-document identifiers & facts (manuscript ↔ supplement ↔ reply)
Extract and compare across all three documents — they must agree:
- OSF data link, pre-registration link/DOI, ethics body + approval number, registry IDs.
- Total N and per-study Ns; key effect sizes quoted in abstract vs results.
- **Software & package versions** — and cross-check against the analysis output's `sessionInfo`/
  `R version` line (the truth). A version that appears as 4.2.3 in one section, 4.3.0 in another, and
  4.4.0 in the actual `.html` is a real inconsistency (REPRO-PKGVER-01).
- Dates (writing date, citation-count "as of" date), author list/affiliations/ORCIDs, the manuscript's
  own OSF DOI in the declarations.

## Method
Grep each identifier/number across the three extracted texts and diff. Any mismatch is at least
Should-fix; identifiers (OSF/ethics/N) are Must-fix.
