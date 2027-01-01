"""Minimal tracked changes: a tracked change strikes ONLY what it changes."""
import os, sys, zipfile

from lxml import etree
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import _provenance_fixture                                                   # noqa: E402
from test_redline import build_docx, run, part, q                            # noqa: E402
import preservation                                                         # noqa: E402
import redline                                                              # noqa: E402


def edits(find, replace, eid="M1", layer="1-notation"):
    return (f'- id: {eid}\n  tier: 2\n  layer: {layer}\n  find: "{find}"\n'
            f'  replace: "{replace}"\n  what: "w"\n  why: "y"\n  evidence: "e"\n'
            f'  verify: "v"\n  remedy: "r"\n')


def markup(tmp_path, body, find, replace):
    src = build_docx(tmp_path / "s.docx", body)
    out = str(tmp_path / "o.docx")
    run(src, edits(find, replace), out)
    d = part(out, "word/document.xml")
    struck = "".join(n.text or "" for e in d.findall(".//" + q("del"))
                     for n in e.iter(q("delText")))
    added = "".join(n.text or "" for e in d.findall(".//" + q("ins"))
                    for n in e.iter(q("t")))
    live = "".join((t.text or "") for t in d.iter(q("t"))
                   if not any(a.tag == q("del") for a in t.iterancestors()))
    back = "".join((t.text or "") for t in d.iter(q("t"), q("delText"))
                   if not any(a.tag == q("ins") for a in t.iterancestors()))
    return struck, added, live, back


def test_adding_a_full_stop_strikes_nothing(tmp_path):
    body = ('<w:p><w:r><w:t xml:space="preserve">summarize the mechanisms (Moreno et al, '
            '2010). Olsen et al. (2011) conducted a diary study.</w:t></w:r></w:p>')
    struck, added, live, back = markup(tmp_path, body, "Moreno et al", "Moreno et al.")
    assert struck == "", \
        f"adding a full stop struck {struck!r} — nothing needed to be deleted at all"
    assert added == ".", f"the insertion carries {added!r}, not the one character that changed"
    assert "(Moreno et al., 2010)" in live
    assert "(Moreno et al, 2010)" in back, "rejecting no longer gives the author's own text"


def test_changing_one_word_does_not_strike_the_sentence(tmp_path):
    """SCREENSHOT 2."""
    body = ('<w:p><w:r><w:t xml:space="preserve">The session consists of four blocks: the '
            '25-item Trait Rating Inventory.</w:t></w:r></w:p>')
    struck, added, live, back = markup(
        tmp_path, body, "The session consists of four blocks:",
        "The session consisted of four blocks:")
    assert struck == "consists", \
        f"the whole sentence was struck to change one word: {struck!r}"
    assert added == "consisted", f"the insertion carries {added!r}"
    assert "The session consisted of four blocks:" in live
    assert "The session consists of four blocks:" in back


def test_a_number_is_changed_whole_and_never_by_the_digit(tmp_path):
    """`.16` -> `.18` is one value, not a `6` swapped for an `8`."""
    body = ('<w:p><w:r><w:t xml:space="preserve">The effect was r(118) = .14 overall.'
            '</w:t></w:r></w:p>')
    struck, added, _, _ = markup(tmp_path, body, "r(118) = .14", "r(111) = .17")
    assert struck == "118" + "14" and added == "111" + "17", \
        f"expected whole numbers, got struck={struck!r} added={added!r}"


def test_a_span_that_changes_nothing_is_refused_rather_than_shipped(tmp_path):
    """An edit whose replacement equals its anchor is not offered as a change."""
    body = '<w:p><w:r><w:t xml:space="preserve">Reliability was acceptable.</w:t></w:r></w:p>'
    src = build_docx(tmp_path / "s.docx", body)
    out = str(tmp_path / "o.docx")
    stdout = run(src, edits("was acceptable", "was acceptable"), out, expect_rc=2)
    assert "with itself" in stdout and "changes nothing" in stdout, stdout
    d = part(out, "word/document.xml")
    assert d.findall(".//" + q("ins")) == [], \
        "an edit that changes nothing still wrote a tracked change"


def test_the_gate_sees_a_revision_that_strikes_more_than_it_changes(tmp_path):
    p = etree.fromstring(
        f'<w:p xmlns:w="{redline.W}">'
        f'<w:del><w:r><w:delText>The session consists of four blocks:</w:delText></w:r></w:del>'
        f'<w:ins><w:r><w:t>The session consisted of four blocks:</w:t></w:r></w:ins>'
        f'</w:p>')
    bad = redline.non_minimal(p)
    assert bad, "the gate did not see a whole sentence struck to change one word"
    assert bad[0][2] == "The session  of four blocks:", bad


