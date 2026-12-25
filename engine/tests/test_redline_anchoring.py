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
import docxtext                                                       # noqa: E402
import _provenance_fixture                                            # noqa: E402

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def q(t):
    return f"{{{W}}}{t}"


def build(path, body):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml",
                   f'<?xml version="1.0"?><Types xmlns="{CT}">'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   "</Types>")
        z.writestr("_rels/.rels",
                   f'<?xml version="1.0"?><Relationships xmlns="{PR}">'
                   f'<Relationship Id="rId1" Type="{RT}/officeDocument" '
                   f'Target="word/document.xml"/></Relationships>')
        z.writestr("word/_rels/document.xml.rels",
                   f'<?xml version="1.0"?><Relationships xmlns="{PR}"></Relationships>')
        z.writestr("word/document.xml",
                   f'<?xml version="1.0"?><w:document xmlns:w="{W}" xmlns:mc="{MC}">'
                   f"<w:body>{body}</w:body></w:document>")
    return str(path)


def para(text):
    """One paragraph, one run."""
    return (f'<w:p><w:r><w:t xml:space="preserve">{text.replace("&", "&amp;").replace("<", "&lt;")}'
            f"</w:t></w:r></w:p>")


def runs(*pairs):
    out = []
    for text, rpr in pairs:
        out.append(f"<w:r>{rpr}<w:t xml:space=\"preserve\">"
                   f'{text.replace("&", "&amp;").replace("<", "&lt;")}</w:t></w:r>')
    return "<w:p>" + "".join(out) + "</w:p>"


def redline(tmp, src, edits, name="out.docx", provenance=True):
    ep = os.path.join(tmp, "edits.yaml")
    out = os.path.join(tmp, name)
    open(ep, "w", encoding="utf-8").write(
        _provenance_fixture.with_provenance(edits, tmp) if provenance else edits)
    r = subprocess.run([sys.executable, TOOL, src, ep, out],
                       capture_output=True, text=True, encoding="utf-8")
    return out, r


def body_of(path):
    return etree.fromstring(zipfile.ZipFile(path).read("word/document.xml"))


def accepted_text(p):
    return "".join(t.text or "" for t in p.iter(q("t")))


def rejected_text(p):
    out = []
    for node in p.iter():
        if node.tag == q("t"):
            if any(a.tag == q("ins") for a in node.iterancestors()):
                continue
            out.append(node.text or "")
        elif node.tag == q("delText"):
            out.append(node.text or "")
    return "".join(out)


ITALIC = "<w:rPr><w:i/></w:rPr>"
SUPER = '<w:rPr><w:vertAlign w:val="superscript"/></w:rPr>'

SPLIT_EDIT = """- id: E1
  tier: 1
  find: "M = 5.17, SD = 1.43"
  replace: "M = 5.15, SD = 1.42"
  what: "the mean does not match the analysis"
  evidence: "ref-descriptives.csv row 3"
  verify: "recompute the group mean"
"""


def test_a_replacement_across_two_runs_does_not_duplicate_its_tail(tmp_path):
    src = build(str(tmp_path / "src.docx"), runs(("M", ITALIC), (" = 5.17, SD = 1.43", "")))
    out, r = redline(str(tmp_path), src, SPLIT_EDIT)
    assert r.returncode == 0, r.stdout + r.stderr
    p = body_of(out).findall(f".//{q('p')}")[0]
    assert accepted_text(p) == "M = 5.15, SD = 1.42", (
        f"accepting the change must give exactly the replacement; got "
        f"{accepted_text(p)!r}")
    assert rejected_text(p) == "M = 5.17, SD = 1.43", (
        f"rejecting the change must give the source back; got {rejected_text(p)!r}")


