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


# ---------------------------------------------------------------- pictures in open changes of the authors
WHO = 'w:author="{}" w:date="2026-01-01T00:00:00Z"'


def pictures(tmp_path, tag, author):
    """Two pictures: image1 in an open change of the authors, image2 in plain text."""
    run = lambda n: S.etree.tostring(S.inline_run(f"rId{n}", 914400, 457200, n, f"p{n}", "d")).decode()
    d = tmp_path / "base.docx"
    with zipfile.ZipFile(d, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="png" ContentType="image/png"/></Types>')
        z.writestr("word/_rels/document.xml.rels", f'<Relationships xmlns="{S.REL}">' + "".join(f'<Relationship Id="rId{n}" Type="{S.IMG_REL}" Target="media/image{n}.png"/>' for n in (1, 2)) + "</Relationships>")
        z.writestr("word/document.xml", f'<w:document xmlns:w="{S.W}"><w:body><w:p><w:{tag} w:id="7" {WHO.format(author)}>{run(1)}</w:{tag}></w:p><w:p>{run(2)}</w:p><w:p><w:r><w:t>Figure 2. Ages.</w:t></w:r></w:p></w:body></w:document>')
        for n in (1, 2):
            z.writestr(f"word/media/image{n}.png", b"old %d" % n)
    png(tmp_path / "f.png")
    return d


@pytest.mark.parametrize("act", ["swap", "delete", "insert"])
@pytest.mark.parametrize("author", ["A co-author", S.AUTHOR])
@pytest.mark.parametrize("tag", ["ins", "del"])
def test_a_picture_in_an_open_change_of_the_authors_is_theirs(tmp_path, tag, author, act):
    base = pictures(tmp_path, tag, author)
    copy = tmp_path / "copy.docx"
    copy.write_bytes(base.read_bytes())
    e = entry(after="Figure 2. Ages.") if act == "insert" else {"id": "G-01", "action": act, "old_media": "image2.png", "new_png": "f.png", "what": "w", "evidence": "e"}
    S.swap(str(copy), [e], str(tmp_path))
    assert S.check(str(base), str(copy), [e], str(tmp_path)) == 0


@pytest.mark.parametrize("tag", ["ins", "del"])
def test_a_lost_picture_of_the_authors_is_still_found(tmp_path, tag):
    base = pictures(tmp_path, tag, "A co-author")
    copy = tmp_path / "copy.docx"
    with zipfile.ZipFile(base) as a, zipfile.ZipFile(copy, "w") as b:
        for n in a.namelist():
            data = a.read(n)
            b.writestr(n, re.sub(rb"<w:%s .*?</w:%s>" % (tag.encode(), tag.encode()), b"", data, flags=re.S) if n == "word/document.xml" else data)
    e = entry(after="Figure 2. Ages.")
    S.swap(str(copy), [e], str(tmp_path))
    assert S.check(str(base), str(copy), [e], str(tmp_path)) == 1


def test_a_picture_the_authors_deleted_themselves_can_be_on_the_list(tmp_path):
    base = pictures(tmp_path, "del", "A co-author")
    e = {"id": "G-01", "action": "delete", "old_media": "image1.png", "what": "w", "evidence": "e"}
    S.swap(str(base), [e], str(tmp_path))
    assert S.check(str(base), str(base), [e], str(tmp_path)) == 0


# ---------------------------------------------------------------- one picture file, several relationship ids
def shared(tmp_path, *shown, ids=(1, 2), extra=""):
    """image1.png under the relationship ids `ids`, shown once for each id in `shown`; image9.png beside it."""
    d = tmp_path / "base.docx"
    run = lambda n, k: S.etree.tostring(S.inline_run(f"rId{n}", 914400, 457200, k, f"p{k}", "d")).decode()
    with zipfile.ZipFile(d, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="png" ContentType="image/png"/></Types>')
        z.writestr("word/_rels/document.xml.rels", f'<Relationships xmlns="{S.REL}"><Relationship Id="rId9" Type="{S.IMG_REL}" Target="media/image9.png"/>' + "".join(f'<Relationship Id="rId{n}" Type="{S.IMG_REL}" Target="media/image1.png"/>' for n in ids) + "</Relationships>")
        z.writestr("word/document.xml", f'<w:document xmlns:w="{S.W}"><w:body><w:p>{run(9, 90)}</w:p>' + "".join(f"<w:p>{run(n, k)}</w:p>" for k, n in enumerate(shown, 1)) + extra + "</w:body></w:document>")
        z.writestr("word/media/image1.png", b"old image")
        z.writestr("word/media/image9.png", b"another image")
    png(tmp_path / "f.png")
    return d


def on(act, media="image1.png"):
    return {"id": "G-01", "action": act, "old_media": media, "new_png": "f.png", "what": "w", "evidence": "e"}


@pytest.mark.parametrize("act", ["swap", "delete"])
@pytest.mark.parametrize("shown, ids", [((1,), (1, 2)), ((2,), (1, 2)), ((1,), (2, 1)), ((2,), (1, 2, 3)), ((1,), (1,))])
def test_an_unused_relationship_id_does_not_hide_the_one_picture(tmp_path, act, shown, ids):
    base = shared(tmp_path, *shown, ids=ids)
    copy = tmp_path / "copy.docx"
    copy.write_bytes(base.read_bytes())
    S.swap(str(copy), [on(act)], str(tmp_path))
    with zipfile.ZipFile(copy) as z:
        struck = list(S.etree.fromstring(z.read("word/document.xml")).iter(S.q(S.W, "del")))
    assert [b.get(S.q(S.R, "embed")) for s in struck for b in s.iter(S.q(S.A, "blip"))] == [f"rId{shown[0]}"]
    assert S.check(str(base), str(copy), [on(act)], str(tmp_path)) == 0


@pytest.mark.parametrize("act", ["swap", "delete"])
@pytest.mark.parametrize("shown", [(1, 2), (2, 1), (1, 1), (2, 2)])
def test_a_picture_shown_twice_is_refused_under_any_ids(tmp_path, act, shown):
    d = shared(tmp_path, *shown)
    before = d.read_bytes()
    with pytest.raises(SystemExit, match="used 2 times"):
        S.swap(str(d), [on("swap", "image9.png") | {"id": "G-00"}, on(act)], str(tmp_path))
    assert d.read_bytes() == before and sorted(p.name for p in tmp_path.iterdir()) == ["base.docx", "f.png"]


def test_a_picture_that_is_in_the_file_and_shown_nowhere_is_refused(tmp_path):
    d = shared(tmp_path)
    before = d.read_bytes()
    with pytest.raises(SystemExit, match="used 0 times"):
        S.swap(str(d), [on("swap")], str(tmp_path))
    assert d.read_bytes() == before


OLD_KIND = f'<w:pict xmlns:v="urn:schemas-microsoft-com:vml" xmlns:r="{S.R}"><v:shape><v:imagedata r:id="rId2"/></v:shape></w:pict>'


def test_an_older_kind_of_picture_counts_as_a_place(tmp_path):
    d = shared(tmp_path, 1, extra=f"<w:p><w:r>{OLD_KIND}</w:r></w:p>")
    before = d.read_bytes()
    with pytest.raises(SystemExit, match="used 2 times"):
        S.swap(str(d), [on("swap")], str(tmp_path))
    assert d.read_bytes() == before


def test_the_second_drawing_word_keeps_for_old_programs_is_no_second_place(tmp_path):
    mc = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    d = shared(tmp_path, 1, extra=f'<w:p><w:r><mc:AlternateContent xmlns:mc="{mc}"><mc:Fallback>{OLD_KIND}</mc:Fallback></mc:AlternateContent></w:r></w:p>')
    S.swap(str(d), [on("swap")], str(tmp_path))
