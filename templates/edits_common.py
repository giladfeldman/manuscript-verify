"""TEMPLATE: copy into Revision/<ts>-manuscript-verify/. Helpers for build_main.py / build_supp.py; S2 is the folder
with the Word files, two levels up. computed/facts.txt has one line per value, `KEY | value ...`, written by code from the analysis output. Each edit names the base paragraph, the read findings it settles (`covers`) and its source.
F("KEY",..) = lines of computed/facts.txt (made by code from the analysis output); T(file, needle) = a line of a text file; D(para) = the manuscript itself; J(alternatives) = a judgement."""
import os,sys,yaml,zipfile
from lxml import etree
HERE=os.path.dirname(os.path.abspath(__file__)); S2=os.path.abspath(os.path.join(HERE,"..","..")); RUN=os.path.relpath(HERE,S2).replace(os.sep,"/")+"/"
sys.path.insert(0,os.path.join(os.environ.get("MV_HOME") or os.path.expanduser("~/.claude/skills/manuscript-verify"),"engine","tools"))
import docxtext
W="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
FACTS={l.split(" | ",1)[0]:(n,l.rstrip("\n")) for n,l in enumerate(open(os.path.join(HERE,"computed/facts.txt"),encoding="utf-8"),1)}
def F(*k): return dict(source="analysis",source_ref=f"{RUN}computed/facts.txt:{FACTS[k[0]][0]}",source_quote=FACTS[k[0]][1],derivation=" ;; ".join(FACTS[x][1] for x in k[1:]))
def T(path,needle,nth=1,more=""):
    k=0
    for n,l in enumerate(open(os.path.join(S2,RUN+path),encoding="utf-8"),1):
        if needle in l:
            k+=1
            if k==nth: return dict(source="external",source_ref=f"{RUN}{path}:{n}",source_quote=needle,derivation=more)
    raise SystemExit(f"not found: {needle!r} in {path}")
def J(alt,more=""): return dict(source="judgement",alternatives=alt,derivation=more)
D=dict(source="document")
P=lambda text,style=None: {"text":text,**({"style":style} if style else {})}
DER={}   # id -> where the words or numbers that the quoted source line does not hold come from
class Doc:
    def __init__(s,docx,name):
        s.name=name; r=etree.fromstring(zipfile.ZipFile(os.path.join(S2,docx)).read("word/document.xml")); s.p=[docxtext.paragraph_text(p) for p in r.iter(W+"p")]; s.e=[]; s.covers={}
    def occ(s,para,find,nth=1):
        if s.p[para].count(find)<nth: raise SystemExit(f"{s.name} para {para}: {find[:80]!r} not there")
        return sum(t.count(find) for t in s.p[:para])+nth
    def add(s,id,para,what,ref,covers="",layer=None,tier=2,**k):
        ref=dict(ref)
        if ref["source"]=="document": ref.update(source_ref=f"{s.name}: para {para}",source_quote=(k.get("find") or s.p[para])[:200])
        if ref["source"]=="judgement": ref.update(source_ref=f"{s.name}: para {para}",source_quote=(k.get("find") or s.p[para])[:200])
        layer=layer or {"judgement":"3-overclaim","analysis":"1-numbers-certain","external":"1-crosssection","document":"1-crosssection"}[ref["source"]]
        s.e.append({"id":id,"tier":tier,"layer":layer,**k,"what":what,"evidence":ref["source_ref"],"verify":"Open the named source line and compare.",**{a:b for a,b in ref.items() if b}})
        s.covers[id]=covers.split()
    def sub(s,id,para,find,repl,what,ref,covers="",nth=1,**k): s.add(id,para,what,ref,covers,find=find,replace=repl,occurrence=s.occ(para,find,nth),**k)
    def note(s,id,para,find,what,covers="",**k): s.add(id,para,what,D,covers,find=find,replace=None,occurrence=s.occ(para,find),**k)
    def ins(s,id,para,content,what,ref,covers="",before=False,anchor=None,**k):
        a=anchor or s.p[para].split("\n")[0].strip()[:90]
        s.add(id,para,what,ref,covers,block={"op":"insert","after":a,"occurrence":s.pocc(para,a),"content":content,**({"before":True} if before else {})},**k)
    def cut(s,id,para,what,ref,covers="",anchor=None,**k):
        a=anchor or s.p[para].split("\n")[0].strip()[:90]
        s.add(id,para,what,ref,covers,block={"op":"delete","anchor":a,"occurrence":s.pocc(para,a),**({"what":k.pop("table")} if "table" in k else {})},**k)
    def pocc(s,para,a):   # block anchors: redline counts text matches in document order
        return s.occ(para,a)
    def style(s,id,para,style,what,covers=""):
        f=s.p[para].split("\n")[0].strip() or s.p[para]; s.add(id,para,what,D,covers,find=f,replace=None,occurrence=s.occ(para,f),format={"op":"style","value":style})
    def write(s,f,cf):
        for e in s.e:
            if e["id"] in DER: e["derivation"]=(e.get("derivation","")+" ;; "+DER.pop(e["id"])).strip(" ;")
        ids=[e["id"] for e in s.e]; assert len(ids)==len(set(ids)),{i for i in ids if ids.count(i)>1}
        yaml.safe_dump(s.e,open(os.path.join(HERE,f),"w",encoding="utf-8"),sort_keys=False,allow_unicode=True,width=110); yaml.safe_dump(s.covers,open(os.path.join(HERE,cf),"w",encoding="utf-8"),sort_keys=False); print(f,len(ids),"edits")
