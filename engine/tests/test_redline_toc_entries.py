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
from test_redline_anchoring import build, q, body_of                  # noqa: E402

BANNER = "NOT APPLIED — this change was NOT made to the document:"


def fld(kind):
    return f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>'


def instr(text):
    return f'<w:r><w:instrText xml:space="preserve"> {text} </w:instrText></w:r>'


def t(text):
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def entry(anchor, title, page):
    return (f'<w:hyperlink w:anchor="{anchor}" w:history="1">{t(title)}'
            '<w:r><w:tab/></w:r>' + fld("begin") + instr(f"PAGEREF {anchor} \\h")
            + fld("separate") + t(page) + fld("end") + "</w:hyperlink>")


def heading(anchor, text, bid):
    return (f'<w:p><w:pPr><w:pStyle w:val="Heading3"/><w:outlineLvl w:val="2"/></w:pPr>'
            f'<w:bookmarkStart w:id="{bid}" w:name="{anchor}"/>{t(text)}'
            f'<w:bookmarkEnd w:id="{bid}"/></w:p>')


FORM = "Form A (Rivera et al, 2006)"
POSITIVITY = "Positivity Index (Rivera et al, 2006)"


def toc_document(second_heading=POSITIVITY):
    return ("<w:p>" + fld("begin") + instr('TOC \\o "1-3" \\h \\z \\u') + fld("separate")
            + entry("_Toc1", FORM, "71") + "</w:p>"
            + "<w:p>" + entry("_Toc2", POSITIVITY, "73") + "</w:p>"
            + "<w:p>" + fld("end") + "</w:p>"
            + heading("_Toc1", FORM, 1) + heading("_Toc2", second_heading, 2))


