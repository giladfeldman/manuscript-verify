"""Give inserted text the look of the author's text around it (seen in a page render). Three faults a text check cannot
see: a wholly inserted paragraph had no line spacing or first-line indent; it took bold from the heading it was anchored to;
and targetL / targetI / BF01, V, p, n and "Note." lost their subscript or italics.
Touches only runs inside w:ins and paragraphs that are wholly inserted, so reject-all still equals the original.
Usage: python style_inserted.py file.docx [base.docx]   (edits in place)"""
import copy, os, re, shutil, sys, tempfile, zipfile
from lxml import etree
from ours import docxtext, ours

q = lambda t: "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}" + t
SPACE = "{http://www.w3.org/XML/1998/namespace}space"
ORDER = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike", "outline", "shadow", "emboss", "imprint", "noProof",
         "snapToGrid", "vanish", "webHidden", "color", "spacing", "w", "kern", "position", "sz", "szCs", "highlight", "u", "effect", "bdr", "shd",
         "fitText", "vertAlign", "rtl", "cs", "em", "lang", "eastAsianLayout", "specVanish", "oMath"]
TOK = re.compile(r"(?<=\btarget)(?P<sub>[LI])(?![A-Za-z])|(?<=\bBF)(?P<sub2>01|10)\b|(?P<it>\b[Vpnw](?= [=<>] )|\bp(?=-values?\b)|^Note(?=[.:] ))")
LABEL = re.compile(r"(?:Table|Figure)\s+S?\d+\b")   # a caption keeps its bold and its own layout
path = sys.argv[1]; mine = ours(*sys.argv[2:3])
with docxtext.open_docx(path) as z:
    root = docxtext.read_part(z, "word/document.xml")
text = lambda p: "".join(t.text or "" for t in p.iter(q("t")))
inserted = lambda p: mine(p.find(f"{q('pPr')}/{q('rPr')}/{q('ins')}"))
style = lambda p: (lambda s: s.get(q("val")) if s is not None else "")(p.find(f"{q('pPr')}/{q('pStyle')}"))


def put(rpr, tag, val=None):
    for e in rpr.findall(q(tag)): rpr.remove(e)
    e = etree.Element(q(tag))
    if val is not None: e.set(q("val"), val)
    at = next((k for k, c in enumerate(rpr) if etree.QName(c).localname in ORDER and ORDER.index(etree.QName(c).localname) > ORDER.index(tag)), len(rpr))
    rpr.insert(at, e)


body = root.find(q("body")); base = None; refs = False; n_space = n_bold = n_split = 0
for p in body.iterchildren(q("p")):
    t = text(p).strip()
    if style(p).startswith("Heading"): refs = t == "References"
    if not inserted(p):
        long = len(t) > (40 if refs else 150)
        if long and not style(p) and not t.startswith(("Note", "*")) and p.find(f"{q('pPr')}/{q('numPr')}") is None: base = p
        continue
    if style(p) or not t or LABEL.match(t) and not t.endswith("."): continue   # "Table S5 shows ..." is a sentence
    runs = [r for r in p.iter(q("r")) if "".join(x.text or "" for x in r.iter(q("t"))).strip()]
    whole = all(r.find(f"{q('rPr')}/{q('b')}") is not None for r in runs) and (len(t) > 100 or t.startswith("Note"))   # a bold run-in heading, or a short bold line, is meant
    for b in [] if not whole else [b for r in p.iter(q("r")) for b in r.findall(f"{q('rPr')}/{q('b')}") + r.findall(f"{q('rPr')}/{q('bCs')}")]:
        b.getparent().remove(b); n_bold += 1
    if t.startswith("Note") or base is None: continue
    ppr, src = p.find(q("pPr")), base.find(q("pPr"))
    for tag in ("spacing", "ind"):
        for e in ppr.findall(q(tag)): ppr.remove(e)
        e = src.find(q(tag)) if src is not None else None
        if e is not None:
            at = next((k for k, c in enumerate(ppr) if etree.QName(c).localname in ("ind", "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc", "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr", "sectPr", "pPrChange")), len(ppr))
            ppr.insert(at, copy.deepcopy(e))
    sp = ppr.find(q("spacing"))   # double-spaced body text whose model paragraph is indented by a typed tab
    if not refs and sp is not None and int(float(sp.get(q("line")) or 0)) >= 450 and ppr.find(q("ind")) is None:
        e = etree.Element(q("ind")); e.set(q("firstLine"), "720"); sp.addnext(e)
    n_space += 1
for r in [r for ins in root.iter(q("ins")) if mine(ins) for r in ins.iter(q("r"))]:
    ts = r.findall(q("t"))
    if len(ts) != 1 or any(etree.QName(c).localname not in ("rPr", "t") for c in r): continue
    s = ts[0].text or ""; parts, pos = [], 0
    for m in TOK.finditer(s):
        if m.start() > pos: parts.append((s[pos:m.start()], ""))
        parts.append((m.group(), "it" if m.group("it") else "sub")); pos = m.end()
    if not parts: continue
    if pos < len(s): parts.append((s[pos:], ""))
    par, at = r.getparent(), r.getparent().index(r); par.remove(r); n_split += 1
    for k, (piece, how) in enumerate(parts):
        c = copy.deepcopy(r); e = c.find(q("t")); e.text = piece; e.set(SPACE, "preserve")
        if how:
            rpr = c.find(q("rPr"))
            if rpr is None: rpr = etree.Element(q("rPr")); c.insert(0, rpr)
            put(rpr, *(("i",) if how == "it" else ("vertAlign", "subscript")))
        par.insert(at + k, c)
# A page section whose right margin is 0 runs the text to the paper's edge: give it the left margin, as a tracked change
n_margin = 0
for sec in list(root.iter(q("sectPr"))):
    m = sec.find(q("pgMar"))
    if m is None or m.get(q("right")) != "0" or sec.find(q("sectPrChange")) is not None or sec.getparent().tag == q("sectPrChange"): continue
    old = etree.Element(q("sectPr"))
    for c in sec:
        if etree.QName(c).localname not in ("headerReference", "footerReference"): old.append(copy.deepcopy(c))
    m.set(q("right"), m.get(q("left")))
    any_ins = next((e for e in root.iter(q("ins")) if mine(e)), None); who = lambda k, d: any_ins.get(q(k), d) if any_ins is not None else d; ch = etree.SubElement(sec, q("sectPrChange"))
    ch.set(q("id"), str(max((int(e.get(q("id"))) for t in ("ins", "del", "rPrChange", "pPrChange") for e in root.iter(q(t)) if (e.get(q("id")) or "").isdigit()), default=0) + 5000 + n_margin))
    ch.set(q("author"), who("author", "5-prose")); ch.set(q("date"), who("date", docxtext.revision_stamp())); ch.append(old); n_margin += 1
fd, tmp = tempfile.mkstemp(suffix=".docx", dir=os.path.dirname(os.path.abspath(path))); os.close(fd)
with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
    for it in zin.infolist():
        zout.writestr(it, etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True) if it.filename == "word/document.xml" else zin.read(it.filename))
shutil.move(tmp, path)
print(f"style_inserted: spacing set on {n_space} inserted paragraph(s), {n_bold} inherited bold mark(s) removed, {n_split} run(s) given subscript or italics, {n_margin} page margin(s) restored")
