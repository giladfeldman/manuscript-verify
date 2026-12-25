"""Pictures swapped in a document that has no comments yet."""
import importlib.util
import os
import struct
import zipfile
import zlib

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
