# P6 — Target-article fidelity

Replications quote the original article a lot (sample sizes, %s, test statistics, the direction and the
comparison groups). Each is checkable against the original PDF.

## Get the target article
If it is not in the project, ask the user for the PDF, or use the `article-finder` skill if it is installed. Make sure that the file
IS that article: compare the title and DOI printed on its first page (PROV-TARGETPDF-01). Extract with
`pdftotext -layout target.pdf -`.

## Table values: render the page, never trust the text extraction alone
`pdftotext -layout` can silently produce off-by-one rows and wrong-but-plausible digits in dense
numeric tables. For any value
quoted from a target-article **table**, rasterize that page and visually confirm the cell before
citing it, for example with `pdftoppm` from poppler:

```bash
pdftoppm -png -r 300 -f <page> -l <page> target.pdf out/page
```

Then open `out/page-<N>.png` and read the cell directly; do not rely on the `-layout` text dump for
table cells.

## TARGET-FIDELITY-01 (must) — value AND group label
For every statement attributed to the original:
- **Numbers**: sample sizes, percentages, χ²/t/F/r, df, p — match the original exactly (allow the
  original's own rounding).
- **Comparison-group labels** — verify the group, not just the number. The classic error is reusing the
  wrong grouping variable: e.g. a sentence about what people *should* do that names the contrast group
  "those who would not act" when the original's contrast is "those who thought that people should not act."
  The percentage can be right while the label is wrong.
- **Direction / wording** of the effect matches (who was higher than whom).
- Cross-check the manuscript's own reconstructed original-effect table(s) (e.g. an "original findings"
  table and a side-by-side comparison table) against EACH OTHER and the PDF — they sometimes disagree
  (e.g. different CIs for the same original effect).

## Exact-location citations (CITE-TARGET-01)
The original's borrowed statistics should cite the exact location (page/paragraph/table). Note any that
don't. Output → `target-fidelity.md` + ISSUES rows.

## TARGET-FEASIBLE-01 (should) — can the original's statistics be true?
Recompute each original t/F/p/η² from its own M, SD, N (classical vs partial η²; F = t² for two
groups; GRIM/GRIMMER for integer scales). Impossible or inconsistent values are top priority: a
footnote at first mention plus a Supplementary "Original-article statistics" section. When the original reports no ES, compute what is computable and say what is not.
