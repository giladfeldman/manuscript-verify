---
name: manuscript-verify
description: |-
  Deep verification of a near-final academic manuscript package before submission or resubmission. Use whenever the user is finalizing, submitting, resubmitting, proofing, error-checking or fact-checking a paper, manuscript, replication, Registered Report, results section, supplementary or reply-to-reviewers letter - including plain asks like "check this paper", "is this ready to submit", "make sure there are no mistakes". Cross-checks manuscript, supplementary, letter, analysis output, pre-registration and target PDF against each other. Delivers fixes as tracked changes in an -AI copy.
metadata:
  user-invocable: true
  invocation_names:
  - manuscript-verify
  - ms-verify
  - verify-manuscript
  - revision-check
  - check-manuscript
  argument-hint: '[quick|standard|deep|prepare] [path-to-project-or-docx] [--report-only]'
  argument-description: >-
    quick — two plain reads by two different models plus one read against the original article and the code-made item list, checked and delivered.
    standard (DEFAULT) — three independent plain reads plus one read against the original article, merged by code, and a code-made list of numbers, checker proposals, figures and intervals that must each be answered.
    deep — four reads, plus the P1–P9 checklists by hand, a completeness critic and an attempt to refute every serious finding.
    prepare — deep + preparation mode (thesis to journal, Registered Report Stage 2, revision round): -AI copies, tracked changes, code rebuild.
    A trailing path narrows to one project or folder (default: current directory).
    --report-only writes the report alone, without the -AI tracked-changes copy that every run delivers by default (--apply is accepted and adds nothing).
  tags: [academic, replication, registered-report, manuscript, verification, statistics, citations, reproducibility, meta-science]
tags: [academic, replication, registered-report, manuscript, verification, statistics, citations, reproducibility, meta-science]
---

## What this skill is for

Find **real, verifiable mistakes and inconsistencies** in a near-final manuscript package, not polish. The analysis output, the pre-registration and the original article are the ground truth. The prose and the tables are claims, checked against them and against each other. Full principles: `references/mv-principles.md` (read at P0, and before any edit to argumentative sections).

**It never touches the authors' files and always delivers the fixes.** Every run writes a report plus an `-AI` copy of each document in `Revision/`, with every fix as a Word tracked change. `--report-only` writes the report alone. Limits: in a Discussion owned by a co-author only errors of fact (and house rules, if there are any) ship as tracked changes, the rest goes to a Discussion review file (`references/stage2-and-thesis-prep.md`, section 5, item 7); accepted proofs get a corrections table, not a copy; a document that is not a .docx gets its fixes in the report as before → after (code: `references/code-standard.md`); if `redline.py` reports a failure (exit 1), no copy is handed over and the report says so.

## The most important rule: the programs never stand alone

The programs (statistics, citations, links, notation, tables) are a **useful but limited** check. They see only what somebody wrote a rule for. So:

- **Blind reads by at least two different AI models are part of every run**, at every depth. Different models miss different things.
- **A different model checks**, in the source files, every serious finding that was set aside, downgraded or corrected differently.
- **A run without these reads ends INCONCLUSIVE**, whatever the programs say.
- **The silence of a program is never evidence that a manuscript is clean.** "0 findings" may mean that it could not read the text. Never write "no errors found" on that basis.

What to expect, measured on two papers with fixed lists of serious errors: one read found 81–89% of them, two reads 89–93%, three reads 92–94%; the checklists alone found 81–82%. **Both papers also shaped this skill**, both are replications, and models helped to make the error lists. Expect less on your paper, and expect that some errors remain. Say so to the user.

## Before you start

