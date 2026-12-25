import os, sys, zipfile

from lxml import etree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import subprocess                                                            # noqa: E402
from test_redline import build_docx, run, part, q, TOOL                      # noqa: E402
import _provenance_fixture                                                   # noqa: E402


def accepted(d):
    return "".join((t.text or "") for t in d.iter(q("t"))
                   if not any(a.tag == q("del") for a in t.iterancestors()))


def _blast_edits(tmp_path, text):
    p = os.path.join(str(tmp_path), "edits.yaml")
    open(p, "w", encoding="utf-8").write(
        _provenance_fixture.with_provenance(text, str(tmp_path)))
    return p

BODY = (
    '<w:p><w:r><w:t xml:space="preserve">Participants were recruited on Studdy in 2019.'
    '</w:t></w:r></w:p>'
    '<w:p><w:r><w:t xml:space="preserve">The effect was large, eta2 = .19, 95% CI '
    '[.20, .36] overall.</w:t></w:r></w:p>'
    '<w:p><w:r><w:t xml:space="preserve">Reliability was acceptable, alpha = .81 here.'
    '</w:t></w:r></w:p>')

EDITS = """- id: GOOD-1
  tier: 1
  layer: 1-numbers-certain
  find: "eta2 = .19, 95% CI"
  replace: "eta2 = .19, 90% CI"
  what: "an F-derived effect size at 95%"
  why: "-"
  evidence: "-"
  verify: "-"
- id: GOOD-2
  tier: 1
  layer: 1-numbers-certain
  find: "alpha = .81"
  replace: "alpha = .81, 95% CI [.76, .85]"
  what: "an alpha with no interval"
  why: "-"
  evidence: "-"
  verify: "-"
- id: TABLES-013
  tier: 2
  layer: 1-notation
  find: "Studdy"
  replace: "Study"
  source: judgement
  source_ref: "doc:para 0"
  source_quote: "Participants were recruited on Studdy in 2019."
  what: "a misspelled platform name"
  why: "-"
  evidence: "-"
  verify: "-"
  # `remedy` IS REQUIRED FOR THIS FIXTURE TO EXERCISE THE DEFECT. Without it `comment_body`
  # never reaches the `WHAT TO DO` branch at all, and the test asserting the instruction is
  # rewritten passes against a comment that simply has no instruction -- a test green for
  # the absence of the thing it tests. Real findings carry one; the row this reproduces
  # carried "Accept the change, or reject it and keep the sentence as written."
  remedy: "Accept the change, or reject it and keep the sentence as written."
"""


def texts(path):
    d = part(path, "word/document.xml")
    return "".join(n.text or "" for n in d.iter(q("t"), q("delText")))


def test_one_unsourceable_correction_does_not_cost_the_whole_review_copy(tmp_path):
    """THE DEFECT. 163 edits and 122 corrections were discarded for one row."""
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    run(src, EDITS, out, expect_rc=2)
    assert os.path.isfile(out), \
        "no review copy was produced at all -- one row cost the author every other edit"


def test_the_edits_that_are_sourced_still_ship_as_tracked_changes(tmp_path):
    """A correction whose provenance is fine is not implicated by one whose provenance is not."""
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    run(src, EDITS, out, expect_rc=2)
    d = part(out, "word/document.xml")
    live = accepted(d)
    assert "90% CI" in live, "GOOD-1 did not ship"
    assert "[.76, .85]" in live, "GOOD-2 did not ship"


def test_the_withheld_correction_is_not_applied_to_the_document(tmp_path):
    """Downgrading is not accepting."""
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    run(src, EDITS, out, expect_rc=2)
    d = part(out, "word/document.xml")
    ins = "".join(n.text or "" for e in d.findall(".//" + q("ins")) for n in e.iter(q("t")))
    assert "Study" not in ins, "an unsourceable correction was written into the manuscript"
    assert "Studdy" in texts(out), "the author's own word was removed anyway"


