"""Every test here is a way past it, found by reading."""
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "..", "tools")
sys.path.insert(0, TOOLS)
import preservation                                                   # noqa: E402

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def build(path, body, comments=None, rels="", extra_files=None):
    ctypes = ['<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>']
    extra = dict(extra_files or {})
    if comments is not None:
        extra["word/comments.xml"] = (f'<?xml version="1.0"?><w:comments xmlns:w="{W}">'
                                      f"{comments}</w:comments>")
        ctypes.append('<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml",
                   f'<?xml version="1.0"?><Types xmlns="{CT}">'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   + "".join(ctypes) + "</Types>")
        z.writestr("_rels/.rels",
                   f'<?xml version="1.0"?><Relationships xmlns="{PR}">'
                   f'<Relationship Id="rId1" Type="{RT}/officeDocument" '
                   f'Target="word/document.xml"/></Relationships>')
        z.writestr("word/_rels/document.xml.rels",
                   f'<?xml version="1.0"?><Relationships xmlns="{PR}">{rels}</Relationships>')
        z.writestr("word/document.xml",
                   f'<?xml version="1.0"?><w:document xmlns:w="{W}">'
                   f"<w:body>{body}</w:body></w:document>")
        for name, data in extra.items():
            z.writestr(name, data)
    return str(path)


def p(text):
    return (f'<w:p><w:r><w:t xml:space="preserve">'
            f'{text.replace("&", "&amp;").replace("<", "&lt;")}</w:t></w:r></w:p>')


def comment(cid, text):
    return (f'<w:comment w:id="{cid}" w:author="manuscript-verify" w:initials="MV" '
            f'w:date="2026-01-01T00:00:00Z"><w:p><w:r><w:t xml:space="preserve">{text}'
            f"</w:t></w:r></w:p></w:comment>")


AUTHORED = p("The suffering manipulation was successful.") + p("Participants rated the "
                                                               "character on ten items.")


def test_our_own_comment_text_cannot_pay_for_deleted_manuscript_text(tmp_path):
    src = build(str(tmp_path / "src.docx"), AUTHORED)
    out = build(str(tmp_path / "out.docx"),
                p("The suffering manipulation was successful."),
                comments=comment(1, "[TIER 1 | COH-PVAL-01-001] the reported p does not "
                                    "follow from F and its degrees of freedom. EVIDENCE: "
                                    "recomputed with scipy.stats.f.sf. VERIFY YOURSELF: "
                                    "recompute it. " * 3))
    losses = preservation.check(src, out)
    assert losses, ("a whole paragraph of the author's manuscript is gone and the gate "
                    "reported nothing, because our own comment text made the total rise")


def test_duplicated_text_is_a_preservation_failure(tmp_path):
    src = build(str(tmp_path / "src.docx"), p("The fit was R2 = .31 overall."))
    out = build(str(tmp_path / "out.docx"),
                p("The fit was R2 = .29 overall.2 = .31 overall."))
    losses = preservation.check(src, out)
    assert losses, "text was duplicated into the manuscript and the gate said OK"


def test_two_documents_with_no_text_is_not_a_pass(tmp_path):
    """0 elements vs 0 elements, 0 characters vs 0 characters, "preservation: OK"."""
    src = build(str(tmp_path / "src.docx"), "")
    out = build(str(tmp_path / "out.docx"), "")
    losses = preservation.check(src, out)
    assert losses, ("nothing was compared and the gate passed; assert the input was "
                    "non-empty before trusting any all-clear")


def test_a_retargeted_hyperlink_is_a_loss(tmp_path):
    """`_parts` reads only `.xml`, so `word/_rels/document.xml.rels` — where a hyperlink's ADDRESS actually lives
    — is never compared."""
    link = ('<w:p><w:hyperlink r:id="rId9" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<w:r><w:t>the data</w:t></w:r></w:hyperlink></w:p>')
    src = build(str(tmp_path / "src.docx"), link,
                rels=f'<Relationship Id="rId9" Type="{RT}/hyperlink" '
                     f'Target="https://osf.io/abc12/" TargetMode="External"/>')
    out = build(str(tmp_path / "out.docx"), link,
                rels=f'<Relationship Id="rId9" Type="{RT}/hyperlink" '
                     f'Target="https://example.com/gone" TargetMode="External"/>')
    losses = preservation.check(src, out)
    assert losses, "the link's address changed and every count stayed identical"


def test_flattened_run_formatting_is_a_loss(tmp_path):
    sup = ('<w:p><w:r><w:t xml:space="preserve">The fit was R</w:t></w:r>'
           '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>2</w:t></w:r>'
           '<w:r><w:t xml:space="preserve"> = .31.</w:t></w:r></w:p>')
    flat = p("The fit was R2 = .31.")
    src = build(str(tmp_path / "src.docx"), sup)
    out = build(str(tmp_path / "out.docx"), flat)
    losses = preservation.check(src, out)
    assert losses, "the superscript is gone; R2 is not R² and the gate said OK"
    assert any("FLATTENED" in x for x in losses), losses


