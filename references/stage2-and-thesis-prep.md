# Preparation mode: thesis → submission, Registered Report Stage 2, revision rounds

## Contents
- 1. Intake (before anything is edited)
- 2. Front matter (thesis → journal) — check FRONT-THESIS-01
- 3. Stage 2 of a Registered Report — checks PREREG-STAGE1-TEXT-01, PREREG-CONDITIONAL-01
- 4. Tracked changes and comments
- 5. Thesis → Stage 2: checks that each caught a wrong claim
- 6. Errors in accepted text, uncleared changes, links and data
- 7. A build that can be repeated
- 8. Second opinions
- 9. Hand-over

Read at P0 when the user asks to "prepare / revise / get this ready for submission", when a thesis becomes a paper, or when a
Registered Report goes to Stage 2. The checking still runs in full (`deep`: four plain reads, then P0–P11). This file adds what
preparation needs on top. Code and data: `code-standard.md`. Figures: `figures.md`.

The rules of journals and platforms differ and change. Where this file describes what a Registered Report needs, the journal's
own instructions and the letter of acceptance come first.

## 1. Intake (before anything is edited)

1. **Never touch the authors' files.** Copy each source into the working folder, then make a second copy with `-AI` before the extension
   (`<name>-AI.docx`). Edit only the -AI copies. Record source → copy → -AI copy with checksums in `PROVENANCE.md`. The
   same for code: `<script>-vN-AI.Rmd`, never an edit in place.
2. **Names:** follow the names of the project's earlier stage. Ask when two conventions compete.
3. **Which folder?** If the project exists in more than one place (a student's folder and a shared one), ask which one is the working folder, and
   never write to both.
4. **List the sources of truth:** the accepted Stage 1 or pre-registration (the accepted version, not a draft that the thesis was written
   from); the acceptance letter (address of the registration, level of bias control, date); the dates of data collection; the raw data;
   every analysis script with its date and the data it LOADS; the original article; the thesis and its reply letters. Dates decide which
   registration a thesis really followed.
5. **Plan, then ask everything in ONE batch**, with a recommendation for each question: folder, base document, how deviations are handled, list of
   authors, how many second opinions, facts that only the recruitment platform knows (pay, dates, limits; "leave a placeholder" is a fine
   answer), and whether changes to the survey after acceptance were cleared with the editor or recommender. Then run to the end: a best-effort change plus a
   comment where you are not sure.
6. Write the user's requests, in clear words, to a file in the run folder, and tick them off.

## 2. Front matter (thesis → journal) — check FRONT-THESIS-01

- Remove what belongs to a thesis only: student number, course code, supervisor line, thesis date, personal acknowledgements, reply
  appendices, notes about pending acceptance.
- Author block in the form the journal asks for: name, ORCID, current affiliation, e-mail, notes on equal contribution, corresponding author. **Never invent any of it.**
  What is missing becomes a placeholder with a comment. The authors decide the order.
- CRediT statement that credits the thesis work; a placeholder COMMENT, not invented text, for the contribution of a new co-author. Thank
  the reviewers of Stage 1.
- Funding and conflicts of interest, checked against the pre-registration and the thesis. Disclosure of AI use (PREREG-AI-01).
- Do not guess pronouns. If the source uses one, keep it, and leave a comment when it may be wrong.

## 3. Stage 2 of a Registered Report — checks PREREG-STAGE1-TEXT-01, PREREG-CONDITIONAL-01

- **Stay close to the accepted Stage 1.** Align the Stage 2 text with the accepted file paragraph by paragraph and class every difference: (a)
  tense, real data, a filled placeholder → keep; (b) other wording in Introduction, rationale, hypotheses or Method → restore the
  accepted wording as a tracked change; (c) a real change → keep it and log it as a deviation. A thesis written BEFORE the acceptance
  carries older wording. **Compare the analysis plan word for word**, not only the hypotheses.
- **If Stage 1 misread the original**, correct it as a disclosed deviation and explain it in the letter. **First read the acceptance
  letter:** if it says that changes to the accepted Introduction or hypotheses can lead to rejection, leave that text and follow
  section 6, item 1.
- **Sequence:** state the date of acceptance, the address of the registered protocol (not a working link), the level of bias
  control, and when the data were collected relative to it (PREREG-SEQUENCE-01).
- **Results:** every registered analysis is reported and COMPLETED, also conditional ones whose condition was met (order effects, Bayesian
  follow-ups). Label every result: "(Pre-Registered Confirmatory Test)", "(Pre-Registered, Non-Confirmatory)", "(Exploratory, Not
  Pre-Registered)", with one paragraph under the Results heading that defines the labels. The registered tests come first; the
  original article's own tests follow, labelled as specified after Stage 1. Conclusions follow the registered alpha and decision rules; a later
  change is a deviation reported beside them, never instead of them. Exploratory analyses are reported whatever they show.
