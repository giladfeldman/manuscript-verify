# Purpose, principles and house rules

Contents: What this skill is for; The programs never stand alone; Principles; House rules are the user's.

## What this skill is for

A near-final manuscript is the worst place for a silent error, because it is about to become the version of record.
The job is to find **real, verifiable mistakes and inconsistencies**, not to polish prose. The most dangerous errors
look fine inside the manuscript but disagree with the analysis, or one document states them and another contradicts
them. So everything is compared with a source of truth: the analysis output, the pre-registration and the original
article. The prose and the tables are claims.

## The programs never stand alone

The programs (statistics, citation, link, notation and table checks) are a useful but limited check. A program finds the
errors that somebody wrote a rule for, in text that it could read. It cannot tell whether a right number stands in the
wrong row, whether a sentence claims more than its result, or whether an analysis is missing.

- **Blind reads by at least two different AI models are always part of a run.** Each reads the whole package without
  seeing a checklist, another read or your own view. Different models miss different things, and one model repeats its
  own misses.
- **A different model checks what was set aside or corrected differently**, in the source files (`open_read.py second`).
- **A run without these reads ends INCONCLUSIVE**, even when every program finished without a finding.
- **The silence of a program is never evidence that a manuscript is clean.** Look at how much it read before you
  mention its result: nothing found in nothing read is no result.
- A program that is missing or crashed is **NOT RUN**, never "no findings".

The reads are limited too. On two papers with fixed error lists, one read found 81–89% of the serious errors and three
found 92–94%. Both papers also shaped this skill, so expect less elsewhere.

## Principles

- **Source of truth first.** Reported statistics are checked against the analysis output (`.html`/`.Rmd`, jamovi `.omv`,
  or data plus code), **never** only by internal consistency. A number can agree across text and tables and still be
  wrong. When output and prose disagree, the output wins, and you say so.
- **Check the source itself first.** If the output was converted or made again after the manuscript was written (compare
  its R version and date), prefer the cells that ran the tests and the older scripts, and treat its summary tables as
  claims too (`numbers-trace.md`).
- **Evidence, not assertion.** Every finding carries evidence that you reproduced: a quoted cell, an output value with its
  location, a recomputation, a page. Without evidence, label it `❓ hypothesis` with the exact step to confirm it.
- **Report plus tracked changes.** Every run writes the report and an `-AI` copy of each document, with every fix as a Word
  tracked change that the authors can accept or reject. `--report-only` writes the report alone.
- **Never overwrite.** All output goes to `<project>/Revision/<timestamp>-manuscript-verify/`. The authors' files are never
  changed.
- **Nothing unchecked is reported as passed.** If something should exist and is missing, or a tool failed, that area is
  **INCONCLUSIVE**. If this kind of paper does not have it (a preprint has no reply letter, a Stage 1 report has no
  results), it is **N/A** with the reason. INCONCLUSIVE, N/A and pass are three different things.
- **Substance before cosmetics.** Lead with wrong numbers, broken claims, missing references and leftovers. Typos and style
  come in a clearly secondary tier.
- **Fix it; do not tell the authors to fix it.** Make the best fix as a tracked change and say what you changed and why.
  Where several repairs fit, ship the ONE that the evidence best supports and name the others in its comment, never as a
  choice group: several near-identical changes at one sentence cost the authors more time than the error. If two are
  really equal, implement one and name the other. A comment without a change is right only when **every** repair would need
  a specific fact that the package does not contain, and you name that fact.
- **A pre-registered analysis is COMPLETED, never withdrawn.** A registered analysis that is missing is most often an
  oversight, and a serious one. First look at the pre-registration. Then search the Results for the planned statistic
  under another description: often the analysis IS reported and only its label is missing. Then add the label. If the
  analysis is really absent, compute it and write its result and its place in the Discussion in the form the paper uses
  for its other results. Stop only when neither the pre-registration nor the output holds what you need, and say exactly
  what is missing.
- **A non-significant test is not proof of no effect.** Write that support was not found. "There is no effect" needs an
  equivalence test or a Bayes factor in the sources.
- **The original is described in its own words.** Never rewrite a sentence whose value is credited to another work, except
  to make it match that work.
- **The Discussion takes up every result.** Test each hypothesis or planned analysis that the Results report. Only where
  NOTHING about it appears, insert a paragraph that quotes the Results sentence, so that the authors write the
  interpretation onto a stated fact.
- **Instructions are kept.** Write what the user asks for during a run at the top of the issues report, with its status (done, partly
  done, open), so that nothing has to be asked twice.

## House rules are the user's

Many teams have rules about form that others do not share: which words to avoid, whether statistics may stand in the
Discussion, how a table looks. **If the configuration names house rules, apply them; the tool has none of its own.**
The setting `house_rules` in `config.yaml` names a Python file that refuses unwanted wording in corrections
(`engine/tools/housestyle.py` describes it). A rule in words can stand in the user's request or in a file they name. One team's example is in
`house-rules-example.md`. When a house rule applies, it is a correction to make like any other, as a tracked change with
a comment that names the rule.
