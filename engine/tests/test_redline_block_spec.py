import os, subprocess, sys, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_redline import build_docx, part, q, TOOL                           # noqa: E402
import _provenance_fixture                                                   # noqa: E402

BODY = (
    '<w:p><w:pPr><w:pStyle w:val="BodyText"/></w:pPr>'
    '<w:r><w:t xml:space="preserve">Reliability was acceptable, alpha = .81 here.'
    '</w:t></w:r></w:p>'
    '<w:p><w:pPr><w:pStyle w:val="BodyText"/></w:pPr>'
    '<w:r><w:t xml:space="preserve">A second paragraph of ordinary prose.</w:t></w:r></w:p>')

ABSENT = "TEXT THAT IS NOT IN THE DOCUMENT AT ALL"


def go(tmp_path, yaml_text, body=BODY):
    """No expected rc — each test states it."""
    src = build_docx(tmp_path / "s.docx", body)
    out = str(tmp_path / "o.docx")
    ep = os.path.join(str(tmp_path), "edits.yaml")
    open(ep, "w", encoding="utf-8").write(
        _provenance_fixture.with_provenance(yaml_text, str(tmp_path)))
    r = subprocess.run([sys.executable, TOOL, src, ep, out],
                       capture_output=True, text=True, encoding="utf-8")
    return r, out


def struck(path):
    d = part(path, "word/document.xml")
    return "".join(n.text or "" for e in d.findall(".//" + q("del"))
                   for n in e.iter(q("delText")))


def comments(path):
    if "word/comments.xml" not in zipfile.ZipFile(path).namelist():
        return ""
    return "".join(n.text or "" for n in part(path, "word/comments.xml").iter(q("t")))


def anchors(path):
    return len(part(path, "word/document.xml").findall(".//" + q("commentRangeStart")))


SOUND_BLOCK = """- id: BLK-SOUND
  tier: 2
  layer: 1-coherence
  what: "a structural change"
  evidence: "-"
  source: document
  source_ref: "doc:para 0"
  source_quote: "Reliability was acceptable, alpha = .81 here."
  block:
    op: delete
    anchor: "Reliability was acceptable"
"""


# ------------------------------------------------------------------ (c) occurrence: 0
OCC0 = """- id: BLK-OCC0
  tier: 2
  layer: 1-coherence
  what: "a structural change addressed at occurrence zero"
  evidence: "-"
  source: document
  source_ref: "doc:para 0"
  source_quote: "Reliability was acceptable, alpha = .81 here."
  block:
    op: delete
    anchor: "%s"
    occurrence: 0
""" % ABSENT


def test_occurrence_zero_does_not_delete_paragraph_zero(tmp_path):
    r, out = go(tmp_path, OCC0)
    assert os.path.isfile(out), r.stdout + r.stderr
    assert "Reliability was acceptable" not in struck(out), (
        "occurrence: 0 struck the first paragraph, which the finding is not about")
    assert r.returncode == 2, f"rc={r.returncode}\n{r.stdout}"
    assert "occurrence" in r.stdout, (
        "the refusal does not name `occurrence` as the thing that is wrong: " + r.stdout)


def test_the_control_an_absent_anchor_at_occurrence_one_already_refused(tmp_path):
    """TWO-SIDED."""
    r, out = go(tmp_path, OCC0.replace("occurrence: 0", "occurrence: 1"))
    assert struck(out) == "", "the control deleted something"
    assert r.returncode == 2, r.stdout


TEXT_OCC0 = """- id: TXT-OCC0
  tier: 1
  layer: 1-numbers-certain
  find: "alpha = .81"
  replace: "alpha = .83"
  occurrence: 0
  what: "a text correction addressed at occurrence zero"
  why: "-"
  evidence: "-"
  verify: "-"
"""


def test_occurrence_zero_on_a_text_edit_is_a_refusal_and_not_a_crash(tmp_path):
    r, out = go(tmp_path, TEXT_OCC0)
    assert "Traceback" not in r.stderr, f"uncaught exception:\n{r.stderr}"
    assert os.path.isfile(out), "a bad occurrence cost the whole review copy"
    assert r.returncode == 2, f"rc={r.returncode}\n{r.stdout}"
    assert "occurrence" in r.stdout, r.stdout


