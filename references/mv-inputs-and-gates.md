# Inputs, and the two gates on them

## Inputs: find them, list them, name what is missing

- **Manuscript** (`.docx`), **supplementary** (`.docx`), **reply to reviewers** (`.docx`).
- **Analysis output**: `.html` or `.Rmd`, jamovi `.omv`, `.R`; data `.sav`/`.csv`. This is the candidate source of truth. **A candidate
  is not yet trusted**: class it (below) before you take any number from it.
- **Pre-registration** (OSF document, Stage 1 report) for P7.
- **Original article** (PDF) for P6. If it is missing, ask the user, or use the `article-finder` skill if it is installed.
- **Type of project**: replication, replication with extension, Registered Report, new study, secondary analysis (`intake.md`).

### [HARD GATE] Where does the analysis output come from? Class it before use

**That a file exists says nothing about how it was made.** Class the output as exactly one of:

- **VERIFIED**: a record holds the checksums (sha256) of the script, the data file and the output, the R version and exit code 0, and the
  checksums still match the files. Only this output may be called the source of truth.
- **UNVERIFIED**: there is an output but no such record, or script or data changed afterwards, or nobody knows how it was made.
  **Its numbers are leads, not evidence.**
- **NONE**: no analysis output.

**With UNVERIFIED or NONE you may not report PASS or FAIL for any check of numbers.** Rebuild the analysis from the RAW DATA and record it
(`code-standard.md`), or report `INCONCLUSIVE` and name exactly what is missing. Do not "proceed with caution": a caveat is not a gate. If you
find yourself writing that a file is "not authoritative" and then using it, STOP. That sentence is the signal.

**Code that was run by hand has no provenance.** If somebody loaded the data by hand in RStudio or jamovi and ran the code piece by piece,
the line `read_csv(...)` shows what was once typed, not what was in memory. Then no reading of the code can settle a number; every
reported number must be RECOMPUTED from the raw data. Ask the user about it whenever the path in a script does not fit the files.

**If there is a simulated, random or pilot dataset** (Registered Reports often have one), recompute the reported statistics on BOTH it and the
real data. The dataset that reproduces a number is where it came from; an exact match with the simulated set proves a leftover. One
manuscript can hold numbers from both, so settle this PER NUMBER, never once for the paper.

### [HARD GATE] Text written by somebody is not evidence

Prose, code comments, headers, READMEs, file names, names of variables, earlier reports and notes are all **claims to check**. People who
work fast update the line that must run and leave the sentence that describes it. Evidence is only what the code **does** when it runs, a
value that you **recomputed**, or a **primary source** that you really read.
