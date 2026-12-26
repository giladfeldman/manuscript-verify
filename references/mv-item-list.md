# The item list: what must be checked, made by code (`bin/item_list.py`)

**Why.** An instruction such as "trace every number" is followed unevenly: one run traces every number, the next a tenth of them, and the supplementary
is forgotten. Proposals of the programs go unread, and a 90% interval that is right gets relabelled to 95%. So code makes the list, code checks the answers, and code
writes what the report may say about it.

`make` (2 min, up to 10 on a busy computer: run it in the background) → answer in `O/items-decisions.yaml` → `status` until nothing is open → `open_read.py build` →
`edits` once per document → `redline.py` → `open_read.py delivered`.

## What `make` lists

| Item | What it is | What you owe |
|---|---|---|
| `N-main-T9`, `N-main-p85` | a table or paragraph with numbers that occur in no source | an answer for each value it names |
| `C-main-not012` | one proposal of a checking program (coherence, notation, exhibits, table cells, links, and the connected tools) | accept, finding, reject or comment; by rule, with exceptions by id |
| `G-main-210` | a figure, saved in `O/figures/`, and with more than six also on `sheet-1.png` and on, six to a sheet | open every sheet, or the picture itself where the sheet is too small, and compare it |
| `E-main-877` | eta-squared intervals that code can move to 90% | nothing, or the finding it belongs to |
| `E-main-85c` | eta-squared intervals code could not reproduce | nothing: they ship as one comment per document |
| `L-main-coherence-1` | something a program says it could not settle: a table it could not read, statistics without df, addresses that refuse programs, entries a connected tool could not decide | look yourself and say what you compared, name the finding, or say why it stays unchecked |
| `X-main-notation` | a checker that did not run | fix the cause and `make` again, or say why it could not run |

A number "in the output" only **occurs** there; nobody compared its label. The focal results are therefore still compared
by you, number and label, with the right output row (`numbers-trace.md` steps 2 to 5). A wrong row passes the look-up.

## The answers

```yaml
numbers:
  - {items: [N-main-T9], values: ["3.41", "1.19"], source_file: 02-analysis/output.txt, quote: "one line that holds them"}
  - {items: [N-main-p85], values: all, finding: R1-012}        # a finding that ships and mentions these values
  - {items: [N-main-p12], values: all, not_applicable: "software version numbers"}
  - {items: [N-supplementary-T3], values: all, blocked: "the pilot data are not in the package"}
checks:
  NOT-ITALIC-01: accept                                        # the whole rule: read a few of its places first
  C-main-not012: {reject: "inside a quoted item"}              # one exception
  COH-XREF-01: {finding: R2-007}
  C-main-coh003: {comment: "Table 12 is cited but there is none"}
figures:
  G-main-210: {looked: "bars and intervals against Table 9 and output lines 120-131"}
  G-main-233: {finding: R3-004}
  sheet-4: {looked: "assumption plots; captions against the test named beside each"}   # its six, except those answered on their own
intervals:
  E-main-877: {finding: R1-037}                                # a pooled finding about the same intervals: one entry, not two
limits:
  L-main-coherence-1: {looked: "recomputed the four z tests by hand, computed/z.txt"}
  L-main-links-1: {blocked: "the publisher's site asks for a login"}
not_run:
  X-main-notation: {blocked: "crashed on this file: <error>"}
```

- **A source line is one line** of an analysis, original, pre-registration or `computed/` file, and holds the value. The
  manuscript is never its own source. Where the line prints the value with the other sign, add `sign: why` (the groups were
  subtracted the other way round), or correct the sign. A finding covers a number only when its claim or fix names it, and a figure only when it names
the figure or its paragraph. Several values from several lines are several entries.
- **`not_applicable` is for what is not a result**: versions, scale anchors, page numbers. A result nobody can trace is `blocked`
  or an `unsettled` finding.
- **Reasons are words.** `true`, a number or a dash is refused.
- **`blocked` is honest and costs the verdict**: at most PARTIAL. Never write `looked` for a figure you did not open.
- Italics for a statistical symbol are a ready change (tracked formatting, no word altered), also beside the original article's values: accept them.
- `accept` only where a change is ready. Read the places of a rule before accepting it: a quoted scale item keeps its own form.

## The 90% interval for eta-squared

**A convention, and the default here.** Eta-squared cannot be negative and comes from an F test, which looks at one side only. Its 90%
interval excludes zero exactly when p < .05, so it is the one that matches a two-sided alpha of .05. A 95% interval can include zero
beside a p value of .04. Other effect sizes (d, r) keep 95%. If the paper follows another convention on purpose, for example because
the journal asks for 95%, leave the intervals and say so in the report. Corrections come with their bounds, as tracked changes.

- Code moves an interval only when the printed effect size **and** the printed 95% bounds both follow from the F and df
  beside it (denominator: the error df), or the very same three numbers do so at another place in the package. Label and bounds move
  together, and a column headed 95% moves whole or not at all. Bounds that stand under a 90% label already are corrected one by one.
- And only when it is **proven to be this paper's own**: that F and its both df stand on one line of the analysis output, and the original
  article does not print them. No analysis output, no code-made change. A sentence or table that credits another work adds doubt; doubt is a comment.
- Misquoted original: write its interval whole, as printed there (`95% CI [.12, .26]`), and `build` accepts it.
- **Never "correct" the label of an eta-squared interval to 95%.** `build` refuses it. When bounds and label disagree, the bounds
  are wrong. Correlations, d and the rest keep 95%.
- `delivered` reads the Word copies: it refuses an eta-squared interval that was relabelled without new bounds.

## The new-number rule

Every number a tracked correction brings in must occur in some source file, in program output under `computed/`, or be computed by
the interval rule: numbers with a decimal point or an exponent wherever they stand in the correction, with their sign, and whole
numbers after an arrow (`100 -> 90`). A value that stands only elsewhere in the manuscript is no proof, because one of the two is
wrong. Save the calculation, or list the finding under `unsettled`. Whether .45 may be printed as .4500 is not checked: R drops
closing zeros itself.

## Limits

Numbers are looked up in printed output only (.txt, .html, .pdf, .docx, .md, .log, .out, .lst); scripts and data files are named
in COVERAGE.md as not searched, because any number occurs somewhere in raw data. The look-up ignores the sign, and one main text and one supplementary are listed: a second supplementary becomes an `X-` item. Only eta-squared is covered, not R², f² or omega². Whole numbers (N, df, counts) are not looked up. A table that mixes r and
eta-squared in one column can hide an interval from the rule. Built and tried on two replication manuscripts only.

**The list is not the check.** It shows what the programs could read and compare. An item list without open items says nothing about errors
of another kind; the blind reads look for those (`mv-principles.md`).