# ------------------------------------------------------------------ (d) a row with no id
GOOD_COMMENT = """- id: GOOD-1
  tier: 2
  layer: 1-coherence
  what: "a sound comment-only finding"
  evidence: "-"
  source: document
  source_ref: "doc:para 1"
  source_quote: "A second paragraph of ordinary prose."
  find: "ordinary prose"
"""
NO_ID = """- tier: 2
  layer: 1-coherence
  what: "a comment-only finding whose emitter forgot the id"
  evidence: "-"
  source: document
  source_ref: "doc:para 0"
  source_quote: "Reliability was acceptable, alpha = .81 here."
  find: "alpha = .81"
"""


def test_one_row_with_no_id_does_not_cost_the_whole_review_copy(tmp_path):
    r, out = go(tmp_path, GOOD_COMMENT + NO_ID)
    assert "Traceback" not in r.stderr, f"uncaught exception:\n{r.stderr}"
    assert os.path.isfile(out), "one row without an id cost the whole review copy"
    body = comments(out)
    assert "GOOD-1" in body, "the sound sibling did not reach the author"
    assert "UNIDENTIFIED" in body, (
        "the id-less finding reached the author by no route: " + body[:400])
    assert "UNIDENTIFIED" in r.stdout, (
        "the run report does not name the emitter defect: " + r.stdout)


def test_an_id_less_row_whose_value_cannot_be_sourced_still_refuses_the_document(tmp_path):
    anon = """- tier: 1
  layer: 1-numbers-certain
  find: "alpha = .81"
  replace: "alpha = .99"
  source: judgement
  source_ref: "doc:para 0"
  source_quote: "Reliability was acceptable, alpha = .81 here."
  what: "an unsupported value on an edit with no id"
  why: "-"
  evidence: "-"
  verify: "-"
"""
    r, out = go(tmp_path, anon)
    assert r.returncode == 1, f"rc={r.returncode}\n{r.stdout}"
    assert "unattributable" in r.stdout + r.stderr, r.stdout
    assert not os.path.exists(out), "a refusal nothing can act on left a copy behind"


# ------------------------------------------------------------------ (e) block: {}
EMPTY_BLOCK = """- id: BLK-EMPTY
  tier: 2
  layer: 1-coherence
  what: "a block edit whose spec is an empty mapping"
  evidence: "-"
  source: document
  source_ref: "doc:para 0"
  source_quote: "Reliability was acceptable, alpha = .81 here."
  block: {}
"""


def test_an_empty_block_mapping_is_not_read_as_a_text_edit(tmp_path):
    r, out = go(tmp_path, EMPTY_BLOCK)
    assert "Traceback" not in r.stderr, f"uncaught exception:\n{r.stderr}"
    assert os.path.isfile(out), "an empty block spec cost the whole review copy"
    assert r.returncode == 2, f"rc={r.returncode}\n{r.stdout}"
    assert "BLK-EMPTY" in comments(out), (
        "the finding reached the author by no route: " + comments(out)[:300])


# ------------------------------------------------------------------ (f) a table with no rows
EMPTY_TABLE = """- id: BLK-TBL
  tier: 2
  layer: 1-coherence
  what: "an insertion carrying a table with no rows"
  evidence: "-"
  source: document
  source_ref: "doc:para 0"
  source_quote: "Reliability was acceptable, alpha = .81 here."
  block:
    op: insert
    after: "Reliability was acceptable"
    content:
      - type: table
        rows: []
"""


def test_an_inserted_table_with_no_rows_is_refused_before_anything_is_written(tmp_path):
    """It has to be refused before anything is inserted."""
    r, out = go(tmp_path, EMPTY_TABLE)
    assert "Traceback" not in r.stderr, f"uncaught exception:\n{r.stderr}"
    assert os.path.isfile(out), "an empty table cost the whole review copy"
    assert r.returncode == 2, f"rc={r.returncode}\n{r.stdout}"
    assert "BLK-TBL" in comments(out), (
        "the finding reached the author by no route: " + comments(out)[:300])
    assert "table with no" in r.stdout, r.stdout


# ------------------------------------------------------- (g) withheld insert, string content
WITHHELD_STRING_CONTENT = """- id: "BLK:STR"
  tier: 2
  layer: 1-notation
  what: "a withheld insertion whose content is a list of strings"
  evidence: "-"
  block:
    op: insert
    after: "Reliability was acceptable"
    content:
      - "oops"
"""


def test_a_withheld_insertion_with_string_content_leaves_no_partial_docx(tmp_path):
    r, out = go(tmp_path, WITHHELD_STRING_CONTENT)
    assert "Traceback" not in r.stderr, f"uncaught exception:\n{r.stderr}"
    assert os.path.isfile(out), "the review copy was lost"
    names = zipfile.ZipFile(out).namelist()
    assert anchors(out) == 0 or "word/comments.xml" in names, (
        "a comment anchor was written into a package with no comments part")
    assert "BLK:STR" in comments(out), (
        "the withheld finding reached the author by no route: " + comments(out)[:300])
    assert "content item 0" in r.stdout, (
        "the run reports a clean withhold rather than naming the malformed content: "
        + r.stdout)


