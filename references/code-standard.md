# Code and data that others can run again (preparation mode, and whenever the analysis has to be rebuilt)

What "reproducible, commented and documented" means here. Folder names and packages are suggestions; the rules are not.

## Layout (inside the project's analysis folder)

```
Data analysis/
  README.md                     how to run it, what each file is, how to check it, known limits
  <study>-analysis-vN-AI.Rmd    ONE script that runs from the raw data to the end
  <study>-analysis-vN-AI.html   its output, with the checksums of script, data and output and the R version
  renv.lock, package-versions.csv   exact versions; packages from GitHub pinned by commit
  data/        raw export (private) + de-identified copy for sharing + codebook.csv
  output/*.csv EVERY reported number, one tidy table per table or group of claims
  figures/     the original plots: kept, never deleted; new ones go into a folder of their own (`figures.md`)
  AI-verification-v1/   the blind recompute (below)
```

## Rules for the script

- Never install packages without asking: check, stop, and list what is missing.
- Relative paths only; `set.seed()` before anything random (bootstrap, Bayes factors by sampling).
- One comment above every chunk: hypothesis, IV, DV, design, test, the section and table it feeds, and its status (registered confirmatory /
  registered non-confirmatory / exploratory).
- Mark every departure from the registered script with `# [Dn]` and a reason in one line. These marks are the code side of
  the deviations table.
- An analysis done in another program (jamovi, JASP, a web app) is done again in R in the same script and compared with that
  program's values (REPRO-EXTERNAL-TOOL-01).
- Composite scores name their item columns one by one (QUAL-DO-COLS-01). Every setting is applied to the data object that the model really uses
  (CODE-WRONG-OBJECT-01).
- Write each reported number to `output/*.csv` at full precision. Edits to the manuscript are made from those files, never
  typed by hand. A new version of the script must reproduce the earlier files exactly, except for intended changes.
- Run it the way the authors ran it. If a small wrapper script starts the analysis, run the wrapper: a filter that seems to be missing may
  be there.
- `sessionInfo()` at the end. Run it without interaction (`Rscript -e "rmarkdown::render(...)"`) and look at the exit code of Rscript itself.

## Rules for the data

- The raw export stays untouched. The analysis file is made from it by code; a file "completed by hand" needs the code that makes it.
- The shared copy is de-identified (DATA-PRIVACY-01): no IP address, location, platform ID, e-mail, name, or free text that identifies
  somebody. Keep the code that removes them.
- Codebook: variable, label, values, study or condition, raw or derived.

## Blind recompute (REPRO-TWOPATH-01)

A fresh subagent gets ONLY the de-identified data, the codebook and the text of the pre-registration: no script, no manuscript. It writes its own
analysis. A short program compares its values with `output/*.csv` by tolerance and reports how many of how many agree. Settle every
difference before you change a number in the manuscript.
