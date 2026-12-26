"""Formatting pass for tables that redline INSERTED (every row carries a tracked insertion).
redline.py builds new tables with equal 2000-twip columns and the body text style (12 pt,
double spaced), so wide tables (Table S4 has 11 columns) wrap numbers across lines. This sets,
inside those tables only: 9 pt text, single spacing, no first-line indent, full-width autofit.
Text is not touched, so reject-all still equals the original. Tables the author wrote (rows
without w:ins) are left alone. Usage: python format_new_tables.py file.docx [base.docx]  (edits in place;
with the base, tables that the authors themselves inserted are left alone too)"""
import shutil
import sys
import tempfile
import zipfile
from lxml import etree
from ours import docxtext, ours

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
q = lambda t: f"{{{W}}}{t}"


def child(parent, tag, first=False):
    el = parent.find(q(tag))
    if el is None:
        el = etree.Element(q(tag))
        parent.insert(0, el) if first else parent.append(el)
    return el


path = sys.argv[1]
mine = ours(*sys.argv[2:3])
with docxtext.open_docx(path) as z:
    root = docxtext.read_part(z, "word/document.xml")
done = 0
for tbl in root.iter(q("tbl")):
    rows = tbl.findall(q("tr"))
    if not rows or not all(mine(r.find(f"{q('trPr')}/{q('ins')}")) for r in rows):
        continue
    pr = tbl.find(q("tblPr"))
    tw = child(pr, "tblW"); tw.set(q("w"), "5000"); tw.set(q("type"), "pct")
    child(pr, "tblLayout").set(q("type"), "autofit")
    for p in tbl.iter(q("p")):
        ppr = child(p, "pPr", first=True)
        sp = child(ppr, "spacing"); sp.set(q("before"), "0"); sp.set(q("after"), "0")
        sp.set(q("line"), "240"); sp.set(q("lineRule"), "auto")
        ind = child(ppr, "ind"); ind.set(q("firstLine"), "0")
        for r in p.iter(q("r")):
            rpr = child(r, "rPr", first=True)
            for t in ("sz", "szCs"):
                child(rpr, t).set(q("val"), "18")
    done += 1
tmp = tempfile.mktemp(suffix=".docx")
with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
    for item in zin.infolist():
        data = zin.read(item.filename)
        if item.filename == "word/document.xml":
            data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        zout.writestr(item, data)
shutil.move(tmp, path)
print(f"formatted {done} inserted table(s) in {path}")
