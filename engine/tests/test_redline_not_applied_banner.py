import os
import subprocess
import sys
import zipfile

from lxml import etree

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "..", "tools")
TOOL = os.path.join(TOOLS, "redline.py")
sys.path.insert(0, TOOLS)
sys.path.insert(0, HERE)
import redline as R                                                   # noqa: E402
import _provenance_fixture                                            # noqa: E402
from test_redline_anchoring import build, para, q, body_of            # noqa: E402

BANNER = "NOT APPLIED — this change was NOT made to the document:"


def run(tmp, src, edits, summary=False):
    ep = os.path.join(tmp, "edits.yaml")
    out = os.path.join(tmp, "out.docx")
    open(ep, "w", encoding="utf-8").write(
        _provenance_fixture.with_provenance(edits, tmp))
    cmd = [sys.executable, TOOL, src, ep, out]
    if summary:
        cmd.append("--summary")
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    return out, r


def comments(path):
    names = set(zipfile.ZipFile(path).namelist())
    if "word/comments.xml" not in names:
        return []
    root = etree.fromstring(zipfile.ZipFile(path).read("word/comments.xml"))
    return ["\n".join(p.xpath("string()") for p in c.findall(f".//{q('p')}"))
            for c in root.findall(q("comment"))]


def about(path, eid):
    got = [t for t in comments(path) if eid in t.split("\n")[0]]
    assert got, f"no comment for {eid} in {[t[:60] for t in comments(path)]}"
    return got[0]


OVERLAP = ('- id: A1\n  tier: 1\n  find: "Table 28"\n  replace: "Table 26"\n'
           '  what: "there is no Table 28"\n  evidence: "the table list"\n'
           '  verify: "count them"\n'
           '- id: B1\n  tier: 1\n  find: "Table 28"\n  replace: "Table 27"\n'
           '  what: "the numbering restarts in the supplementary"\n'
           '  evidence: "the supplementary"\n  verify: "count them"\n')

HYPERLINK_PARA = (
    '<w:p><w:r><w:t xml:space="preserve">The data are at </w:t></w:r>'
    '<w:hyperlink r:id="rId9" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    '<w:r><w:t xml:space="preserve">https://osf.io/abc12/</w:t></w:r></w:hyperlink>'
    '<w:r><w:t xml:space="preserve"> for review.</w:t></w:r></w:p>')


def test_an_overlapped_edit_says_its_change_is_not_in_the_document(tmp_path):
    src = build(str(tmp_path / "src.docx"), para("See Table 28 for the breakdown."))
    out, r = run(str(tmp_path), src, OVERLAP)
    assert r.returncode == 0, r.stdout + r.stderr
    loser = about(out, "B1")
    assert 'CHANGE: “Table 28” → “Table 27”' in loser, loser
    assert BANNER in loser, loser
    assert "another review layer proposed a change to these same characters" in loser, loser
    assert BANNER not in about(out, "A1"), about(out, "A1")
    assert "Table 26" in "".join(
        t.text or "" for t in body_of(out).iter(q("t"))), "A1 did not ship"


def test_an_overlapped_edit_does_not_tell_the_author_to_accept_it(tmp_path):
    src = build(str(tmp_path / "src.docx"), para("See Table 28 for the breakdown."))
    out, r = run(str(tmp_path), src,
                 OVERLAP.replace('  verify: "count them"\n- id: B1',
                                 '  verify: "count them"\n  remedy: "Accept the change."'
                                 '\n- id: B1')
                 + '  remedy: "Accept the change."\n')
    assert r.returncode == 0, r.stdout + r.stderr
    loser = about(out, "B1")
    assert "there is no tracked change to accept" in loser, loser