- `<skill>` below is the folder that holds this file. `R` = `<skill>/bin/open_read.py`, `I` = `<skill>/bin/item_list.py`, `G` = `<skill>/bin/stage_gate.py`, `T` = `<skill>/engine/tools`, and `O` = `<project>/Revision/<timestamp>-manuscript-verify/reads`. Write the paths out in full in every command (on some systems Python is `python3`), and do not keep `O` in a temporary folder.
- **Read the user's settings and lessons.** Settings are optional (`docs/configuration.md`) and live in `config.yaml` (`%APPDATA%\manuscript-verify\` on Windows, `~/.config/manuscript-verify/` elsewhere, or the file named by `MV_CONFIG`). Read `lessons.md` in the same folder if it exists (`references/self-learning.md`), then the top of `checks/error-patterns.md`.
- **House rules.** If the configuration names house rules, apply them; the tool has none of its own. Wording preferences, such as avoiding the word "significant" or keeping statistics out of the Discussion, belong there. One team's example: `references/house-rules-example.md`. Entries marked `optional: house-rule` in `checks/registry.yaml` are skipped unless the configuration asks for them.
- **What leaves the computer:** the reads send the documents to the AI provider behind the `claude` command, as any Claude Code session does; link and reference checks send addresses and DOIs to their servers (`I make --no-fetch`, or the setting `skip: [links, referencecheck]`, keeps those at home; `PRIVACY.md` lists every destination). Tell the user this once, before the first run on a confidential manuscript.

## Hard rules (full text in `references/mv-principles.md`)

- Source of truth first: numbers are checked against the analysis output, never only by whether they agree with each other. Where output and prose differ, the output wins.
- Evidence, not assertion: every finding carries evidence that you reproduced. Without it, label it `❓ hypothesis` and name the step that would settle it.
- **Never overwrite**: all output goes to `<project>/Revision/<timestamp>-manuscript-verify/`, every fix into the `-AI` copies, never into the authors' files.
- Nothing unchecked is reported as passed. Something that should exist but is missing, or a tool that failed ⇒ **INCONCLUSIVE**; something this kind of paper does not have ⇒ **N/A** with the reason.
- A tool that is not installed is reported as **NOT RUN**.
- **No stage is left out unseen.** `python G list --out O` shows the stages of this depth. A stage is done when it is entered there with its evidence, not when it is ticked in a plan. Do not call a run finished while one is open.
- Substance before cosmetics; typos and style in a clearly secondary tier.
- Fix it, do not tell the authors to: every issue gets ONE tracked change, the repair that the evidence best supports. A runner-up goes in the comment of that change, never as a second tracked change or a choice group. A comment without a change is right only when every repair needs a fact that the package lacks; name that fact.
- **A pre-registered analysis is COMPLETED, never withdrawn.** Look at the pre-registration first, and never offer to mark the analysis as withdrawn.
- **A non-significant test is not proof of no effect.** No correction may say more than its evidence shows.
- Never rewrite a sentence whose value is credited to another work, except to make it match that work.

## Invocation

`/manuscript-verify [quick|standard|deep|prepare] [path-to-project-or-docx] [--report-only]`
- **quick** — P0, two plain reads by two models + the original-article read + the item list, P11.
- **standard (DEFAULT)** — P0, three plain reads + the original-article read + the item list, P11.
- **deep** — four plain reads + the original-article read + the item list + the P1–P9 checklists by hand + the P10 completeness critic + an attempt to refute every must-level finding.
- **prepare** — deep + preparation mode: the user wants a package PREPARED (thesis to journal, Stage 2 of a Registered Report, a revision round), not only checked. Follow `references/stage2-and-thesis-prep.md`, `references/code-standard.md` (reproducible code and data, blind recompute) and, when figures are redrawn, `references/figures.md`. Ask your questions in one batch at the start, then run.

## Proof stage (accepted paper, journal proofs, version of record)

When the paper is accepted or in proofs, the accepted text is frozen. (1) Still make the review copy, but give every must-fix also a **proof correction** row in `PROOF-CORRECTIONS.md`: source location, `currently reads` → `please change to`, and the proof page when known. (2) Only errors of fact are corrections: numbers, statistics, labels, references, cross-references, contradictions, wrong claims. Wording, style and new analyses go to a "Not changed at proof" list with no tracked change, because journals refuse rewrites at proof. (3) Pass every file of the accepted version and compare any content that occurs in two of them: the typesetter may have used either.

## Inputs and two HARD GATES (`references/mv-inputs-and-gates.md`, read at P0)