def test_the_gate_passes_a_minimal_revision(tmp_path):
    p = etree.fromstring(
        f'<w:p xmlns:w="{redline.W}">'
        f'<w:r><w:t>The session </w:t></w:r>'
        f'<w:del><w:r><w:delText>consists</w:delText></w:r></w:del>'
        f'<w:ins><w:r><w:t>consisted</w:t></w:r></w:ins>'
        f'<w:r><w:t> of four blocks:</w:t></w:r></w:p>')
    assert redline.non_minimal(p) == [], redline.non_minimal(p)


def test_a_choice_groups_shared_deletion_is_exempt(tmp_path):
    xml = (f'<w:p xmlns:w="{redline.W}">'
           f'<w:del w:id="5"><w:r><w:delText>95% [.20, .36]</w:delText></w:r></w:del>'
           f'<w:ins w:id="6"><w:r><w:t>95% [.22, .35]</w:t></w:r></w:ins>'
           f'<w:ins w:id="7"><w:r><w:t>95% [.19, .38]</w:t></w:r></w:ins></w:p>')
    p = etree.fromstring(xml)
    assert redline.non_minimal(p, choice_dels={"5"}) == []
    assert redline.non_minimal(p) != [], \
        "the fixture passes the ordinary rule, so this test asserts nothing"


REAL_TRACE_FIND = "r(204) = .47, p < .001, 95%[.36, .57]"
REAL_TRACE_REPL = "r(191) = .46, p < .001, 95%[.35, .57]"


def test_a_dense_statistic_does_not_fall_back_to_striking_everything():
    """`edit_regions` once tracked each region's `replace` bounds by ACCUMULATED SHIFTS."""
    regs = redline.edit_regions(REAL_TRACE_FIND, REAL_TRACE_REPL)
    assert len(regs) > 1, f"still one whole-span region: {regs}"
    assert not (regs[0][0] == 0 and regs[0][1] == len(REAL_TRACE_FIND)), \
        f"fell back to striking the whole anchor: {regs}"
    struck = "".join(REAL_TRACE_FIND[a:b] for a, b, _ in regs)
    assert "p < .001" not in struck, \
        f"the unchanged p was struck and written back: {struck!r}"
    assert "204" in struck and "191" in "".join(t for _a, _b, t in regs), \
        f"the sample size correction did not ship: {regs}"
    # AND IT STILL REBUILDS. Minimality that loses a character is not minimality.
    out, prev = [], 0
    for a, b, t in regs:
        out += [REAL_TRACE_FIND[prev:a], t]
        prev = b
    out.append(REAL_TRACE_FIND[prev:])
    assert "".join(out) == REAL_TRACE_REPL


def test_a_statistical_clause_between_two_changes_is_never_merged_away():
    find = ("the first alternative explanation we considered, p < .001, "
            "the second alternative explanation we considered")
    repl = ("a completely different opening statement entirely, p < .001, "
            "a completely different closing statement entirely")
    regs = redline.edit_regions(find, repl)
    struck = "".join(find[a:b] for a, b, _ in regs)
    assert "p < .001" not in struck, \
        f"the statistic was struck and written back: regions={regs} struck={struck!r}"
    assert len(regs) == 2, f"expected the statistic to hold the two changes apart: {regs}"


def test_prose_shared_between_two_rewrites_is_still_merged():
    find = "we ran one study, and we report every measure"
    repl = "a single experiment was run, and all measures are disclosed"
    regs = redline.edit_regions(find, repl)
    assert len(regs) == 1, \
        f"a five-character prose island was kept and split the rewrite in three: {regs}"


def test_a_pure_deletion_among_the_answers_narrows_the_shared_span_to_nothing():
    assert redline.common_affixes("abc", ["", "abd"]) == (0, 0)
    assert redline.common_affixes("abc", ["abd", "abe"]) == (2, 0)
    # CONTROL: no answers at all still returns a span rather than raising on `min([])`.
    assert redline.common_affixes("abc", []) == (0, 0)