def test_a_replacement_across_two_runs_keeps_each_runs_formatting(tmp_path):
    """`R²` is stored as `R` + a superscript `2`."""
    src = build(str(tmp_path / "src.docx"),
                runs(("The fit was R", ""), ("2", SUPER), (" = .31 overall.", "")))
    out, r = redline(str(tmp_path), src,
                     '- id: S1\n  tier: 2\n  find: "R2 = .31"\n  replace: "R2 = .29"\n'
                     '  what: "wrong"\n  evidence: "the fitted model"\n  verify: "refit"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    p = body_of(out).findall(f".//{q('p')}")[0]
    assert accepted_text(p) == "The fit was R2 = .29 overall."
    assert rejected_text(p) == "The fit was R2 = .31 overall."
    def sup_of(text, view):
        skip = q("del") if view == "accept" else q("ins")
        for t in p.iter(q("t")):
            if (t.text or "") != text:
                continue
            if any(a.tag == skip for a in t.iterancestors()):
                continue
            r = next((a for a in t.iterancestors() if a.tag == q("r")), None)
            return [x for x in (r.iter() if r is not None else [])
                    if x.tag == q("vertAlign") and x.get(q("val")) == "superscript"]
        return None
    for view in ("accept", "reject"):
        assert sup_of("2", view), f"the {view}ed document lost the superscript: R2 is not R²"
    assert [t.text for t in p.find(f".//{q('del')}").iter(q("delText"))] == ["31"], \
        "the deletion covers more than the characters that changed"
    assert [t.text for t in p.find(f".//{q('ins')}").iter(q("t"))] == ["29"], \
        "the insertion carries more than the characters that changed"


def test_an_empty_replacement_is_a_tracked_deletion(tmp_path):
    """`replace: ""` says DELETE THIS."""
    src = build(str(tmp_path / "src.docx"),
                para("Keep this. Delete this sentence. Keep that."))
    out, r = redline(str(tmp_path), src,
                     '- id: D1\n  tier: 1\n  find: "Delete this sentence. "\n'
                     '  replace: ""\n  what: "duplicated from the paragraph above"\n'
                     '  evidence: "identical to paragraph 12"\n  verify: "read both"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    p = body_of(out).findall(f".//{q('p')}")[0]
    assert p.find(f".//{q('del')}") is not None, (
        "a proposed deletion must be a w:del the author can accept")
    assert accepted_text(p) == "Keep this. Keep that."
    assert rejected_text(p) == "Keep this. Delete this sentence. Keep that."


def test_an_all_true_comment_only_edit_marks_every_paragraph(tmp_path):
    """It reported `applied: 3` and put a comment range on ONE paragraph."""
    src = build(str(tmp_path / "src.docx"),
                para("Result one: p < .05 here.") + para("Result two: p < .05 here.")
                + para("Result three: p < .05 here."))
    out, r = redline(str(tmp_path), src,
                     '- id: C1\n  tier: 3\n  all: true\n  find: "p < .05"\n'
                     '  what: "p should be italic"\n  evidence: "APA 7 §6.44"\n'
                     '  verify: "look at the run"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    marked = [p for p in body_of(out).findall(f".//{q('p')}")
              if p.find(f".//{q('commentRangeStart')}") is not None]
    assert len(marked) == 3, (
        f"3 paragraphs carry the anchor and were all reported applied; only {len(marked)} "
        f"carries a comment range, so the rest reached the author in no form at all")


def test_an_edit_lands_on_the_occurrence_its_finding_names(tmp_path):
    src = build(str(tmp_path / "src.docx"),
                para("The correct one: F(1, 150) = 4.51, in Study 1.")
                + para("The DEFECTIVE one: F(1, 150) = 4.51, in Study 2."))
    out, r = redline(str(tmp_path), src,
                     '- id: X1\n  tier: 1\n  find: "F(1, 150) = 4.51"\n  occurrence: 2\n'
                     '  replace: "F(1, 148) = 4.51"\n  what: "wrong df"\n'
                     '  evidence: "the fitted aov"\n  verify: "refit"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    ps = body_of(out).findall(f".//{q('p')}")
    assert ps[0].find(f".//{q('ins')}") is None, "the CORRECT instance was edited"
    assert ps[1].find(f".//{q('ins')}") is not None, "the defective instance was not edited"


TWO_IN_ONE = ("The one-way ANOVA showed no effect on recall accuracy "
              "(F(1, 212) = .37, p = .544), or on confidence (F(1, 212) = .37, p = .543).")


def test_two_findings_in_one_paragraph_reach_their_own_instances(tmp_path):
    src = build(str(tmp_path / "src.docx"), para(TWO_IN_ONE))
    out, r = redline(str(tmp_path), src,
                     '- id: A1\n  tier: 1\n  find: "F(1, 212) = .37"\n  occurrence: 1\n'
                     '  replace: "F(1, 210) = .37"\n  what: "df2 is the group size"\n'
                     '  evidence: "ref-anovas.csv"\n  verify: "refit"\n'
                     '- id: A2\n  tier: 1\n  find: "F(1, 212) = .37"\n  occurrence: 2\n'
                     '  replace: "F(1, 210) = .37"\n  what: "df2 is the group size"\n'
                     '  evidence: "ref-anovas.csv"\n  verify: "refit"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    p = body_of(out).findall(f".//{q('p')}")[0]
    got = accepted_text(p)
    assert got.count("F(1, 210) = .37") == 2 and "F(1, 212)" not in got, (
        f"both instances are defective and both were addressed; accepting gives {got!r}")
    assert rejected_text(p) == TWO_IN_ONE, (
        f"rejecting everything must give the source back; got {rejected_text(p)!r}")


def test_occurrence_counts_matches_not_paragraphs():
    paras = ["a hit here and a hit there", "nothing", "a hit at the end"]
    second = paras[0].index("a hit", 1)
    assert docxtext.occurrence_of(paras, 0, "a hit", at=0) == 1
    assert docxtext.occurrence_of(paras, 0, "a hit", at=second) == 2
    assert docxtext.occurrence_of(paras, 0, "a hit", at=second - 1) is None
    assert docxtext.occurrence_of(paras, 2, "a hit", at=0) == 3
    assert docxtext.occurrence_of(paras, 2, "a hit") == 3
    assert docxtext.occurrence_of(paras, 1, "a hit") is None


TEXTBOX = f"""
<w:p><w:r><w:t xml:space="preserve">Body says F(1, 150) = 4.51 first.</w:t></w:r></w:p>
<w:p><w:r>
  <mc:AlternateContent xmlns:mc="{MC}">
    <mc:Choice Requires="wps"><w:drawing><w:txbxContent>
      <w:p><w:r><w:t xml:space="preserve">Box says F(1, 150) = 4.51 too.</w:t></w:r></w:p>
    </w:txbxContent></w:drawing></mc:Choice>
    <mc:Fallback><w:pict><w:txbxContent>
      <w:p><w:r><w:t xml:space="preserve">Box says F(1, 150) = 4.51 too.</w:t></w:r></w:p>
    </w:txbxContent></w:pict></mc:Fallback>
  </mc:AlternateContent>
</w:r></w:p>
<w:p><w:r><w:t xml:space="preserve">Body says F(1, 150) = 4.51 last.</w:t></w:r></w:p>
"""


def test_redline_resolves_occurrence_the_way_docxtext_counts_paragraphs(tmp_path):
    src = build(str(tmp_path / "src.docx"), TEXTBOX)
    anchor = "F(1, 150) = 4.51"
    paras = docxtext.Doc(src).paras
    hits = [i for i, t in enumerate(paras) if anchor in t]
    assert len(hits) == 3, f"the fixture should give docxtext 3 hits, got {len(hits)}"
    last = next(i for i in hits if "last" in paras[i])
    want = docxtext.occurrence_of(paras, last, anchor)

    out, r = redline(str(tmp_path), src,
                     f'- id: T1\n  tier: 1\n  find: "{anchor}"\n  occurrence: {want}\n'
                     f'  replace: "F(1, 148) = 4.51"\n  what: "wrong df"\n'
                     f'  evidence: "the fitted aov"\n  verify: "refit"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    after = docxtext.Doc(out).paras
    changed = [i for i, t in enumerate(after) if "F(1, 148) = 4.51" in t]
    assert changed, "nothing was edited at all"
    assert "last" in after[changed[0]], (
        f"occurrence {want} in docxtext's count is the LAST body paragraph; redline "
        f"changed {after[changed[0]]!r} instead")


# ------------------------------------------------------ anchors that touch a hyperlink
HYPERLINK_PARA = (
    '<w:p><w:r><w:t xml:space="preserve">The data are at </w:t></w:r>'
    '<w:hyperlink r:id="rId9" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    '<w:r><w:t xml:space="preserve">https://osf.io/abc12/</w:t></w:r></w:hyperlink>'
    '<w:r><w:t xml:space="preserve"> for review.</w:t></w:r></w:p>')


def test_a_replacement_that_only_touches_a_hyperlink_does_not_cut_it(tmp_path):
    src = build(str(tmp_path / "src.docx"), HYPERLINK_PARA)
    before = docxtext.Doc(src).paras[0]
    out, r = redline(str(tmp_path), src,
                     '- id: L1\n  tier: 1\n  find: "at https://osf.io/abc12/"\n'
                     '  replace: "at https://osf.io/xyz99/"\n'
                     '  what: "the link points at the wrong project"\n'
                     '  evidence: "the registration"\n  verify: "open it"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    p = body_of(out).findall(f".//{q('p')}")[0]
    assert p.find(f".//{q('hyperlink')}") is not None, "the hyperlink was cut open"
    assert rejected_text(p) == before, (
        f"rejecting every change must give the source back; got {rejected_text(p)!r} "
        f"instead of {before!r}")
    assert p.find(f".//{q('commentRangeStart')}") is not None, (
        "the finding must still reach the author, as a comment carrying the change")


def test_a_comment_reaches_a_paragraph_that_already_carries_tracked_changes(tmp_path):
    revised = ('<w:p><w:r><w:t xml:space="preserve">The effect was </w:t></w:r>'
               '<w:ins w:id="7" w:author="A" w:date="2026-01-01T00:00:00Z">'
               '<w:r><w:t xml:space="preserve">clearly </w:t></w:r></w:ins>'
               '<w:r><w:t xml:space="preserve">significant, p = .04.</w:t></w:r></w:p>')
    src = build(str(tmp_path / "src.docx"), revised)
    out, r = redline(str(tmp_path), src,
                     '- id: R1\n  tier: 1\n  find: "p = .04"\n'
                     '  what: "the recomputed p is .12"\n'
                     '  evidence: "scipy.stats.t.sf"\n  verify: "recompute"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    p = body_of(out).findall(f".//{q('p')}")[0]
    assert p.find(f".//{q('commentRangeStart')}") is not None, (
        "the finding reached the author in no form at all")
    assert rejected_text(p) == rejected_text(
        body_of(src).findall(f".//{q('p')}")[0]), "the paragraph's text changed"


# ------------------------------------------------------------ Word and Zotero fields
FLDSIMPLE_PARA = (
    '<w:p><w:r><w:t xml:space="preserve">As shown by </w:t></w:r>'
    '<w:fldSimple w:instr=" ADDIN ZOTERO_ITEM CSL_CITATION ">'
    '<w:r><w:t xml:space="preserve">Rivera et al. (2006)</w:t></w:r></w:fldSimple>'
    '<w:r><w:t xml:space="preserve">, the effect was F(1, 212) = 4.51.</w:t></w:r></w:p>')


def test_an_edit_reaches_a_paragraph_holding_a_zotero_field(tmp_path):
    src = build(str(tmp_path / "src.docx"), FLDSIMPLE_PARA)
    out, r = redline(str(tmp_path), src,
                     '- id: F1\n  tier: 1\n  find: "F(1, 212) = 4.51"\n'
                     '  replace: "F(1, 210) = 4.51"\n  what: "df2 is the group size"\n'
                     '  evidence: "ref-anovas.csv"\n  verify: "refit"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    assert "structure not understood" not in r.stdout, r.stdout
    p = body_of(out).findall(f".//{q('p')}")[0]
    assert p.find(f".//{q('ins')}") is not None, f"the edit never applied\n{r.stdout}"
    assert p.find(f".//{q('fldSimple')}") is not None, "the field was destroyed"


def test_a_replacement_inside_a_field_result_is_downgraded_to_a_comment(tmp_path):
    src = build(str(tmp_path / "src.docx"), FLDSIMPLE_PARA)
    before = docxtext.Doc(src).paras[0]
    out, r = redline(str(tmp_path), src,
                     '- id: F2\n  tier: 1\n  find: "Rivera et al. (2006)"\n'
                     '  replace: "Rivera et al. (2005)"\n  what: "wrong year"\n'
                     '  evidence: "the reference list"\n  verify: "check the entry"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    p = body_of(out).findall(f".//{q('p')}")[0]
    assert p.find(f".//{q('commentRangeStart')}") is not None, (
        f"the finding reached the author in no form at all\n{r.stdout}")
    assert rejected_text(p) == before, (
        f"rejecting every change must give the source back; got {rejected_text(p)!r}")
    assert p.find(f".//{q('ins')}") is None, (
        "a tracked change inside a field result is discarded when Word updates the field")


COMPLEX_FIELD_PARA = (
    '<w:p><w:r><w:t xml:space="preserve">The means are in </w:t></w:r>'
    '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
    r'<w:r><w:instrText xml:space="preserve"> REF _Ref1234 \h </w:instrText></w:r>'
    '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
    '<w:r><w:t xml:space="preserve">Table 3</w:t></w:r>'
    '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    '<w:r><w:t xml:space="preserve"> and Table 7.</w:t></w:r></w:p>')


def test_a_replacement_inside_a_complex_field_result_is_downgraded(tmp_path):
    src = build(str(tmp_path / "src.docx"), COMPLEX_FIELD_PARA)
    before = docxtext.Doc(src).paras[0]
    out, r = redline(str(tmp_path), src,
                     '- id: X1\n  tier: 2\n  find: "Table 3"\n  replace: "Table 4"\n'
                     '  what: "the cross-reference points at the wrong table"\n'
                     '  evidence: "the caption list"\n  verify: "update fields and look"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    p = body_of(out).findall(f".//{q('p')}")[0]
    assert p.find(f".//{q('commentRangeStart')}") is not None, (
        f"the finding reached the author in no form at all\n{r.stdout}")
    assert p.find(f".//{q('ins')}") is None, (
        "a tracked change inside a field result is discarded when Word updates the field")
    assert rejected_text(p) == before, f"got {rejected_text(p)!r}"


def test_text_outside_the_field_in_the_same_paragraph_is_still_editable(tmp_path):
    src = build(str(tmp_path / "src.docx"), COMPLEX_FIELD_PARA)
    out, r = redline(str(tmp_path), src,
                     '- id: X2\n  tier: 2\n  find: "Table 7"\n  replace: "Table 8"\n'
                     '  what: "wrong table"\n  evidence: "the caption list"\n'
                     '  verify: "look"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    p = body_of(out).findall(f".//{q('p')}")[0]
    assert p.find(f".//{q('ins')}") is not None, (
        f"plain text outside the field was not edited\n{r.stdout}")
