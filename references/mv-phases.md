# The checklists P0 to P11 in full

**These do not do the finding.** The plain reads do (`mv-plain-reads.md`). P0 and P11 run always. P1–P10 run in full in `deep` and
`prepare`, after the reads are collected. In `standard`, P2 runs as the item list (`mv-item-list.md`) plus a comparison of the focal
results, and the rest are recipes for settling a finding of that kind.

Read the file named at each phase for the commands.

- **P0 — Intake.** Read the settings and lessons (`self-learning.md`). Find the inputs. **Class the provenance of the source of truth (hard
  gate).** Choose the depth. Create the `Revision/…` folder. `intake.md`.

  **Look at the history of the files before you decide that anything is missing.** Real projects collect several copies of the "same" script,
  in folders for the pre-registration, the data and the manuscript, from different stages. For each copy record: which data file it LOADS
  (the line that runs, not the comment), when it was made, by whom or by which process, and how it relates to the others. Then
  say WHICH one is final and WHY. **Ask the user when the files do not show it.** Folder names mislead: the final analysis may sit in a
  folder called "Datasets", and the script beside the manuscript may be a later conversion of it.

  Ask also: **was the code run by hand?** If yes, the paths in it prove nothing and every number needs a recomputation. An earlier
  conversion of the code by an AI, without a record of checksums, is UNVERIFIED: neither "missing" nor "the source of truth".
- **P1 — Submission hygiene.** Leftover tracked changes, comments, placeholders, empty "link here" lines; gaps in the numbering of figures
  and tables; references to exhibits that do not exist. `hygiene.md`.
- **P2 — Numbers-trace (core).** Build a table of true values from the analysis output. Then: (a) every reported number → a value in the
  output; (b) every value in the output → a place in the manuscript (the **findings comparison**); (c) **descriptive tables cell by
  cell**, with percentages recomputed; (d) a **matrix text ↔ table ↔ table** for N, df, statistic, effect size, interval, %. effectcheck, if
  installed. `numbers-trace.md`.
- **P3 — Consistency inside and across documents.** Sample sizes (recruited − excluded = analysed; the groups add up). Identifiers, software
  versions, dates and Ns agree in manuscript, supplementary and reply. `consistency.md`.
- **P4 — References and citations.** Cited ↔ listed in both directions; two entries with one DOI; retractions; a sample of
  whether citations support their claims. `references.md`.
- **P5 — Reply letter ↔ manuscript.** Every "we changed / added / clarified X" is really in the current manuscript; quoted passages match; no
  repair contradicts another. `reply-letter.md`.
- **P6 — The original article.** Every statistic and claim credited to the original, against its PDF: sample sizes, percentages, tests, the
  exact groups compared. `target-fidelity.md`.
- **P7 — Pre-registration and deviations.** Method, analysis and exclusions against the registration; every undocumented deviation is a
  finding; the deviations table is complete; what was registered and is missing gets COMPLETED. `prereg.md`.
- **P8 — Scorecard.** Fill the rows that apply, with status, evidence and repair. `scorecard.md`.
- **P9 — Writing and coherence.** Does the Discussion follow from the results and not only repeat them (WRITE-COHERENCE-01)? Is the Introduction
  still right given the results? Do the methods match what the results report? Does the Abstract carry the main effects with
  intervals and the verdict (WRITE-ABSTRACT-01)? Does any claim go beyond its evidence, and are the limitations named (WRITE-DISC-01,
  WRITE-LIMITS-01)? Keep these findings clearly apart from the errors of substance; they are usually should-fix. This skill checks. It does
  not rewrite a paper to sound better.
- **P10 — Completeness critic (deep).** Ask: "Which document, table, claim, citation or dimension did I not really verify?" An unchecked area is a
  gap to look into, not a pass.
- **P11 — Verdict, output, lessons.** Give `verdict=PASS|FAIL|PARTIAL|INCONCLUSIVE`. A run without usable reads by two different models is
  INCONCLUSIVE. Write the output, then the lessons (`self-learning.md`).
