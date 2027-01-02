# Changelog

## 1.2.2

**Replacing figures**
- A Word file can hold several links to one picture file. When one of them was not used, replacing or deleting that figure stopped with "used 0 times". The figure is now found by the place that shows it.
- A picture that is shown in two places is refused before anything is written, whichever links the two places use. An older kind of picture (VML) counts as a place too.
- Limit: a figure that also has an SVG version keeps the old SVG when it is replaced. Replace such a figure by hand in Word.

## 1.2.1

**Word files that already hold tracked changes**
- A tracked change that was in your file before the run is no longer counted as an edit of the run. Until now, one older change that struck more words than it changed (a whole sentence replaced for one number, for example) made the last check of the copy report "NOT MINIMAL" and fail, although the new edits were right and the older change was kept as it was.
- This holds for the text, headers, footers, footnotes and endnotes, also when the older change carries the author name this program writes. New edits are checked as strictly as before.
- As before, a correction for a paragraph with tracked insertions or deletions directly in its text is given as a comment that states the change, not as a tracked change.
- A correction inside a text box that a co-author inserted as a tracked change no longer makes the copy fail with "PRESERVATION FAILED".
- The last check of a copy takes only new comments and new tracked changes as proof that an edit was made. Comments and changes your file already had could hide that an edit was missing.
- The check of replaced figures accepts pictures that stand in tracked changes of your own.

## 1.2.0

**No stage of a run is left out unseen**
- Each depth has a list of stages (`checks/stages.yaml`), and `bin/stage_gate.py` keeps the record of a run. A stage counts as done when it is entered with its evidence, after its rules were read to the end.
- A stage about the finished text goes stale when the text or a picture of a copy changes later.
- Redrawn figures count when the Word file shows them as tracked changes, not when the picture files exist.
- The report names every stage that was not done, with the reason. The last check refuses a report that does not, and accepts nothing better than PARTIAL.
- Fewer blind reads than the depth asks for count as a stage that was not done.
- `prepare` has the option `--depth`, and the setting `stages` adds stages of your own.

It proves that somebody claimed each stage with files that exist. It cannot judge whether the work was good.

## 1.1.0

Repairs after an outside audit of 1.0.0. The repairs come with tests that fail on 1.0.0; two that show only on another system or at the start of a program were checked by reading.

**What a run may claim**
- A report without a verdict, with two verdicts, or with a better one than the list of findings allows is refused; a must-fix error that ships means FAIL.
- What a program could not settle (tables it could not read, statistics it could not recompute, addresses that refuse programs) is now listed, and somebody has to answer for it.
- A program that ends in an error or writes half a result counts as not run. The table-cell check runs by itself.
- The report names documents that no blind read opened, and scripts and data files in which no number was looked up.
- The item list can no longer be left out, and a manuscript changed after `prepare` is noticed.
- The delivered Word file is compared with the record of edits made for it, and each correction has to stand in the paragraph it names.
- Reads of the original article no longer stand in for missing reads of the manuscript, a file that could not be read limits the verdict, and a serious error keeps its weight when it is joined to a small finding.

**Numbers**
- *p* values in scientific notation, with thousands separators, with N in the brackets or with other signs are recomputed; what cannot be recomputed is counted.
- Every number a correction brings in needs a source, with its sign; a number that stands only elsewhere in the manuscript is no source.
- Eta-squared intervals: the level is taken from the words about eta-squared itself, and values credited to other work and generalized eta-squared are never changed.
- A mean or a rate is no longer added up in a table, and a *p* value is matched only with the test that stands next to it.
- Another test, or an *F* with other degrees of freedom, no longer proves that an eta-squared interval is the paper's own.
- Notation and numbering corrections change the exact place they are about, never a longer number that contains it.

**Word files**
- Every number in a correction or an inserted paragraph is looked up with its sign, and a turned direction word needs a reason. What code cannot check is listed in `references/mv-gate-tracked-changes.md`.
- A correction never lands inside a longer number, and "Table 3" is never found in "Table 30".
- The sentence that a small edit makes is checked too (a deleted minus sign or "not"), and claims that trade places are seen.
- Replacing or deleting a picture no longer takes text of the same run along, and the accepted text is never written over a Word file.
- The check that a copy only adds now also covers links, pictures, fields, bookmarks, notes, format, styles and media.
- A copy that somebody edited is not overwritten, a wrong entry in the edit list no longer stops the others, and the last steps on a copy succeed as a whole or change nothing.
- Tracked changes carry the time of the run.
- Files with a document type declaration, double parts or an absurd size are refused.

**Privacy and safety**
- The link check opens public addresses only, never this computer or its network, also after a redirect, and does not repeat keys and passwords that stand in an address.
- The log check of the blind reads follows links between folders and looks at every way a call can name a place.
- Comments in a manuscript are given to the reads as material, not as instructions.
- The blind reads get no keys of other programs, no database addresses and no Word file with deleted passages.

**Settings and installation**
- New setting `careful_model`. Two versions of one model no longer count as two models. `private_folders` needs full paths.
- citelink and referencecheck are installed at a tested version, and a failed installation is no longer reported as success.

## 1.0.0

First public version.

- Blind reads of the whole package by fresh AI sessions from at least two different models, with an extra read of the original article for replications.
- Programs for numbers, *p* values, partial eta-squared intervals, tables, figures, notation, links and Word tracked changes.
- effectcheck, citelink and referencecheck run on every Word file when they are installed.
- Every finding is settled at its source, checked by a second model, and delivered as a tracked change that a program counts.
