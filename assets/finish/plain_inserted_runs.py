"""Drop the colour that inserted text inherited from its anchor paragraph.

Why: redline builds a block insertion's runs with the FIRST RUN's properties of the paragraph it is inserted after
(redline.py `apply_block_edit`: rPr = _run_props(p0)). If that paragraph is a red placeholder
("[Placeholder]"), every caption, table and paragraph inserted after it prints red.
This pass removes `w:color` from runs INSIDE `w:ins` in wholly inserted paragraphs only: text the author wrote (runs outside insertions) is never
touched, so reject-all still equals the original. It then counts coloured inserted runs and exits 1 if any are
left. Usage: python plain_inserted_runs.py file.docx [base.docx]   (edits in place)
"""
import os
import shutil
import sys
import tempfile
import zipfile
from lxml import etree
from ours import docxtext, ours

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
q = lambda t: f"{{{W}}}{t}"


mine = ours(*sys.argv[2:3])


def coloured(root):
    """Colours on runs inside w:ins, in paragraphs that are WHOLLY inserted (the paragraph mark itself is a tracked
    insertion: a block insertion). An inline insertion inside the author's paragraph keeps the colour of the run it
    sits in (a page number added to a reference printed in #222222 stays #222222)."""
    out = []
    for p in root.iter(q("p")):
        if not mine(p.find(f"{q('pPr')}/{q('rPr')}/{q('ins')}")):
            continue
        out += [c for ins in p.iter(q("ins")) if mine(ins) for r in ins.iter(q("r")) for c in r.findall(f"{q('rPr')}/{q('color')}")]
    return out


path = sys.argv[1]
with docxtext.open_docx(path) as z:
    root = docxtext.read_part(z, "word/document.xml")
gone = 0
for c in coloured(root):
    c.getparent().remove(c); gone += 1
left = len(coloured(root))
if gone:
    fd, tmp = tempfile.mkstemp(suffix=".docx", dir=os.path.dirname(os.path.abspath(path))); os.close(fd)
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for it in zin.infolist():
            data = zin.read(it.filename)
            if it.filename == "word/document.xml":
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            zout.writestr(it, data)
    shutil.move(tmp, path)
print(f"plain_inserted_runs: {gone} inherited colour(s) removed from inserted runs; coloured inserted runs left: {left}")
sys.exit(1 if left else 0)
