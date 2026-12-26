"""Block-level tracked changes: whole paragraphs and whole tables."""
import os
import subprocess
import sys
import zipfile
from xml.sax.saxutils import escape

import pytest
from lxml import etree

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "..", "tools")
sys.path.insert(0, TOOLS)
import provenance                                                    # noqa: E402
import redline as R                                                  # noqa: E402

from test_redline import build_docx                                  # noqa: E402

W = R.W
NS = {"w": W}


def p(text):
    return f"<w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p>"


def tbl(rows):
    return "<w:tbl>" + "".join(
        "<w:tr>" + "".join(f"<w:tc>{p(c)}</w:tc>" for c in r) + "</w:tr>"
        for r in rows) + "</w:tbl>"


def sourced(**kw):
    base = {"tier": 2, "layer": "1-duplication", "what": "x", "why": "y", "evidence": "z",
            "remedy": "r", "source": "document", "source_ref": "d.docx:para 0",
            "source_quote": "Alpha"}
    base.update(kw)
    return base


def run(tmp_path, body, edits, name="d.docx"):
    import yaml
    src = build_docx(tmp_path / name, body)
    ep = tmp_path / "edits.yaml"
    ep.write_text(yaml.safe_dump(edits, allow_unicode=True), encoding="utf-8")
    out = tmp_path / "out.docx"
    r = subprocess.run([sys.executable, os.path.join(TOOLS, "redline.py"),
                        str(src), str(ep), str(out),
                        "--source-root", str(tmp_path)],
                       capture_output=True, text=True, encoding="utf-8")
    return r, out


def doc_xml(path):
    return etree.fromstring(zipfile.ZipFile(path).read("word/document.xml"))


# ------------------------------------------------------------------ deleting paragraphs
def test_a_run_of_paragraphs_is_deleted_as_a_tracked_change(tmp_path):
    r, out = run(tmp_path, p("Alpha") + p("Beta") + p("Gamma") + p("Delta"),
                 [sourced(id="D-1", block={"op": "delete", "anchor": "Beta",
                                           "until": "Gamma"})])
    assert r.returncode == 0, r.stdout
    root = doc_xml(out)
    # THE TEXT IS STILL THERE, struck through — a tracked deletion removes nothing, which
    # is why `preservation.check` is satisfied by construction.
    dels = root.findall(f".//{{{W}}}delText")
    assert sorted(d.text for d in dels) == ["Beta", "Gamma"]
    assert not root.findall(f".//{{{W}}}delText[.='Alpha']")


def test_the_paragraph_mark_is_deleted_too(tmp_path):
    _, out = run(tmp_path, p("Alpha") + p("Beta"),
                 [sourced(id="D-1", block={"op": "delete", "anchor": "Beta"})])
    root = doc_xml(out)
    marks = root.findall(f".//{{{W}}}pPr/{{{W}}}rPr/{{{W}}}del")
    assert len(marks) == 1


def test_deleted_text_is_delText_not_t(tmp_path):
    """`w:t` INSIDE A DELETION RENDERS AS NOTHING."""
    _, out = run(tmp_path, p("Alpha") + p("Beta"),
                 [sourced(id="D-1", block={"op": "delete", "anchor": "Beta"})])
    root = doc_xml(out)
    for d in root.findall(f".//{{{W}}}del"):
        assert not d.findall(f".//{{{W}}}t"), "a deleted run kept a w:t and will render blank"


# --------------------------------------------------------------------- deleting a table
def test_a_whole_table_is_deleted_rows_and_all(tmp_path):
    _, out = run(tmp_path, p("Table 1. X") + tbl([["Var", "M"], ["Cog", "4.2"]]) + p("After"),
                 [sourced(id="D-1", source_quote="Table 1. X",
                                   block={"op": "delete", "what": "table",
                                          "anchor": "Cog"})])
    root = doc_xml(out)
    assert len(root.findall(f".//{{{W}}}trPr/{{{W}}}del")) == 2
    assert sorted(d.text for d in root.findall(f".//{{{W}}}delText")) == ["4.2", "Cog", "M", "Var"]