List the inputs before checking and name what is missing: manuscript, supplementary, reply letter, analysis output (`.html`/`.Rmd`/`.omv`/`.R`/data), pre-registration, target article PDF, type of project (`references/intake.md`). If the target article is missing, ask the user for it, or use the `article-finder` skill if it is installed.
- **Provenance gate — STOP.** Class the analysis output as VERIFIED (recorded checksums of script, data and output still match, with R version and exit 0) / UNVERIFIED / NONE. With UNVERIFIED or NONE you may NOT report PASS or FAIL for any check of numbers: rebuild the analysis from the raw data (`references/code-standard.md`), or report `INCONCLUSIVE` and name what is missing. A caveat is not a gate: "not authoritative, but using it anyway" is the point at which to stop. If the code was run by hand, line by line, recompute everything. If there is a simulated or pilot dataset, recompute on BOTH, number by number.
- **Text written by somebody is not evidence**: prose, code comments, READMEs, file names and earlier reports are claims to check.
- The recipe for each kind of error, and the edit it leads to, is in `checks/registry.yaml` (`references/mv-rubric-and-tools.md`).

## The item list, made WHILE the plain reads work (`references/mv-item-list.md`, read at step 3)

`python I make --out O` runs the checking programs on every document and lists what somebody must answer for: each number with a decimal point found in no source, each proposal of a program, each figure, each eta-squared interval, each program that failed to run, and whatever a program says it could not settle. `build` refuses while one is unanswered, and code writes the sentences the report makes about coverage. Eta-squared takes the **90% interval**: code recomputes the bounds and moves number and label together; never relabel one to 95%. This is a convention and the default: eta-squared cannot be negative, and its 90% interval is the one that matches a two-sided alpha of .05.

Three other open tools are connected, where they are installed: **effectcheck** (R: p values, effect sizes, intervals), **citelink** (Node: citations against the reference list) and **referencecheck** (Node: retractions and expressions of concern). A fourth, **docpluck** (Python), reads the cells of tables. `make` runs them on every Word file (`references/mv-rubric-and-tools.md`). A tool that is missing or fails is reported as NOT RUN. Their findings are proposals to settle at the source, like those of any program.

## How a run works: plain reads find, code merges, you settle (`references/mv-plain-reads.md`, read at P0)

A checklist finds what somebody already thought of. So fresh sessions do the finding, blind to this skill, its checks, each other and you.

