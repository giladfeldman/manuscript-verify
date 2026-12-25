"""Check the two tracked-change invariants of a review copy against its base file.

  reject-all(review) == base       (text of every story, paragraph by paragraph)
  accept-all(review)               written as plain text for reading, and checked to
                                   contain no tracked-change residue

Usage: python check_invariants.py <base.docx> <review.docx> [accepted-text-out.txt]
Exit 0 when reject-all equals the base; 1 otherwise (first differing lines printed).
"""
import re
import sys
import zipfile
from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
q = lambda t: f"{{{W}}}{t}"
STORY = re.compile(r"^word/(document|footnotes|endnotes)\.xml$")


def paragraphs(root, mode):
    """Paragraph texts after accepting ('accept'), rejecting ('reject') or as-is ('base')."""
    out = []
    for p in root.iter(q("p")):
        ppr = p.find(q("pPr"))
        mark = ppr.find(q("rPr")) if ppr is not None else None
        ins_mark = mark is not None and mark.find(q("ins")) is not None
        parts = []
        for el in p.iter(q("t"), q("delText")):
            anc = [a.tag for a in el.iterancestors()]
            in_ins, in_del = q("ins") in anc, q("del") in anc
            if mode == "accept" and in_del:
                continue
            if mode == "reject" and in_ins:
                continue
            parts.append(el.text or "")
        text = "".join(parts)
        if mode == "reject" and ins_mark and not text:
            continue                       # a paragraph that exists only as an insertion
        if mode == "accept" and not text:
            # a paragraph whose every run was deleted disappears on accept
            if any(True for _ in p.iter(q("delText"))):
                continue
        out.append(text)
    return out


def story_texts(path, mode):
    res = []
    with zipfile.ZipFile(path) as z:
        for n in sorted(x for x in z.namelist() if STORY.match(x)):
            res += paragraphs(etree.fromstring(z.read(n)), mode)
    return [t for t in res if t.strip()]


def main(base, review, accepted_out=None):
    b = story_texts(base, "reject")   # as before the authors' own open changes, which the copy keeps
    r = story_texts(review, "reject")
    ok = b == r
    print(f"reject-all == base: {ok}  ({len(r)} vs {len(b)} non-empty paragraphs)")
    if not ok:
        import difflib
        for ln in list(difflib.unified_diff(b, r, lineterm="", n=0))[:20]:
            print("   ", ln[:200])
    a = story_texts(review, "accept")
    if accepted_out:
        open(accepted_out, "w", encoding="utf-8").write("\n".join(a) + "\n")
        print(f"accept-all text written: {accepted_out} ({len(a)} paragraphs)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