def test_a_table_deletion_whose_anchor_is_not_in_a_table_is_refused(tmp_path):
    """REFUSING BEATS DELETING THE PARAGRAPH INSTEAD."""
    r, _ = run(tmp_path, p("Alpha") + tbl([["a"]]),
               [sourced(id="D-1", block={"op": "delete", "what": "table",
                                        "anchor": "Alpha"})])
    assert r.returncode == 2
    assert "not inside" in r.stdout


# ------------------------------------------------------------------------- inserting
def test_a_new_paragraph_is_inserted_as_a_tracked_change(tmp_path):
    r, out = run(tmp_path, p("Alpha") + p("Beta"),
                 [sourced(id="I-1", derivation="the year 2019 is printed in the entry at doi 10.1525/x",
                          block={
                     "op": "insert", "after": "Alpha",
                     "content": [{"type": "paragraph", "text": "LeBel, E. P. (2019)."}]})])
    assert r.returncode == 0, r.stdout
    root = doc_xml(out)
    texts = [t.text for t in root.findall(f".//{{{W}}}ins//{{{W}}}t")]
    assert "LeBel, E. P. (2019)." in texts
    all_p = [("".join(t.text or "" for t in x.findall(f".//{{{W}}}t")))
             for x in root.findall(f".//{{{W}}}body/{{{W}}}p")]
    assert all_p[:3] == ["Alpha", "LeBel, E. P. (2019).", "Beta"]


def test_a_new_table_is_inserted_with_every_row_marked(tmp_path):
    _, out = run(tmp_path, p("Alpha"),
                 [sourced(id="I-1", layer="1-tables", derivation="M = 1.2 is the mean of 1.0 and 1.4",
                          block={
                     "op": "insert", "after": "Alpha",
                     "content": [{"type": "table",
                                  "rows": [["Var", "M"], ["A", "1.2"]]}]})])
    root = doc_xml(out)
    assert len(root.findall(f".//{{{W}}}trPr/{{{W}}}ins")) == 2
    assert "1.2" in [t.text for t in root.findall(f".//{{{W}}}ins//{{{W}}}t")]


def test_an_inserted_table_has_visible_borders(tmp_path):
    _, out = run(tmp_path, p("Alpha"),
                 [sourced(id="I-1", layer="1-tables", block={
                     "op": "insert", "after": "Alpha",
                     "content": [{"type": "table", "rows": [["a"]]}]})])
    assert doc_xml(out).find(f".//{{{W}}}tblBorders") is not None


# ------------------------------------------------- THE COLLISION, WHICH IS THE POINT
def test_deleting_a_table_another_layer_has_already_edited_nests_rather_than_collides(tmp_path):
    """Nested `<w:ins><w:del><w:delText>` keeps both revisions under their own author names."""
    r, out = run(tmp_path, p("Table 1. X") + tbl([["Var", "M"], ["A", "82"]]),
                 [sourced(id="C-1", layer="1-tables", find="82", replace=".82",
                          source_quote="82", source_ref="d.docx:para 4",
                          derivation="the digits with the point moved: .82"),
                  sourced(id="B-1", layer="4-tables",
                          source="judgement", source_quote="Var",
                          source_ref="d.docx:para 1",
                          alternatives="keeping the table, rejected: it duplicates Table 2",
                          block={"op": "delete", "what": "table", "anchor": "Var"})])
    assert r.returncode == 0, r.stdout
    root = doc_xml(out)
    nested = [d for d in root.findall(f".//{{{W}}}del")
              if any(a.tag == f"{{{W}}}ins" for a in d.iterancestors())]
    assert nested, "the consolidation deletion did not nest inside the other layer's insertion"
    authors = {x.get(f"{{{W}}}author") for x in root.findall(f".//{{{W}}}ins")} | \
              {x.get(f"{{{W}}}author") for x in root.findall(f".//{{{W}}}del")}
    assert {"1-tables", "4-tables"} <= authors, authors