- **Discussion:** if the authors have not written it, do not write it for them: add a marked block of recommended points with one or two example
  sentences each. If it exists, check it: does it cover every result, does it claim more than the evidence, does it keep every promise that Stage 1
  made for it ("we will discuss …")? Apply house rules only if there are any.
- **Deviations table** (PREREG-DEV-01), one row per deviation: what was registered, what was done, why, when it was decided (before or after
  seeing the data), effect on the results, who approved it. Sources: the registration, the code against the Stage 1 script, the survey against the
  Stage 1 materials, and the rule for the sample (PREREG-SAMPLE-SWITCH-01). If it is in the supplementary, the main text points to it by number.
- **Comparison for the editor:** `python <skill>/assets/stage_compare.py STAGE1.docx STAGE2-AI.docx compare.html` marks every word added and
  removed, per section.

## 4. Tracked changes and comments

- Use `engine/tools/redline.py`; do not write another program for tracked changes (`mv-gate-tracked-changes.md`). If it cannot express an edit,
  make that one edit by hand and check: accepting all gives the intended text, rejecting all gives the source, and nothing of the authors' is lost.
- **Never apply a co-author's cut of tables or figures silently**; restore them and propose a compromise. Check every factual sentence that a co-author
  adds as you would check your own.
- Comments are short: CHANGE, WHY (one line), EVIDENCE (file and place, the quoted value), and ACTION only if somebody has to decide.
- The supplementary is in scope.
- Look at the "No Markup" view for stray signs (η², ²) and misplaced figures. `assets/render_figure_pages.py` renders pages (Windows with Word;
  it refuses to run while Word is open). On other systems export a PDF from your word processor and look at it.

## 5. Thesis → Stage 2: checks that each caught a wrong claim

1. **Take over the thesis sections, then rebuild them from evidence.** Sample flows and all-"No" deviations tables of theses are often wrong.
   Build the sample flow from the raw file (screened out, partial, restarted, duplicate). Build the deviations table from four
   comparisons: Stage 1 script against analysis code; Stage 1 survey file against every version of the survey in the project; settings of
   the platform against the Stage 1 text; promises of Stage 1 against the thesis. Replace template text about another platform.
2. **A faulty first batch of data** is disclosed. Its text needs the user's yes before it ships.
3. **Registered code written on simulated data has errors.** Look in every chunk for values typed in from the simulation (a chi-square, an
   N) and for variables that do not mean what their names say. A finding built on such a chunk is removed, with its text in the Discussion.
4. **Post-hoc tables** can stack comparisons of main effects and of single cells: match every reported one to its term. Read the
   unrounded bounds before you write "includes 0".
5. **Every conditional analysis whose condition was met** is run and reported, even if the thesis skipped it.
6. **Blind recompute** (`code-standard.md`) catches coding choices, such as people who did not answer counted as zero. Differences go to the
   authors as decisions, never as silent changes.
7. **Discussion owned by a co-author:** tracked changes only for contradicted facts, house rules (if there are any), duplicates and
   missing coverage. Everything else goes into `Discussion-review-for-<name>.md`: per paragraph the claim, the evidence, what was done or is left to them.
8. **Values of the original article come from the rendered page.** The text layer of a PDF can lose minus signs. Render each statistic that you
   copy, read it on the image, keep the image in `evidence/`, and check the whole column.
9. **"Pre-registered" post-hoc comparisons:** read what the registered script really computes, plots included, because plotting packages run
   tests. If it names single cells, comparisons of main effects were added at Stage 2: say so. If two registered tests
   disagree, report both and say that the verdict depends on the choice.