def test_a_copy_that_adds_a_comment_beside_a_co_authors_still_passes(tmp_path):
    """OUR COMMENTS ARE NOT PART OF THE INVARIANT, and something has to hold that line."""
    src = build(str(tmp_path / "src.docx"), AUTHORED,
                comments=comment(1, "Co-author: is this the right sample?"))
    out = build(str(tmp_path / "out.docx"), AUTHORED,
                comments=comment(1, "Co-author: is this the right sample?")
                + comment(2, "[TIER 1 | COH-PVAL-01-001] the reported p does not follow "
                             "from the statistic and its degrees of freedom."))
    assert preservation.check(src, out) == [], (
        "adding a comment beside a co-author's is exactly what this tool does")


def test_an_ordinary_review_copy_still_passes(tmp_path):
    src = build(str(tmp_path / "src.docx"), AUTHORED)
    edited = ('<w:p><w:r><w:t xml:space="preserve">The suffering manipulation was </w:t>'
              '</w:r><w:del w:id="1" w:author="stage-3" w:date="2026-01-01T00:00:00Z">'
              '<w:r><w:delText xml:space="preserve">successful.</w:delText></w:r></w:del>'
              '<w:ins w:id="2" w:author="stage-3" w:date="2026-01-01T00:00:00Z">'
              '<w:r><w:t xml:space="preserve">not successful.</w:t></w:r></w:ins></w:p>'
              + p("Participants rated the character on ten items."))
    out = build(str(tmp_path / "out.docx"), edited,
                comments=comment(1, "[TIER 1 | COH-01] the manipulation check does not "
                                    "support this sentence."))
    assert preservation.check(src, out) == [], (
        "a tracked change and a comment are what this tool is FOR")


def test_two_paragraphs_merged_into_one_is_a_loss(tmp_path):
    """THE INVARIANT WAS CONCATENATED PER PART, NOT PER PARAGRAPH."""
    src = build(str(tmp_path / "src.docx"),
                p("The manipulation was successful.") + p("Participants rated ten items."))
    out = build(str(tmp_path / "out.docx"),
                p("The manipulation was successful.Participants rated ten items."))
    assert preservation.check(src, out), "a paragraph boundary was deleted and the gate " \
                                         "reported nothing"


def test_a_field_instruction_that_changes_is_a_loss(tmp_path):
    """`w:instrText` holds what a FIELD actually does — a Zotero citation's key, a cross-reference's target, a
    hyperlink field's address."""
    field = ('<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
             '<w:r><w:instrText xml:space="preserve"> ADDIN ZOTERO_ITEM CSL_CITATION '
             '{"citationID":"miller2006"} </w:instrText></w:r>'
             '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
             '<w:r><w:t>(Miller et al., 2006)</w:t></w:r>'
             '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')
    src = build(str(tmp_path / "src.docx"), field)
    out = build(str(tmp_path / "out.docx"),
                field.replace('"miller2006"', '"somebodyElse2019"'))
    assert preservation.check(src, out), "a field instruction was rewritten and the gate " \
                                         "reported nothing"


def test_a_lost_bookmark_end_is_a_loss(tmp_path):
    """`bookmarkStart` was preserved and `bookmarkEnd` was not."""
    body = ('<w:p><w:bookmarkStart w:id="1" w:name="table1"/>'
            '<w:r><w:t>Table 1</w:t></w:r><w:bookmarkEnd w:id="1"/></w:p>')
    src = build(str(tmp_path / "src.docx"), body)
    out = build(str(tmp_path / "out.docx"), body.replace('<w:bookmarkEnd w:id="1"/>', ""))
    assert preservation.check(src, out), "a bookmark's end was deleted and the gate said OK"


def test_lost_paragraph_and_section_properties_are_a_loss(tmp_path):
    body = ('<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
            '<w:r><w:t>Method</w:t></w:r></w:p>')
    src = build(str(tmp_path / "src.docx"), body)
    out = build(str(tmp_path / "out.docx"),
                body.replace('<w:pPr><w:pStyle w:val="Heading1"/></w:pPr>', ""))
    assert preservation.check(src, out), "a paragraph's properties were dropped and the " \
                                         "gate said OK"


def test_a_lost_embedded_object_file_is_a_loss(tmp_path):
    """`word/media/` was compared and `word/embeddings/` was not — which is where an embedded spreadsheet, a
    chart's data workbook and an OLE object live."""
    src = build(str(tmp_path / "src.docx"), p("A chart follows."),
                extra_files={"word/embeddings/Microsoft_Excel_Sheet1.xlsx": b"PK\x03\x04data"})
    out = build(str(tmp_path / "out.docx"), p("A chart follows."))
    assert preservation.check(src, out), "an embedded workbook is gone and the gate said OK"
