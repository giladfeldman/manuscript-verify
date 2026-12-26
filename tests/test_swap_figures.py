"""Pictures swapped in a document that has no comments yet."""
import importlib.util
import os
import re
import struct
import zipfile
import zlib

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("swap_figures", os.path.join(ROOT, "assets", "swap_figures.py"))
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)


def png(path):
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 2, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"\0\0\0\0\0" * 2)) + chunk(b"IEND", b""))


def test_a_document_without_comments_gets_its_comments_part(tmp_path):
    d = tmp_path / "m.docx"
    with zipfile.ZipFile(d, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/_rels/document.xml.rels", f'<Relationships xmlns="{S.REL}"><Relationship Id="rId1" Type="x" Target="styles.xml"/></Relationships>')
        z.writestr("word/document.xml", f'<w:document xmlns:w="{S.W}"><w:body><w:p><w:r><w:t>Figure 1. Means.</w:t></w:r></w:p></w:body></w:document>')
    png(tmp_path / "f.png")
    S.swap(str(d), [{"id": "G-01", "action": "insert", "new_png": "f.png", "after": "Figure 1. Means.", "width_in": 3, "what": "w", "evidence": "e"}], str(tmp_path))
    with zipfile.ZipFile(d) as z:
        assert b"G-01" in z.read("word/comments.xml")
        assert b"/word/comments.xml" in z.read("[Content_Types].xml") and b'"comments.xml"' in z.read("word/_rels/document.xml.rels")


# ---------------------------------------------------------------- ids, names and places
def doc(tmp_path, *texts, media=()):
    d = tmp_path / "m.docx"
    with zipfile.ZipFile(d, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/_rels/document.xml.rels", f'<Relationships xmlns="{S.REL}"/>')
        z.writestr("word/document.xml", f'<w:document xmlns:w="{S.W}"><w:body>' + "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in texts) + "</w:body></w:document>")
        for n in media:
            z.writestr(n, b"the author's")
    png(tmp_path / "f.png")
    return d


def entry(i="G-01", after="Figure 1. Means."):
    return {"id": i, "action": "insert", "new_png": "f.png", "after": after, "width_in": 3, "what": "w", "evidence": "e"}


@pytest.mark.parametrize("i", ["../../evil", "a/b", "C:\\x", "..", "G 01", 7])
def test_no_id_can_write_outside_the_media_folder(tmp_path, i):
    d = doc(tmp_path, "Figure 1. Means.")
    S.swap(str(d), [entry(i)], str(tmp_path))
    with zipfile.ZipFile(d) as z:
        new, = [n for n in z.namelist() if n.endswith(".png")]
    assert re.fullmatch(r"word/media/figure_[a-z0-9_]*\.png", new), new


def test_ordinary_ids_keep_their_file_names():
    assert S.media_name({"id": "G-01"}) == "figure_g01.png"


def test_a_name_that_is_taken_is_refused(tmp_path):
    d = doc(tmp_path, "Figure 1. Means.", media=["word/media/figure_g01.png"])
    before = d.read_bytes()
    with pytest.raises(SystemExit, match="already holds"):
        S.swap(str(d), [entry()], str(tmp_path))
    with pytest.raises(SystemExit, match="same file name"):
        S.swap(str(d), [entry("a/b"), entry("a b")], str(tmp_path))
    assert d.read_bytes() == before


def test_figure_1_is_not_figure_10(tmp_path):
    d = doc(tmp_path, "Figure 10. Ages.", "Figure 1. Means.")
    S.swap(str(d), [entry(after="Figure 1")], str(tmp_path))
    with zipfile.ZipFile(d) as z:
        ps = S.etree.fromstring(z.read("word/document.xml"))[0]
    assert [S.para_text(p) for p in ps] == ["Figure 10. Ages.", "Figure 1. Means.", ""]
    with pytest.raises(SystemExit, match="0 paragraphs"):
        S.swap(str(doc(tmp_path, "Figure 10. Ages.")), [entry(after="Figure 1")], str(tmp_path))


def test_a_new_picture_carries_the_time_of_the_run():
    assert not S.DATE.startswith("2026-01-01T00:00:00") or os.environ.get("SOURCE_DATE_EPOCH")