1. **P0 — Intake.** Discover the inputs; **class the provenance (hard gate)**; get a missing target article first; create the `Revision/…` folder (`references/intake.md`). Before you call anything missing, record for each script which data file it LOADS, when it was made and by whom, and say which one is final and why. **Ask the user when the history is not clear from the files**, and whether the code was run by hand.
2. **Prepare and start the reads, before you read the manuscript yourself.** `python R prepare --out O --depth <quick|standard|deep|prepare> --main M.docx --supp S.docx --analysis ... --prereg ... --target ... --materials ... --reply ...`, then `python R start --out O --n 3` (quick 2, deep/prepare 4). `prepare` also writes the list of stages: `python G list --out O`. Give each stage a line of its own in your plan, and copy the output of `list` into any summary of the conversation. With `--target` one more read checks every statement about the original article against its pages; a paper without one needs `--no-target "<none exists, or where you looked>"`. The models take turns (setting `read_models`, at least two different ones). Pass EVERY document (.docx, .pdf, .html, code and text are converted for you). A file listed as NOT IN THE PACKAGE: export it to text and prepare again; only if that is impossible name it under "What was NOT checked", and the verdict is then at most PARTIAL.
3. **While they run (10–17 min), do only what a text read cannot.** `python I make --out O`; answer every item in `O/items-decisions.yaml`; open every figure, which `make` saves as an image. For the focal results compare number AND label with the output row (`references/numbers-trace.md`); save what you compute in `Revision/<timestamp>-manuscript-verify/computed/` so that it can be quoted. Rebuild the analysis when the provenance gate demands it. `standard` does NOT hand-read the documents against the checklists, and neither does `quick`.
4. **Collect.** `python R wait --out O` (exit 3 = still running, call it again), then `python R collect --out O` → `reads.yaml`. Replace a refused read with `start --add --n 1`, wait and collect again. If usable reads by two different models cannot be had, the verdict is INCONCLUSIVE.
5. **Settle every pooled finding, whatever its grade,** with the source open, in `O/decisions.yaml`: `decided_by` (the model you are, for example `opus`), `confirmed`, `merge`, `change`, `unsettled`, `refuted`, and `added` for findings of programs and of your own tracing. Listing a finding under `confirmed`, `merge`, `change` or `added` states BOTH that the error is real AND that the correction is right, each checked at the source. What the sources do not settle, or only the authors can supply, goes under `unsettled` and ships as a comment, never as a change. Merge the same defect as `{keep, same, also}`: `same` = the kept correction covers it completely, `also` = it needs its own; never merge two defects because they share a place. `where` names every paragraph to correct, in every document, and nothing else. Then three checks, each `--out O --decisions O/decisions.yaml` (exit 3 = call again): `python R covered` first, a fresh reader asked whether the authors will still be told every separate error of each report you merged or reworded; then `python R wording`: does any correction claim more than its evidence shows; then `python R second`: a model other than `decided_by` checks, in the source files, every must-fix you refute, downgrade or correct differently, and every part you set aside.
6. **Build.** `python R build --out O --decisions O/decisions.yaml` → `FINDINGS-FINAL.yaml`: the ONE list from which ISSUES.md, the `-AI` copies and the verdict are made. Every place of every correction has its own id (`F-012-a-m321` = main text, paragraph 321; `s` = supplementary). It refuses anything undecided, unsourced or not agreed, an open item (`python I status --out O` lists them) a new number that is in no source, and a manuscript that was changed after `prepare`. It writes `COVERAGE.md`: copy it unchanged to the top of ISSUES.md, and claim no check beyond it.
7. **Deliver, then prove it arrived.** Every edit's id is its place's id (several there: `F-012-a-m321-2`); every listed place gets an edit, or is named under the edit that repairs it (`python R fold`). `python I edits --out O --doc main|supplementary --into <your edit list>` adds the code-made ones. Run `python <skill>/engine/tools/redline.py SOURCE.docx edits.yaml COPY-AI.docx --source-root <project>`, so that each replacement's quote is checked in its source, then `assets/finish/finish_copy.py`, and write ISSUES.md with `assets/finish/make_issues.py`. Then `python R delivered --out O --delivery <each -AI copy>.delivery.json --issues ISSUES.md`: exit 0 or the run is not finished. A place where nothing should change needs a reason in `--waive`, repeated in ISSUES.md. With `--report-only`, or when the paper is a PDF or LaTeX file, there are no copies: write ISSUES.md with every correction as before → after and run `python R delivered --out O --report-only --issues ISSUES.md`. On success it removes the private text folder; if the run stops early, run `python R clean --out O`.
8. **Enter every stage as you do it, and before the last `delivered`.** Read its rules only with `python G read --out O STAGE`, never with a cut: a step that stands below the cut is a step nobody sees. Then `python G done --out O STAGE --words W --evidence FILE ... --what "..."`, or `na` with a reason when this paper does not need it, or `notdone` with a reason when it was not done. After the copies are made: `python G copies --out O MAIN-AI.docx SUPP-AI.docx`; stages about the finished text go stale when a copy changes later, and are done again for what changed. (With `--report-only` there are no copies: add `--report-only` to `done` for those stages.) `delivered` refuses while a stage is open without a reason, or when the report lacks the block in `O/STAGES.md`, and accepts nothing better than PARTIAL while one is not done.
9. **P11 — Verdict, output, lessons.** Give `verdict=PASS|FAIL|PARTIAL|INCONCLUSIVE`. One must-level defect in the authors' version ⇒ FAIL, also when it was there before; `delivered` then accepts no better verdict, and it accepts no report without one. Fewer usable reads than the depth asks for, an unsettled must-fix, a document that no read opened, or anything that COVERAGE.md calls NOT CHECKED or NOT RUN ⇒ never PASS, at most PARTIAL (a program that the user switched off with the setting `skip` is still named as not run, but does not lower the verdict). No usable reads by two different models ⇒ INCONCLUSIVE. Then write down what the skill missed (last section).