def test_two_adjacent_insertions_are_not_a_choice_unless_the_emitter_says_so():
    xml = (f'<w:p xmlns:w="{redline.W}">'
           f'<w:del w:id="7"><w:r><w:delText>the whole clause here</w:delText></w:r></w:del>'
           f'<w:ins w:id="8"><w:r><w:t>the whole clause there</w:t></w:r></w:ins>'
           f'<w:ins w:id="9"><w:r><w:t>and something else</w:t></w:r></w:ins></w:p>')
    p = etree.fromstring(xml)
    assert redline.non_minimal(p, choice_dels={"7"}) == [], \
        "a DECLARED choice group was reported as non-minimal"
    undeclared = redline.non_minimal(p)
    assert undeclared, \
        "an undeclared deletion was exempted because two insertions happened to follow it"
    assert "the whole clause " in undeclared[0][2], undeclared


def test_the_gate_sees_a_whole_span_revision_that_kept_most_of_its_text():
    p = etree.fromstring(
        f'<w:p xmlns:w="{redline.W}">'
        f'<w:del w:id="1"><w:r><w:delText>.14 [.07, .21]</w:delText></w:r></w:del>'
        f'<w:ins w:id="2"><w:r><w:t>.14 [.08, .19]</w:t></w:r></w:ins></w:p>')
    real = redline.edit_regions
    try:
        # EXACTLY WHAT THE FALLBACK RETURNS — `return [(0, len(find), replace)]`.
        redline.edit_regions = lambda f, r: [(0, len(f), r)]
        bad = redline.non_minimal(p)
    finally:
        redline.edit_regions = real
    assert bad, ("with `edit_regions` failing, the gate agreed with it — a revision that "
                 "struck `.14 [` and wrote it straight back passed")
    assert ".14 [" in bad[0][2], bad
    ok = etree.fromstring(
        f'<w:p xmlns:w="{redline.W}">'
        f'<w:del w:id="1"><w:r><w:delText>The study was conducted</w:delText></w:r></w:del>'
        f'<w:ins w:id="2"><w:r><w:t>We conducted the study</w:t></w:r></w:ins></w:p>')
    try:
        redline.edit_regions = lambda f, r: [(0, len(f), r)]
        assert redline.non_minimal(ok) == []
    finally:
        redline.edit_regions = real


def test_the_gate_does_not_fail_a_word_that_changed_whole():
    for struck, added in (("consists", "consisted"), ("Table", "Tables"),
                          ("The study was conducted", "We conducted the study")):
        p = etree.fromstring(
            f'<w:p xmlns:w="{redline.W}">'
            f'<w:del w:id="1"><w:r><w:delText>{struck}</w:delText></w:r></w:del>'
            f'<w:ins w:id="2"><w:r><w:t>{added}</w:t></w:r></w:ins></w:p>')
        assert redline.non_minimal(p) == [], \
            f"{struck!r} -> {added!r} is minimal at the token and was reported"


# ---------------------------------------------- revisions the source document already had
OLD, NEW = "The sample size was 10 people.", "The sample size was 20 people."
PLAIN = ('<w:p><w:r><w:t xml:space="preserve">The session consists of four blocks.'
         '</w:t></w:r></w:p>')


def old_revision(author="A co-author"):
    """A whole sentence struck to change one number, as a co-author may have left it."""
    who = f'w:author="{author}" w:date="2026-01-01T00:00:00Z"'
    return (f'<w:p><w:del w:id="10" {who}><w:r><w:delText>{OLD}</w:delText></w:r></w:del>'
            f'<w:ins w:id="11" {who}><w:r><w:t>{NEW}</w:t></w:r></w:ins></w:p>')


def source_with_old_revision(path, where, author):
    """The same old revision in the named story; the body always has an ordinary paragraph."""
    old = old_revision(author)
    return build_docx(
        path, (old if where == "body" else "") + PLAIN,
        headers=[old] if where == "header" else None,
        footnotes_xml=f'<w:footnote w:id="2">{old}</w:footnote>' if where == "footnote" else None,
        comments_xml=(f'<w:comment w:id="0" w:author="A co-author">{old}</w:comment>'
                      if where == "comment" else None))


# "comment" is a control: that part was never read for broad edits, so those cases pass without the fix.
STORIES = {"body": "word/document.xml", "header": "word/header1.xml",
           "footnote": "word/footnotes.xml", "comment": "word/comments.xml"}