10. **Errors of the Stage 1 text travel on.** Check what the Introduction says about the original. Correct a wrong fact with a comment that it was
    already in the accepted text (section 6, item 1).
11. **No working notes inside inserted text** ("PENDING", "DECISION"): they would be in the accepted text. They belong in the comment. Search the
    accepted text for them.
12. **Before you "repair" a missing symbol** that an extracted text lacks, look at the document: equation objects show in Word but drop out of plain
    text.
13. **For every main result ask four things:** share of whom doing what (percentages); in which direction (Bayes factors; V has no sign); with or
    without a continuity correction; corrected together with which tests. Then vary the choices that the original names, and say in the Discussion which conclusions
    depend on them.
14. **For every mechanism the Discussion claims,** name the condition that would show its absence. If the design has none, the claim becomes a
    possibility.

## 6. Errors in accepted text, uncleared changes, links and data

1. **Errors in accepted text, when the acceptance letter warns against changing it.** Leave the sentence, add a comment, and list it in a supplementary
   section "Notes on the text accepted at Stage 1" (accepted wording | note). A wrong accepted power paragraph gets one bracketed
   "[Stage 2 note: ...]" under it, which says that the error was found after data collection. The cover letter names both. Without such a warning,
   correct the error and disclose it (section 3).
2. **Changes to the survey that nobody cleared** are disclosed plainly in the deviations table and in the cover letter. Whether to
   write to the editor before that is the authors' decision.
3. **The original authors' own files are a source.** Search their materials in the project folder, old formats too, before you ask the user: they can
   settle quotes, details of the sample and pre-tests that the article lacks.
4. **Links.** The pre-registration link must open a frozen registration (`https://api.osf.io/v2/registrations/<id>/`), and its files
   must include the survey and the analysis plan. If the site is down, try again later in the run before you write "not confirmed".
5. **Shared data.** The raw survey file can hold platform IDs, places and free text. Ship a de-identified copy made by a script, and tell
   the authors not to upload the raw file.

## 7. A build that can be repeated

- Copy `templates/edits_common.py` into the run folder. Write one small script per document that makes its edit list. Name every edit after its
  paragraph (`M-321`, `S-86`) and give each the findings it settles.
- Values quoted in edits come from one file, `computed/facts.txt`, one line per value, written by code. If a new run leaves that file unchanged, no
  edit needs checking again.
- One run script starts from the originals every time: `redline.py`, then `assets/finish/finish_copy.py BASE COPY --accepted accepted.txt [--figures ...]`,
  then `open_read.py fold`, `assets/finish/make_issues.py`, `open_read.py delivered`.
- What trips people up in `redline.py`:
  - a `judgement` edit still needs `source_ref` and `source_quote`;
  - a value that is not in the quote, or a claim that is turned round, needs one line of `derivation`, or it ships as a comment;
  - a find/replace whose middle part is the same on both sides can be refused: split it;
  - two finds that share a word overlap;
  - `block: {op: delete, what: table}` deletes a whole table; `before: true` inserts before the anchor;
  - several inserts after one anchor arrive in reverse order.
- **Last, read the accepted text as a stranger**, with fresh blind reads by two models: first the accepted text, then the letter and the summary against it. This
  still finds errors after several rounds, such as a summary that claims more than was changed, or a disclosure that the letter lacks.
- **Look at the rendered pages.** They show inherited bold, spacing and colour that no check of the text sees.

## 8. Second opinions

Follow `mv-cross-model.md`. In preparation mode ask about code, numbers, claims and decisions, and text separately, each with a complete
evidence pack, and again after the repairs. Disagreements are settled from the evidence; only a choice that evidence cannot settle goes to the authors, named in the comment as the authors' decision, with
a provisional best change still shipped. In a Discussion owned by a co-author a disputed rewrite goes to the Discussion review file, not
into a tracked change.

## 9. Hand-over

- A summary of changes for the authors and for the next session: files with checksums, table of results, changes by section, deviations,
  decisions with reasons, what was checked and how (N of N numbers matched), what is open, known limits.
- A short note for co-authors: how to review (filter by author in the Review pane, accept or reject each), and what needs their decision
  (comments that start with `DECISION`).
- Letters, e-mails and posts are drafts only. Nothing is sent or published, and no list of errors in somebody's work becomes public, without the
  user's yes.