def test_the_withheld_correction_reaches_the_author_as_a_comment(tmp_path):
    """It never silently disappears."""
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    run(src, EDITS, out, expect_rc=2)
    names = zipfile.ZipFile(out).namelist()
    assert "word/comments.xml" in names, "the withheld finding reached the author by no route"
    body = etree.tostring(part(out, "word/comments.xml"), encoding="unicode")
    assert "TABLES-013" in body, "the comment does not name the finding"


def test_the_run_still_fails_and_names_what_it_withheld(tmp_path):
    """Exit 0 would let a mislabelled batch ship as comments with nobody told."""
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    stdout = run(src, EDITS, out, expect_rc=2)
    assert "TABLES-013" in stdout, "the loss was not named"
    assert "source: judgement" in stdout, "the reason for the loss was not stated"


def test_a_document_with_no_refusal_at_all_is_unaffected(tmp_path):
    """THE CONTROL."""
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    clean = EDITS.split("- id: TABLES-013")[0]
    run(src, clean, out, expect_rc=0)
    d = part(out, "word/document.xml")
    live = accepted(d)
    assert "90% CI" in live and "[.76, .85]" in live


def test_a_withheld_finding_does_not_tell_the_author_to_accept_a_change_that_is_not_there(
        tmp_path):
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    run(src, EDITS, out, expect_rc=2)
    cm = part(out, "word/comments.xml")
    for c in cm.findall(".//" + q("comment")):
        text = "".join(n.text or "" for n in c.iter(q("t")))
        if "TABLES-013" not in text:
            continue
        assert "NOT APPLIED" in text, "the withholding is not stated where the author reads it"
        assert "no tracked change to accept" in text, \
            "the comment still instructs the author to accept a revision that is not there"
        return
    raise AssertionError("no comment for the withheld finding")


CHOICE = """- id: OPT-A-001
  tier: 2
  layer: 1-numbers-certain
  find: "alpha = .81"
  replace: "alpha = .81, 95% CI [.76, .85]"
  choice: G1
  option: "add the interval"
  what: "an alpha with no interval"
  why: "-"
  evidence: "-"
  verify: "-"
- id: OPT-B-002
  tier: 2
  layer: 1-notation
  find: "alpha = .81"
  replace: "Cronbach's alpha = .81"
  choice: G1
  option: "name the coefficient"
  source: judgement
  source_ref: "doc:para 2"
  source_quote: "Reliability was acceptable, alpha = .81 here."
  what: "an unnamed reliability coefficient"
  why: "-"
  evidence: "-"
  verify: "-"
"""


def test_a_choice_group_that_loses_a_member_is_withheld_whole(tmp_path):
    """A choice group that loses a member before it ships stops being a choice."""
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    stdout = run(src, CHOICE, out, expect_rc=2)
    d = part(out, "word/document.xml")
    ins = "".join(n.text or "" for e in d.findall(".//" + q("ins")) for n in e.iter(q("t")))
    assert "[.76, .85]" not in ins, \
        "the sound option shipped alone, so its comment names a sibling that is not there"
    assert "Cronbach" not in ins, "the refused option was written into the document"
    assert "OPT-A-001" in stdout and "OPT-B-002" in stdout, \
        "the run does not name both members of the withheld group"
    assert "choice group" in stdout, "the reason the sound option was withheld is not stated"


SOUND = """- id: CI-95
  tier: 1
  layer: 1-numbers-certain
  find: "eta2 = .19, 95% CI"
  replace: "eta2 = .19, 90% CI"
  what: "an F-derived effect size at 95%"
  why: "-"
  evidence: "-"
  verify: "-"
"""

COLON_UNSOURCED = """- id: "CI-95:100"
  tier: 2
  layer: 1-notation
  find: "alpha = .81"
  replace: "alpha = .99"
  source: judgement
  source_ref: "doc:para 2"
  source_quote: "Reliability was acceptable, alpha = .81 here."
  what: "an unsupported reliability value"
  why: "-"
  evidence: "-"
  verify: "-"
"""