def run(tmp, src, edits, expect=0):
    ep = os.path.join(tmp, "edits.yaml")
    out = os.path.join(tmp, "out.docx")
    open(ep, "w", encoding="utf-8").write(_provenance_fixture.with_provenance(edits, tmp))
    r = subprocess.run([sys.executable, TOOL, src, ep, out], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    assert r.returncode == expect, r.stdout + r.stderr
    return out, r.stdout


def edit(eid, occurrence, find="al", replace="al."):
    return (f'- id: {eid}\n  tier: 1\n  find: "{find}"\n  occurrence: {occurrence}\n'
            f'  replace: "{replace}"\n  what: "APA 7 needs et al."\n'
            f'  evidence: "the manual"\n  verify: "read it"\n'
            f'  remedy: "add the period"\n')


def paragraphs(path):
    return body_of(path).findall(f".//{q('p')}")


def inserted(p):
    return "".join(x.text or "" for i in p.iter(q("ins")) for x in i.iter(q("t")))


def comments(path):
    root = etree.fromstring(zipfile.ZipFile(path).read("word/comments.xml"))
    return {c.get(q("id")): "\n".join(x.xpath("string()") for x in c.findall(q("p")))
            for c in root.findall(q("comment"))}


def comments_in(path, i):
    body = comments(path)
    return [body[c.get(q("id"))] for c in paragraphs(path)[i].iter(q("commentRangeStart"))]


def test_an_edit_on_a_contents_entry_is_made_on_its_heading(tmp_path):
    """Occurrences of `al` in document order: entry 1 is 1, entry 2 is 2, heading 1 is 3, heading 2 is 4."""
    src = build(str(tmp_path / "s.docx"), toc_document())
    out, _ = run(str(tmp_path), src, edit("E2", 2))
    ps = paragraphs(out)
    assert inserted(ps[1]) == "", "a revision was written into a contents entry"
    assert inserted(ps[4]) == ".", "the heading the entry comes from did not get the change"
    assert R.para_text(ps[4]) == "Positivity Index (Rivera et al., 2006)"
    got = comments_in(out, 4)
    assert got and "PLACED ON THE HEADING" in got[0], got
    assert BANNER not in got[0], "the change IS in the document, so no NOT APPLIED banner"


def test_the_first_entry_shares_its_paragraph_with_the_field_begin(tmp_path):
    """It is still an entry."""
    src = build(str(tmp_path / "s.docx"), toc_document())
    out, _ = run(str(tmp_path), src, edit("E1", 1))
    ps = paragraphs(out)
    assert inserted(ps[0]) == ""
    assert inserted(ps[3]) == "."


def test_an_entry_whose_heading_already_gets_the_change_is_not_written_twice(tmp_path):
    src = build(str(tmp_path / "s.docx"), toc_document())
    out, _ = run(str(tmp_path), src, edit("E2", 2) + edit("H2", 4))
    ps = paragraphs(out)
    assert inserted(ps[4]) == ".", inserted(ps[4])
    assert inserted(ps[1]) == ""
    entry_note = comments_in(out, 1)
    assert entry_note, "the entry's own finding must still reach the author"
    assert "table of contents" in entry_note[0], entry_note
    assert "same correction is a tracked change on the heading" in entry_note[0], entry_note
    assert "another review layer" not in entry_note[0], (
        "it is the same finding, not a competing reviewer")
    assert "make the edit yourself" not in entry_note[0], entry_note
    assert "accept the change on the heading" in entry_note[0], entry_note


def test_an_entry_that_does_not_read_as_its_heading_is_not_moved(tmp_path):
    src = build(str(tmp_path / "s.docx"), toc_document(second_heading="Positivity Index, revised"))
    out, _ = run(str(tmp_path), src, edit("E2", 2))
    ps = paragraphs(out)
    assert inserted(ps[1]) == "" and inserted(ps[4]) == ""
    note = comments_in(out, 1)
    assert note and BANNER in note[0], note
    assert "table of contents" in note[0], note
    assert "could not make the correction on the heading" in note[0], note


def test_a_link_inside_the_document_is_not_described_as_an_address(tmp_path):
    body = ('<w:p>' + t("As shown in ")
            + '<w:hyperlink w:anchor="_Ref1">' + t("Table 2 (Rivera et al, 2006)")
            + '</w:hyperlink>' + t(".") + '</w:p>')
    src = build(str(tmp_path / "s.docx"), body)
    out, _ = run(str(tmp_path), src, edit("X1", 1))
    note = comments_in(out, 0)
    assert note and BANNER in note[0], note
    assert "another place in this same document" in note[0], note
    assert "address" not in note[0].split(BANNER, 1)[1], note


def test_a_web_link_no_longer_says_it_might_be_a_field(tmp_path):
    body = ('<w:p>' + t("See ")
            + '<w:hyperlink r:id="rId9" xmlns:r="http://schemas.openxmlformats.org/'
              'officeDocument/2006/relationships">' + t("mailto:x@example.com") + '</w:hyperlink>'
            + '</w:p>')
    src = build(str(tmp_path / "s.docx"), body)
    out, _ = run(str(tmp_path), src, edit("W1", 1, find="x@e", replace="z@e"))
    note = comments_in(out, 0)
    assert note and "must not cut open" in note[0], note
    assert "address outside this document" in note[0], note
    assert "Word field" not in note[0], note


def test_text_inside_a_field_that_began_paragraphs_earlier_is_not_rewritten(tmp_path):
    """A citation manager's bibliography is one field whose result runs across many paragraphs."""
    body = ("<w:p>" + fld("begin") + instr("ADDIN ZOTERO_BIBL") + fld("separate")
            + t("Rivera, M. N. (2006). First entry.") + "</w:p>"
            + "<w:p>" + t("Lind, H. M., et al, (2007). Second entry.") + "</w:p>"
            + "<w:p>" + t("Last entry.") + fld("end") + "</w:p>")
    src = build(str(tmp_path / "s.docx"), body)
    out, _ = run(str(tmp_path), src, edit("B1", 1, find="et al,", replace="et al.,"))
    ps = paragraphs(out)
    assert inserted(ps[1]) == "", "a revision was written into a field's result"
    note = comments_in(out, 1)
    assert note and "produced by a field" in note[0], note


def test_field_carry_reads_the_toc_the_way_the_supplementary_holds_it():
    import docxtext
    root = etree.fromstring(
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{toc_document()}</w:body></w:document>")
    paras = [("word/document.xml", p) for p in docxtext.paragraph_elements(root)]
    carry = R.field_carry(paras)
    assert sorted(carry) == [0, 1, 2], carry
    assert carry[0][0] == 0 and carry[1][0] == 1, carry
    assert all(v[1].startswith("TOC") for v in carry.values()), carry


def _heading_with_revision(anchor, text, bid):
    return (f'<w:p><w:pPr><w:pStyle w:val="Heading3"/><w:outlineLvl w:val="2"/></w:pPr>'
            f'<w:bookmarkStart w:id="{bid}" w:name="{anchor}"/>{t(text)}'
            '<w:del w:id="900" w:author="Author" w:date="2026-01-01T00:00:00Z">'
            '<w:r><w:delText xml:space="preserve"> (draft)</w:delText></w:r></w:del>'
            f'<w:bookmarkEnd w:id="{bid}"/></w:p>')


def test_an_entry_does_not_claim_a_heading_revision_that_was_never_written(tmp_path):
    body = ("<w:p>" + fld("begin") + instr('TOC \\o "1-3" \\h \\z \\u') + fld("separate")
            + entry("_Toc1", FORM, "71") + "</w:p>"
            + "<w:p>" + entry("_Toc2", POSITIVITY, "73") + "</w:p>"
            + "<w:p>" + fld("end") + "</w:p>"
            + heading("_Toc1", FORM, 1) + _heading_with_revision("_Toc2", POSITIVITY, 2))
    src = build(str(tmp_path / "s.docx"), body)
    out, _ = run(str(tmp_path), src, edit("E2", 2) + edit("H2", 4), expect=2)
    ps = paragraphs(out)
    assert inserted(ps[4]) == "", "the fixture must make the heading refuse a revision"
    assert R.para_text(ps[4]) == POSITIVITY, "the heading must still read as the entry"
    note = comments_in(out, 1)
    assert note, "the entry's own finding must still reach the author"
    assert "is a tracked change on the heading" not in note[0], note
    assert "nothing on this entry" not in note[0], note


def test_a_page_number_edit_is_not_told_the_heading_reads_differently(tmp_path):
    src = build(str(tmp_path / "s.docx"), toc_document())
    out, _ = run(str(tmp_path), src, edit("P1", 1, find="73", replace="74"))
    note = comments_in(out, 1)
    assert note and BANNER in note[0], note
    assert "does not read the same" not in note[0], note


def test_an_all_edit_on_the_heading_absorbs_the_positional_entry_edit(tmp_path):
    all_edit = ('- id: ALL\n  tier: 1\n  find: "et al,"\n  all: true\n'
                '  replace: "et al.,"\n  what: "APA 7 needs et al."\n'
                '  evidence: "the manual"\n  verify: "read it"\n  remedy: "add it"\n')
    src = build(str(tmp_path / "s.docx"), toc_document())
    out, stdout = run(str(tmp_path), src, all_edit + edit("E2", 2, find="et al,",
                                                            replace="et al.,"))
    ps = paragraphs(out)
    assert inserted(ps[4]) == ".", inserted(ps[4])
    assert "overlapping anchor" not in stdout, stdout
    assert not any("another review layer" in c for c in comments(out).values()), (
        "the same change twice is not a collision between reviewers")


def test_a_bookmark_on_a_paragraph_that_is_not_a_heading_is_not_a_source(tmp_path):
    """Equal text alone is not enough."""
    normal = (f'<w:p><w:bookmarkStart w:id="2" w:name="_Toc2"/>{t(POSITIVITY)}'
              '<w:bookmarkEnd w:id="2"/></w:p>')
    body = ("<w:p>" + fld("begin") + instr('TOC \\o "1-3" \\h \\z \\u') + fld("separate")
            + entry("_Toc1", FORM, "71") + "</w:p>"
            + "<w:p>" + entry("_Toc2", POSITIVITY, "73") + "</w:p>"
            + "<w:p>" + fld("end") + "</w:p>" + heading("_Toc1", FORM, 1) + normal)
    src = build(str(tmp_path / "s.docx"), body)
    out, _ = run(str(tmp_path), src, edit("E2", 2))
    assert inserted(paragraphs(out)[4]) == "", "a Normal paragraph was treated as a heading"


def test_a_lower_case_toc_field_code_is_still_a_table_of_contents(tmp_path):
    body = toc_document().replace('TOC \\o "1-3"', 'toc \\o "1-3"')
    src = build(str(tmp_path / "s.docx"), body)
    out, _ = run(str(tmp_path), src, edit("E2", 2))
    assert inserted(paragraphs(out)[4]) == "."


def test_an_inner_field_still_in_its_instruction_does_not_unfreeze_the_outer_result(tmp_path):
    body = ("<w:p>" + fld("begin") + instr("ADDIN ZOTERO_BIBL") + fld("separate")
            + t("Rivera, M. N. (2006). First.") + fld("begin") + instr("PAGE") + "</w:p>"
            + "<w:p>" + fld("end") + t("Lind, H. M., et al, (2007). Target.") + "</w:p>"
            + "<w:p>" + t("Last.") + fld("end") + "</w:p>")
    src = build(str(tmp_path / "s.docx"), body)
    out, _ = run(str(tmp_path), src, edit("B1", 1, find="et al,", replace="et al.,"))
    assert inserted(paragraphs(out)[1]) == "", "outer field text was rewritten"


def test_a_deleted_field_end_does_not_close_the_field(tmp_path):
    deleted_end = ('<w:p><w:del w:id="901" w:author="Author" w:date="2026-01-01T00:00:00Z">'
                   '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:del>'
                   + t("Middle entry.") + "</w:p>")
    body = ("<w:p>" + fld("begin") + instr("ADDIN ZOTERO_BIBL") + fld("separate")
            + t("First entry.") + "</w:p>" + deleted_end
            + "<w:p>" + t("Lind, H. M., et al, (2007). Target.") + "</w:p>"
            + "<w:p>" + t("Last.") + fld("end") + "</w:p>")
    src = build(str(tmp_path / "s.docx"), body)
    out, _ = run(str(tmp_path), src, edit("B1", 1, find="et al,", replace="et al.,"))
    assert inserted(paragraphs(out)[2]) == "", "a deleted field end closed the field"


def test_an_external_link_is_not_called_a_web_address_when_it_may_not_be_one(tmp_path):
    body = ('<w:p>' + t("Write to ")
            + '<w:hyperlink r:id="rId9" xmlns:r="http://schemas.openxmlformats.org/'
              'officeDocument/2006/relationships">' + t("x@example.com") + '</w:hyperlink></w:p>')
    src = build(str(tmp_path / "s.docx"), body)
    out, _ = run(str(tmp_path), src, edit("W2", 1, find="x@e", replace="z@e"))
    note = comments_in(out, 0)
    assert note and "must not cut open" in note[0], note
    assert "web address" not in note[0], note


def test_a_field_with_no_end_is_named_on_the_console(tmp_path):
    """A `begin` whose `end` never comes freezes every later paragraph of its story."""
    body = ("<w:p>" + fld("begin") + instr("ADDIN ZOTERO_BIBL") + fld("separate")
            + t("First.") + "</w:p>" + "<w:p>" + t("Lind et al, 2007.") + "</w:p>")
    src = build(str(tmp_path / "s.docx"), body)
    _out, stdout = run(str(tmp_path), src, edit("B1", 1, find="et al,", replace="et al.,"))
    assert "never ends" in stdout, stdout


def test_an_all_edit_entry_does_not_claim_a_heading_that_refused_it(tmp_path):
    all_edit = ('- id: ALL\n  tier: 1\n  find: "et al,"\n  all: true\n'
                '  replace: "et al.,"\n  what: "APA 7 needs et al."\n'
                '  evidence: "the manual"\n  verify: "read it"\n  remedy: "add it"\n')
    body = ("<w:p>" + fld("begin") + instr('TOC \\o "1-3" \\h \\z \\u') + fld("separate")
            + entry("_Toc1", FORM, "71") + "</w:p>"
            + "<w:p>" + entry("_Toc2", POSITIVITY, "73") + "</w:p>"
            + "<w:p>" + fld("end") + "</w:p>"
            + heading("_Toc1", FORM, 1) + _heading_with_revision("_Toc2", POSITIVITY, 2))
    src = build(str(tmp_path / "s.docx"), body)
    out, _ = run(str(tmp_path), src, all_edit, expect=2)
    note = comments_in(out, 1)
    assert note, "the entry's instance must still reach the author"
    assert "is a tracked change on the heading" not in note[0], note
    assert "nothing on this entry" not in note[0], note


TWO_CITES = "Lind et al, 2007 and Rivera et al, 2006"


def test_the_same_change_at_another_place_in_the_heading_is_not_its_twin(tmp_path):
    """`et al,` occurrences: entry 1 is 1, entry 2 is 2 and 3, heading 1 is 4, heading 2 is 5 and 6."""
    src = build(str(tmp_path / "s.docx"), toc_document().replace(POSITIVITY, TWO_CITES))
    out, _ = run(str(tmp_path), src,
                 edit("E2", 3, find="et al,", replace="et al.,")
                 + edit("H2", 5, find="et al,", replace="et al.,"))
    ps = paragraphs(out)
    assert inserted(ps[1]) == "", "a revision was written into a contents entry"
    assert R.para_text(ps[4]) == "Lind et al., 2007 and Rivera et al., 2006", (
        "both places in the heading must carry the change", R.para_text(ps[4]))
    note = comments_in(out, 1)
    assert not any("is a tracked change on the heading" in n for n in note), note
