# Kinds of mistakes that came back

## Contents
- A. Numbers against the source of truth
- B. References and citations
- C. Reply letter
- D. The original article
- E. Leftovers
- F. Pre-registration and Registered Reports
- G. Analysis code and data
- H. Text and labels

Mistakes met in real manuscripts, in general words. **Read this at the start of a run, after you have started the blind reads, and look for
these while you settle the findings.** Never give this list to the reads: they have to stay blind. Your own additions go into your
`lessons.md` (`references/self-learning.md`), never with text or names from a manuscript.

Form of an entry: `- **kind of mistake** — detect: <how> — check: <id in registry.yaml>`. (★) = met in three or more manuscripts.

## A. Numbers against the source of truth
- **A column of a descriptive table holds the TOTALS or another condition.** detect: compute % = count/condition n; if it implies the grand
  total, it is the total column. check: TRACE-DESC-01
- **The N of a test is the full sample, not the subset analysed.** detect: match N and df with the rows the code used. check: TRACE-N-01
- **An effect size or interval in the text matches neither the table nor the output**, often raw against adjusted, or an old value. check: TRACE-CODE-01,
  TRACE-CONSIST-01
- **One contrast has different statistics, or different intervals, in two tables.** detect: matrix text ↔ table ↔ table. check: TRACE-CONSIST-01
- **A reliability contradicts the code or the manuscript's own table.** detect: compute it again; mind reverse-scored items. check: TRACE-RELIABILITY-01
- **The level of an interval is wrong** (90% bounds under a 95% label, or the reverse). check: TRACE-CILEVEL-01. False alarm to avoid: some packages give
  one-sided intervals for eta-squared.
- **An estimate lies outside its own interval.** detect: test every pair. check: STAT-CI-CONTAINS-01
- **Different N and df for the same group in different tables.** check: TRACE-N-01, TRACE-CONSIST-01
- **Values of an earlier sample survive** after the main sample changed. detect: search for the old N. check: TRACE-STALESAMPLE-01
- **"p < .001" where the output gives .001 or more.** detect: compute p again. check: COH-PVAL-01
- **A percentage is given for one event and counted for another** (not choosing one option printed as choosing the other). check: TRACE-PCT-MEANING-01
- **A Bayes factor is read in the wrong direction.** check: STAT-BF-DIRECTION-01
- **p copied from the F column; a Welch t with Student df.** check: STAT-PCOL-01, STAT-WELCH-DF-01
- **Cramér's V printed as negative**; V has no sign. detect: say the direction in words.
- **A continuity correction in some 2×2 tests and not in others**, from package defaults. detect: read the setting in every call and say which was used.
- **A p value ten times too large or small** through a lost zero. detect: compute it again. check: COH-PVAL-01

## B. References and citations
- **Cited but not in the list (★).** check: CITE-XREF-01
- **In the list but never cited (★)**, often because the text moved to the supplementary. check: CITE-XREF-01, CITE-ORPHAN-01
- **The year differs from the list or from the work itself (★).** check: CITE-YEAR-01
- **Two entries share one DOI.** check: CITE-DUP-01

## C. Reply letter
- **The reply claims a change that is not in the manuscript.** check: REPLY-CLAIM-01
- **The reply quotes a passage that has changed since.** check: REPLY-QUOTE-01
- **Internal notes between authors are left in the letter.** detect: search for names in brackets. check: HYGIENE-PLACEHOLDER-01

## D. The original article
- **The right number with the wrong comparison group.** detect: check the group, not only the number. check: TARGET-FIDELITY-01
- **The design or procedure of the original is described wrongly**, also in text that a new co-author added. detect: every claim about the original against its
  Method section. check: TARGET-FIDELITY-01
- **The size of an original effect is described wrongly** ("small" for a large d). detect: compute d from the printed t. check: TARGET-FIDELITY-01
- **Items of a scale are pasted under the wrong label.** check: TARGET-FIDELITY-01
- **Statistics of the original that its own means, SDs and Ns make impossible.** check: TARGET-FEASIBLE-01

