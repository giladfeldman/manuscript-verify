"""Empty paragraphs that carry a Heading style show as blank lines in the navigation pane and the table of contents.
Sets them to Normal as a tracked paragraph-format change (w:pPrChange). Usage: python empty_headings.py file.docx"""
import copy,sys,os,shutil,tempfile,zipfile
from lxml import etree
from ours import docxtext
W="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"; p=sys.argv[1]
z=docxtext.open_docx(p); root=docxtext.read_part(z,"word/document.xml"); z.close(); now=docxtext.revision_stamp()
ids=[int(e.get(W+"id")) for e in root.iter() if e.get(W+"id") and e.get(W+"id").lstrip("-").isdigit()]; n=max(ids,default=0)+1000; k=0
for q in root.iter(W+"p"):
    pr=q.find(W+"pPr"); st=pr.find(W+"pStyle") if pr is not None else None
    if st is None or not st.get(W+"val").startswith("Heading"): continue
    if "".join(t.text or "" for t in q.iter(W+"t",W+"delText")).strip() or q.find(".//"+W+"drawing") is not None or q.find(".//"+W+"pict") is not None: continue
    if pr.find(W+"pPrChange") is not None: continue
    r=pr.find(W+"rPr");
    if r is not None and (r.find(W+"ins") is not None or r.find(W+"del") is not None): continue
    old=etree.Element(W+"pPr")
    for c in pr:
        if c.tag not in (W+"rPr",W+"sectPr",W+"pPrChange"): old.append(copy.deepcopy(c))
    pr.remove(st); ch=etree.SubElement(pr,W+"pPrChange"); n+=1; k+=1
    ch.set(W+"id",str(n)); ch.set(W+"author","5-prose"); ch.set(W+"date",now); ch.append(old)
fd,tmp=tempfile.mkstemp(suffix=".docx",dir=os.path.dirname(os.path.abspath(p))); os.close(fd)
with zipfile.ZipFile(p) as a, zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED) as b:
    for it in a.infolist(): b.writestr(it,etree.tostring(root,xml_declaration=True,encoding="UTF-8",standalone=True) if it.filename=="word/document.xml" else a.read(it.filename))
shutil.move(tmp,p); print(f"empty_headings: {k} empty heading paragraph(s) set to Normal, tracked")