# --------------------------------------------- (a) a block edit that could not be applied
WITHHELD_ABSENT_ANCHOR = """- id: "BLK:MISS"
  tier: 2
  layer: 1-notation
  what: "a withheld block deletion whose anchor is not in the document"
  evidence: "-"
  block:
    op: delete
    anchor: "%s"
""" % ABSENT

WITHHELD_NOT_A_MAPPING = """- id: "BLK:OOPS"
  tier: 2
  layer: 1-notation
  what: "a withheld block edit whose spec is a string"
  evidence: "-"
  block: oops
"""


def test_a_block_edit_whose_anchor_is_absent_still_reaches_the_author(tmp_path):
    r, out = go(tmp_path, WITHHELD_ABSENT_ANCHOR)
    assert os.path.isfile(out), r.stdout
    body = comments(out)
    assert "BLK:MISS" in body, "the finding reached the author by no route: " + body[:300]
    assert "NOT APPLIED" in body, (
        "the comment does not say the change was not made: " + body[:400])
    assert anchors(out) >= 1, "the comment has no anchor, so Word will not display it"


def test_a_block_spec_that_is_not_a_mapping_still_reaches_the_author(tmp_path):
    r, out = go(tmp_path, WITHHELD_NOT_A_MAPPING)
    assert os.path.isfile(out), r.stdout
    body = comments(out)
    assert "BLK:OOPS" in body, "the finding reached the author by no route: " + body[:300]
    assert "NOT APPLIED" in body, body[:400]


def test_an_unplaced_block_edit_says_so_in_a_sentence_of_its_own(tmp_path):
    """A SOURCED block edit that could not be applied, NOT a withheld one."""
    r, out = go(tmp_path, OCC0.replace("occurrence: 0", "occurrence: 1"))
    body = comments(out)
    assert "BLK-OCC0" in body, "the finding reached the author by no route: " + body[:300]
    assert "could not be made" in body, (
        "the comment does not say the structural change was not performed: " + body[:400])
    assert "could not show where its value came from" not in body, (
        "an edit that IS sourced was labelled as unsourceable: " + body[:400])
    assert "block anchor not found" in body, (
        "the comment does not name WHY it could not be made: " + body[:400])


def test_a_sound_block_edit_is_still_performed(tmp_path):
    """THE CONTROL."""
    r, out = go(tmp_path, SOUND_BLOCK)
    assert r.returncode == 0, f"rc={r.returncode}\n{r.stdout}"
    assert "Reliability was acceptable" in struck(out), \
        "the sound block deletion was not performed"


# ---------------------------------------------------- (b) a withheld spec that is malformed
WITHHELD_BROKEN_UNTIL = """- id: "BLK:UNTIL"
  tier: 2
  layer: 1-notation
  what: "a withheld block deletion whose `until` resolves nowhere"
  evidence: "-"
  block:
    op: delete
    anchor: "Reliability was acceptable"
    until: "%s"
""" % ABSENT


def test_a_withheld_block_with_a_broken_until_is_not_a_clean_withhold(tmp_path):
    """`_withheld_block` must not short-circuit before `until` is resolved, or a spec that could never be
    performed is reported as a sound proposal to make by hand."""
    r, out = go(tmp_path, WITHHELD_BROKEN_UNTIL)
    assert r.returncode == 2, (
        f"a withheld block with an unresolvable `until` reported a clean run: "
        f"rc={r.returncode}\n{r.stdout}")
    assert "BLK:UNTIL" in comments(out), "the finding reached the author by no route"
    assert "block end anchor not found" in r.stdout, (
        "the structural defect in the withheld spec is not named: " + r.stdout)


def test_a_withheld_block_whose_spec_is_sound_is_still_a_clean_withhold(tmp_path):
    ok = WITHHELD_BROKEN_UNTIL.replace(ABSENT, "A second paragraph")
    r, out = go(tmp_path, ok)
    body = comments(out)
    assert "BLK:UNTIL" in body, body[:300]
    assert "NOT APPLIED" in body, body[:400]
    assert struck(out) == "", "a withheld block edit was performed"
    assert "block end anchor not found" not in r.stdout, (
        "a resolvable `until` was reported as unresolvable: " + r.stdout)