def test_a_frozen_anchor_says_why_the_change_is_absent(tmp_path):
    src = build(str(tmp_path / "src.docx"), HYPERLINK_PARA)
    out, r = run(str(tmp_path), src,
                 '- id: L1\n  tier: 1\n  find: "at https://osf.io/abc12/"\n'
                 '  replace: "at https://osf.io/xyz99/"\n'
                 '  what: "the link points at the wrong project"\n'
                 '  evidence: "the registration"\n  verify: "open it"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    got = about(out, "L1")
    assert BANNER in got, got
    assert "hyperlink" in got, got
    assert body_of(out).find(f".//{q('hyperlink')}") is not None, "the link was cut open"


def test_a_paragraph_the_tool_will_not_rebuild_says_so(tmp_path):
    """THE FOURTH ROUTE."""
    revised = ('<w:p><w:r><w:t xml:space="preserve">The effect was </w:t></w:r>'
               '<w:ins w:id="7" w:author="A" w:date="2026-01-01T00:00:00Z">'
               '<w:r><w:t xml:space="preserve">clearly </w:t></w:r></w:ins>'
               '<w:r><w:t xml:space="preserve">significant, p = .04.</w:t></w:r></w:p>')
    src = build(str(tmp_path / "src.docx"), revised)
    out, r = run(str(tmp_path), src,
                 '- id: R1\n  tier: 1\n  find: "p = .04"\n  replace: "p = .12"\n'
                 '  what: "the recomputed p is .12"\n'
                 '  evidence: "scipy.stats.t.sf"\n  verify: "recompute"\n')
    got = about(out, "R1")
    assert BANNER in got, got
    assert "already carries unaccepted tracked changes" in got, got
    assert "of your own" not in got, got


def test_a_format_edit_that_restyled_nothing_says_so_in_its_comment(tmp_path):
    body = ('<w:p><w:r><w:rPr><w:i/></w:rPr>'
            '<w:t xml:space="preserve">M</w:t></w:r>'
            '<w:r><w:t xml:space="preserve"> = 5.17</w:t></w:r></w:p>')
    src = build(str(tmp_path / "src.docx"), body)
    out, r = run(str(tmp_path), src,
                 '- id: F1\n  tier: 2\n  find: "M = 5.17"\n'
                 '  format: {op: italic, span: "M"}\n'
                 '  what: "the statistical symbol M is not italic"\n'
                 '  evidence: "APA 7 sets statistical symbols in italic"\n'
                 '  verify: "look at it"\n')
    got = about(out, "F1")
    assert BANNER in got, got
    assert "ALREADY carries that formatting" in got, got


def test_a_format_edit_that_did_restyle_carries_no_banner(tmp_path):
    """THE TWO-SIDED CONTROL."""
    body = ('<w:p><w:r><w:t xml:space="preserve">M = 5.17</w:t></w:r></w:p>')
    src = build(str(tmp_path / "src.docx"), body)
    out, r = run(str(tmp_path), src,
                 '- id: F2\n  tier: 2\n  find: "M = 5.17"\n'
                 '  format: {op: italic, span: "M"}\n'
                 '  what: "the statistical symbol M is not italic"\n'
                 '  evidence: "APA 7 sets statistical symbols in italic"\n'
                 '  verify: "look at it"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    got = about(out, "F2")
    assert BANNER not in got, got
    assert body_of(out).find(f".//{q('rPrChange')}") is not None, (
        "the restyle did not reach the document, so this test is not the control it "
        "claims to be")


def test_a_format_edit_states_what_it_changed_even_in_a_full_comment(tmp_path):
    body = ('<w:p><w:r><w:t xml:space="preserve">M = 5.17</w:t></w:r></w:p>')
    src = build(str(tmp_path / "src.docx"), body)
    out, r = run(str(tmp_path), src,
                 '- id: F3\n  tier: 2\n  find: "M = 5.17"\n'
                 '  format: {op: italic, span: "M"}\n'
                 '  what: "the statistical symbol M is not italic"\n'
                 '  evidence: "APA 7 sets statistical symbols in italic"\n'
                 '  verify: "look at it"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    got = about(out, "F3")
    assert "FORMAT: italicise “M”" in got, got


def test_a_trivial_edit_that_shipped_no_change_keeps_its_whole_comment():
    e = {"id": "T1", "band": R.BAND_FORM, "what": "spacing", "tier": 3,
         "layer": "1-notation", "replace": "95% CI ", "find": "95%CI = "}
    assert R._trivial(e), "the control: a band-5 edit that DID ship is still terse"
    e["_no_revision"] = "another review layer is already changing these same characters"
    assert not R._trivial(e)


def test_the_summary_does_not_count_a_downgraded_edit_as_a_tracked_change(tmp_path):
    src = build(str(tmp_path / "src.docx"), para("See Table 28 for the breakdown."))
    out, r = run(str(tmp_path), src, OVERLAP, summary=True)
    assert r.returncode == 0, r.stdout + r.stderr
    head = [t for t in comments(out) if t.startswith("SUMMARY OF THIS REVIEW COPY")]
    assert head, "no summary was written"
    head = head[0]
    assert "1 arrive as a TRACKED CHANGE" in head, head
    assert "1 state a change this tool could NOT make" in head, head
    assert "B1 — states a change that is NOT in the document" in head, head


def test_the_run_log_reports_the_route_split_rather_than_a_reassurance(tmp_path):
    """A count with a comforting sentence after it is how this went three weeks unseen."""
    src = build(str(tmp_path / "src.docx"), para("See Table 28 for the breakdown."))
    out, r = run(str(tmp_path), src, OVERLAP)
    assert "1 overlap" in r.stdout, r.stdout
    assert "NOT APPLIED banner" in r.stdout, r.stdout
    assert "states the proposed change in full" not in r.stdout, r.stdout


def test_the_run_writes_a_delivery_record_beside_the_copy(tmp_path):
    """WHAT EACH EDIT PUT IN THE FILE, where a later check can read it."""
    import json
    src = build(str(tmp_path / "src.docx"), para("See Table 28 for the breakdown."))
    out, r = run(str(tmp_path), src, OVERLAP)
    assert r.returncode == 0, r.stdout + r.stderr
    rec = json.load(open(out + ".delivery.json", encoding="utf-8"))
    assert rec["self_check"] == "ok", rec
    assert rec["edits"]["A1"]["ins"], rec
    assert not any(rec["edits"]["B1"][k] for k in ("ins", "del", "fmt")), rec
    assert rec["edits"]["B1"]["no_revision"], rec


HYPERLINK_TWICE = (
    '<w:p><w:r><w:t xml:space="preserve">See Table 28 at </w:t></w:r>'
    '<w:hyperlink r:id="rId9" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    '<w:r><w:t xml:space="preserve">Table 28</w:t></w:r></w:hyperlink>'
    '<w:r><w:t xml:space="preserve"> here.</w:t></w:r></w:p>')


def test_an_all_true_edit_banners_the_occurrence_that_did_not_land(tmp_path):
    """An `all: true` edit reaches many places under ONE id."""
    src = build(str(tmp_path / "src.docx"),
                para("Table 28 is in the appendix.") + HYPERLINK_TWICE)
    out, r = run(str(tmp_path), src,
                 '- id: ALL1\n  tier: 1\n  all: true\n  find: "Table 28"\n'
                 '  replace: "Table 26"\n  what: "there is no Table 28"\n'
                 '  evidence: "the table list"\n  verify: "count them"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    mine = [t for t in comments(out) if "ALL1" in t.split("\n")[0]]
    assert len(mine) == 3, [t[:60] for t in mine]
    with_banner = [t for t in mine if BANNER in t]
    assert len(with_banner) == 1, (
        f"{len(with_banner)} of {len(mine)} comments carry a banner; before the fix it "
        f"was 0 of 3 and the frozen occurrence said the change had been made")
    assert "hyperlink" in with_banner[0], with_banner[0]
    assert body_of(out).find(f".//{q('hyperlink')}") is not None, "the link was cut open"


def test_a_choice_alternative_that_is_a_pure_deletion_gets_no_banner(tmp_path):
    src = build(str(tmp_path / "src.docx"), para("The result was abc in the table."))
    out, r = run(str(tmp_path), src,
                 '- id: C1\n  tier: 1\n  find: "abc"\n  replace: "abX"\n  choice: "G1"\n'
                 '  option: "correct the third character"\n  what: "the value is wrong"\n'
                 '  evidence: "the output"\n  verify: "recompute"\n'
                 '- id: C2\n  tier: 1\n  find: "abc"\n  replace: "ab"\n  choice: "G1"\n'
                 '  option: "drop the third character"\n  what: "or drop it"\n'
                 '  evidence: "the output"\n  verify: "recompute"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    doc = body_of(out)
    assert len(doc.findall(f".//{q('del')}")) == 1, "the shared deletion did not ship"
    assert BANNER not in about(out, "C2"), about(out, "C2")
    assert BANNER not in about(out, "C1"), about(out, "C1")


def test_a_line_break_is_not_reported_as_a_hyperlink(tmp_path):
    two_line = ('<w:p><w:r><w:t xml:space="preserve">Note. Values are </w:t></w:r>'
                '<w:r><w:br/></w:r>'
                '<w:r><w:t xml:space="preserve">means from teh sample.</w:t></w:r></w:p>')
    src = build(str(tmp_path / "src.docx"), two_line)
    out, r = run(str(tmp_path), src,
                 '- id: BR1\n  tier: 2\n  all: true\n'
                 '  find: "Values are \\nmeans from teh sample."\n'
                 '  replace: "Values are \\nmeans from the sample."\n'
                 '  what: "a typo"\n  evidence: "the word"\n  verify: "read it"\n')
    got = about(out, "BR1")
    assert BANNER in got, got
    assert "line break or a tab" in got, got
    assert "hyperlink" not in got, got


def test_a_paragraph_whose_structure_is_unreadable_does_not_blame_his_revisions(tmp_path):
    assert set(R._REFUSE_ROUTE.values()) == {"unrebuildable", "unreadable"}, R._REFUSE_ROUTE
    for reason, route in R._REFUSE_ROUTE.items():
        assert reason in open(
            os.path.join(TOOLS, "redline.py"), encoding="utf-8").read(), reason
        assert route in R.NO_REVISION_SAYS, route
    assert "tracked changes" in R.NO_REVISION_SAYS["unrebuildable"]
    assert "tracked changes" not in R.NO_REVISION_SAYS["unreadable"]
    assert "limit of ours" in R.NO_REVISION_SAYS["unreadable"]


def test_the_overlap_sentence_does_not_promise_a_revision_that_may_not_exist(tmp_path):
    """State only what is certain."""
    src = build(str(tmp_path / "src.docx"), HYPERLINK_TWICE.replace("See Table 28 at ",
                                                                    "See "))
    out, r = run(str(tmp_path), src,
                 '- id: H1\n  tier: 1\n  find: "Table 28"\n  replace: "Table 26"\n'
                 '  what: "wrong number"\n  evidence: "the list"\n  verify: "count"\n'
                 '- id: H2\n  tier: 1\n  find: "Table 28"\n  replace: "Table 27"\n'
                 '  what: "other wrong number"\n  evidence: "the list"\n'
                 '  verify: "count"\n')
    assert len(body_of(out).findall(f".//{q('ins')}")) == 0, (
        "this fixture is only the control it claims to be if NOTHING shipped")
    loser = about(out, "H2")
    assert BANNER in loser, loser
    assert "revision you can see on this text is that other one" not in loser, loser


def test_a_delivery_record_calls_the_self_check_failed_when_preservation_failed(tmp_path):
    """`self_check` must include `losses` (preservation) and `pkg_problems`, not only `problems`, or a destroyed
    copy records `ok`."""
    src_txt = open(os.path.join(TOOLS, "redline.py"), encoding="utf-8").read()
    i = src_txt.index('"self_check": "failed" if')
    expr = src_txt[i:i + 120]
    for gate in ("problems", "pkg_problems", "losses"):
        assert gate in expr, (gate, expr)
    import json as _json
    out, r = run(str(tmp_path), build(str(tmp_path / "s.docx"),
                                      para("See Table 28 for the breakdown.")), OVERLAP)
    rec = _json.load(open(out + ".delivery.json", encoding="utf-8"))
    assert "w:rPrChange totals" in rec["self_check_excludes"], rec
    assert "preservation" in rec["self_check_covers"], rec


def test_a_block_edit_is_in_the_delivery_record(tmp_path):
    import json as _json
    body = para("Keep this line.") + para("Delete this whole paragraph.")
    src = build(str(tmp_path / "src.docx"), body)
    out, r = run(str(tmp_path), src,
                 '- id: B1\n  tier: 2\n  layer: "6-consolidate"\n'
                 '  block: {op: delete, anchor: "Delete this whole paragraph."}\n'
                 '  what: "the paragraph is a duplicate"\n'
                 '  evidence: "the earlier one"\n  verify: "read both"\n')
    rec = _json.load(open(out + ".delivery.json", encoding="utf-8"))
    assert "B1" in rec["edits"], rec["edits"]
    assert rec["edits"]["B1"] == {"ins": 0, "del": 0, "fmt": 0, "instances": 1,
                                  "no_revision": None, "sunk_instances": 0,
                                  # It DID propose a structural change, which separates it from a comment-only
                                  # finding that proposes none.
                                  "proposes_change": True}, rec["edits"]


def test_a_block_edit_that_DID_delete_reports_what_it_wrote(tmp_path):
    import json as _json
    body = para("Keep this line.") + para("Delete this whole paragraph.")
    src = build(str(tmp_path / "src.docx"), body)
    out, r = run(str(tmp_path), src,
                 '- id: B2\n  tier: 2\n  layer: "1-duplication"\n'
                 '  block: {op: delete, anchor: "Delete this whole paragraph."}\n'
                 '  source: document\n  source_ref: "src.docx:para 1"\n'
                 '  source_quote: "Delete this whole paragraph."\n'
                 '  what: "the paragraph is a duplicate"\n'
                 '  evidence: "the earlier one"\n  verify: "read both"\n')
    rec = _json.load(open(out + ".delivery.json", encoding="utf-8"))
    assert rec["edits"]["B2"]["del"], (rec["edits"], r.stdout)


def test_an_edit_that_proposes_no_change_says_so_in_the_record(tmp_path):
    """Both directions are asserted."""
    import json as _json
    src = build(str(tmp_path / "src.docx"), para("See Table 28 for the breakdown."))
    out, r = run(str(tmp_path), src,
                 '- id: N1\n  tier: 2\n  find: "Table 28"\n'
                 '  what: "two arms disagree about which number this should be"\n'
                 '  evidence: "the two readings"\n  verify: "ask the author"\n'
                 '- id: Y1\n  tier: 1\n  find: "the breakdown"\n'
                 '  replace: "the breakdown of scores"\n  what: "incomplete phrase"\n'
                 '  evidence: "the sentence"\n  verify: "read it"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    rec = _json.load(open(out + ".delivery.json", encoding="utf-8"))
    assert rec["edits"]["N1"]["proposes_change"] is False, rec["edits"]["N1"]
    assert rec["edits"]["Y1"]["proposes_change"] is True, rec["edits"]["Y1"]


def test_the_record_says_which_edit_CARRIES_a_folded_repair(tmp_path):
    import json as _json
    src = build(str(tmp_path / "src.docx"), para("The alpha was .91 and the beta was .40."))
    out, r = run(str(tmp_path), src,
                 '- id: CARRIER\n  tier: 2\n  find: "alpha was .91"\n'
                 '  replace: "alpha was .87"\n  what: "wrong alpha"\n'
                 '  evidence: "the analysis"\n  verify: "read it"\n'
                 '  layered_with: ["FOLDED"]\n'
                 '- id: FOLDED\n  tier: 2\n  find: "beta was .40"\n'
                 '  what: "this repair is in CARRIER"\n'
                 '  evidence: "the analysis"\n  verify: "read it"\n'
                 '  layered_with: ["CARRIER"]\n')
    assert r.returncode == 0, r.stdout + r.stderr
    rec = _json.load(open(out + ".delivery.json", encoding="utf-8"))
    assert rec["edits"]["FOLDED"]["layered_with"] == ["CARRIER"], rec["edits"]["FOLDED"]
    c = rec["edits"]["CARRIER"]
    assert c["ins"] or c["del"], c