def test_deleting_an_already_deleted_run_is_a_no_op():
    """THE GUARD, PINNED DIRECTLY."""
    p = etree.fromstring(
        f'<w:p xmlns:w="{W}"><w:r><w:t>hello</w:t></w:r></w:p>')
    counter = iter(range(1000, 2000))
    assert R._mark_runs_deleted(p, counter, "6-consolidate") == 1
    assert R._mark_runs_deleted(p, counter, "6-consolidate") == 0
    assert len(p.findall(f".//{{{W}}}del")) == 1


def test_the_written_file_still_passes_its_own_self_check_with_block_edits(tmp_path):
    r, _ = run(tmp_path, p("Alpha") + tbl([["Var", "M"], ["Cog", "4.2"]]) + p("Beta"),
               [sourced(id="D-1", block={"op": "delete", "what": "table", "anchor": "Cog"}),
                sourced(id="I-1", block={"op": "insert", "after": "Beta",
                                         "content": [{"type": "paragraph", "text": "New"}]})])
    assert r.returncode == 0, r.stdout
    assert "SELF-CHECK FAILED" not in r.stdout
    assert "preservation: OK" in r.stdout


def test_a_block_deletion_preserves_everything_the_census_counts(tmp_path):
    r, _ = run(tmp_path, p("Alpha") + tbl([["Var", "M"]]),
               [sourced(id="D-1", block={"op": "delete", "what": "table", "anchor": "Var"})])
    assert "preservation: OK" in r.stdout


def test_a_block_edit_with_no_source_is_refused():
    bad = provenance.problems([{"id": "X", "layer": "1-duplication",
                                "block": {"op": "delete", "anchor": "Beta"}}])
    assert len(bad) == 3, bad
    assert all("X:" in b for b in bad)


def test_a_block_insertion_carrying_nothing_is_refused():
    bad = provenance.problems([{"id": "X", "layer": "1-duplication",
                                "source": "document", "source_ref": "d:1",
                                "source_quote": "q",
                                "block": {"op": "insert", "after": "Alpha"}}])
    assert any("inserts nothing" in b for b in bad), bad


def test_an_unknown_block_op_is_refused():
    bad = provenance.problems([{"id": "X", "layer": "1-duplication",
                                "source": "document", "source_ref": "d:1",
                                "source_quote": "q", "block": {"op": "rearrange"}}])
    assert any("'delete' or 'insert'" in b for b in bad), bad


def test_a_block_edits_quote_is_opened_and_checked(tmp_path):
    """`unquoted` skipped anything with no `replace`, which is every block edit."""
    bad = provenance.unquoted(
        [{"id": "X", "layer": "1-duplication", "source": "document",
          "source_ref": "d.docx:para 0", "source_quote": "NOT IN THE DOCUMENT",
          "block": {"op": "delete", "anchor": "Beta"}}],
        str(tmp_path), paras=["Alpha", "Beta"])
    assert bad and "NOT IN THE DOCUMENT" in bad[0]


def test_the_comment_states_what_a_block_edit_does(tmp_path):
    lines = R.comment_body(sourced(id="D-1", block={"op": "delete", "anchor": "Beta",
                                                    "until": "Gamma"}))
    assert any(l.startswith("CHANGE: DELETE from") for l in lines), lines
    lines = R.comment_body(sourced(id="I-1", block={
        "op": "insert", "after": "Alpha",
        "content": [{"type": "table", "rows": [["a"]]}]}))
    assert any("INSERT 1 new table" in l for l in lines), lines


def test_a_block_edit_that_cannot_find_its_anchor_is_reported_never_silent(tmp_path):
    r, _ = run(tmp_path, p("Alpha"),
               [sourced(id="D-1", block={"op": "delete", "anchor": "Nowhere"})])
    assert r.returncode == 2
    assert "D-1" in r.stdout and "block anchor not found" in r.stdout


