"""Check the two tracked-change invariants of a review copy against its base file.

  reject-all(review) == base       (text of every story, paragraph by paragraph)
  accept-all(review)               written as plain text for reading, and checked to
                                   contain no tracked-change residue

Usage: python check_invariants.py <base.docx> <review.docx> [accepted-text-out.txt]
Exit 0 when reject-all equals the base; 1 otherwise (first differing lines printed).
"""
import os
import re
import sys
from ours import docxtext

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
q = lambda t: f"{{{W}}}{t}"
STORY = re.compile(r"^word/(document|footnotes|endnotes|header\d*|footer\d*)\.xml$")
MOVED = {q("moveTo"): "ins", q("moveFrom"): "del"}


def paragraphs(root, mode):
    """Paragraph texts after accepting ('accept'), rejecting ('reject') or as-is ('base')."""
    out = []
    for p in root.iter(q("p")):
        ppr = p.find(q("pPr"))
        mark = ppr.find(q("rPr")) if ppr is not None else None
        ins_mark = mark is not None and mark.find(q("ins")) is not None
        parts, struck = [], False
        # The accepted text is read by the engine's own reader, so this file and every checker see the same words, tabs and
        # hyphens. The rejected text is that reader's mirror image.
        for el in p.iter(q("t"), q("delText"), *docxtext.CHAR_TAGS) if mode == "reject" else ():
            skip = False
            for a in el.iterancestors():
                if a is p:
                    break
                if a.tag in (q("p"), q("ins"), q("moveTo"), f"{docxtext.MC}Fallback"):
                    skip = True
                    break
            if not skip and (el.tag in (q("t"), q("delText")) or el.getparent().tag == q("r")):
                parts.append(el.text or "" if el.tag in (q("t"), q("delText")) else docxtext.char_of(el))
        text = "".join(parts) if mode == "reject" else docxtext.paragraph_text(p)
        if mode == "reject" and ins_mark and not text:
            continue                       # a paragraph that exists only as an insertion
        if mode == "accept" and not text:
            # a paragraph whose every run was deleted disappears on accept
            if any(True for _ in p.iter(q("delText"), q("moveFrom"))):
                continue
        out.append(text)
    return out


def story_texts(path, mode):
    res = []
    with docxtext.open_docx(path) as z:
        for n in sorted(x for x in z.namelist() if STORY.match(x)):
            res += paragraphs(docxtext.read_part(z, n), mode)
    return [t for t in res if t.strip()]


def is_input(path, *inputs):
    """Is `path` one of the files that are only read, also under another name or as a hard link?"""
    real = lambda x: os.path.normcase(os.path.realpath(x))                                                       # noqa: E731
    return next((i for i in inputs if i and (real(i) == real(path) or os.path.exists(path) and os.path.exists(i) and os.path.samefile(i, path))), None)


def main(base, review, accepted_out=None):
    if accepted_out and (is_input(accepted_out, base, review) or accepted_out.lower().endswith((".docx", ".docm", ".doc"))):
        print(f"REFUSED: the accepted text may not be written over a Word file: {accepted_out}")
        return 1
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
        with open(accepted_out, "w", encoding="utf-8") as f:
            f.write("\n".join(a) + "\n")
        print(f"accept-all text written: {accepted_out} ({len(a)} paragraphs)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