@pytest.mark.parametrize("author", ["A co-author", redline.AUTHOR, "1-notation"])
@pytest.mark.parametrize("where", STORIES)
@pytest.mark.parametrize("new_edit", [False, True], ids=["no-edit", "valid-edit"])
def test_an_old_broad_revision_is_not_this_runs_edit(tmp_path, where, author, new_edit):
    src = source_with_old_revision(tmp_path / "s.docx", where, author)
    out = str(tmp_path / "o.docx")
    stdout = run(src, edits("consists", "consisted") if new_edit else "[]\n", out,
                 provenance=new_edit)
    assert "NOT MINIMAL" not in stdout, stdout
    # THE OLD REVISION IS STILL THERE, whole, and only the new edit was added.
    story = part(out, STORIES[where])
    kept = [e for e in story.iter(q("del"), q("ins")) if e.get(q("id")) in ("10", "11")]
    assert ["".join(e.itertext()) for e in kept] == [OLD, NEW]
    assert [e.get(q("author")) for e in kept] == [author, author]
    n = sum(len(part(out, STORIES[s]).findall(".//" + q("del")))
            for s in {"body", where, "comment"})
    assert n == 1 + new_edit


@pytest.mark.parametrize("where", ["body", "header", "footnote"])
def test_a_new_broad_edit_still_fails_beside_an_old_one(tmp_path, where, monkeypatch, capsys):
    """Same author, date and words as the old revision: only the `w:id` tells them apart."""
    monkeypatch.setattr(redline, "edit_regions", lambda f, r: [(0, len(f), r)])
    monkeypatch.setattr(redline.docxtext, "revision_stamp", lambda: "2026-01-01T00:00:00Z")
    old = old_revision(author="1-notation")
    plain = f'<w:p><w:r><w:t>{OLD}</w:t></w:r></w:p>'
    src = build_docx(
        tmp_path / "s.docx", old + plain if where == "body" else PLAIN,
        headers=[old + plain] if where == "header" else None,
        footnotes_xml=(f'<w:footnote w:id="2">{old + plain}</w:footnote>'
                       if where == "footnote" else None))
    spec = tmp_path / "edits.yaml"
    spec.write_text(_provenance_fixture.with_provenance(edits(OLD, NEW), str(tmp_path)),
                    encoding="utf-8")
    assert redline.main(src, str(spec), str(tmp_path / "o.docx")) == 1
    stdout = capsys.readouterr().out
    assert "NOT MINIMAL — 1 revision(s)" in stdout, stdout


def test_an_old_half_of_a_pair_is_not_judged_with_a_new_one():
    """A new insertion beside an old deletion, or the reverse, is two unrelated revisions."""
    source = etree.fromstring(f'<w:body xmlns:w="{redline.W}">{old_revision()}</w:body>')
    for stays in ("del", "ins"):
        known = {k for k in preservation.revisions(source) if k[0] == q(stays)}
        assert len(known) == 1
        assert redline.non_minimal(source, known=known) == []
    assert redline.non_minimal(source, known=set()), "the fixture is not broad"


# ------------------------------------------- a text box that a co-author inserted
def boxed(wrapper, words):
    who = 'w:author="A co-author" w:date="2026-01-01T00:00:00Z"'
    return ('<w:p><w:r><w:t>Other text.</w:t></w:r></w:p>'
            f'<w:p><w:{wrapper} w:id="10" {who}><w:r><w:pict><v:textbox xmlns:v="urn:schemas-microsoft-com:vml">'
            f'<w:txbxContent><w:p><w:r><w:t>{words}</w:t></w:r></w:p></w:txbxContent></v:textbox></w:pict></w:r>'
            f'</w:{wrapper}></w:p>')


@pytest.mark.parametrize("wrapper", ["ins", "moveTo"])
def test_an_edit_inside_a_text_box_leaves_the_old_insertion_around_it_known(tmp_path, wrapper):
    src = build_docx(tmp_path / "s.docx", boxed(wrapper, "The session consists of four blocks."))
    out = str(tmp_path / "o.docx")
    assert "preservation: OK" in run(src, edits("consists", "consisted"), out)
    assert "consisted" in "".join(part(out, "word/document.xml").itertext())


@pytest.mark.parametrize("wrapper", ["ins", "moveTo"])
def test_words_lost_from_such_a_text_box_are_still_found(tmp_path, wrapper):
    src = build_docx(tmp_path / "s.docx", boxed(wrapper, "The session consists of four blocks."))
    bad = build_docx(tmp_path / "o.docx", boxed(wrapper, "The session consists of blocks."))
    assert preservation.check(src, bad)
    assert preservation.check(src, src) == []
