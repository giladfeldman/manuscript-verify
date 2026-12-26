# The plain reads: how errors are found

## Contents
- Why reads and not checklists
- Rules that keep the gain
- Settling the pool (`decisions.yaml`): every pooled id appears in it
- Delivering the list
- What a text read cannot see

`R` and `O` are explained in `SKILL.md` ("Before you start").

## Why reads and not checklists

Measured on two replication manuscripts with fixed lists of must-fix errors (111 and 81 rows), one model version, a finding
counted only when two matchers agreed:

| Setup | Paper 1 | Paper 2 |
|---|---|---|
| checklists, one run | 81% | 82% |
| one plain read | 89% | 81% |
| two plain reads merged (mean of all pairs) | 93% | 89% |
| three plain reads merged | 94% | 92% |

A checklist finds what somebody already thought of and takes attention away from everything else. Each extra read adds
less: a third read added 1.7 must-fix errors on paper 1 and 3.0 on paper 2, a fourth 1.1 and 1.5. The reads run
side by side, so a third costs no waiting. `quick` uses two, `standard` three, `deep` four.

**Different models miss different things.** A third read by another model added 1.2 to 1.9 times what a third read by the same
model added, in all five comparisons; two Opus reads plus one Sonnet read found 96% and 93%, three Opus reads 94% and 92%, at
four fifths of the cost. So the default is `opus, sonnet, opus` (setting `read_models`). That is one or two errors per paper,
chosen after seeing the figures: a cheap bet, not a proven gain. But at least two different models are always used, and a
run without them ends INCONCLUSIVE. `reads.yaml` records which model really answered.

**Reads run at high thinking effort**, stated on the command (`open_read.py` does it; `MV_READ_EFFORT` overrides). On paper 1, six
medium reads found 77% to 87% of the known must-fix errors, three high reads 88% to 92%, for a fifth more cost. `reads.yaml`
records effort, program version and output tokens per read. An Opus read far under 60k tokens on a full-length paper did
less than the measured ones: look at its log before you trust it.

**Pending edits in the authors' file.** When `prepare` prints `UNACCEPTED TRACKED CHANGES`, put the paragraphs in ISSUES.md and ask the
authors to accept or reject them first: an edit there may be refused and has to ship as a comment.

**Limits of these figures:** two papers, both replications, both from one lab. The skill was developed on them, and models
helped to make the error lists. About 4% of the listed errors were found by no read. Expect less on another paper.

**The read against the original article.** On a paper whose errors were mostly about the original, one read with only that job
reported 8 to 10 extra must-fix errors, against 1 to 4 for one more plain read; that is one paper, so provisional. `start` adds it when
`--target` is given and more than one read is asked for (`original-read-brief.md`, with the setting `careful_model`; both papers were measured with Opus). It does not count as a plain
read, a failed one is replaced by the same kind (`start --add --n 1`), and `COVERAGE.md` says how many of the original's pages it
opened as images. No original article: `prepare --no-target "<none exists, or where you looked>"`.

## Rules that keep the gain

- **The prompt is `open-read-brief.md` and is not improved in passing.** Those are the measured words. A change to it, to the
  models, to the number of reads or to the merge is measured again before it ships.
- **Wording is not an error.** The prompt holds no wording rules unless the setting `house_rules_brief` adds some. Without them, a finding that asks ONLY for such a wording is not an error: list it
  under `refuted` with the reason "a wording preference, not an error; no house rules are configured", quoting the sentence itself
  as `evidence_quote` from the manuscript text of the package. If a finding also holds a
  real error, keep the error and take the wording out of its fix (`change`).
- **The reads stay blind.** Nothing you know goes into the package: no checklist, no earlier report, no lessons, no list of
  suspected errors, no other read's findings. Start them before you form your own view.
- **Never do the reads yourself or in your own context.** If the `claude` command cannot be started, there are no
  blind reads: the run ends INCONCLUSIVE, with a report and no corrected copies. Subagents of your own session are no replacement,
  because nothing records what they opened.
- **One list.** Everything downstream uses `FINDINGS-FINAL.yaml`; nothing is typed again from memory.

## Settling the pool (`decisions.yaml`): every pooled id appears in it

```yaml
decided_by: opus                      # the model that settles, which is you; `second` always asks another one
# Listing a finding under confirmed, merge, change or added states that you opened the source and checked BOTH the
# error AND the correction.
confirmed: [R1-001, R2-014]
merge:                               # one defect, reported more than once
  - keep: R1-002                     # the best-written report; its correction is the one that ships
    same: [R2-005, {id: R3-011, why: "its 96 is wrong: output line 212 gives 97"}]   # covered by the kept correction
      # {id: R3-012, why: "its point about the note is repaired there", see: [R1-030]}   another finding repairs that point
    also: [R3-012]                   # same defect, but it needs a further correction of its own
change:                              # any field of any report you keep, merged ones too; `why` always
  R1-007: {fix: "'t(98)' -> 't(97)'", why: "output line 212 gives df 97"}
  R2-009: {severity: should, why: "the sentence is about the pilot"}
unsettled:                           # comment only: the sources do not settle it, or the repair needs a fact only the authors have
  - {id: R3-004, why: "two output files disagree and neither is dated"}
refuted:
  - {id: R2-031, reason: "...", evidence_quote: "N = 90", evidence_file: "02-analysis/output.txt"}
added:                               # findings of programs, tracing or checklists that no read reported
  - {source: numbers-trace, class: number, severity: must, doc: main, where: "para 12", quote: "...", claim: "...",
     evidence_file: trace.txt, evidence_quote: "...", fix: "..."}   # a package file, or program output in Revision/<run>/computed/
     # add `unsettled: why` when the sources do not hold the right value: it then ships as a comment
```

