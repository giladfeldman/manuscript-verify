"""Tests for the "nothing is ever deleted" invariant."""
import os, shutil, subprocess, sys, zipfile

from lxml import etree
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import preservation as P
import _provenance_fixture

from test_redline import build_docx, run, RICH_PARA, EDIT, q, W

TOOLS = os.path.join(os.path.dirname(__file__), "..", "tools")


def strip(src, out, drop_tag=None, drop_part=None, replace_part=None):
    """Copy a docx, removing one element type or one part — a synthetic loss."""
    zin = zipfile.ZipFile(src)
    with zipfile.ZipFile(out, "w") as zo:
        for item in zin.infolist():
            if drop_part and item.filename == drop_part:
                continue
            data = zin.read(item.filename)
            if replace_part and item.filename == replace_part[0]:
                data = replace_part[1]
            elif drop_tag and item.filename.endswith(".xml") and item.filename.startswith("word/"):
                try:
                    root = etree.fromstring(data)
                except etree.XMLSyntaxError:
                    zo.writestr(item, data); continue
                for el in root.findall(f".//{W2}{drop_tag}"):
                    el.getparent().remove(el)
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8",
                                      standalone=True)
            zo.writestr(item, data)
    return str(out)


W2 = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def test_a_lost_figure_is_caught(tmp_path):
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    bad = strip(src, tmp_path / "bad.docx", drop_tag="drawing")
    losses = P.check(src, bad)
    assert any("drawing" in x for x in losses), losses


def test_a_lost_footnote_reference_is_caught(tmp_path):
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    bad = strip(src, tmp_path / "bad.docx", drop_tag="footnoteReference")
    assert any("footnoteReference" in x for x in P.check(src, bad))


def test_replacing_comments_with_our_own_is_caught_despite_an_equal_count(tmp_path):
    """THE COUNT WAS NEVER THE RIGHT THING TO CHECK."""
    src = build_docx(tmp_path / "s.docx", RICH_PARA, comments_xml=(
        '<w:comment w:id="1" w:author="A co-author" w:initials="AC" w:date="2026-01-01T00:00:00Z">'
        "<w:p><w:r><w:t>Please double-check this.</w:t></w:r></w:p></w:comment>"))
    ours = (f'<?xml version="1.0"?><w:comments xmlns:w="{W}">'
            '<w:comment w:id="1" w:author="manuscript-verify" w:initials="MV" '
            'w:date="2026-01-01T00:00:00Z"><w:p><w:r><w:t>ours</w:t></w:r></w:p>'
            "</w:comment></w:comments>").encode()
    bad = strip(src, tmp_path / "bad.docx",
                replace_part=("word/comments.xml", ours))
    losses = P.check(src, bad)
    assert any("author" in x for x in losses), losses
    assert P.census(src)["comment_ids"] == P.census(bad)["comment_ids"], \
        "premise: the ids and the COUNT are identical — only the authors differ"


def test_a_lost_media_file_is_caught(tmp_path):
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    with zipfile.ZipFile(src, "a") as z:
        z.writestr("word/media/image1.png", b"\x89PNG fake")
    bad = strip(src, tmp_path / "bad.docx", drop_part="word/media/image1.png")
    assert any("media" in x for x in P.check(src, bad))


def test_lost_text_is_caught(tmp_path):
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    bad = strip(src, tmp_path / "bad.docx", drop_tag="t")
    losses = P.check(src, bad)
    assert losses, "every character of authored text is gone"
    assert any("word/document.xml" in x for x in losses), losses


def test_a_faithful_review_copy_passes(tmp_path):
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    out = str(tmp_path / "o.docx")
    run(src, EDIT, out)
    assert P.check(src, out) == [], P.check(src, out)


def test_a_tracked_deletion_is_not_a_loss(tmp_path):
    """If it did not, this whole guard would fire on every correct run and be turned off."""
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    out = str(tmp_path / "o.docx")
    run(src, EDIT, out)
    assert P.census(out)["text"] >= P.census(src)["text"]