def test_a_colon_in_an_edit_id_does_not_ship_the_unsourced_value(tmp_path):
    """`CI-95:100`'s refusal truncated to `CI-95`, a real and SOUND id."""
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    run(src, SOUND + COLON_UNSOURCED, out, expect_rc=2)
    d = part(out, "word/document.xml")
    ins = "".join(n.text or "" for e in d.findall(".//" + q("ins")) for n in e.iter(q("t")))
    assert "alpha = .99" not in ins, \
        "the unsourced value reached the manuscript because its id contained a colon"
    assert "90% CI" in accepted(d), \
        "the SOUND correction was withheld instead of the bad one"


BLOCK_UNSOURCED = """- id: "CI-95:200"
  tier: 2
  layer: 1-notation
  what: "an unsourced structural change"
  evidence: "-"
  block:
    op: delete
    anchor: "Reliability was acceptable"
"""

ANONYMOUS = """- tier: 1
  layer: 1-numbers-certain
  find: "alpha = .81"
  replace: "alpha = .99"
  source: judgement
  source_ref: "doc:para 2"
  source_quote: "Reliability was acceptable, alpha = .81 here."
  what: "an unsupported value on an edit with no id"
  why: "-"
  evidence: "-"
  verify: "-"
"""


def test_a_colon_in_a_block_edits_id_does_not_ship_an_unsourced_structural_change(
        tmp_path):
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    stdout = run(src, SOUND + BLOCK_UNSOURCED, out, expect_rc=2)
    assert "CI-95:200" in stdout, "the withheld block edit is not named in the run report"
    d = part(out, "word/document.xml")
    struck = "".join(n.text or "" for e in d.findall(".//" + q("del"))
                     for n in e.iter(q("delText")))
    assert "Reliability was acceptable" not in struck, \
        "the unsourced block deletion was performed on the author's document"
    live = "".join(n.text or "" for n in d.iter(q("t")))
    assert "Reliability was acceptable" in live, \
        "the author's paragraph is gone from the document"
    assert "90% CI" in accepted(d),         "the sound edit did not ship alongside the withheld block"


def test_a_withheld_block_edit_still_reaches_the_author_as_a_comment(tmp_path):
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    run(src, SOUND + BLOCK_UNSOURCED, out, expect_rc=2)
    cm = part(out, "word/comments.xml")
    text = "".join(n.text or "" for n in cm.iter(q("t")))
    assert "CI-95:200" in text, "the withheld block finding reached the author by no route"
    assert "NOT APPLIED" in text, \
        "the comment describes a restructure without saying it did not happen"