## E. Leftovers
- **Tracked changes still open; comments left (★).** check: HYGIENE-TRACKCHANGES-01, HYGIENE-COMMENTS-01
- **Placeholders such as [INSERT LINK], [XXXX], "found on:" (★).** check: HYGIENE-PLACEHOLDER-01
- **References to figures or tables that do not exist, or that hold something else; gaps in the numbering.** check: HYGIENE-XREF-01
- **Notes copied from a template** that explain stars or columns the table does not have. check: EXHIBIT-NOTE-01
- **Thesis front matter in a journal submission (★).** check: FRONT-THESIS-01

## F. Pre-registration and Registered Reports
- **Values from the SIMULATED data in the final manuscript.** detect: compare with the simulated results; look for df that fit no real model. check: PREREG-SIM-LEAK-01
- **A design choice registered for SOME studies is described as registered for ALL.** detect: open every registration that the sentence covers.
- **The main sample was changed without a deviation entry.** check: PREREG-SAMPLE-SWITCH-01
- **A registered test was dropped and the accepted plan rewritten to match.** check: PREREG-STAGE1-TEXT-01
- **A correction for multiple comparisons was promised without naming the tests.** check: PREREG-CORRECTION-FAMILY-01
- **The "pre-registration" link opens a file, not a frozen registration.** check: PREREG-LINK-FROZEN-01
- **The survey was changed after acceptance and the deviations table does not say so.** detect: compare the survey files. check: PREREG-DEV-01
- **A hypothesis is "supported" under a rule that nobody stated.** check: HYP-RULE-01
- **A hypothesis is tested in the wrong direction, or an opposite effect counts as consistent.** check: REPEVAL-DIRECTION-01

## G. Analysis code and data
- **The output was made again after the manuscript was written**, so its summary tables are not reliable. detect: compare R version and date.
- **Bootstrap or sampling without a seed.** check: TRACE-SEED-01
- **A statistic from the wrong model**, because code was copied. check: TRACE-BF-MODEL-01
- **A reported value whose model is never printed.** check: TRACE-SUPPRESSED-01
- **A claim computed in a web tool with no code.** check: REPRO-EXTERNAL-TOOL-01
- **An effect in the output that the paper does not report**, in a paper that finds "no support anywhere". check: TRACE-UNREPORTED-SIG-01
- **Columns with the order of display summed into a scale.** check: QUAL-DO-COLS-01
- **Settings applied to another data object than the one analysed.** check: CODE-WRONG-OBJECT-01
- **p values corrected twice.** check: STAT-DOUBLE-ADJUST-01
- **Identifiers of participants in shared data.** check: DATA-PRIVACY-01
- **A "missing" filter that really runs in a wrapper script**: a false finding. detect: run the analysis the way the authors ran it (`references/code-standard.md`).
- **A text export that loses citations made by a reference manager.** check: EXTRACT-SDT-01

## H. Text and labels
- **Software versions differ between sections, or from what ran.** check: REPRO-PKGVER-01
- **A required N differs by one between manuscript and supplementary.** check: TRACE-CONSIST-01
- **Results text contradicts its own p value, table or Abstract.** check: DERIVED-CLASS-01
- **The Abstract sums up an analysis with another test than the registered one.** check: WRITE-ABSTRACT-01
- **The Discussion claims a mechanism that the design cannot test.** detect: name the condition that would show its absence.
- **The title claims more than the evidence shows.** check: WRITE-DISC-01
- **A sentence copied from another paper names the wrong phenomenon.** detect: does each effect named in the Limitations occur in the Introduction? check: WRITE-COHERENCE-01
- **Typos that change the meaning**: doubled words, unmatched parentheses, labels of two studies swapped.
- **A price, wage or rule quoted for a date before it applied.** detect: date of data collection against the date it started.
