import os, subprocess, sys, zipfile

from lxml import etree
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _provenance_fixture                                                   # noqa: E402

TOOL = os.path.join(os.path.dirname(__file__), "..", "tools", "redline.py")
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def q(t):
    return f"{{{W}}}{t}"


def build_docx(path, body_xml, footnotes_xml=None, comments_xml=None, headers=None,
               extra_rels=None):
    ctypes = [
        f'<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>']
    drels = []
    parts = {}
    if footnotes_xml:
        parts["word/footnotes.xml"] = f'<?xml version="1.0"?><w:footnotes xmlns:w="{W}">{footnotes_xml}</w:footnotes>'
        ctypes.append('<Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/>')
        drels.append(f'<Relationship Id="rId1" Type="{RT}/footnotes" Target="footnotes.xml"/>')
    if comments_xml:
        parts["word/comments.xml"] = f'<?xml version="1.0"?><w:comments xmlns:w="{W}">{comments_xml}</w:comments>'
        ctypes.append('<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>')
        drels.append(f'<Relationship Id="rId2" Type="{RT}/comments" Target="comments.xml"/>')
    for n, h in enumerate(headers or [], 1):
        parts[f"word/header{n}.xml"] = f'<?xml version="1.0"?><w:hdr xmlns:w="{W}">{h}</w:hdr>'
        ctypes.append(f'<Override PartName="/word/header{n}.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>')
        drels.append(f'<Relationship Id="rIdH{n}" Type="{RT}/header" Target="header{n}.xml"/>')
    for rid, kind, target, external in (extra_rels or []):
        drels.append(f'<Relationship Id="{rid}" Type="{RT}/{kind}" Target="{target}"'
                     + (' TargetMode="External"/>' if external else "/>"))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml",
                   f'<?xml version="1.0"?><Types xmlns="{CT}">'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   + "".join(ctypes) + "</Types>")
        z.writestr("_rels/.rels", f'<?xml version="1.0"?><Relationships xmlns="{PR}">'
                   f'<Relationship Id="rId1" Type="{RT}/officeDocument" Target="word/document.xml"/>'
                   "</Relationships>")
        z.writestr("word/_rels/document.xml.rels",
                   f'<?xml version="1.0"?><Relationships xmlns="{PR}">' + "".join(drels)
                   + "</Relationships>")
        z.writestr("word/document.xml",
                   f'<?xml version="1.0"?><w:document xmlns:w="{W}"><w:body>{body_xml}'
                   "</w:body></w:document>")
        for name, data in parts.items():
            z.writestr(name, data)
    return str(path)