def test_the_only_thing_that_still_refuses_a_whole_document_is_an_unownable_refusal(
        tmp_path):
    """WHERE FAIL-CLOSED STILL LIVES, now that block edits are withholdable."""
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    r = subprocess.run([sys.executable, TOOL, src,
                        _blast_edits(tmp_path, SOUND + ANONYMOUS), out],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "unattributable" in r.stdout + r.stderr, r.stdout + r.stderr
    assert not os.path.exists(out), "a refusal nothing can act on still left a copy behind"


REVISED_BODY = (
    '<w:p><w:r><w:t xml:space="preserve">The study recruited participants online and '
    'measured several outcomes across two waves.</w:t></w:r></w:p>'
    '<w:p><w:ins w:id="900" w:author="A Human" w:date="2026-01-01T00:00:00Z">'
    '<w:r><w:t xml:space="preserve">Reliability was acceptable, alpha = .81 here.'
    '</w:t></w:r></w:ins></w:p>'
    '<w:p><w:r><w:t xml:space="preserve">Descriptives appear in Table 1 and the full '
    'matrix is in the supplement.</w:t></w:r></w:p>')

IN_REVISED = """- id: ALPHA-03
  tier: 2
  layer: 1-numbers-certain
  find: "alpha = .81"
  replace: "alpha = .84"
  what: "a reliability that disagrees with the analysis output"
  why: "-"
  evidence: "-"
  verify: "-"
"""


def _anchors(path):
    n_c = len(part(path, "word/comments.xml").findall(".//" + q("comment")))
    d = part(path, "word/document.xml")
    return n_c, len(d.findall(".//" + q("commentRangeStart")))


def test_a_finding_in_a_paragraph_the_author_already_revised_is_visible_in_word(tmp_path):
    """THE CONTROL CASE, and it is not about withholding at all."""
    src = build_docx(tmp_path / "s.docx", REVISED_BODY)
    out = str(tmp_path / "o.docx")
    run(src, IN_REVISED, out, expect_rc=2)
    n_c, starts = _anchors(out)
    assert n_c == 1, f"expected the finding's comment, got {n_c}"
    assert starts == 1, \
        "the comment has no commentRangeStart — Word shows nothing and it would be counted as delivered"


def test_a_withheld_finding_in_a_revised_paragraph_is_visible_too(tmp_path):
    src = build_docx(tmp_path / "s.docx", REVISED_BODY)
    out = str(tmp_path / "o.docx")
    withheld = IN_REVISED.replace("layer: 1-numbers-certain", "layer: 1-notation").replace(
        '  what: "a reliability', '  source: judgement\n'
        '  source_ref: "doc:para 1"\n'
        '  source_quote: "Reliability was acceptable, alpha = .81 here."\n'
        '  what: "a reliability')
    run(src, withheld, out, expect_rc=2)
    n_c, starts = _anchors(out)
    assert n_c == 1 and starts == 1, f"comments={n_c} rangeStart={starts}"


def test_the_withheld_comment_is_anchored_and_not_merely_present(tmp_path):
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    run(src, EDITS, out, expect_rc=2)
    d = part(out, "word/document.xml")
    starts = {e.get(q("id")) for e in d.findall(".//" + q("commentRangeStart"))}
    ends = {e.get(q("id")) for e in d.findall(".//" + q("commentRangeEnd"))}
    refs = {e.get(q("id")) for e in d.findall(".//" + q("commentReference"))}
    cm = part(out, "word/comments.xml")
    for c in cm.findall(".//" + q("comment")):
        text = "".join(n.text or "" for n in c.iter(q("t")))
        if "TABLES-013" in text:
            cid = c.get(q("id"))
            assert cid in starts and cid in ends and cid in refs, \
                f"comment {cid} is an orphan: start={cid in starts} end={cid in ends} ref={cid in refs}"
            return
    raise AssertionError("no comment for the withheld finding")


PPR_BODY = (
    '<w:p><w:pPr><w:pStyle w:val="BodyText"/></w:pPr>'
    '<w:r><w:t xml:space="preserve">Reliability was acceptable, alpha = .81 here.'
    '</w:t></w:r></w:p>'
    '<w:p><w:pPr><w:pStyle w:val="BodyText"/></w:pPr>'
    '<w:r><w:t xml:space="preserve">A second paragraph of ordinary prose.</w:t></w:r></w:p>')

SOUND_BLOCK = """- id: BLK-01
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


def _before_ppr(path):
    """Comment anchors written in front of their paragraph's `w:pPr` — schema-invalid."""
    d = part(path, "word/document.xml")
    n = 0
    for para in d.iter(q("p")):
        kids = list(para)
        for i, k in enumerate(kids):
            if k.tag == q("commentRangeStart") and any(
                    x.tag == q("pPr") for x in kids[i + 1:]):
                n += 1
    return n


def test_a_block_comment_is_not_written_in_front_of_the_paragraph_properties(tmp_path):
    src = build_docx(tmp_path / "s.docx", PPR_BODY)
    out = str(tmp_path / "o.docx")
    run(src, SOUND_BLOCK, out, expect_rc=0)
    assert _before_ppr(out) == 0, \
        "a commentRangeStart was written in front of w:pPr — Word may refuse the file"
    d = part(out, "word/document.xml")
    assert len(d.findall(".//" + q("commentRangeStart"))) == 1, "the comment lost its anchor"


def test_a_malformed_block_spec_is_a_refusal_and_not_a_traceback(tmp_path):
    src = build_docx(tmp_path / "s.docx", PPR_BODY)
    out = str(tmp_path / "o.docx")
    bad = ('- id: BLK-02\n  tier: 2\n  layer: 1-coherence\n  what: "x"\n'
           '  evidence: "-"\n'
           '  source: document\n'
           '  source_ref: "doc:para 0"\n'
           '  source_quote: "Reliability was acceptable, alpha = .81 here."\n'
           '  block: oops\n')
    r = subprocess.run([sys.executable, TOOL, src, _blast_edits(tmp_path, bad), out],
                       capture_output=True, text=True, encoding="utf-8")
    assert "Traceback" not in r.stderr, f"uncaught exception:\n{r.stderr}"
    assert r.returncode == 2, f"rc={r.returncode}\n{r.stdout}\n{r.stderr}"
    assert os.path.isfile(out), "one malformed row still cost the whole review copy"
    assert "not a mapping" in r.stdout, r.stdout
    # AND THE FINDING IS IN THE FILE THE AUTHOR OPENS.
    cm = part(out, "word/comments.xml")
    said = "".join(n.text or "" for n in cm.iter(q("t")))
    assert "BLK-02" in said, f"the refused row reached the author by no route: {said[:300]}"
    assert "NOT APPLIED" in said, f"the comment does not say nothing was done: {said[:300]}"
    d = part(out, "word/document.xml")
    assert len(d.findall(".//" + q("commentRangeStart"))) >= 1, \
        "the comment has no anchor, so Word never displays it"


def test_a_withheld_flag_in_the_input_cannot_suppress_a_sound_change(tmp_path):
    """`withheld` is `main`'s own state, computed from THIS run's provenance refusals, and it decides that a
    change is not made."""
    src = build_docx(tmp_path / "s.docx", PPR_BODY)
    out = str(tmp_path / "o.docx")
    injected = SOUND_BLOCK.replace('  block:\n',
                                   '  withheld:\n    - "manual"\n  block:\n')
    run(src, injected, out, expect_rc=0)
    d = part(out, "word/document.xml")
    assert len(d.findall(".//" + q("del"))) > 0, \
        "a sound block deletion was suppressed by a `withheld` key in its own yaml"
    cm = part(out, "word/comments.xml")
    text = "".join(n.text or "" for n in cm.iter(q("t")))
    assert "NOT APPLIED" not in text, \
        "the comment claims the change was withheld when it was made"


def test_the_reconciliation_refuses_when_a_refusal_has_no_owner(tmp_path, monkeypatch):
    """It still stands between a future cross-edit rule in `provenance` and a refusal that is printed and then
    ignored while its edit ships."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "..", "tools"))
    import provenance                                                    # noqa: E402
    import redline                                                       # noqa: E402

    real = provenance.problems

    def ghost(edits):
        out = list(real(edits))
        if len(edits) > 1:
            out.append("GHOST-01: a refusal that belongs to no edit in this run")
        return out

    monkeypatch.setattr(provenance, "problems", ghost)
    src = build_docx(tmp_path / "s.docx", BODY)
    out = str(tmp_path / "o.docx")
    rc = redline.main(src, _blast_edits(tmp_path, SOUND + COLON_UNSOURCED), out)
    assert rc == 1, "a refusal with no owner did not refuse the document"
    assert not os.path.exists(out), "the document was written despite an unowned refusal"
