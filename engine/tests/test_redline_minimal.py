"""Minimal tracked changes: a tracked change strikes ONLY what it changes."""
import os, sys, zipfile

from lxml import etree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
from test_redline import build_docx, run, part, q                            # noqa: E402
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
