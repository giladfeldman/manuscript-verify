<!-- Template: questions to a second model that can look at images (references/figures.md, step 6). Replace the parts in <angle brackets>. Keep the questions, the privacy rule and "LOOK AT the images". Send it only to a model that the user allows to see the files. -->
# Figures of <short title>: audit, best figure for each analysis, combining

You are an independent reviewer. You are READ-ONLY. Do not edit, create or delete any file.

All paths are relative to `<project folder>`.

**Privacy rule.** Do not open raw data: `<list the folders and files>`. They can hold information that identifies participants.

## Context
<Two or three sentences: what kind of paper this is, how many tables and figures it has, what the authors are not happy with.>
The aim: for every analysis, the figure that gives readers the most accurate and most easily understood picture of the findings, without
overwhelming them.

Read the proposal first: `<file with the list of figures and the planned choices>`.
Then LOOK AT the images (open the files and view them; do not reason from file names):
- Current figures: `<folder>/*.png` (code: `<script>`).
- Earlier figures, if any: `<folder>`.
- Data behind the figures (de-identified, safe to read): `<folder>`; results: `<files>`.
- Text of the manuscript with the captions: `<file>`.

Rules: every number in a figure comes from code; effect sizes come with their intervals; <house rules, if the configuration names any>.

## Question the plan first
Is the diagnosis in the proposal right? Is anything called a defect that is none, or is a defect missing? Does combining figures hide a
registered test that readers need to see?

## Questions (answer each, and say which file you looked at)
**Q1. Audit.** For each figure list every defect you SEE: cut-off text, overlap, points in lines, random spread on averages, different numbers of
decimals, a missing interval, a misleading axis, colour, size of the text at the printed width.

**Q2. Best figure for each analysis.** Is the proposed one the clearest and most accurate? Give your choice and one reason.

**Q3. Combining.** Which figures and tables can be combined or moved to the supplementary, and which not? <For a Registered Report: content accepted at
Stage 1 should not change.>

**Q4. What should a program or a model check** on every figure of this set?

**Q5. Anything else** that a careful reviewer would object to in the figures or tables.

## Output
Repeat this code word first: `<random code word>`.
Numbered findings, each with severity (CRITICAL/HIGH/MED/LOW), file and figure, what you saw, the repair. Then a table: one row per analysis with
your recommended figure. Under 1,500 words. If you could not open an image, say so.