- Work through the pool by place in the document, with the source open. **Reads agreeing with each other is not proof**:
  they can share a mistake. Open the source.
- **Check the correction, not only the error.** The number may be wrong and the proposed one too: take the replacement
  from the analysis output (the right row, the right analysis), never from another place in the manuscript alone.
- `quote_ok: false`: the quoted text is not in the manuscript as written. Find the real wording and correct `quote`
  through `change`; refute only if the text is nowhere. `malformed: true`: the read wrote it badly; read it in `claim`.
- **A merge never drops a correction.** `same` says the kept correction covers that report completely. `build` stops when
  the report names a value or a replacement the kept one lacks: extend the kept one (`change`), move the report to `also`,
  or write why that part is wrong. **Two defects in one place are two findings:** do not merge them.
- **`covered` checks that no point vanishes**, and `build` refuses without it: two fresh readers compare what each read wrote with
  the entry the authors will see, for every report under `same` and every report whose claim or fix you reworded. In a real
  run 117 reports had been merged as `same`; 7 held a separate error that was gone, two of them must-fix. A lost point goes
  into the entry's claim AND fix (`change`; one reader's objection is enough, because each misses some), or the report moves
  to `also`, or out of the merge. Give a `why` only when the point itself is wrong; `second` then checks that `why` in the
  sources, whatever the grade.
- **A limit is a point.** When a report limits a claim (what a result does not show, how far it holds), that limit goes into the
  entry's claim and fix.
- **"Handled elsewhere" names the finding.** A point may be left out because another finding repairs it only with
  `see: [R1-030]` beside the `why`. `build` refuses it when that finding is refuted, a comment only, graded below this point,
  or this same entry; `covered` reads both, and the authors see "Also corrected under F-...".
- **No correction claims more than its evidence shows.** `wording` reads every correction, whatever its grade and whoever wrote
  it. A non-significant test means that support was not found: write "we did not find support for an interaction", not "the
  effects are independent". Stronger words need an equivalence test or a Bayes factor in the sources. The same holds for every
  sentence you write later, in an edit or a comment.
- **Order: `covered`, `wording`, `second`, `build`.** A change made for one of them is asked about again by the others.
- **Every place counts.** `where` lists each paragraph to correct, with its document: `main paras 12, 40; supplementary para
  88`. Places named by `same` reports are added for you. A paragraph only cited as the source does not belong in `where`:
  set `where` through `change`. A place without a paragraph number gets the id ending `-p0`. Without this check it is easy
  to correct a finding at fewer places than it names.
- Reads propose different fixes for one defect: ship the one the evidence supports; the others go under `same` with why.
- A must-fix is refuted, downgraded, or given another claim, fix or document only if the second model, reading the files
  itself, agrees with that very decision; the same goes for dropping one of its places. If it does not: go back to the
  source, then keep the finding, decide again, or list it as `unsettled` with both views in the comment.
- `second` asks about all of them in one call, shows every merged report and your `computed/` output, asks again after an
  unclear answer, and records every earlier answer.
- Evidence is a quoted passage in a package file, or program output saved in `Revision/<run>/computed/`. Your own notes,
  the decisions file and an earlier report are not evidence.
- Decided something differently after building? Edit `decisions.yaml` and run `build` again; the ids may change, so do it
  before writing any edit.

## Delivering the list

- **An edit's id is the id of its place**, listed under `places` in `FINDINGS-FINAL.yaml`: `F-012-a-m321` is correction
  `F-012-a` in the main text at paragraph 321, `F-012-a-s88` in the supplementary at paragraph 88. Several edits in one place:
  `F-012-a-m321-1`, `F-012-a-m321-2`. A range (`F-012-a-m317..327`) needs an edit at each cell that is wrong, each with its
  own paragraph number (`F-012-a-m320`). Word each edit for its own place.
- `delivered` checks every place: a settled correction must be a tracked change there, an unsettled one a comment. It
  refuses a copy, ISSUES.md or waiver file older than the list's last change, and an edit that is not in the list.
- **One edit that repairs several findings** (a rewritten paragraph, a rebuilt table) keeps an id of its own, such as `M-321`.
  List what it delivers in a file, `M-321: [F-012-a-m321, {F-020-b-m214: "the note under the new table says it"}]`, and run
  `python R fold --out O --doc main|supplementary --copy <-AI copy> --covers <file>` after the last build of the copy and after
  `item_list.py edits`. It opens the Word file and refuses a place whose own paragraph still reads as before, unless you say
  where the correction is. It prints those, and every place whose paragraph changed: read each once more. A code-made edit (an
  interval) never delivers a correction in words beside it by itself; list it here if it does all of it. The list is written
  anew each time, so `--covers` holds all of them.
- A place where nothing should change goes in a small file passed with `--waive` (`F-012-a-m305: only cited as the source`),
  and ISSUES.md names it with that reason, in the same words: `delivered` compares them. Never waive a place because it is laborious.
- `fold` wants a reason for every place whose words read as before, also when the edit changes only the format (italics, a style).
- A finding that ships as a comment needs a comment edit of its own. A question written into the comment of a tracked change does not count.
- An edit id of the form `F-<number>` belongs to the final list. Name your own edits differently, such as `M-321`.
- `delivered` removes the private text folder when everything arrived. If a run stops early, run `clean` yourself.

## What a text read cannot see

Figures (every drawn value, read from the image), live links and DOIs, retractions, data files it cannot open, and
anything lost when a document became text (equations, images of tables). Those are yours while the reads run
(`mv-item-list.md` lists most of them).