# ------------------------------------- THE VIEW A BLOCK ANCHOR RESOLVES AGAINST
def test_a_block_anchor_resolves_against_the_authors_text_not_the_edited_text(tmp_path):
    r, out = run(tmp_path,
                 p("Figure 1. Interpretation criteria for evaluation of replications")
                 + p("Untouched"),
                 [sourced(id="C-1", layer="1-exhibits", find="Figure 1",
                          replace="Figure 2", source_quote="Figure 1",
                          source_ref="d.docx:para 0",
                          derivation="2 is one more than 1, the highest number any "
                                     "caption in this document uses"),
                  sourced(id="D-1", layer="1-exhibits", source_quote="Figure 1",
                          source_ref="d.docx:para 0",
                          alternatives="renumbering it, offered as C-1",
                          block={"op": "delete",
                                 "anchor": "Figure 1. Interpretation criteria for eval"})])
    assert "block anchor not found" not in r.stdout, r.stdout
    assert r.returncode == 0, r.stdout
    root = doc_xml(out)
    ins = root.findall(f".//{{{W}}}ins")
    assert ins, "the renumbering did not ship at all"
    assert "".join(t.text or "" for i in ins
                   for t in i.iter(f"{{{W}}}t", f"{{{W}}}delText")) == "2"
    para0 = root.findall(f".//{{{W}}}p")[0]
    ordered = "".join(t.text or "" for t in para0.iter(f"{{{W}}}t", f"{{{W}}}delText"))
    assert ordered.startswith("Figure 12. Interpretation criteria"), ordered
    assert root.findall(f".//{{{W}}}pPr/{{{W}}}rPr/{{{W}}}del"), "the block deletion is absent"


def test_a_block_deletion_in_a_footnote_reports_the_part_it_actually_wrote(tmp_path):
    """`parts written` is what a reader uses to tell a whole-document run from a partial one."""
    import yaml
    src = build_docx(tmp_path / "d.docx", p("Body text."),
                     footnotes_xml=(
                         '<w:footnote w:type="separator" w:id="0"><w:p><w:r>'
                         '<w:separator/></w:r></w:p></w:footnote>'
                         '<w:footnote w:id="2"><w:p><w:r><w:footnoteRef/></w:r>'
                         '<w:r><w:t xml:space="preserve"> Duplicated in the appendix.'
                         '</w:t></w:r></w:p></w:footnote>'))
    ep = tmp_path / "edits.yaml"
    ep.write_text(yaml.safe_dump(
        [sourced(id="D-1", source_quote="Duplicated in the appendix.",
                 source_ref="d.docx:para 1",
                 block={"op": "delete", "anchor": "Duplicated in the appendix."})],
        allow_unicode=True), encoding="utf-8")
    out = tmp_path / "out.docx"
    r = subprocess.run([sys.executable, os.path.join(TOOLS, "redline.py"),
                        str(src), str(ep), str(out), "--source-root", str(tmp_path)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout
    line = [l for l in r.stdout.splitlines() if l.startswith("parts written")]
    assert line and "footnotes.xml" in line[0], line or r.stdout


def test_the_parts_line_counts_occurrence_like_the_edit_that_wrote_it(tmp_path):
    """`_part_of` must honour `occurrence` as `apply_block_edit` does, or a second copy of one sentence deleted
    in a footnote is reported as written to `word/document.xml`."""
    import yaml
    src = build_docx(tmp_path / "d.docx", p("Repeated sentence."),
                     footnotes_xml=(
                         '<w:footnote w:type="separator" w:id="0"><w:p><w:r>'
                         '<w:separator/></w:r></w:p></w:footnote>'
                         '<w:footnote w:id="2"><w:p><w:r><w:footnoteRef/></w:r>'
                         '<w:r><w:t xml:space="preserve">Repeated sentence.</w:t>'
                         '</w:r></w:p></w:footnote>'))
    ep = tmp_path / "edits.yaml"
    ep.write_text(yaml.safe_dump(
        [sourced(id="D-1", source_quote="Repeated sentence.", source_ref="d.docx:para 1",
                 block={"op": "delete", "anchor": "Repeated sentence.",
                        "occurrence": 2})], allow_unicode=True), encoding="utf-8")
    out = tmp_path / "out.docx"
    r = subprocess.run([sys.executable, os.path.join(TOOLS, "redline.py"),
                        str(src), str(ep), str(out), "--source-root", str(tmp_path)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout
    line = [l for l in r.stdout.splitlines() if l.startswith("parts written")]
    assert line and "footnotes.xml" in line[0], line or r.stdout
    assert "document.xml" not in line[0], line
