# Quotes and the form of the report

### [HARD GATE] Every quote must be found again, or the report does not ship

Before you finish, extract each quoted text FRESH from the file you name and confirm that it is there **word for word**. A quote that
cannot be found is **deleted, not softened**. Paraphrase belongs in your own sentences, never inside quotation marks or a
`before → after` pair. And search completely: a search that shows only its first three matches can make a quote look invented that is there.

Locations must be usable by somebody who has never seen the project: `file.docx, paragraph 183`, `target.pdf, page 12`, `analysis.html,
section Reliability`. **Never cite line numbers of an intermediate text version**; they lead the reader nowhere.

### The report must be readable without knowing this skill

Do not use the inner names (`P0–P11`, depth names, check ids) as if everybody knew them. Every report opens with:
- **Files read**, with full paths: manuscript, supplementary, analysis output, data, pre-registration, original article.
- **Source of truth and its class** (VERIFIED / UNVERIFIED / NONE) and how it was made.
- **How the errors were looked for**: how many blind reads, by which models; which programs ran. If the reads did not run, the verdict is
  INCONCLUSIVE, and the first paragraph says so.
- **What was checked**, in plain language, one line each.
- **What was NOT checked**, and why. Programs that did not run stand here as NOT RUN.

Never write that a manuscript is free of errors. Write what was checked and what was found.

Templates in `templates/`:
- `ISSUES.md`: Must-fix / Should-fix / Authors' decisions, each with **location, evidence, before → after**. Say also how the wrong
  value arose, and test that explanation: a right finding with a wrong cause sends the authors to repair the wrong thing.
- `Findings_Comparison_Report.md`: per analysis, manuscript value ↔ output value ↔ match or gap.
- `reply-reconciliation.md`, `deviations.md`: the detail for the reply letter and the pre-registration.
- `VERDICT.md`: the verdict and a summary of one screen.

Without a template: `scorecard.yaml` (form in `scorecard.md`) and `target-fidelity.md` (one row per statement about the original: place,
what we say, what the original says and where, match).