**Checklists P1–P9** (P1 hygiene, P2 numbers-trace, P3 consistency, P4 references, P5 reply letter, P6 target fidelity, P7 pre-registration, P8 scorecard, P9 writing; full text `references/mv-phases.md` and each phase's own file): `deep` and `prepare` run them in full AFTER `collect`; they make the scorecard and the tables for the target article, the reply letter and the deviations, and what they find enters through `added`. In `standard` they are the recipe for settling a finding of that kind, and those tables are listed as not made. P7 holds at every depth: a registered analysis that was not run or not reported gets COMPLETED (run it and report it, or name the exact input that is missing) and is never described as done when it was not. **P10 — Completeness critic (deep):** "which document, claim, citation or dimension did nobody verify?" Unchecked is a gap to look into, never a pass.

## Output in `<project>/Revision/<timestamp>-manuscript-verify/`: HARD GATES (read the named file when you write)

- **One complete pass, never a partial one**: a full set of reference values (every group × measure, every test, every correlation); every extracted claim gets a verdict and the counts add up; write down what you did NOT check; compare rounding by tolerance `|computed − printed| <= 0.5×10^−decimals`. **A rebuilt document must not lose content**: compare old and new, and decide on every missing passage BEFORE you report any other gate as passed. → `references/mv-gates-completeness.md`
- **Labels derived from numbers are statistics**: recompute every "replicated" or "supported" label from the reported statistics; an effect size without a sign cannot show "opposite". No comment asks the authors for work that the tool could have done. → `references/mv-gates-classification.md`
- **EVERY finding ships as a tracked change** in the review copy, within the limits above; a finding with no text to change ships as a comment. A `replace` edit needs `source`, `source_ref`, `source_quote`; a mechanical fix (spelling, punctuation, spacing, a doubled word) that touches no digit, statistic, symbol, name or technical term is sourced by the sentence itself - `source: document`, `source_ref` its location, `source_quote` the text as it stands. One entry per occurrence, never a blanket replacement. The comment gives CHANGE, WHY and EVIDENCE (quoted). The counts of `redline.py` must add up; a tool may only ADD (`engine/tools/preservation.py`). → `references/mv-gate-tracked-changes.md`
- **Every quote must be found again or the report does not ship**: extract each quote fresh, word for word; a quote that fails is **deleted, not softened**. Locations must be usable by a person (`file.docx, paragraph 183`). **The report opens with** the files read, the source of truth and its provenance class, how many reads ran and by which models, what was checked, and what was NOT checked. Templates in `templates/`. → `references/mv-report-format.md`

## A second model on risky changes (`references/mv-cross-model.md`)

`python R second` covers the read findings. For everything else that changes a reported statistic, effect size, interval, p or N, contradicts the reply letter, or rests on a recreated analysis, ask a model other than the one that proposed it, AFTER the list of issues is drafted and BEFORE you write the fix. It gets only a self-contained evidence pack and answers `VERDICT: AGREE|DISAGREE`. An empty answer is not a clean review.

On DISAGREE, settle it from the evidence and not by who proposed it: read the source again and, outside a Discussion owned by a co-author, where a disputed rewrite goes to the Discussion review file, ship the best-supported reading as the tracked change. Its comment gives every position and the resolution, marked `⚖ disputed`, and the summary lists it. Where evidence cannot settle the question, because it is a choice only the authors can make (which composite to report, a framing), the comment says it is the authors' decision, a provisional best change still ships, and the item is listed under Authors' decisions. Every finding is a HYPOTHESIS until you have reproduced it.

## Lessons (last step of every run; `references/self-learning.md`)

Write what the skill missed or got wrong to `lessons.md` beside the user's `config.yaml`, and read that file at the start of the next run. Describe the KIND of mistake in general words. **Never put manuscript text, results, titles or names in it.** Nothing is sent anywhere. Do not change the skill's own files during a run.

Anyone who changes the rules of this skill (this file, `references/`, `templates/`, `checks/`) runs `python <skill>/bin/rule_lint.py` afterwards: it fails when a rule contradicts the ones above, or when the measured prompt of the reads was changed.