def test_reverting_the_paragraph_rebuild_fix_makes_redline_fail(tmp_path):
    """VERIFY THE GUARD BY BREAKING THE CODE IT GUARDS."""
    tools = tmp_path / "tools"
    shutil.copytree(TOOLS, tools)
    p = tools / "redline.py"
    s = p.read_text(encoding="utf-8")
    s = s.replace('                    atoms.append({"k": "opaque", "el": g, "rPr": rPr})',
                  '                    pass  # REVERTED: silently drop non-text runs')
    p.write_text(s, encoding="utf-8")

    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    ed = tmp_path / "e.yaml"
    ed.write_text(_provenance_fixture.with_provenance(EDIT, str(tmp_path)), encoding="utf-8")
    out = str(tmp_path / "o.docx")
    r = subprocess.run([sys.executable, str(p), src, str(ed), out],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode != 0, f"the guard did not fire:\n{r.stdout}"
    assert "PRESERVATION FAILED" in r.stdout, r.stdout
    assert "drawing" in r.stdout or "footnoteReference" in r.stdout, r.stdout


def test_an_unreadable_relationships_file_is_a_LOSS_and_not_a_zero(tmp_path):
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    rels = "word/_rels/document.xml.rels"
    assert rels in zipfile.ZipFile(src).namelist(), \
        "the fixture no longer carries a relationships part, so this test proves nothing"
    broken = strip(src, tmp_path / "broken-src.docx",
                   replace_part=(rels, b"<Relationships><this is not xml"))
    # THE SOURCE unreadable: a comparison that establishes nothing must say so.
    losses = P.check(broken, src)
    assert any("could not be READ" in x and "relationships" in x for x in losses), losses
    losses = P.check(src, strip(src, tmp_path / "broken-out.docx",
                                replace_part=(rels, b"<Relationships><this is not xml")))
    assert any("could not be READ" in x and "relationships" in x for x in losses), losses


def test_a_readable_relationships_file_is_not_reported(tmp_path):
    """THE CONTROL."""
    src = build_docx(tmp_path / "s.docx", RICH_PARA)
    same = strip(src, tmp_path / "same.docx")
    assert not [x for x in P.check(src, same) if "could not be READ" in x], P.check(src, same)


def _two_runs(path, a_italic, b_italic, a_was=None):
    """One paragraph, two runs: `AAAAA` then `BBBBB`, each italic or upright."""
    import io

    def rpr(on, was=None):
        change = ""
        if was is not None:
            change = ('<w:rPrChange w:id="9" w:author="T" w:date="2026-01-01T00:00:00Z">'
                      "<w:rPr><w:i" + ("" if was else ' w:val="0"') + "/></w:rPr>"
                      "</w:rPrChange>")
        return "<w:rPr><w:i" + ("" if on else ' w:val="0"') + "/>" + change + "</w:rPr>"
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           "<w:body><w:p>"
           f"<w:r>{rpr(a_italic, a_was)}<w:t>AAAAA</w:t></w:r>"
           f"<w:r>{rpr(b_italic)}<w:t>BBBBB</w:t></w:r>"
           "</w:p></w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
    return str(path)


def test_italic_moved_from_one_run_to_another_is_caught(tmp_path):
    """Rejecting every revision does not give that formatting back: nothing was a revision."""
    src = _two_runs(tmp_path / "s.docx", True, False)
    out = _two_runs(tmp_path / "o.docx", False, True)
    losses = P.check(src, out)
    assert any("formatting" in x and "AAAAA" in x for x in losses), losses


def test_a_TRACKED_formatting_change_is_not_a_loss(tmp_path):
    src = _two_runs(tmp_path / "s.docx", True, False)
    out = _two_runs(tmp_path / "o.docx", False, False, a_was=True)
    assert P.check(src, out) == [], P.check(src, out)
