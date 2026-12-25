"""Write the example package: an invented study, invented numbers, invented authors. Needs only the Python standard library.

    python make_example.py        writes manuscript.docx, analysis-output.txt and preregistration.txt beside this file

The output is computed from simulated data with a fixed seed. The manuscript contains eleven planted errors; README.md lists them.
"""
import math
import random
import statistics as st
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def simulate():
    """120 invented people, two groups: puzzles solved (0-20) and mood (1-7)."""
    r = random.Random(20260101)
    clip = lambda x, lo, hi: min(hi, max(lo, x))
    return {g: [(round(clip(r.gauss(m, 3.0), 0, 20)), round(clip(r.gauss(4.6, 1.1), 1, 7), 1)) for _ in range(60)] for g, m in (("coffee", 12.4), ("water", 10.6))}


def t_p(t, df, steps=20000):
    """Two-sided p of a t value, by adding up the density (Simpson's rule)."""
    c = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)
    f = lambda x: c * (1 + x * x / df) ** (-(df + 1) / 2)
    h = abs(t) / steps
    area = h / 3 * (f(0) + f(abs(t)) + sum((4 if i % 2 else 2) * f(i * h) for i in range(1, steps)))
    return max(0.0, 1 - 2 * area)


def test(a, b):
    na, nb, ma, mb, sa, sb = len(a), len(b), st.mean(a), st.mean(b), st.stdev(a), st.stdev(b)
    sp = math.sqrt(((na - 1) * sa ** 2 + (nb - 1) * sb ** 2) / (na + nb - 2))
    d = (ma - mb) / sp
    t, se = d / math.sqrt(1 / na + 1 / nb), math.sqrt((na + nb) / (na * nb) + d ** 2 / (2 * (na + nb)))
    return dict(ma=ma, mb=mb, sa=sa, sb=sb, t=t, df=na + nb - 2, p=t_p(t, na + nb - 2), d=d, lo=d - 1.96 * se, hi=d + 1.96 * se)


def p_text(p):
    return "p < .001" if p < .001 else "p = " + f"{p:.3f}"[1:]


def line(x):
    return f"t({x['df']}) = {x['t']:.2f}, {p_text(x['p'])}, d = {x['d']:.2f}, 95% CI [{x['lo']:.2f}, {x['hi']:.2f}]"


def docx(path, body):
    run = lambda t, bold=False: f"<w:r>{'<w:rPr><w:b/></w:rPr>' if bold else ''}<w:t xml:space='preserve'>{escape(t)}</w:t></w:r>"
    out = []
    for x in body:
        if isinstance(x, list):
            grid = "".join("<w:gridCol w:w='2200'/>" for _ in x[0])
            out.append("<w:tbl><w:tblPr><w:tblW w:w='0' w:type='auto'/></w:tblPr><w:tblGrid>" + grid + "</w:tblGrid>" +
                       "".join("<w:tr>" + "".join(f"<w:tc><w:p>{run(c)}</w:p></w:tc>" for c in row) + "</w:tr>" for row in x) + "</w:tbl>")
        else:
            out.append(f"<w:p>{run(x.lstrip('#'), x.startswith('#'))}</w:p>")
    types = ("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/>"
             "<Default Extension='xml' ContentType='application/xml'/><Override PartName='/word/document.xml' ContentType='application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'/></Types>")
    rels = ("<Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'><Relationship Id='rId1' "
            "Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument' Target='word/document.xml'/></Relationships>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in (("[Content_Types].xml", types), ("_rels/.rels", rels), ("word/document.xml", f"<?xml version='1.0' encoding='UTF-8' standalone='yes'?><w:document {NS}><w:body>{''.join(out)}</w:body></w:document>")):
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), text)


def main():
    data = simulate()
    solved, mood = (test([x[k] for x in data["coffee"]], [x[k] for x in data["water"]]) for k in (0, 1))
    m = lambda x, k: f"{x['m' + k]:.2f}"
    s = lambda x, k: f"{x['s' + k]:.2f}"
    (HERE / "analysis-output.txt").write_text(
        "Invented data, simulated with seed 20260101\nParticipants: 126 recruited, 6 excluded (failed the attention check), 120 analysed (60 coffee, 60 water)\n\n"
        f"Puzzles solved: coffee M = {m(solved, 'a')}, SD = {s(solved, 'a')}; water M = {m(solved, 'b')}, SD = {s(solved, 'b')}\n  {line(solved)}\n"
        f"Mood (1-7): coffee M = {m(mood, 'a')}, SD = {s(mood, 'a')}; water M = {m(mood, 'b')}, SD = {s(mood, 'b')}\n  {line(mood)}\n", encoding="utf-8")
    (HERE / "preregistration.txt").write_text(
        "Preregistration (invented)\nH1: People who drink coffee solve more puzzles than people who drink water.\nH2: People who drink coffee report a better mood than people who drink water.\n"
        "Sample: we stop at 120 participants after exclusions. Exclusion: failing the attention check.\nAnalyses: independent-samples t tests, two-sided, alpha = .05, for puzzles solved and for mood.\n", encoding="utf-8")
    swapped = {**solved, "ma": solved["mb"], "mb": solved["ma"]}
    wrong_p = dict(mood, p=.018)
    docx(HERE / "manuscript.docx", [
        "#Coffee and puzzle solving: An invented example", "#Abstract",
        f"We tested whether coffee helps people solve puzzles (N = 126). People who drank coffee solved more puzzles than people who drank water, d = {solved['d'] + .3:.2f}. Coffee makes people smarter.",
        "#Introduction", "Coffee is widely used before mental work (Alder & Birch, 2015). Some doubt that it helps (Cedar, 2018).",
        "We predicted that people who drink coffee solve more puzzles than people who drink water (H1).",
        "#Method", "We recruited 126 people and excluded 6 who failed the attention check, which left 118 people (60 coffee, 60 water).",
        "Participants drank coffee or water, solved puzzles for ten minutes, and rated their mood from 1 to 7.",
        "#Results", f"People in the coffee condition solved more puzzles than people in the water condition, {line(solved)}.",
        f"Mood was {m(mood, 'a')} after coffee and {m(mood, 'b')} after water, {line(wrong_p)}.",
        "Table 1. Descriptive statistics",
        [["Measure", "Coffee M (SD)", "Water M (SD)"], ["Puzzles solved", f"{m(swapped, 'a')} ({s(solved, 'a')})", f"{m(swapped, 'b')} ({s(solved, 'b')})"], ["Mood", f"{m(mood, 'a')} ({s(mood, 'a')})", f"{m(mood, 'b')} ({s(mood, 'b')})"]],
        "#Discussion", "Coffee drinkers solved more puzzles. There was no difference in mood, which shows that mood plays no role.",
        "#References", "Alder, A., & Birch, B. (2014). Drinks before work. Journal of Invented Studies, 3(1), 1-12.",
        "Dogwood, D. (2012). Tea and patience. Journal of Invented Studies, 1(2), 20-31."])
    print("written:", ", ".join(p.name for p in sorted(HERE.glob("*")) if p.suffix in (".docx", ".txt")))


if __name__ == "__main__":
    main()
