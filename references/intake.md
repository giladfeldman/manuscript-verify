# P0 — Intake & extraction recipes

## Discover artifacts (from the project root / target dir)
```bash
# manuscripts, supplement, reply letter
ls -la *.docx
# analysis output (source of truth) and data
find . -maxdepth 3 -iname "*.Rmd" -o -iname "*.html" -o -iname "*.omv" -o -iname "*.sav" -o -iname "*.R" 2>/dev/null
# pre-registration and target article
find . -maxdepth 3 -iname "*prereg*" -o -iname "*registration*" -o -iname "*target*" -o -iname "*.pdf" 2>/dev/null
```
Heuristics for which docx is which: filename ("supplement", "reply"/"response"/"decision"), and content
(a reply letter has reviewer text + point-by-point responses; the supplement has S-tables / TOP checklist).

## Detect the type of project
- **Project type** (REPL / REP-EXT / RRR / RR / NOVEL / SECONDARY): look for an explicit declaration; else
  infer (RR/RRR if a Stage-1 / PCI-RR snapshot / in-principle acceptance is referenced; REP-EXT if an
  extension/added condition exists; REPL if a close replication only).
- The abbreviations: replication, replication with extension, registered replication report, Registered Report, new study,
  secondary analysis.

## Extract text (once, into the run folder)
```bash
# DOCX → markdown (final, tracked changes accepted = default)
# read big documents in parts; pandoc output is deterministic so line numbers are stable
pandoc "Main manuscript.docx" -t markdown 2>/dev/null | sed -n '1,470p'
# wider columns when a table looks mis-split
pandoc "Main manuscript.docx" --columns=200 -t markdown 2>/dev/null | sed -n '1,40p'
# PDF (target article) → keep layout for tables
pdftotext -layout "target.pdf" - 2>/dev/null | sed -n '1,150p'
```

## Surface tracked changes & comments (hygiene precondition — P1)
```bash
# tracked changes still present?
pandoc file.docx --track-changes=all -t markdown 2>/dev/null | grep -nE '\{\.(insertion|deletion)'
# leftover comments? (separate from tracked changes)
unzip -l file.docx | grep -c comments.xml
unzip -p file.docx word/comments.xml 2>/dev/null | tr '>' '>\n' | grep -iE "w:t|w:author"
```

## Create the output dir (never overwrite source)
```bash
TS=$(date +%Y%m%d-%H%M%S 2>/dev/null || echo run)   # if date unavailable, ask the user for a stamp
mkdir -p "Revision/${TS}-manuscript-verify"
```
Everything the run makes lives under `Revision/`. Never edit the authors' files.

## Record the provenance of the analysis output
An output counts as VERIFIED only when a record says which files made it and those files are unchanged (`mv-inputs-and-gates.md`):
```bash
sha256sum analysis.Rmd data.csv analysis.html > provenance.txt      # Windows: certutil -hashfile FILE SHA256
Rscript -e "R.version.string" >> provenance.txt                      # and the exit code of the run that made the output
```
Later, compute the checksums again and compare. No such record: the output is UNVERIFIED until you have run the code yourself.

## Programs this skill uses
Needed: Python 3 with the packages `lxml`, `PyYAML` and `scipy`; `pdftotext` and `pdftoppm` (poppler); the `claude` command, logged in, for the reads.
Useful: `pandoc` (the commands above); R (to run the analysis, and for effectcheck); Node (citelink, referencecheck); docpluck (cells of
tables); Word on Windows with the Python package `pymupdf` (pictures of pages). Say which are missing before you start. What a missing program would have checked is reported as
NOT RUN.
