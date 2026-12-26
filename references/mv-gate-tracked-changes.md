# Every finding ships as a tracked change

Contents: The steps; Layers; Where a value may come from; What the program checks, and what it cannot; Rules 1 to 7.

A report is a summary; the Word file is where authors work. A defect that exists only in the report costs them a search through the
manuscript. So **the review copy is the main result of a run, not an extra.**

## The steps

1. `python <skill>/engine/tools/redline.py SOURCE.docx edits.yaml COPY-AI.docx --source-root <project>`. Exit 0: all delivered.
   Exit 2: the file is sound, but something was refused or withheld and arrived as a comment or not at all; read the lines
   WITHHELD and NOT APPLIED and repair the edits. Exit 1: do not hand the copy over.
2. `python <skill>/assets/finish/finish_copy.py SOURCE.docx COPY-AI.docx --accepted accepted.txt` (`--figures` for pictures). It
   repairs what inserted text inherits (red colour, bold, spacing, lost subscripts and italics, wide tables, empty
   headings), then checks that rejecting all changes gives back the source.
3. `redline.py` checks the numbers inside inserted paragraphs and tables itself. `assets/finish/check_block_provenance.py --root <dir> edits.yaml` is a
   preview of that check, before step 1.
4. `open_read.py delivered`: every correction of the list has arrived, in the paragraph it names, as a tracked change and not only as a
   comment, with the new words still in the copy.

Do not copy these programs into a run folder: an old copy lacks later repairs. `templates/edits_common.py` helps to write the edit list.

## Layers

Each edit names a layer, and the layer becomes the author name of the change in Word. The authors can then filter, accept or
reject one kind of change at a time, in working order. The names are fixed (`LAYERS` in `engine/tools/provenance.py`); an unknown one is
refused. The usual ones: `1-numbers-certain`, `1-numbers-adjudicate`, `1-coherence`, `1-notation`, `1-links`, `1-prereg`,
`1-exhibits`, `2-sources`, `3-overclaim`, `4-argument`, `5-prose`.

Layers 1 and 2 have an outside source. Layers 3 to 5 are somebody's reading. The name keeps "the output shows it" apart from
"this reads better".

## Where a value may come from

"Never guess" and "really fix it" go together through one rule: an edit that sets `replace` carries `source`, `source_ref`
(FILE:LINE) and `source_quote`. The program opens the file and looks for the quote on that line. Every value that a
correction brings in must be in the quote at the precision printed, or the edit has a `derivation` that says how it was computed.
`source: judgement` is allowed only in layers 3 to 5 and must name the alternatives it rejected.

**A removal must name its replacement.** "We must not guess" is a reason to look for the value elsewhere, not to stop delivering
one. Example: an eta-squared with a 95% interval used to get the comment "recompute at 90%". The F and the degrees of freedom are
printed beside it, so `engine/tools/effectsize_ci.py` computes the interval, and label and both bounds change together. Where the numbers
beside it do not determine the interval, the comment says exactly what was missing.

## What the program checks, and what it cannot

- Every number that is changed or inserted, with its sign, thousands commas and exponent, also in an inserted paragraph or table.
- A `derivation` names the new value and an input or the operation ("210 is 212 less 2"). It may name `FILE:LINE`, `FILE:LINE-LINE` or
  `x.docx:para N-M` (300 lines at most); the program opens that place. A place that is nowhere in the file is refused.
- A table, figure, study or hypothesis number, a citation year or an id that takes the place of another must be named in the quote or the
  `derivation` ("Figure S1: numbering of the supplement"). Naming it is enough.
- A turned direction word (higher/lower, more/less) or an added or dropped "not" needs support in the quote or a stated reason, in a
  sentence that keeps at least half of its old words. Sentences and parts of a sentence are compared one by one, so claims that trade
  places are seen.
- The sentence that a small edit makes, not only the edit: taking out `-`, `not` or a point can make another number or claim.
- A block ends in the same part of the file as it starts (main text, notes, header), and its anchors are never a part of a longer number.
- An edit that changes only the format needs `what` or `why`, not a data source.
- A quote or `find` never matches a part of a longer number, also one written `12 345` or `3 × 10-5`. `all: true` prints how many places it left alone for that reason.
- A copy that somebody changed since it was made is not replaced, unless you pass `--overwrite`.
- Changes carry the time of the run; the environment variable `SOURCE_DATE_EPOCH` fixes it, for a build that must come out the same twice.
- `swap_figures.py` moves text that shares a run with a picture out of the way, and its check fails when a picture takes text along.
- `finish_copy.py` never writes the accepted text over a file that is read, and replaces the copy only when every step succeeded, and refuses to run a second time on the same copy.

**Not checked by code, so read these yourself:** whether the quoted line is the right one and the arithmetic is right; other changed
words, names and units, also two names that changed places; a "not" that moved to another clause; numbers written as words;
a table number, study number or citation year that is only added; a claim turned round in a sentence that was written anew, or in an
inserted paragraph. Equations, charts, SmartArt and comments of the authors' file are listed as NOT READ.

## Rules

1. **Every finding gets an entry in `edits.yaml`**, also citations, leftovers and labels. If there is no text to change (a missing
   reference has no place), it becomes a comment on the relevant words. Nothing is in the report only.
2. **Every occurrence gets its OWN entry, at its own place; never a blanket `all: true`.** The same label can be wrong in 16 places
   and right in the 17th, for example where the sentence credits the value to another article. A blanket replacement would change
   that one too, and nobody would see it. `occurrence` counts matches in the document, not paragraphs. The comment of each entry says
   what was found there.
3. **The comment states the change in full and quotes its evidence**: CHANGE (old → new, or DELETE), WHY, EVIDENCE with the place and
   the source line word for word, ALTERNATIVES in the judgement layers. It never asks the authors to repeat the work.
4. **Say it when the authors have to decide.** Some findings are real choices, such as which composite to report. Do not present such
   a choice as a correction.
5. **Counts must add up and the file must be valid.** `redline.py` prints insertions, deletions and comments against what it
   expected and checks the structure of the Word file.
6. **A tool may only ADD.** `engine/tools/preservation.py SOURCE.docx COPY.docx` counts figures, notes, links, bookmarks, tables, media and
   comments (by id and author) in both files. Rejecting the changes of THIS run gives back the source. That is not the same as
   "Reject All" when the authors' file held changes of its own; tell them so.
7. **Measure what you hand over, not only the edit list.** Open the delivered file and count the tracked changes and the corrections
   with a quoted source. A capability can get lost while every test passes, because no test looked at the product.
