"""Stage 1 -> Stage 2 word-level comparison for the recommender (HTML + PDF).

Compares the accepted Stage 1 docx (as is) with a Stage 2 review copy taken with every tracked change
ACCEPTED, paragraph by paragraph (difflib alignment), and marks words added (green, underlined) and removed
(red, struck). Reports both files' MD5s and words added/removed per Heading 1 section of the Stage 2 file.
Headless only (Playwright Chromium prints the PDF; no window opens).

Usage: python stage_compare.py <stage1.docx> <stage2-AI.docx> <out.html> [--title T] [--pdf]
"""
import argparse
import difflib
import hashlib
import html
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "engine", "tools"))
import docxtext   # noqa: E402

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def q(t):
    return f"{{{W}}}{t}"


def _document(path):
    with docxtext.open_docx(path) as z:
        return docxtext.read_part(z, "word/document.xml")


def paras(path):
    """[(heading1?, text)] in document order; tracked insertions kept, deletions dropped (accept-all)."""
    root = _document(path)
    out = []
    for p in root.iter(q("p")):
        ppr = p.find(q("pPr"))
        mark = ppr.find(q("rPr")) if ppr is not None else None
        if mark is not None and mark.find(q("del")) is not None and not "".join(
                t.text or "" for t in p.iter(q("t"))).strip():
            continue                                  # a deleted empty paragraph
        sty = ppr.find(q("pStyle")) if ppr is not None else None
        sid = sty.get(q("val")) if sty is not None else ""
        txt = []
        for el in p.iter(q("t")):
            if q("del") in [a.tag for a in el.iterancestors()]:
                continue
            txt.append(el.text or "")
        t = re.sub(r"\s+", " ", "".join(txt)).strip()
        if t:
            out.append((sid in ("Heading1", "heading1", "Heading 1"), t))
    return out


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def word_diff(a, b):
    aw, bw = a.split(" "), b.split(" ")
    sm = difflib.SequenceMatcher(None, aw, bw, autojunk=False)
    out, add, rem = [], 0, 0
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            out.append(html.escape(" ".join(aw[i1:i2])))
        if op in ("delete", "replace"):
            out.append(f"<del>{html.escape(' '.join(aw[i1:i2]))}</del>")
            rem += i2 - i1
        if op in ("insert", "replace"):
            out.append(f"<ins>{html.escape(' '.join(bw[j1:j2]))}</ins>")
            add += j2 - j1
    return " ".join(out), add, rem


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage1"); ap.add_argument("stage2"); ap.add_argument("out")
    ap.add_argument("--title", default="Stage 1 to Stage 2 comparison")
    ap.add_argument("--pdf", action="store_true")
    a = ap.parse_args()
    p1, p2 = paras(a.stage1), paras(a.stage2)
    t1, t2 = [t for _, t in p1], [t for _, t in p2]
    sm = difflib.SequenceMatcher(None, t1, t2, autojunk=False)
    rows, section, stats = [], "Front matter", {}
    order = ["Front matter"]

    def bump(sec, add, rem):
        s = stats.setdefault(sec, [0, 0, 0])
        s[0] += add; s[1] += rem; s[2] += 1 if (add or rem) else 0

    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for j in range(j1, j2):
                if p2[j][0]:
                    section = t2[j]; order.append(section)
                rows.append(f"<p class='same'>{html.escape(t2[j])}</p>")
            continue
        a_blk, b_blk = t1[i1:i2], t2[j1:j2]
        # pair paragraphs inside a replaced block by similarity, the rest are whole inserts/deletes
        used = set()
        for j, b in enumerate(b_blk):
            if p2[j1 + j][0]:
                section = b; order.append(section)
            best, bi = 0.0, None
            for i, x in enumerate(a_blk):
                if i in used:
                    continue
                r = difflib.SequenceMatcher(None, x, b, autojunk=False).quick_ratio()
                if r > best:
                    best, bi = r, i
            if bi is not None and best >= 0.5:
                used.add(bi)
                d, add, rem = word_diff(a_blk[bi], b)
                rows.append(f"<p class='chg'>{d}</p>"); bump(section, add, rem)
            else:
                n = len(b.split(" "))
                rows.append(f"<p class='chg'><ins>{html.escape(b)}</ins></p>"); bump(section, n, 0)
        for i, x in enumerate(a_blk):
            if i not in used:
                n = len(x.split(" "))
                rows.append(f"<p class='chg'><del>{html.escape(x)}</del></p>"); bump(section, 0, n)
    seen, table = set(), []
    for s in order:
        if s in seen or s not in stats:
            continue
        seen.add(s); v = stats[s]
        table.append(f"<tr><td>{html.escape(s[:60])}</td><td>{v[0]}</td><td>{v[1]}</td><td>{v[2]}</td></tr>")
    tot = [sum(v[k] for v in stats.values()) for k in range(3)]
    css = ("body{font-family:Georgia,serif;max-width:900px;margin:2em auto;line-height:1.45;font-size:11pt}"
           "ins{background:#d4f7d4;text-decoration:underline}del{background:#f9d0d0;color:#900}"
           "p.same{color:#555}table{border-collapse:collapse}td,th{border:1px solid #999;padding:2px 8px}"
           "h1{font-size:16pt}")
    doc = (f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(a.title)}</title>"
           f"<style>{css}</style></head><body><h1>{html.escape(a.title)}</h1>"
           f"<p>Stage 1 (in-principle accepted): {html.escape(a.stage1.split('/')[-1])}, MD5 {md5(a.stage1)}<br>"
           f"Stage 2 (all tracked changes accepted): {html.escape(a.stage2.split('/')[-1])}, MD5 {md5(a.stage2)}</p>"
           "<p>Green underlined = added at Stage 2; red struck = removed. Unchanged paragraphs in grey. "
           "Paragraphs are aligned automatically; a moved paragraph shows as removed in one place and added "
           "in another.</p><table><tr><th>Section (Stage 2)</th><th>Words added</th><th>Words removed</th>"
           f"<th>Paragraphs changed</th></tr>{''.join(table)}<tr><th>Total</th><th>{tot[0]}</th>"
           f"<th>{tot[1]}</th><th>{tot[2]}</th></tr></table><hr>{''.join(rows)}</body></html>")
    open(a.out, "w", encoding="utf-8").write(doc)
    print(f"wrote {a.out}: {tot[0]} words added, {tot[1]} removed, {tot[2]} paragraphs changed")
    if a.pdf:
        from playwright.sync_api import sync_playwright
        pdf = re.sub(r"\.html?$", "", a.out) + ".pdf"
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page()
            pg.goto("file:///" + a.out.replace("\\", "/"))
            pg.pdf(path=pdf, format="A4", margin={"top": "15mm", "bottom": "15mm", "left": "15mm", "right": "15mm"})
            b.close()
        print(f"wrote {pdf}")


if __name__ == "__main__":
    sys.exit(main())
