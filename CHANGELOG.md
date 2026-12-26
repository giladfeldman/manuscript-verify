# Changelog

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