def run(src, edits, out, expect_rc=0, provenance=True):
    d = os.path.dirname(out)
    p = os.path.join(d, "edits.yaml")
    open(p, "w", encoding="utf-8").write(
        _provenance_fixture.with_provenance(edits, d) if provenance else edits)
    r = subprocess.run([sys.executable, TOOL, src, p, out],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == expect_rc, f"rc={r.returncode}\n{r.stdout}\n{r.stderr}"
    return r.stdout


def part(path, name):
    return etree.fromstring(zipfile.ZipFile(path).read(name))


def accept_one(root, keep):
    out = []
    for node in root.iter():
        if node.tag != q("t"):
            continue
        ins = [a for a in node.iterancestors() if a.tag == q("ins")]
        if ins and ins[0] is not keep:
            continue
        out.append(node.text or "")
    return "".join(out)


EDIT = """- id: E1
  tier: 1
  layer: 1-numbers-certain
  find: "eta2 = .19, 95% CI"
  replace: "eta2 = .19, 90% CI"
  what: "an F-derived effect size at 95%"
  why: "-"
  evidence: "-"
  verify: "-"
"""

RICH_PARA = (
    '<w:p><w:r><w:t xml:space="preserve">The effect was large, </w:t></w:r>'
    '<w:r><w:t xml:space="preserve">eta2 = .19, 95% CI [.20, .36]</w:t></w:r>'
    '<w:r><w:t xml:space="preserve"> see the figure. </w:t></w:r>'
    '<w:r><w:drawing/></w:r>'
    '<w:r><w:footnoteReference w:id="2"/></w:r>'
    '<w:r><w:t xml:space="preserve"> Tail text.</w:t></w:r></w:p>')


# ============================================================ information destruction
def test_editing_a_paragraph_preserves_its_inline_figure(tmp_path):
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    out = str(tmp_path / "o.docx")
    run(src, EDIT, out)
    d = part(out, "word/document.xml")
    assert len(d.findall(".//" + q("drawing"))) == 1, "the inline figure was destroyed"


def test_editing_a_paragraph_preserves_its_footnote_reference(tmp_path):
    """Same defect, different casualty."""
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    out = str(tmp_path / "o.docx")
    run(src, EDIT, out)
    d = part(out, "word/document.xml")
    assert len(d.findall(".//" + q("footnoteReference"))) == 1, \
        "the footnote reference was destroyed, orphaning the note"


def test_the_edit_still_applies_around_the_preserved_runs(tmp_path):
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    out = str(tmp_path / "o.docx")
    run(src, EDIT, out)
    d = part(out, "word/document.xml")
    assert len(d.findall(".//" + q("ins"))) == 1
    assert len(d.findall(".//" + q("del"))) == 1
    text = "".join(t.text or "" for t in d.findall(".//" + q("t")))
    assert "90% CI" in text and "Tail text." in text


def test_an_existing_comment_by_a_co_author_survives(tmp_path):
    """`build_comments` rewrote comments.xml from scratch."""
    src = build_docx(tmp_path / "s.docx", RICH_PARA, comments_xml=(
        '<w:comment w:id="1" w:author="A co-author" w:initials="AC" w:date="2026-01-01T00:00:00Z">'
        '<w:p><w:r><w:t>CO-AUTHOR NOTE: please double-check this number.</w:t></w:r></w:p>'
        "</w:comment>"))
    out = str(tmp_path / "o.docx")
    run(src, EDIT, out)
    c = part(out, "word/comments.xml")
    authors = [x.get(q("author")) for x in c.findall(q("comment"))]
    assert "A co-author" in authors, f"the co-author's comment was destroyed: {authors}"
    assert "1-numbers-certain" in authors, "the new comment was not added"
    ids = [x.get(q("id")) for x in c.findall(q("comment"))]
    assert len(ids) == len(set(ids)), f"comment id collision: {ids}"


# ==================================================================== multi-part reach
def test_an_edit_anchored_in_a_footnote_is_applied(tmp_path):
    src = build_docx(tmp_path / "s.docx",
                     '<w:p><w:r><w:t>Body text.</w:t></w:r></w:p>',
                     footnotes_xml=(
                         '<w:footnote w:type="separator" w:id="0"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
                         '<w:footnote w:id="2"><w:p><w:r><w:footnoteRef/></w:r>'
                         '<w:r><w:t xml:space="preserve"> Note: t(38) = 2.50, p = .900.</w:t></w:r></w:p></w:footnote>'))
    out = str(tmp_path / "o.docx")
    run(src, """- id: F1
  tier: 1
  find: "p = .900"
  replace: "p = .017"
  what: "recomputed p"
  why: "-"
  evidence: "-"
  verify: "-"
""", out)
    f = part(out, "word/footnotes.xml")
    assert len(f.findall(".//" + q("ins"))) == 1, "the footnote was not edited"
    assert len(f.findall(".//" + q("footnoteRef"))) == 1, "the footnote marker was destroyed"


def test_all_true_does_not_leak_into_headers_by_default(tmp_path):
    """Reading more parts silently widens what `all: true` means."""
    src = build_docx(tmp_path / "s.docx",
                     '<w:p><w:r><w:t>Study 1 and Study 1 again.</w:t></w:r></w:p>',
                     headers=['<w:p><w:r><w:t>Study 1</w:t></w:r></w:p>'])
    out = str(tmp_path / "o.docx")
    run(src, """- id: A1
  tier: 2
  find: "Study 1"
  replace: "Study One"
  all: true
  what: "rename"
  why: "-"
  evidence: "-"
  verify: "-"
""", out)
    d = part(out, "word/document.xml")
    h = part(out, "word/header1.xml")
    assert len(d.findall(".//" + q("ins"))) == 2, "both body occurrences must be edited"
    assert len(h.findall(".//" + q("ins"))) == 0, "the header must not be touched"


def test_the_self_check_counts_every_part(tmp_path):
    """A self-check that reads one part cannot notice what it wrote into another."""
    src = build_docx(tmp_path / "s.docx",
                     '<w:p><w:r><w:t>Body p = .900 here.</w:t></w:r></w:p>',
                     footnotes_xml=('<w:footnote w:id="2"><w:p><w:r><w:footnoteRef/></w:r>'
                                    '<w:r><w:t xml:space="preserve"> Note p = .900 too.</w:t></w:r></w:p></w:footnote>'))
    out = str(tmp_path / "o.docx")
    stdout = run(src, """- id: A1
  tier: 1
  find: "p = .900"
  replace: "p = .017"
  all: true
  scope: all-parts
  what: "recomputed p"
  why: "-"
  evidence: "-"
  verify: "-"
""", out)
    assert "w:ins=2" in stdout, stdout


# ============================================================== unchanged guarantees
def test_the_source_file_is_never_modified(tmp_path):
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    before = open(src, "rb").read()
    run(src, EDIT, str(tmp_path / "o.docx"))
    assert open(src, "rb").read() == before


def test_output_must_differ_from_source(tmp_path):
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    p = str(tmp_path / "e.yaml")
    open(p, "w", encoding="utf-8").write(EDIT)
    r = subprocess.run([sys.executable, TOOL, src, p, src],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode != 0 and "REFUSED" in (r.stdout + r.stderr)


def test_an_unfindable_anchor_is_reported_not_swallowed(tmp_path):
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    out = str(tmp_path / "o.docx")
    stdout = run(src, """- id: X1
  tier: 1
  find: "text that is nowhere in the document"
  what: "nope"
  why: "-"
  evidence: "-"
  verify: "-"
""", out, expect_rc=2)
    assert "UNAPPLIED" in stdout and "X1" in stdout
    assert "PRESERVATION FAILED" not in stdout


def test_a_paragraph_already_carrying_tracked_changes_is_refused(tmp_path):
    """Refuse, and say why, rather than guess."""
    src = build_docx(tmp_path / "s.docx",
                     '<w:p><w:r><w:t xml:space="preserve">Before </w:t></w:r>'
                     '<w:ins w:id="9" w:author="X" w:date="2026-01-01T00:00:00Z">'
                     '<w:r><w:t xml:space="preserve">eta2 = .19, 95% CI</w:t></w:r></w:ins>'
                     '<w:r><w:t xml:space="preserve"> after.</w:t></w:r></w:p>')
    out = str(tmp_path / "o.docx")
    stdout = run(src, EDIT, out, expect_rc=2)
    assert "UNAPPLIED" in stdout
    assert "tracked changes" in stdout.lower()


def test_the_authors_own_tracked_changes_are_not_counted_as_the_tools(tmp_path):
    """A manuscript in revision arrives carrying unaccepted revisions."""
    src = build_docx(tmp_path / "s.docx",
                     '<w:p><w:r><w:t xml:space="preserve">Kept text. </w:t></w:r>'
                     '<w:ins w:id="9" w:author="A co-author" w:date="2026-01-01T00:00:00Z">'
                     '<w:r><w:t>an earlier suggestion</w:t></w:r></w:ins></w:p>'
                     + RICH_PARA)
    out = str(tmp_path / "o.docx")
    stdout = run(src, EDIT, out, expect_rc=0)
    assert "SELF-CHECK FAILED" not in stdout
    d = part(out, "word/document.xml")
    assert len(d.findall(".//" + q("ins"))) == 2, "one pre-existing, one new"


MIXED_PARA = (
    '<w:p><w:r><w:t xml:space="preserve">Descriptives: </w:t></w:r>'
    '<w:r><w:rPr><w:i/></w:rPr><w:t>M</w:t></w:r>'
    '<w:r><w:t xml:space="preserve"> = 5.17,</w:t></w:r>'
    '<w:r><w:footnoteReference w:id="2"/></w:r>'
    '<w:r><w:t xml:space="preserve"> </w:t></w:r>'
    '<w:r><w:rPr><w:i/></w:rPr><w:t>SD</w:t></w:r>'
    '<w:r><w:t xml:space="preserve"> = 1.43 overall.</w:t></w:r></w:p>')

COMMENT_ONLY = """- id: C1
  tier: 2
  find: "M = 5.17, SD = 1.43"
  what: "a comment, changing nothing"
  why: "-"
  evidence: "-"
  verify: "-"
"""


def run_layout(path):
    p = part(path, "word/document.xml").find(".//" + q("p"))
    out = []
    for el in p.iter(q("r")):
        out.append((el.find(q("rPr") + "/" + q("i")) is not None,
                    "".join(t.text or "" for t in el.findall(".//" + q("t"))),
                    el.find(q("footnoteReference")) is not None))
    return out


def test_a_comment_only_edit_does_not_reformat_the_text_it_comments_on(tmp_path):
    src = build_docx(tmp_path / "s.docx", MIXED_PARA)
    out = str(tmp_path / "o.docx")
    run(src, COMMENT_ONLY, out)
    assert (False, " = 5.17,", False) in run_layout(out), run_layout(out)
    assert (True, "M", False) in run_layout(out)
    assert (True, "SD", False) in run_layout(out)


def test_a_comment_only_edit_leaves_an_inline_element_where_it_was(tmp_path):
    src = build_docx(tmp_path / "s.docx", MIXED_PARA)
    out = str(tmp_path / "o.docx")
    run(src, COMMENT_ONLY, out)
    layout = run_layout(out)
    texts = [t for _, t, _ in layout]
    fn = next(i for i, (_, _, f) in enumerate(layout) if f)
    assert "".join(texts[:fn]).endswith("= 5.17,"), layout
    assert "SD" in "".join(texts[fn:]), layout


def test_the_comment_still_anchors_on_the_whole_span(tmp_path):
    src = build_docx(tmp_path / "s.docx", MIXED_PARA)
    out = str(tmp_path / "o.docx")
    run(src, COMMENT_ONLY, out)
    p = part(out, "word/document.xml").find(".//" + q("p"))
    kinds = [el.tag.split("}")[1] for el in p]
    assert "commentRangeStart" in kinds and "commentRangeEnd" in kinds
    inner = kinds[kinds.index("commentRangeStart"):kinds.index("commentRangeEnd")]
    assert inner.count("r") >= 4, "the span's own runs must survive inside the range"


SIMPLE = '<w:p><w:r><w:t>The reliability was alpha = .327 overall.</w:t></w:r></w:p>'

UNSOURCED = """- id: TRACE-RELIABILITY-01-006
  tier: 1
  layer: 1-numbers-certain
  find: "alpha = .327"
  replace: "alpha = .862"
  what: "reproduces the simulated dataset, not the collected data"
  evidence: "-"
"""


def test_a_correction_that_cannot_quote_its_source_is_never_written_into_the_document(
        tmp_path):
    src = build_docx(tmp_path / "s.docx", SIMPLE)
    out = str(tmp_path / "o.docx")
    r = subprocess.run([sys.executable, TOOL, src,
                        _write(tmp_path, UNSOURCED), out],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode != 0, r.stdout
    # ASSERT ON WHAT THE TOOL SAID, not only that it failed: an unrecognised argument, an
    # import error and a working gate all exit non-zero. (`a-test-can-pass-for-the-wrong-
    # reason`, which this project learned by shipping exactly that test.)
    assert "source" in r.stdout + r.stderr
    assert "TRACE-RELIABILITY-01-006" in r.stdout + r.stderr
    body = etree.tostring(part(out, "word/document.xml"), encoding="unicode")
    assert "alpha = .862" not in body, \
        "the unsourced correction was written into the document"
    assert "alpha = .327" in body, "the author's own value was removed anyway"


def test_a_sourced_correction_ships_and_says_it_was_verified(tmp_path):
    src = build_docx(tmp_path / "s.docx", SIMPLE)
    (tmp_path / "ref.csv").write_text("scale,k,alpha\nTRI,25,0.8621\n", encoding="utf-8")
    yaml_text = UNSOURCED + ('  source: analysis\n  source_ref: "ref.csv:2"\n'
                             '  source_quote: "TRI,25,0.8621"\n')
    out = str(tmp_path / "o.docx")
    r = subprocess.run([sys.executable, TOOL, src, _write(tmp_path, yaml_text), out],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "provenance" in r.stdout
    d = part(out, "word/document.xml")
    assert len(d.findall(".//" + q("ins"))) == 1, "the sourced correction did not ship"


def test_the_run_states_the_root_the_citations_were_resolved_against(tmp_path):
    """A verification whose scope is invisible is one nobody can check."""
    src = build_docx(tmp_path / "s.docx", SIMPLE)
    out = str(tmp_path / "o.docx")
    stdout = run(src, UNSOURCED, out)
    assert "provenance" in stdout and str(tmp_path) in stdout, stdout


def _write(d, text, name="edits.yaml"):
    p = os.path.join(str(d), name)
    open(p, "w", encoding="utf-8").write(text)
    return p


def comment_lines(path):
    c = part(path, "word/comments.xml")
    return ["".join(t.text or "" for t in cm.findall(".//" + q("t")))
            for cm in c.findall(q("comment"))]


def comment_text(path):
    return "\n".join("\n".join(
        t.text or "" for t in cm.findall(".//" + q("t")))
        for cm in part(path, "word/comments.xml").findall(q("comment")))


SOURCED = """- id: TRACE-RELIABILITY-01-006
  tier: 1
  layer: 1-numbers-certain
  find: "alpha = .327"
  replace: "alpha = .862"
  what: "reproduces the SIMULATED pre-registration dataset, not the collected data"
  why: "A published alpha that comes from simulated data is not a result."
  evidence: "regenerated from the raw data by reference-values.R, independently of the manuscript"
  remedy: "Accept the change, or recompute the inventory on the collected dataset."
  source: analysis
  source_ref: "ref.csv:2"
  source_quote: "TRI,25,0.8621,collected"
"""


def _sourced_run(tmp_path):
    src = build_docx(tmp_path / "s.docx", SIMPLE)
    (tmp_path / "ref.csv").write_text("scale,k,alpha,dataset\nTRI,25,0.8621,collected\n",
                                      encoding="utf-8")
    out = str(tmp_path / "o.docx")
    r = subprocess.run([sys.executable, TOOL, src, _write(tmp_path, SOURCED), out],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    return out


def test_verify_yourself_is_gone(tmp_path):
    assert "VERIFY YOURSELF" not in comment_text(_sourced_run(tmp_path))


def test_the_comment_quotes_the_row_the_value_came_from(tmp_path):
    text = comment_text(_sourced_run(tmp_path))
    assert "TRI,25,0.8621,collected" in text, text
    assert "ref.csv:2" in text, text


def test_the_comment_names_its_layer(tmp_path):
    """Spec §5's header."""
    assert "1-numbers-certain" in comment_lines(_sourced_run(tmp_path))[0]


def test_the_tier_survives_the_new_header(tmp_path):
    assert "TIER 1" in comment_lines(_sourced_run(tmp_path))[0]


def test_the_remedy_reaches_the_author_under_an_honest_label(tmp_path):
    text = comment_text(_sourced_run(tmp_path))
    assert "Accept the change, or recompute the inventory" in text, text


def test_a_judgement_edit_states_its_alternatives(tmp_path):
    src = build_docx(tmp_path / "s.docx",
                     '<w:p><w:r><w:t>This proves that framing causes choice.</w:t></w:r></w:p>')
    (tmp_path / "m.txt").write_text("This proves that framing causes choice.\n",
                                    encoding="utf-8")
    y = ('- id: OVERCLAIM-001\n  tier: 2\n  layer: 3-overclaim\n'
         '  find: "proves that framing causes choice"\n'
         '  replace: "is consistent with framing influencing choice"\n'
         '  what: "causal language on a correlational design"\n'
         '  evidence: "the Method reports no manipulation of framing"\n'
         '  source: judgement\n  source_ref: "m.txt:1"\n'
         '  source_quote: "This proves that framing causes choice."\n'
         '  alternatives: "considered \'suggests that framing causes choice\' (rejected: '
         'still asserts causation)"\n')
    out = str(tmp_path / "o.docx")
    r = subprocess.run([sys.executable, TOOL, src, _write(tmp_path, y), out],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    text = comment_text(out)
    assert "ALTERNATIVES" in text, text
    assert "still asserts causation" in text, text


def test_a_proposed_deletion_states_the_change_in_its_comment(tmp_path):
    """REGRESSION: `comment_body` tested `replace` for truthiness."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
    import redline
    lines = redline.comment_body({"id": "E1", "tier": 1, "layer": "1-notation",
                                  "find": " and clearly", "replace": "",
                                  "what": "a redundant intensifier", "why": "-",
                                  "evidence": "-", "remedy": "-"})
    change = [x for x in lines if x.startswith("CHANGE:")]
    assert change, f"a proposed deletion stated no change at all: {lines}"
    assert "DELETE" in change[0] and "and clearly" in change[0], change
    lines = redline.comment_body({"id": "E1", "tier": 1, "layer": "1-notation",
                                  "find": "0.28", "replace": ".28", "what": "-",
                                  "why": "-", "evidence": "-", "remedy": "-"})
    assert any(x.startswith("CHANGE:") and "→" in x for x in lines), lines


# ------------------------------------------------ choices: two answers over one span
def test_two_options_over_one_span_are_one_deletion_and_two_insertions(tmp_path):
    src = str(build_docx(tmp_path / "s.docx",
                         "<w:p><w:r><w:t>The effect was 95% CI [.20, .36] overall."
                         "</w:t></w:r></w:p>"))
    out = str(tmp_path / "o.docx")
    edits = """
- id: A-001
  tier: 2
  layer: 1-numbers-adjudicate
  find: "[.20, .36]"
  replace: "[.22, .35]"
  choice: g1
  option: the interval implied by F(1, 317) = 124.19
  what: two analyses could govern this effect size
  why: y
  evidence: z
  remedy: r
- id: A-002
  tier: 2
  layer: 1-numbers-adjudicate
  find: "[.20, .36]"
  replace: "[.19, .38]"
  choice: g1
  option: the interval implied by F(1, 210) = 98.40
  what: two analyses could govern this effect size
  why: y
  evidence: z
  remedy: r
"""
    run(src, edits, out)
    root = part(out, "word/document.xml")
    dels = root.findall(f".//{q('del')}")
    inss = root.findall(f".//{q('ins')}")
    assert len(dels) == 1, f"one deletion of the source span, got {len(dels)}"
    assert len(inss) == 2, f"one insertion per answer, got {len(inss)}"
    got = {accept_one(root, i) for i in inss}
    assert got == {"The effect was 95% CI [.22, .35] overall.",
                   "The effect was 95% CI [.19, .38] overall."}, got
    # REJECTING EVERYTHING RETURNS THE AUTHOR'S OWN TEXT: a choice is two additions over one
    # deletion, not a rewrite.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "..", "tools"))
    import preservation
    lost = preservation.check(src, out)
    assert not lost[0] if isinstance(lost, tuple) else not lost, lost
    body = zipfile.ZipFile(out).read("word/comments.xml").decode("utf-8")
    assert body.count("CHOOSE ONE") == 2, body[:400]
