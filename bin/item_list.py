#!/usr/bin/env python3
"""item_list.py - what a plain read cannot be trusted to have covered, listed by code, each item with a status.

Why: "every number traced" means little when different runs trace very different counts, checker proposals go unused,
and a correct computed interval can be set aside for a wrong relabel. So code makes the list, code checks the answers,
and code writes the sentence the report makes about them.

  make       run the checkers on every document and list: numbers with a decimal point (looked up in the analysis
             output), checker proposals, figures, links, eta-squared intervals, and what the programs could not settle -> items.yaml
  status     what items-decisions.yaml still leaves undecided (open_read.py build refuses while anything is)
  edits      write the code-made tracked changes into your edit list, under the ids build gave them

  python item_list.py make   --out O [--no-fetch]
  python item_list.py status --out O
  python item_list.py edits  --out O --doc main --into edits-main.yaml

A number that is FOUND only occurs somewhere in the output: nobody compared its label. The report says so.
`open_read.py` calls plan() from `build` and check_copies() from `delivered`.
"""
import argparse
import bisect
import collections
import concurrent.futures
import glob
import json
import os
import re
import subprocess
import sys
import zipfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import open_read as R   # noqa: E402

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
V = "{urn:schemas-microsoft-com:vml}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
CHECKERS = ("coherence", "notation", "exhibits", "tablecells", "links")
CONNECTED = {"effectcheck": "stats_effectcheck", "citelink": "cites_citelink", "referencecheck": "refs_referencecheck"}   # other open tools (engine/tools/connect.py)
PRINTED = (".txt", ".html", ".htm", ".pdf", ".docx", ".md", ".log", ".out", ".lst")   # what a program printed: raw data and code hold so many numbers that they match anything
FIELD = {"main": "main", "supp": "supplementary"}
MADE_BY_CODE = ("NOT-ZERO", "NOT-SPACE", "NOT-ITALIC", "NOT-DECIMAL", "NOT-DP")   # form only: no claim, so no reader of wording
VALUE = re.compile(r"(?<![\w.])-?(?:(?:\d{1,3}(?:,\d{3})+|\d+)?\.\d+(?:e[+-]?\d+)?|\d+e-\d+)(?![\d.]*\.\d)(?!\w)", re.I)
ANY = re.compile(r"(?<![\w.])-?(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+|(?<=\d))(?:e[+-]?\d+)?(?![\w])", re.I)
RULE = "eta-squared cannot be negative and comes from an F test, so the interval that matches a two-sided .05 test is the 90% one; "
START, END = "<!-- coverage: written by code, do not edit -->", "<!-- end of coverage -->"


# ---------------------------------------------------------------- numbers
def link_state(v, url=None):
    """What links.py found out about one address: [status, final address, network error, did a second request fail too] or a bare word."""
    if not isinstance(v, (list, tuple)):
        return "NOT FETCHED"
    status, _, error, sure = (list(v) + [None] * 4)[:4]
    if "not opened: " in str(error):   # links.py says so of an address on this computer or a private network, and reports it
        R.docxtext()
        import links   # a public name that this computer's network answers with a private address was simply not checked
        return "not a public address" if url is None or links.local_name(url) else "NOT FETCHED"
    if str(status) in ("404", "410") and sure is True:   # False: a second request answered differently; None: there was none
        return "dead"
    if str(status)[:1] in "23" and str(status).isdigit():
        return "working"
    return "NOT FETCHED" if error or not str(status).isdigit() or int(status) in (0, 404, 408, 410, 429) or int(status) >= 500 else "closed to programs, so not confirmed"


def plain(t):
    for a, b in (("\u2212", "-"), ("\u2013", "-"), ("\u00a0", " "), ("\u2009", " "), ("\u202f", " "), ("\u00b2", "2"), ("\u2082", "2")):
        t = t.replace(a, b)
    return t


def dec(s):
    return len(s.split(".")[1]) if "." in s else 0


def tens(t):
    """`1.5 \u00d7 10-6` as `1.5e-6`, one number. Without a sign or `^` (`3 \u00d7 106`) it may be a product, and stays."""
    t = t.translate(str.maketrans("\u2070\u00b9\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207b\u207a", "013456789-+"))
    return re.sub(r"(?<=\d)\s*[\u00d7x*\u00b7\u22c5]\s*10\s*(?:\^\s*[{(]?([+-]?\d+)[})]?|([+-]\d+))(?!\d)", lambda m: "e" + (m[1] or m[2]), t)


def values(t):
    """The numbers printed with a decimal point; not those inside a link, a DOI or a version such as 4.1.2."""
    t = re.sub(r"(?i)\b(?:https?://|doi:?\s*|www\.)\S+|\b10\.\d{4,}/\S+|\b\d+\.\d+\.\d+\S*", " ", tens(plain(t)))
    return [m[0].replace(",", "") for m in VALUE.finditer(re.sub(r"(?<=\d)-(?=[\d.])", " ", t))]


def slack(s):
    """Half a unit in the last digit printed: .005 for `.45`, .000005 for `1.23e-3`."""
    m = re.fullmatch(r"-?([\d,]*\.?\d*)(?:e([+-]?\d+))?", s.strip(), re.I)
    return 0.5 * 10.0 ** ((int(m[2]) if m and m[2] else 0) - dec(m[1] if m else s))


def signed(t):
    """[(value with its sign, is it followed by %)]. The dash between two numbers (`.12-.26`, `p. 10-20`) is no minus."""
    t, out = re.sub(r"(?<=\d)-(?=[\d.])", " ", tens(plain(t))), []
    for m in ANY.finditer(t):
        try:
            out.append((float(m[0].replace(",", "")), bool(re.match(r"\s*%", t[m.end():]))))
        except ValueError:
            pass
    return out


def numbers_in(t):
    return [abs(x) for x, _ in signed(t)]


class Pile:
    """The values some files hold; `has` allows half a unit in the last digit printed, and 12.5% for .125."""

    def __init__(self, texts):
        self.all = sorted({x for t in texts for x in signed(t)})
        self.v, self.signed = sorted({abs(x) for x, _ in self.all}), [x for x, _ in self.all]
        self.pct = sorted({x for x, p in self.all if p})

    @staticmethod
    def near(v, c, w):
        i = bisect.bisect_left(v, c - w)
        return i < len(v) and v[i] <= c + w

    def has(self, s, percent=True):
        """Does the value occur, whatever its sign? `percent`: 12.5 is also .125, and .125 is also a printed 12.5%."""
        x, h = abs(float(s)), slack(s) + 1e-9
        return self.near(self.v, x, h) or percent and (self.near(self.v, x / 100, h / 100) or x <= 1 and self.near(self.pct, x * 100, h * 100))

    def prints(self, s, percent=False):
        """Does it occur with this sign? `percent` only for a number that itself stands before a % sign."""
        x, h = float(s), slack(s) + 1e-9
        return self.near(self.signed, x, h) or percent and self.near(self.signed, x / 100, h / 100) or abs(x) <= 1 and self.near(self.pct, x * 100, h * 100)


# ---------------------------------------------------------------- the documents
def text_of(p, before=False):
    """One paragraph with every tracked change accepted (as every tool here reads it), or as it was before them."""
    m = R.docxtext()
    if not before:
        return m.paragraph_text(p)
    out = []
    for t in p.iter(W + "t", W + "delText", W + "tab", W + "br", W + "cr"):
        up = []
        for a in t.iterancestors():
            if a is p:
                break
            up.append(a.tag)
        if any(x in (W + "p", W + "ins", W + "moveTo") or x.endswith("}Fallback") for x in up):
            continue
        if t.tag in (W + "t", W + "delText"):
            out.append(t.text or "")
        elif t.getparent().tag == W + "r":
            out.append(m.SEPARATORS[t.tag])
    return "".join(out)


class Doc:
    """Paragraph texts and tables of a .docx, in the paragraph numbering every tool here uses."""

    def __init__(self, path, before=False):
        self.path = path
        m = R.docxtext()
        with m.open_docx(path) as z:
            root = m.read_part(z, "word/document.xml")
            rest = [m.read_part(z, n) for n in m.part_names(z) if n != "word/document.xml"]   # notes, headers and footers follow the body
        self.els = list(m.paragraph_elements(root))   # tables and figures are looked for in the body only
        idx = {p: i for i, p in enumerate(self.els)}
        self.paras = [text_of(p, before) for p in (*self.els, *(p for x in rest for p in m.paragraph_elements(x)))]
        self.tables, self.table_of = [], {}
        for tb in root.iter(W + "tbl"):
            if any(a.tag == W + "tbl" for a in tb.iterancestors()):
                continue
            rows = []
            for tr in tb.iter(W + "tr"):
                row, col = [], 0
                for tc in tr.iter(W + "tc"):
                    span = tc.find(f"{W}tcPr/{W}gridSpan")
                    ps = [idx[p] for p in tc.iter(W + "p") if p in idx]
                    row.append((col, ps, " ".join(self.paras[i] for i in ps).strip()))
                    col += int(span.get(W + "val")) if span is not None else 1
                rows.append(row)
            ids = [i for row in rows for _, ps, _ in row for i in ps]
            if not ids:
                continue
            first, last = min(ids), max(ids)
            near = lambda r, rx: next((i for i in r if 0 <= i < len(self.paras) and re.match(rx, self.paras[i].strip(), re.I)), None)
            self.tables.append({"rows": rows, "first": first, "last": last, "caption": near(range(first - 1, first - 6, -1), r"table\s"),
                                "note": near(range(last + 1, last + 5), r"notes?\b")})
            self.table_of.update({i: len(self.tables) - 1 for i in range(first, last + 1)})


# ---------------------------------------------------------------- eta-squared intervals
NUMBER = r"-?(?:\d+)?\.?\d+"
ETA = r"(?:\u03b7|(?<![a-z])eta)(?:[\s-]*squared)?[\s\u00b2\u2082\u209a_^]*(?:2\s*p?|p\s*2?)?\s*(?:\(partial\))?"
PROSE = re.compile(rf"({ETA})\s*=\s*({NUMBER})\s*[,;(\[]*\s*(\d\d(?:\.\d+)?)\s*%\s*(?:CI|confidence interval)s?\s*[=:]?\s*[\[(]\s*({NUMBER})\s*[,;]\s*({NUMBER})\s*[\])]", re.I)
CELL = re.compile(rf"({NUMBER})\s*[\[(]\s*({NUMBER})\s*[,;]\s*({NUMBER})\s*[\])]")
F_TEST = re.compile(r"\bF\s*\(\s*(\d+)\s*,\s*([\d,]+(?:\.\d+)?)\s*\)\s*=\s*([\d,]*\.?\d+)")
LEVEL = re.compile(r"(?<![\d.])(90|95)(?=\s*%)")
CREDITED = re.compile(r"\boriginal(?:ly)?\b|\btarget\b|\bprevious(?:ly)?\b|\bprior\b|\bpublished\b|\bearlier (?:work|stud|research|finding|report|result|paper|article)|\bmeta-?analy|\bpast (?:work|research|stud)|\bin the literature\b|\bet al\b|\b(?:19|20)\d\d[a-z]?\)|\bthe(?:y|ir)\b|\bthe authors?\b", re.I)
OWN = re.compile(r"\breplication\s*(?:study|sample|results?|findings?)?\s*[:=]|\bwe (?:found|observed|obtained|failed)\b|\b(?:in )?our (?:replication|results?|data|sample|findings?)\b", re.I)
OTHER_ETA = re.compile(r"(?i)\bgenerali[sz]ed\b|\u03b7\s*[\u00b22]?\s*_?G\b|\bges\b|\bomega|\u03c9|\bepsilon")   # not the partial eta-squared that follows from F and its df
CI_LEVEL = re.compile(r"(?<![\d.])(90|95)(?:\.0+)?(?=\s*%\s*-?\s*(?:CI|C\.I|confidence|interval|limits?))|(?<=CI)[\s=:(\[]*(90|95)(?=\s*%)", re.I)
A_STATISTIC = r"(?:\u03b7|\u03c9|\u03b2|\u03c7|(?<![A-Za-z])(?:eta|omega|beta|OR|RR|BF|M|MD|SMD|[rdgbBtFVf])(?![A-Za-z]))"
RANGE = re.compile(rf"{NUMBER}\s*(?:[,;]|to|-|\u2013)\s*{NUMBER}\s*[\])]")


def credited(t, start, end):
    """Does the sentence around an interval give it to another work? When the words leave it open, yes: it then ships as a comment."""
    a = max([m.end() for m in re.finditer(r"[.!?]\)?\s+(?=[A-Z\u03b7])", t[:start]) if not re.search(r"\b(?:al|vs|cf|e\.g|i\.e|p|pp|Fig|no)\.\s*$", t[:m.end()])] or [0])
    b = re.search(r"[.!?](?:\s+[A-Z]|\s*$)", t[end:])
    before, after = t[a:start], t[end:end + b.start() if b else len(t)]
    own = [m.start() for m in OWN.finditer(before)]
    theirs = [m.start() for m in CREDITED.finditer(before)]
    if own:
        return bool(theirs) and theirs[-1] > own[-1]
    return bool(theirs) or bool(CREDITED.search(after.split(";")[0]))


def level_of(t, told=False):
    """The confidence level a heading or note gives for eta-squared: (level, where it stands), or None. A level belongs to the statistic named
    after it with `for` (`95% CI for r`), else to the one named before it (`\u03b7\u00b2 [95% CI]`). Another statistic's level is never eta-squared's, and
    `90% power` is no level. `told`: a note, whose single level names no statistic, speaks of every interval above it."""
    all_ = [(m[1] or m[2], m.start(1) if m[1] else m.start(2)) for m in CI_LEVEL.finditer(t)]
    if not all_:
        loose = list(LEVEL.finditer(t))   # "95%" alone, in a heading such as `\u03b7\u00b2 [95%]`
        return None if told or len(loose) != 1 or re.match(r"\s*%\s*[A-Za-z]", t[loose[0].end():]) else (loose[0][1], loose[0].start())
    ours_, open_ = [], []
    for n, (lv, at) in enumerate(all_):
        after = t[at:all_[n + 1][1] if n + 1 < len(all_) else len(t)]
        before = re.split(r"[;.]", t[all_[n - 1][1] if n else 0:at])[-1]
        named = re.match(r"[^;.]{0,60}?\b(?:for|of|around|on)\s+(?:the\s+)?([^;.]*)", after)
        said = named[1] if named and re.search(A_STATISTIC, named[1]) else before if re.search(A_STATISTIC, before) else ""
        if re.search(r"\u03b7|(?<![a-z])eta(?![a-z])", said, re.I):
            ours_.append((lv, at))
        elif not said:
            open_.append((lv, at))
    pick = ours_ or open_
    return pick[0] if len(pick) == 1 else None


def eta():
    R.docxtext()   # puts engine/tools on the path
    import effectsize_ci
    return effectsize_ci


def follows(f, d1, d2, es, lo, hi):
    """What the printed F and df say about a printed interval: {es, at 95, at 90: bool, new: 90% bounds or None}."""
    E = eta()
    f, d1, d2 = f.replace(",", ""), int(d1), float(str(d2).replace(",", ""))
    ends = [x for x in E.printed_range(f)]

    def near(a, b, printed):   # the values the rounded F allows, against the values the printed digits allow
        h = 0.5 * 10 ** -(dec(printed) or 2) + 1e-9
        return min(a, b) - h <= float(printed) <= max(a, b) + h

    def at(level):
        a, b = (E.eta2p_ci(x, d1, d2, level) for x in ends)
        return bool(a and b) and near(a[0], b[0], lo) and near(a[1], b[1], hi)
    ok = E.available() and ends[0] > 0
    return {"es": ok and near(E.eta2p_point(ends[0], d1, d2), E.eta2p_point(ends[1], d1, d2), es), 95: ok and at(.95), 90: ok and at(.90),
            "new": E.eta2p_ci_from_printed(f, d1, d2, .90, lo, hi) if ok else None}


def intervals(doc):
    """Every eta-squared interval printed in a document, with the F and df printed beside it (None when there is not exactly one)."""
    out = []
    for i, t in enumerate(doc.paras):
        t, end = plain(t), 0
        for m in PROSE.finditer(t):
            gap = t[end:m.start()]
            gap = gap[max([x.end() for x in re.finditer(r"[.!?]\s+(?=[A-Z])", gap)] or [0]):]   # an F of the sentence before may be another outcome's
            fs = F_TEST.findall(gap)
            out.append({"para": i, "table": None, "es": m[2], "level": m[3], "lo": m[4], "hi": m[5], "span": [m.start(), m.end()],
                        "level_at": m.start(3) - m.start(), "lo_at": m.start(4) - m.start(), "hi_at": m.start(5) - m.start(), "f": fs[-1] if len(fs) == 1 else None,
                        "credited": credited(t, m.start(), m.end()), "other": bool(OTHER_ETA.search(t[max(end, m.start() - 40):m.start()] + m[1]))})
            end = m.end()
    for k, tb in enumerate(doc.tables):
        for h, row in enumerate(tb["rows"]):
            heads = [(c, ps, plain(x)) for c, ps, x in row if re.search(r"(?:\u03b7|(?<![a-z])eta(?![a-z]))", plain(x), re.I) and not CELL.search(plain(x))
                     and (re.search(r"\bCI\b", x) or len(x) < 60)]
            if not heads:
                continue
            f_cols = [c for c, _, x in row if re.fullmatch(r"F(?:[\s-]*(?:value|statistic|test))?", x.strip(), re.I)]
            spans = " ".join(plain(x) for r in tb["rows"] for _, _, x in r if re.search(r"[A-Za-z]", x) and not RANGE.search(plain(x)))
            told = plain(doc.paras[tb["note"]]) if tb["note"] is not None else ""
            told = "" if re.search(r"(?i)\breplication\b", told) else told   # "same hypotheses as in the original study" under a table of the replication
            about = " ".join([plain(doc.paras[tb["caption"]]) if tb["caption"] is not None else "", told, spans])
            theirs = re.search(r"(?i)\b(?:original|target article)\b", about)
            for col, hps, head in heads:
                below = [(p, plain(doc.paras[p])) for r in tb["rows"][h + 1:] for c, ps, _ in r if c == col for p in ps]
                lost = [p for p, x in below if re.search(r"\d", CELL.sub("", x))]   # a digit nobody accounts for: a form code cannot read, or another statistic
                lv = level_of(head)
                lv_at = place_in(doc, hps, lv[1], lv[0]) if lv else None
                note = plain(doc.paras[tb["note"]]) if tb["note"] is not None else ""
                nl = level_of(note, told=True)
                for r in tb["rows"][h + 1:]:
                    cell = next((x for x in r if x[0] == col), None)
                    if cell is None:
                        continue
                    if any(re.search(r"(?:\u03b7|(?<![a-z])eta(?![a-z]))", plain(x), re.I) and not CELL.search(plain(x)) for _, _, x in r):
                        break   # the next header
                    for p in cell[1]:
                        for m in CELL.finditer(plain(doc.paras[p])):
                            whole = [F_TEST.search(plain(x)) for _, _, x in r]
                            whole = [x.groups() for x in whole if x]
                            df = [re.fullmatch(r"\(?\s*(\d+)\s*,\s*(\d+(?:\.\d+)?)\s*\)?", plain(x)) for c, _, x in r if c not in f_cols]
                            df = [x.groups() for x in df if x]
                            fv = [plain(x).strip() for c, _, x in r if c in f_cols and re.fullmatch(r"[\d,]*\.?\d+", plain(x).strip())]
                            f = whole[0] if len(whole) == 1 else (*df[0], fv[0]) if not whole and len(df) == len(fv) == 1 else None
                            row_label = plain(r[0][2]) if r[0][0] != col else ""
                            out.append({"para": p, "table": k, "es": m[1], "level": (lv or nl)[0] if lv or nl else None, "head_at": lv_at[1] if lv_at else None, "stuck": bool(lv and not lv_at), "note_at": nl[1] if nl else None,
                                        "other": bool(OTHER_ETA.search(head)), "lo": m[2], "hi": m[3],
                                        "span": [m.start(), m.end()], "level_at": None, "lo_at": m.start(2) - m.start(), "hi_at": m.start(3) - m.start(), "f": f,
                                        "at_head": hps[0], "head": lv_at[0] if lv_at else hps[0] if lv else None, "note": tb["note"] if nl else None,
                                        "unread": bool(lost), "credited": bool(re.search(r"(?i)\boriginal\b", head + " " + row_label) or theirs and not re.search(r"(?i)\b(?:replication|present|current|our)\b", head + " " + row_label))})
    return out


def place_in(doc, paras, at, word):
    """(paragraph, offset) of a place in the joined text of a table cell, or None when `word` does not stand there."""
    raw = " ".join(doc.paras[p] for p in paras)
    at += len(raw) - len(raw.lstrip())
    for p in paras:
        if at < len(doc.paras[p]):
            return (p, at) if at >= 0 and doc.paras[p][at:at + len(word)] == word else None
        at -= len(doc.paras[p]) + 1
    return None


def unread_intervals(doc):
    """[where: words] of eta-squared values with an interval that PROSE does not match: no level, `to` between the bounds, no brackets, the interval first."""
    out = []
    for i, t in enumerate(doc.paras):
        if i in doc.table_of:
            continue   # a column that holds an unread form is stopped as a whole
        t = plain(t)
        for a, b in reversed([m.span() for m in PROSE.finditer(t)]):
            t = t[:a] + " " * (b - a) + t[b:]
        for m in re.finditer(rf"{ETA}\s*=\s*{NUMBER}(?P<rest>[^;]{{0,60}})", t, re.I):
            if re.match(rf"[^=]{{0,30}}?(?:\bCI\b|confidence|[\[(])[^=]{{0,25}}?{NUMBER}\s*(?:[,;]|to|-)\s*{NUMBER}", m["rest"], re.I):
                out.append(f"para {i}: {m[0].strip()[:90]}")
    return out


def ours(output, target):
    """Positive proof that a test is this paper's own: its F and both df stand on one line of the analysis output (or its F, named as F, with the
    error df), and the original article does not print that F with that df. Words around it ("original", a citation) only ever add doubt."""
    lines = [plain(x) for t in output for x in t.splitlines() if len(x) < 2000]
    theirs = [(float(d.replace(",", "")), f.replace(",", "")) for t in target for _, d, f in F_TEST.findall(plain(t))]
    named = re.compile(r"([A-Za-z\u0370-\u03ff]\w*)[\s=:<>(]*$")

    def is_anova(i, d1, d2, F, rest):
        """A row of bare numbers is a test only when something says so: its p or its partial eta-squared follows from F and df, or the heading above it has a column F.
        `Age 98 4.52 1` can as well be n, mean and SD."""
        lo, hi = max(float(F) - slack(F), 0), float(F) + slack(F)
        a, b = eta().f_p(hi, d1, d2), eta().f_p(lo, d1, d2)
        for q in rest:
            v, h = float(q.replace(",", "")), slack(q)
            if not 0 <= v < 1 or not re.search(r"\.\d\d|e-", q, re.I):
                continue
            if a is not None and (a - h <= v <= b + h or b <= v <= .001):   # the last: `<.001`, `<2e-16`
                return True
            if eta().eta2p_point(lo, d1, d2) - h <= v <= eta().eta2p_point(hi, d1, d2) + h:
                return True
        for x in reversed(lines[max(0, i - 60):i]):
            n = [q for q in ANY.findall(x) if re.search(r"\d", q) and q not in ("90", "95", "99")]
            if not n and len(re.findall(r"[^\W\d]+", x)) >= 2:   # words and no numbers: the heading
                return bool(re.search(r"(?<![\w'])F(?![\w'])", x) and re.search(r"(?i)(?<![\w'])(?:df\d?|num|den|p|Pr|sig|SS|MS|(?:sum|mean) sq\w*|\u03b7\S*|p?eta\S*|ges)(?![\w'])", x))   # `Sex F M` heads no table of tests
        return False

    def test(f):
        d1, d2, F = float(f[0]), float(str(f[1]).replace(",", "")), f[2].replace(",", "")
        v, h = float(F), slack(F) + 1e-9
        if not (dec(F) or len(F) > 2) or v <= 0:   # `F = 5` fits too many numbers to prove anything
            return False
        if any(d == d2 and abs(float(x) - v) <= max(h, slack(x) + 1e-9) for d, x in theirs):   # the original may print it shorter
            return False
        for i, x in enumerate(lines):
            if any((float(a), float(b.replace(",", ""))) == (d1, d2) and abs(float(c.replace(",", "")) - v) <= h for a, b, c in F_TEST.findall(x)):
                return True
            at = [(m, float(m[0].replace(",", ""))) for m in ANY.finditer(re.sub(r"(?<=\d)-(?=[\d.])", " ", x)) if re.search(r"\d", m[0])]
            if not any(n == d2 for _, n in at):
                continue
            for m, n in at:
                if abs(n - v) > h or n in (d1, d2) and dec(m[0]) == 0:
                    continue
                name = named.search(x[:m.start()])
                name = name[1] if name else None
                told = re.search(r"\bF\s*\(([^()]*)\)[\s=:<>]*$", x[:m.start()])
                if told or name in ("F", "Fvalue", "F_value") or name in ("value", "statistic") and re.search(r"\bF[\s.-]*(?:value|statistic)[\s=:<>(]*$", x[:m.start()]):
                    beside = [float(q) for q in re.findall(r"(?<![\d.])\d+(?:\.\d+)?(?![\d.])", told[1].replace(",", " "))] if told else []
                    beside = beside or [float(q) for q in re.findall(r"\bon\s+(\d+(?:\.\d+)?)\s+and\b|\bdf1\s*[=:]\s*(\d+)", x) for q in q if q]
                    if len(beside) > (1 if told else 0) and beside[0] != d1:   # F(3, 98) is not the test F(1, 98)
                        continue
                    return True
                if name in (None, "num", "den") and any(k == d1 for q, k in at if q is not m) and is_anova(i, d1, d2, F, [q[0] for q, _ in at if q is not m]):   # a printed row: effect, df, F, p
                    return True
                if name and len(name) > 2 and name.lower() not in ("mean", "median", "chisq", "wald") and any(k == d1 for q, k in at if q is not m) and is_anova(i, d1, d2, F, [q[0] for q, _ in at if q is not m]):   # the name of the row
                    return True
        return False
    return test


def judge_intervals(docs, own=lambda f: False):
    """-> one record per table or paragraph: certain (with its changes) or a comment (with the reason)."""
    found = {tag: intervals(d) for tag, d in docs.items()}
    groups = collections.OrderedDict()
    for tag, xs in found.items():
        for x in xs:
            x["text"] = docs[tag].paras[x["para"]][x["span"][0]:x["span"][1]]
            x["doc"], x["calc"] = tag, follows(x["f"][2], x["f"][0], x["f"][1], x["es"], x["lo"], x["hi"]) if x["f"] else None
            groups.setdefault((tag, "T", x["table"], x["head"], x["note"]) if x["table"] is not None else (tag, "p", x["para"]), []).append(x)
    triple = lambda x: (float(x["es"]), float(x["lo"]), float(x["hi"]))

    def settle(x, known):
        c, x["new"], x["why"], x["by"] = x["calc"], None, None, None
        if x["credited"]:
            x["why"] = "reported as the original study's, and a value credited to another work is not rewritten"
        elif x["level"] not in ("90", "95"):
            x["why"] = f"its level ({x['level'] or 'none printed for this statistic'}) is neither 90% nor 95%"
        elif x["level"] == "95" and x.get("stuck"):
            x["why"] = "its level stands in a heading code cannot change, and the bounds never move without it"
        elif x["other"]:
            x["why"] = "it is not partial eta-squared, so it does not follow from F and its degrees of freedom alone"
        elif c is None:
            same = known.get(triple(x), set())
            if len({n for n, *_ in same}) == 1:
                n, t0, p0, f0 = sorted(same, key=str)[0]
                x["new"], x["by"] = n, {"doc": t0, "para": p0, "f": f0}
            else:
                x["why"] = "no single F and df stands beside it"
        elif not own(x["f"]):
            x["why"] = "its F and df are not on one line of the analysis output, so nothing proves it is this paper's own result"
        elif not c["es"]:
            x["why"] = "the printed effect size does not follow from the F and df printed beside it"
        elif c[90] and (x["level"] == "90" or not c[95]):
            x["new"] = (x["lo"], x["hi"])   # the bounds already are the 90% ones
        elif not c[95]:
            x["why"] = "the printed bounds are neither the 95% nor the 90% interval of the F and df printed beside it"
        elif not c["new"]:
            x["why"] = "the printed F is too rounded to fix the 90% bounds"
        else:
            x["new"], x["by"] = c["new"], {"doc": x["doc"], "para": x["para"], "f": x["f"]}

    def judge(key, g, known):
        for x in g:
            settle(x, known)
        fine = [x for x in g if x["level"] == "90" and (x["new"] == (x["lo"], x["hi"]) or x["credited"])]
        rest = [x for x in g if x not in fine]
        if not rest:
            return []
        bad = [x for x in rest if x["new"] is None]
        rec = lambda kind, part, para, where, **k: {"doc": key[0], "kind": kind, "para": para, "where": where, "items": part, "why": next((x["why"] for x in part if x["why"]), None), **k}
        if key[1] == "p" or all(x["level"] == "90" for x in g):   # a label moves only with every other interval of its paragraph; bounds under a 90% label move on their own
            good = [x for x in rest if x["new"] is not None]
            if any(x["level"] == "95" for x in bad):
                for x in good:
                    if x["level"] == "95":
                        x["why"] = "another interval in this paragraph cannot be moved to 90%, and one paragraph keeps one level"
                good, bad = [x for x in good if x["level"] == "90"], [x for x in rest if x["new"] is None or x["level"] == "95"]
            para = key[2] if key[1] == "p" else g[0]["para"]
            return [rec(k, part, para, f"para {para}" if key[1] == "p" else f"table from para {para}") for k, part in (("certain", good), ("comment", bad)) if part]
        tb = docs[key[0]].tables[key[2]]
        if any(x["unread"] for x in g):
            rest[0]["why"], bad = rest[0]["why"] or "another interval in this column is printed in a form code cannot read", rest
        if key[4] is not None and (sum(len(re.findall(r"\[", plain(x))) for row in tb["rows"] for _, ps, x in row if not {p for p in ps} & {y.get("head") for y in g}) > len(g)
                                   or any(re.search(r"\bC\.?I|(?i:\b(?:LL|UL|lower|upper|confidence)\b)", x) for row in tb["rows"] for _, ps, x in row if not set(ps) & {y["at_head"] for y in g})):
            rest[0]["why"], bad = rest[0]["why"] or "the table's note gives one level for other intervals too", rest
        para = key[3] if key[3] is not None else g[0]["para"]
        if bad:   # one column, one level: all of it moves or none of it does
            return [rec("comment", rest, para, f"table at paras {tb['first']}-{tb['last']}")]
        return [rec("certain", g, para, f"table at paras {tb['first']}-{tb['last']}", head=key[3], note=key[4])]
    first = [r for key, g in groups.items() for r in judge(key, g, {})]
    known = collections.defaultdict(set)   # the same three numbers elsewhere: only from a place that is itself certain
    for r in first:
        for x in r["items"] if r["kind"] == "certain" else []:
            if x["by"]:
                known[triple(x)].add((x["new"], x["doc"], x["para"], x["f"]))
    out = [r for key, g in groups.items() for r in judge(key, g, known)]
    for r in out:
        r["items"] = [dict(x) for x in r["items"]]
    return [{"id": f"E-{FIELD[r['doc']]}-{r['para']}{'' if r['kind'] == 'certain' else 'c'}", **r} for r in out]


def interval_edits(rec, doc, name):
    """The tracked changes of one certain record: bounds and level together."""
    rows = []

    def add(para, start, end, new, quote, how):
        find = doc.paras[para][start:end]
        if find != new:
            rows.append({"para": para, "find": find, "at": start, "replace": new, "source": "document", "source_ref": f"{name}:para {para}", "source_quote": find, "derivation": how})
    for x in rec["items"]:
        s, e = x["span"]
        text = doc.paras[x["para"]][s:e]
        out, at = "", 0
        cuts = [(x["lo_at"], len(x["lo"]), x["new"][0]), (x["hi_at"], len(x["hi"]), x["new"][1])]
        if x["level_at"] is not None:
            cuts.append((x["level_at"], 2, "90"))
        from_ = min(a for a, _, _ in cuts)   # the effect size itself is not touched, so its own correction can stand beside this one
        at = from_
        for a, n, new in sorted(cuts):
            out, at = out + text[at:a] + new, a + n
        out = re.sub(r"(?<![\d.])0(?=\.\d)", "", out + text[at:])   # these bounds never pass 1, so no zero before the point
        by = x["by"]
        how = (f"the 90% interval [{x['new'][0]}, {x['new'][1]}] was computed from F({by['f'][0]}, {by['f'][1]}) = {by['f'][2]} "
               f"({FIELD[by['doc']]} para {by['para']}) by inverting the noncentral F distribution (Steiger 2004); at 95% the same calculation gives the printed [{x['lo']}, {x['hi']}]"
               if by else f"the printed bounds [{x['lo']}, {x['hi']}] are the 90% interval of the F and df printed beside them")
        add(x["para"], s + from_, e, out, text[from_:], how)
    for p, at in ((rec.get("head"), rec["items"][0].get("head_at")), (rec.get("note"), rec["items"][0].get("note_at"))):
        if p is None or at is None:
            continue
        t = doc.paras[p]
        if t[at:at + 2] == "95":   # the very level that was read for these intervals, never the first one that stands there
            tail = re.match(r"(?:\.0+)?\s*%(?:\s*(?:CI|confidence intervals?|confidence))?", t[at + 2:])
            add(p, at, at + 2 + tail.end(), "90" + tail[0], t, "every interval in this column moves to 90% in this copy, so its label moves with them")
    return rows


# ---------------------------------------------------------------- make
def documents(out):
    s = R.state(out)
    pk = os.path.join(s["root"], "package")
    if "files" not in s:
        raise R.Refused("this read set was prepared by an older version: prepare again")
    seen, first = set(), []
    for f in s["files"]:
        if f["role"] in FIELD and f["role"] not in seen:
            seen.add(f["role"])
            first.append(f)
    return pk, first


def extra(out):
    """A second supplementary: places are numbered per role, so only the first file of a role can be listed."""
    seen, more = set(), []
    for f in R.state(out)["files"]:
        if f["role"] in FIELD:
            if f["role"] in seen:
                more.append(f)
            seen.add(f["role"])
    return more


def para_texts(pk, f):
    """[(paragraph number, text)] from the package text; a plain file without locators counts lines."""
    t = open(os.path.join(pk, f["text"]), encoding="utf-8", errors="replace").read()
    if not re.search(r"(?m)^\[para \d+\]", t):
        return list(enumerate(t.splitlines(), 1))
    return [(int(n), x) for n, x in re.findall(r"(?ms)^\[para (\d+)\] (.*?)(?=^\[para \d+\] |\Z)", t)]


def readable(path, checker):
    """What a checker wrote, or why it is no answer: half a file must not stand for a check that ran."""
    try:
        d = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, f"it wrote no readable result ({type(e).__name__})"
    need = ("check", "severity", "para", "find", "what", "why", "evidence")
    if not isinstance(d, dict) or not isinstance(d.get("findings"), list) or not all(isinstance(x, dict) and all(k in x for k in need) for x in d["findings"]):
        return None, "its result has no complete list of findings"
    lack = [k for k in (("tool", "did", "undecided") if checker in CONNECTED.values() else ("candidates", "limits", *(["links"] if checker == "links" else []))) if k not in d]
    return (None, f"its result lacks {', '.join(lack)}") if lack else (d, None)


def run_checkers(out, pk, files, fetch, seconds=900):
    """The checkers, and the connected tools the user did not switch off, on every .docx. One that fails is an item somebody has to answer for, never a silence."""
    d = os.path.join(out, "checks")
    os.makedirs(d, exist_ok=True)
    tools, docx, jobs = R.ENGINE, [f for f in files if f.get("docx")], []
    for f in docx:
        for c in (*CHECKERS, *(v for k, v in CONNECTED.items() if k not in R.config.get("skip"))):
            stem = os.path.join(d, f"{f['role']}-{f['name']}.{c}")
            for e in (".json", ".yaml"):
                if os.path.isfile(stem + e):
                    os.remove(stem + e)   # an earlier run's answer must never stand in for this one's
            cmd = [sys.executable, os.path.join(tools, c + ".py"), "--doc", os.path.join(pk, f["docx"]), "--json", stem + ".json", "--emit-edits", stem + ".yaml"]
            if c == "coherence":
                cmd += [x for g in docx if g is not f for x in ("--companion", os.path.join(pk, g["docx"]))]
            if c == "links" and fetch and "links" not in R.config.get("skip"):
                cmd.append("--resolve")
            if c == CONNECTED["referencecheck"] and not fetch:
                cmd.append("--offline")   # says itself that it did not run
            jobs.append((f, c, stem, cmd))
    env = {**R.no_keys(os.environ), "PYTHONIOENCODING": "utf-8"}

    def one(job):
        f, c, stem, cmd = job
        late = False
        with open(stem + ".log", "w", encoding="utf-8") as log:
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env, **R.OWN_GROUP)
            try:
                p.wait(seconds)
            except subprocess.TimeoutExpired:
                late = True
                R.end(p.pid)   # with the R or Node it started
                p.wait(30)
        said = " ".join(open(stem + ".log", encoding="utf-8", errors="replace").read().split())[-200:]
        data, why = readable(stem + ".json", c)
        if late:
            why = f"it did not finish within {seconds} seconds"
        elif p.returncode:
            why = f"exit {p.returncode}: {said}" if said else f"exit {p.returncode}"
        return {"doc": f["role"], "name": f["name"], "checker": c, "ran": not why, "stem": stem, "why": why}
    with concurrent.futures.ThreadPoolExecutor(max(2, min(6, (os.cpu_count() or 4) // 2))) as ex:   # the connected tools start programs of their own
        return list(ex.map(one, jobs))


def shown_twice(b):
    """Is this the copy for old programs of a picture that also stands here in the new form?"""
    old = next((a for a in b.iterancestors() if a.tag.endswith("}Fallback")), None)
    return old is not None and any(x.tag == A + "blip" for c in old.getparent() if c is not old for x in c.iter())


def unseen(pk, f):
    """What a reader sees as a figure and no picture file holds: Word charts and SmartArt. They cannot be saved as an image here, so they are named."""
    out = []
    for i, p in enumerate(Doc(os.path.join(pk, f["docx"])).els):
        for x in p.iter():
            tag = str(x.tag)
            if tag.endswith(("/chart}chart", "/chartex}chart", "/diagram}relIds")) and not any(a.tag.endswith("}Fallback") for a in x.iterancestors()):
                out.append({"id": f"X-{FIELD[f['role']]}-chart-{i}" + (f"-{len(out)}" if any(o["id"].endswith(f"-chart-{i}") for o in out) else ""), "doc": f["role"],
                            "why": f"the {'SmartArt drawing' if tag.endswith('relIds') else 'Word chart'} in para {i} is not a picture and could not be saved as one: open it in Word, or export the document to PDF"})
    return out


def pictures(out, pk, f):
    path = os.path.join(pk, f["docx"])
    doc, items = Doc(path), []
    with R.docxtext().open_docx(path) as z:
        x = z.read("word/_rels/document.xml.rels").decode("utf-8") if "word/_rels/document.xml.rels" in z.namelist() else ""
        rels = {re.search(r'\bId="([^"]+)"', r)[1]: re.search(r'\bTarget="([^"]+)"', r)[1] for r in re.findall(r"<Relationship\s[^>]*>", x)}
        for i, p in enumerate(doc.els):
            for b in p.iter(A + "blip", V + "imagedata"):   # today's pictures and those of old Word files
                if shown_twice(b) or any(a.tag == W + "object" and any(str(o.get("ProgID")).startswith("Equation") for o in a.iter()) for a in b.iterancestors()):
                    continue   # shown once already, or a formula
                t = rels.get(b.get(REL + "embed") or b.get(REL + "id") or "", "")
                full = "word/" + t if not t.startswith("/") else t[1:]
                if full not in z.namelist():
                    continue
                os.makedirs(os.path.join(out, "figures"), exist_ok=True)
                n = f"G-{FIELD[f['role']]}-{i}" + (f"-{sum(x['para'] == i for x in items) + 1}" if any(x["para"] == i for x in items) else "")
                dst = os.path.join(out, "figures", n + os.path.splitext(full)[1])
                open(dst, "wb").write(z.read(full))
                cap = next((doc.paras[j].strip() for j in (*range(i, i + 4), *range(i - 1, i - 4, -1)) if 0 <= j < len(doc.paras) and re.match(r"(?i)\s*(?:figure|fig\.)\s", doc.paras[j])), "")
                items.append({"id": n, "doc": f["role"], "para": i, "file": dst.replace("\\", "/"), "caption": cap[:160]})
    return items


def sheets(out, items):
    """Six pictures to a page, each under its id: 94 assumption plots are 16 pages to open, not 94. Needs Pillow; without it, no sheets."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return
    w, h, bar = 900, 620, 34
    font = ImageFont.load_default(24)
    done = []
    for x in items:
        try:
            im = Image.open(x["file"])
            im.load()
        except Exception:   # .emf and the like: opened on its own, or blocked
            continue
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB")
        im.thumbnail((w, h))
        done.append((x, im))
    for n in range(0, len(done), 6):
        part = done[n:n + 6]
        if len(done) < 7:
            break
        page = Image.new("RGB", (2 * w, (len(part) + 1) // 2 * (h + bar)), "white")
        draw = ImageDraw.Draw(page)
        for k, (x, im) in enumerate(part):
            at = (k % 2 * w, k // 2 * (h + bar))
            draw.text((at[0] + 6, at[1] + 2), f"{x['id']}  {x['caption'][:40]}", fill="red", font=font)
            page.paste(im, (at[0], at[1] + bar))
            x["sheet"] = f"sheet-{n // 6 + 1}"
        page.save(os.path.join(out, "figures", f"sheet-{n // 6 + 1}.png"))


def other_statistic(t):
    """Do these words print a statistic that is not eta-squared, such as `R2 = .30, 95% CI`?"""
    return bool(re.search(r"[^\W\d_][^=;,(]{0,20}=", plain(t))) and not re.search(ETA, plain(t), re.I)


def make(a):
    pk, files = documents(a.out)
    s = R.state(a.out)
    texts = lambda roles: [open(os.path.join(pk, f["text"]), encoding="utf-8", errors="replace").read() for f in s["files"] if f["role"] in roles and
                           os.path.splitext(f["source"])[1].lower() in PRINTED]
    code = [f["source"] for f in s["files"] if f["role"] == "analysis" and os.path.splitext(f["source"])[1].lower() not in PRINTED]
    output, target, prereg = Pile(texts(("analysis",))), Pile(texts(("target",))), Pile(texts(("prereg",)))
    checks = run_checkers(a.out, pk, files, not a.no_fetch)
    docs = {f["role"]: Doc(os.path.join(pk, f["docx"])) for f in files if f.get("docx")}
    def limit(tag, name, text, more=()):
        n = sum(x["doc"] == tag and x["by"] == name for x in items["limits"]) + 1
        items["limits"].append({"id": f"L-{FIELD[tag]}-{name}-{n}", "doc": tag, "by": name, "why": " ".join(str(text).split()), **({"list": list(more)} if more else {})})
    items = {"numbers": [], "checks": [], "figures": [], "links": [], "intervals": [], "output": bool(output.v), "not_looked_in": code,
             "connected": [], "limits": [], "looked_at": [], "skipped": sorted(R.config.get("skip")),
             "not_run": [{"id": f"X-{FIELD[f['role']]}-{f['name']}", "doc": f["role"], "why": f"a second {FIELD[f['role']]} file: it is not in this list; combine the files and prepare again, or run it on its own"} for f in extra(a.out)]
             + [{"id": f"X-{FIELD[f['role']]}-checkers", "doc": f["role"], "why": "not a Word file: the checkers, the interval rule and the figure list read .docx only"} for f in files if not f.get("docx")]}
    for f in files:
        doc, groups = docs.get(f["role"]), collections.OrderedDict()
        for i, t in para_texts(pk, f):
            v = values(t)
            if v:
                k = doc.table_of.get(i) if doc else None
                groups.setdefault(f"T{k + 1}" if k is not None else f"p{i}", []).append((i, t, v))
        for key, g in groups.items():
            pct = any("%" in re.sub(r"9\d(?:\.\d+)?\s*%", "", t) for _, t, _ in g)   # 5.27 is .0527 in the output only where percentages are printed
            nums = [(i, x, "output" if output.has(x, pct) else "original" if target.has(x, pct) else "prereg" if prereg.has(x, pct) else "none") for i, _, v in g for x in v]
            cap = doc.tables[int(key[1:]) - 1]["caption"] if key[0] == "T" else None
            items["numbers"].append({"id": f"N-{FIELD[f['role']]}-{key}", "doc": f["role"], "where": f"paras {g[0][0]}-{g[-1][0]}" if len(g) > 1 else f"para {g[0][0]}",
                                     "label": (doc.paras[cap].strip()[:120] if cap is not None else g[0][1].strip()[:120]), "count": len(nums),
                                     **{k: sum(x[2] == k for x in nums) for k in ("output", "original", "prereg")}, "open": [f"{x} (para {i})" for i, x, k in nums if k == "none"]})
    names = {f["role"]: os.path.basename(f["docx"]) for f in files if f.get("docx")}
    for rec in judge_intervals(docs, ours(texts(("analysis",)), texts(("target",)))):
        rec["edits"] = interval_edits(rec, docs[rec["doc"]], names[rec["doc"]]) if rec["kind"] == "certain" else []
        items["intervals"].append(rec)
    for tag, doc in docs.items():
        lost = unread_intervals(doc)
        if lost:
            limit(tag, "intervals", f"{len(lost)} eta-squared interval(s) stand in a form code cannot read, so nobody compared them with F and df", lost)

    def loose(tag, p):   # a level the older checker would move although the table still prints an interval nobody recomputed
        doc = docs[tag]
        k = next((i for i, t in enumerate(doc.tables) if t["first"] <= p <= t["last"] or t["note"] == p), None)
        return k is None or any(re.search(r"\[[^\]]*[,;][^\]]*\]", plain(x)) for row in doc.tables[k]["rows"] for _, _, x in row)
    def covered(tag, p, e):
        i, at = R.docxtext().resolve(docs[tag].paras, e["find"], e["occurrence"])
        return any(r["doc"] == tag and y["para"] == p and y["at"] < at + len(e["find"]) and at < y["at"] + len(y["find"]) for r in items["intervals"] for y in r["edits"])
    ruled = {(r["doc"], p) for r in items["intervals"] for x in r["items"] for p in (x["para"], x.get("head"), x.get("note"))}
    for c in checks:
        if not c["ran"]:
            items["not_run"].append({"id": f"X-{FIELD[c['doc']]}-{c['checker']}", "doc": c["doc"], "why": c["why"]})
            continue
        d = json.load(open(c["stem"] + ".json", encoding="utf-8"))   # run_checkers looked at its form
        for x in d.get("limits") or []:   # what a program itself says it could not establish
            if c["doc"] == "supp" and re.match(r"COH-ABSTRACT-01 DID NOT RUN", str(x)):
                continue   # a supplementary has no abstract
            limit(c["doc"], c["checker"], x)
        if d.get("candidates") is not None:
            items["looked_at"].append({"doc": c["doc"], "checker": c["checker"], "candidates": {k: d["candidates"].get(k, 0) for k in dict.fromkeys([*(d.get("checks") or []), *d["candidates"]])}})
        if c["checker"] == "links":
            items["links"] += [{"doc": c["doc"], "url": x["url"], "paras": x["paragraphs"], "verdict": link_state(x["verdict"], x["url"])} for x in d.get("links") or []]
            shut = [f"{x['url']} (para {', '.join(map(str, x['paras']))})" for x in items["links"] if x["doc"] == c["doc"] and x["verdict"].startswith("closed")]
            if shut:
                limit(c["doc"], "links", f"{len(shut)} address(es) refuse programs, so nobody knows yet whether they work: open them in a browser", shut)
        if c["checker"] in CONNECTED.values():
            items["connected"].append({"doc": c["doc"], "tool": d["tool"], "findings": len(d["findings"]), "undecided": d["undecided"], "did": d["did"]})
            if d["undecided"]:
                limit(c["doc"], d["tool"], f"{d['tool']} could not decide {len(d['undecided'])}", d["undecided"])
        rows = (yaml.safe_load(open(c["stem"] + ".yaml", encoding="utf-8")) if os.path.isfile(c["stem"] + ".yaml") else None) or []
        rows = rows.get("edits") or [] if isinstance(rows, dict) else rows
        choices = collections.defaultdict(list)   # one question with several answers is one item, not several
        for x in d["findings"]:
            if x.get("choice"):
                choices[x["choice"]].append(x)
        for n, x in enumerate(d["findings"], 1):
            same = choices.get(x.get("choice")) or [x]
            if x is not same[0]:
                continue
            if len(same) > 1:
                x = next((y for y in same if y.get("text") and str(y["text"]) in y["what"]), x)   # the place it is about, not where one of the answers would write
                x = {**x, "replace": None, "what": x["what"] + ". Which one is it: " + "; or ".join(str(y.get("option")) for y in same)}
            if x["check"] == "COH-CILEVEL-01" and (c["doc"], x["para"]) in ruled and not other_statistic(x["find"]):
                continue   # decided by the interval rule below, on stricter grounds
            # the same words can stand in several tables: the ready change is the one that lands in this finding's paragraph
            e = next((r for r in rows if r.get("find") == x["find"] and r["id"].startswith(x["check"]) and r.get("occurrence") and
                      (R.docxtext().resolve(docs[c["doc"]].paras, r["find"], r["occurrence"]) or (None,))[0] == x["para"]), None)
            if e:
                rows.remove(e)
            if e and x["check"].startswith(MADE_BY_CODE) and covered(c["doc"], x["para"], e):
                continue   # the interval's own change already prints these characters right
            if e and x["check"] == "COH-CILEVEL-01" and re.search(r"\u03b7|\beta|CI", x["find"]) and loose(c["doc"], x["para"]):
                e = None
            items["checks"].append({"id": f"C-{FIELD[c['doc']]}-{c['checker'][:3]}{n:03d}", "doc": c["doc"], "check": x["check"], "severity": x["severity"], "para": x["para"],
                                    "find": x["find"], "replace": x.get("replace"), "what": x["what"], "why": x["why"], "evidence": x["evidence"],
                                    "edit": e if e and (e.get("replace") is not None or e.get("format")) and not e.get("choice") else None})
    for f in files:
        if f.get("docx"):
            items["figures"] += pictures(a.out, pk, f)
            items["not_run"] += unseen(pk, f)
    sheets(a.out, items["figures"])
    R.dump(items, os.path.join(a.out, "items.yaml"))
    show(a.out, items)
    return 0


def pool_near(out, item):
    """Pooled findings that name the item's paragraph and quote its text."""
    p = os.path.join(out, "reads.yaml")
    if not os.path.isfile(p) or item.get("para") is None:
        return []
    return [x["id"] for x in R.load(p)["pool"] if item["para"] in R.paras_of(x["where"]) and R.flat(item["find"]) in R.flat(str(x["quote"]) + " " + str(x["fix"]))]


def show(out, items):
    print("NUMBERS (a value is 'in the output' when it occurs anywhere in it; its label was not compared)" + ("" if items["output"] else " - NO ANALYSIS OUTPUT TO LOOK IN"))
    for d in FIELD:
        g = [x for x in items["numbers"] if x["doc"] == d]
        if g:
            print(f"  {FIELD[d]}: {sum(x['count'] for x in g)} with a decimal point; {sum(x['output'] for x in g)} in the output, {sum(x['original'] for x in g)} only in the original, "
                  f"{sum(x['prereg'] for x in g)} only in the pre-registration, {sum(len(x['open']) for x in g)} NOWHERE, in {sum(bool(x['open']) for x in g)} places")
    for x in items["numbers"]:
        if x["open"]:
            print(f"  {x['id']}: {', '.join(x['open'])}   [{x['label'][:60]}]")
    print("INTERVALS (eta-squared takes 90%)")
    for r in items["intervals"]:
        print(f"  {r['id']}: " + (f"{len(r['edits'])} changes, made by code" if r["kind"] == "certain" else f"comment only: {r['why']}"))
    print("CHECKER PROPOSALS, by rule")
    for k in sorted({x["check"] for x in items["checks"]}):
        g = [x for x in items["checks"] if x["check"] == k]
        print(f"  {k}: {len(g)}, {sum(bool(x['edit']) for x in g)} with a ready change - {g[0]['what'][:90]}" + (" (`accept` sets them italic as a tracked formatting change)" if k.startswith("NOT-ITALIC") else ""))
        for x in g if not k.startswith("NOT-") else []:
            near = pool_near(out, x)
            print(f"     {x['id']} para {x['para']}: {x['find'][:60]!r} -> {str(x['replace'])[:60] if x['edit'] else 'no change proposed'}" + (f"   see {', '.join(near)}" if near else ""))
    print(f"FIGURES: {', '.join(x['id'] for x in items['figures']) or 'none'} (saved in {os.path.join(out, 'figures')})" +
          (f"\n  on {len({x.get('sheet') for x in items['figures']} - {None})} sheets of six, sheet-1.png and on: open every sheet, and a picture on its own where a sheet is too small to read" if any(x.get("sheet") for x in items["figures"]) else ""))
    v = collections.Counter(x["verdict"] for x in items["links"])
    print("LINKS: " + (", ".join(f"{n} {k}" for k, n in v.items()) or "none"))
    for x in items.get("connected") or []:
        print(f"{x['tool'].upper()}, {FIELD[x['doc']]}: {x['did']}; {x['findings']} findings above" + (f"; it could not decide {len(x['undecided'])}, listed below" if x["undecided"] else ""))
    if items.get("limits"):
        print("NOT SETTLED BY THE PROGRAMS: look yourself, or say that it stays unchecked")
    for x in items.get("limits") or []:
        print(f"  {x['id']}: {x['why'][:400]}")
        for u in (x.get("list") or [])[:15]:
            print(f"     {u[:150]}")
        if len(x.get("list") or []) > 15:
            print(f"     and {len(x['list']) - 15} more in items.yaml")
    for x in items["not_run"]:
        print(f"DID NOT RUN: {x['id']}: {x['why'][:160]}")
    print("Answer in items-decisions.yaml, then: item_list.py status")


# ---------------------------------------------------------------- the answers
def as_items(x):
    return [str(i) for i in (x if isinstance(x, (list, tuple)) else [x] if x else [])]


def reason(x):
    """An answer in words. `true`, a number or a dash says nothing about why."""
    return x.strip() if isinstance(x, str) and len(re.findall(r"[^\W\d_]", x)) >= 3 and x.strip().lower() not in ("true", "yes", "none", "null", "n/a") else ""


def source_line(out, texts, who, f, quote, need, errs, sign=""):
    """The quote is on one line of an analysis, original, pre-registration or computed file and holds every value it is given for."""
    f = str(f or "").replace("\\", "/")
    hit = [t for n, t in texts.items() if (n == f or n.endswith("/" + f)) and not n.startswith("01-manuscript/")] if f else []
    base = os.path.realpath(os.path.join(out, "..", "computed"))
    own = os.path.realpath(os.path.join(base, re.sub(r"^computed/", "", f))) if f else ""
    if not hit and own.startswith(base + os.sep) and os.path.isfile(own) and not own.lower().endswith((".yaml", ".yml", ".md", ".json", ".py")):
        hit = [open(own, encoding="utf-8", errors="replace").read()]
    q = R.flat(str(quote or ""))
    if not hit or not q or not any(R.docxtext().quote_at(R.flat(line), q) >= 0 for t in hit for line in t.splitlines()):   # `.30` is no quote of `-.30`
        errs.append(f"{who}: the quote is not on one line of {f or '(no file named)'} (an analysis, original, pre-registration or computed file; never the manuscript)")
        return False
    pile = Pile([str(quote)])
    lost = [v for v in need if not pile.has(v)]
    if lost:
        errs.append(f"{who}: the quoted line does not hold {', '.join(lost)}")
    turned = [v for v in need if v not in lost and not pile.prints(v, percent=True)] if not sign else []
    if turned:
        errs.append(f"{who}: the quoted line prints {', '.join(turned)} with the other sign. If the paper may print it like that (the groups were subtracted the other way round), say so: `sign: why`; otherwise it is a finding")
    return not lost and not turned


def unproven(fix, quote, proof, every):
    """The numbers a correction brings in that no source shows: (nowhere, only with the other sign, only elsewhere in the manuscript).
    Looked at are all numbers with a decimal point or an exponent, and whole numbers in the form `old -> new`, after `=`, `<` or `>`, or as df; a whole number that stands
    elsewhere in the manuscript is accepted (a year in the reference list, a table that was counted)."""
    said, nowhere, turned, inside = plain(quote), [], [], []
    clean = re.sub(r"(?i)\b(?:https?://|doi:?\s*|www\.)\S+|\b10\.\d{4,}/\S+|\b\d+\.\d+\.\d+\S*", " ", plain(fix))
    clean = re.sub(r"(?<=\d)-(?=[\d.])", " ", clean)
    had = {(m[0].replace(",", "")) for m in ANY.finditer(re.sub(r"(?<=\d)-(?=[\d.])", " ", said))}
    for m in ANY.finditer(clean):
        v = m[0].replace(",", "")
        if not re.search(r"\d", v) or not re.search(r"[.e]", v, re.I) or v in had:
            continue
        pct = bool(re.match(r"\s*%", clean[m.end():]))
        if proof.prints(v, pct):
            continue
        if re.search(r"(?i)\bp\s*<\s*$", clean[:m.start()]) and float(v) in (.05, .01, .005, .001, .0001) and any(x < float(v) for x in proof.v):
            continue   # `p < .001` where the output prints the exact p
        (turned if proof.has(v, pct) else inside if every.has(v, pct) else nowhere).append(v)
    for new in re.findall(r"(?:->|\u2192)([^\n;]*)", re.sub(r"(?i)\b9[059]\s*%\s*-?\s*(?=C\.?I|confidence|interval)", " ", plain(fix))):   # the level of an interval is a choice, not a result
        nowhere += [v for v in sorted(R.nums(new) - R.nums(said) - R.nums(re.split(r"->|\u2192", fix)[0])) if re.fullmatch(r"-?\d+", v) and not every.has(v, False)]
    for m in re.finditer(r"[=<>\u2264\u2265]\s*(-?\d[\d,]*)(?![\d.]*\d)(?!\s*%)|\b[Ft]\s*\((\s*\d+(?:\s*,\s*\d+)?)\s*\)", re.sub(r"[^;\n]*(?:->|\u2192)", " ", clean)):   # `N = 123` and `F(1, 98)` in words of any form
        whole = [m[1].replace(",", "").rstrip(",")] if m[1] else re.findall(r"\d+", m[2])
        nowhere += [v for v in whole if v not in had and not every.has(v, False)]
    return tuple(list(dict.fromkeys(x)) for x in (nowhere, turned, inside))


def original_prints(texts):
    """-> does the original article print this very interval, as a 95% one?"""
    pair = re.compile(rf"95\s*%[^\[(%]{{0,40}}[\[(]?[^\[(%]{{0,12}}[\[(]\s*({NUMBER})\s*(?:[,;]|to|-)\s*({NUMBER})\s*[\])]")
    theirs = {(float(a), float(b)) for n, t in texts.items() if n.startswith("04-") for a, b in pair.findall(" ".join(plain(t).split()))}
    return lambda t: any((float(a), float(b)) in theirs for a, b in pair.findall(plain(t)))


def raw_texts(out):
    pk = os.path.join(R.state(out)["root"], "package")
    out_ = {}
    for d, _, fs in os.walk(pk):
        for f in fs:
            if os.path.splitext(f)[1].lower() not in (".docx", ".pdf"):
                p = os.path.join(d, f)
                out_[os.path.relpath(p, pk).replace("\\", "/")] = open(p, encoding="utf-8", errors="replace").read()
    return out_


def plan(out, D, pool, rd):
    """items.yaml + items-decisions.yaml -> (errors, findings made by code, coverage lines). D is open_read's checked plan."""
    p = os.path.join(out, "items.yaml")
    if not os.path.isfile(p):
        return ["there is no item list: run item_list.py make"], [], [], False
    items = R.load(p)
    dp = os.path.join(out, "items-decisions.yaml")
    dec = (R.load(dp) if os.path.isfile(dp) else None) or {}
    texts, errs, rows, short = raw_texts(out), [], [], False
    bad = set(dec) - {"numbers", "checks", "figures", "intervals", "not_run", "limits"}
    if bad:
        errs.append(f"items-decisions.yaml: unknown key(s) {sorted(bad)}")
    added = {f"A{n}": x for n, x in enumerate(D["added"], 1) if isinstance(x, dict)}

    def handled(who, ref, need=(), para=None, label=None, doc=None, about=""):
        """`finding:` names a finding that ships and that speaks of this item."""
        ref = str(ref)
        top = D["absorbed"].get(ref, ref)
        if ref not in pool and ref not in added:
            errs.append(f"{who}: there is no finding {ref}")
        elif top in D["refuted"]:
            errs.append(f"{who}: {ref} was refuted, so it handles nothing")
        else:
            x = added.get(ref) or {**D["row"][ref], "top": D["row"][top]}
            t = " ".join(str(v) for y in (x, x.get("top") or {}) for k, v in y.items() if k in R.FIELDS)
            pile = Pile([" ".join(str(y.get(k) or "") for y in (x, x.get("top") or {}) for k in ("claim", "fix"))])   # quoting a number is not dealing with it
            lost = [v for v in need if not pile.prints(v, percent=True)]
            if lost:
                errs.append(f"{who}: {ref} does not mention {', '.join(lost)}")
            if para is not None and para not in R.paras_of(t) | {q for y in (x, x.get("top") or {}) for q in R.paras_of(y.get("where"))}:
                errs.append(f"{who}: {ref} does not name para {para}")
            if doc and not {str(y.get("doc")) for y in (x, x.get("top") or {})} & {FIELD[doc], "both"}:
                errs.append(f"{who}: {ref} is about the other document")
            if label and not re.search(label, t):
                errs.append(f"{who}: {ref} does not speak of this figure: it has to name {about}")
            return top in D["unsettled"] or bool(x.get("unsettled"))

    # numbers
    N, tally = {x["id"]: x for x in items["numbers"]}, collections.defaultdict(collections.Counter)
    left = {i: [v.split(" ")[0] for v in x["open"]] for i, x in N.items() if x["open"]}
    for n, g in enumerate(dec.get("numbers") or [], 1):
        ids = as_items(g.get("items")) if isinstance(g, dict) else []
        who = f"numbers entry {n}"
        if not ids or any(i not in N for i in ids):
            errs.append(f"{who}: unknown item(s) {[i for i in ids if i not in N] or 'none named'}")
            continue
        how = [k for k in ("source_file", "finding", "not_applicable", "blocked") if g.get(k)]
        if len(how) != 1:
            errs.append(f"{who} ({ids[0]}): give exactly one of source_file + quote, finding, not_applicable, blocked")
            continue
        if how[0] in ("not_applicable", "blocked") and not reason(g[how[0]]):
            errs.append(f"{who} ({ids[0]}): {how[0]} needs the reason in words")
            continue
        for i in ids:
            vals = [v for v in left.get(i, []) if g.get("values") in (None, "all") or v in as_items(g["values"])]
            missing = [v for v in as_items(g.get("values")) if v != "all" and v not in left.get(i, [])]
            if missing:
                errs.append(f"{i}: {', '.join(missing)} is not among its open numbers")
            if how[0] == "source_file" and not source_line(out, texts, i, g["source_file"], g.get("quote"), vals, errs, reason(g.get("sign"))):
                continue
            open_ = how[0] == "finding" and handled(i, g["finding"], vals, doc=N[i]["doc"])
            tally[N[i]["doc"]]["asked" if open_ else how[0]] += len(vals)
            for v in vals:
                left[i].remove(v)
    for i, v in left.items():
        if v:
            errs.append(f"{i}: nobody decided on {', '.join(v)}: give its source line, the finding that corrects it, or say why it was not checked")
    # checker proposals
    C, ch, seen = {x["id"]: x for x in items["checks"]}, dec.get("checks") or {}, {}
    known = set(C) | {x["check"] for x in C.values()}
    errs += [f"checks: {k} is neither a rule nor a proposal" for k in ch if k not in known]
    for i, x in C.items():
        d = ch.get(i, ch.get(x["check"]))
        how = d if isinstance(d, str) else next((k for k in ("finding", "reject", "comment") if isinstance(d, dict) and d.get(k)), None)
        if how == "accept" and not x["edit"]:
            errs.append(f"{i}: it proposes no change, so it cannot be accepted: name the finding that handles it, reject it with the reason, or write the comment")
        elif how == "finding":
            handled(i, d["finding"], para=x["para"])
        elif how in ("reject", "comment") and not reason(d[how]):
            errs.append(f"{i}: {how} needs " + ("the reason in words" if how == "reject" else "the words of the comment"))
            continue
        elif how not in ("accept", "reject", "comment"):
            errs.append(f"{i} ({x['check']}, para {x['para']}): nobody decided: accept, {{finding: ...}}, {{reject: why}} or {{comment: text}}")
            continue
        seen[i] = how
        if how in ("accept", "comment"):
            rows.append({"doc": x["doc"], "group": x["check"] if how == "accept" else i, "severity": x["severity"] if x["severity"] in R.SEV else "should", "class": "apa" if x["check"].startswith("NOT-") else "cross-section",
                         "claim": x["what"], "why": x["why"], "evidence": x["evidence"], "para": x["para"], "quote": x["find"],
                         "fix": str(d["comment"]) if how == "comment" else f"{x['find']} -> {x['replace']}" if x["replace"] is not None else x["what"],
                         "edit": x["edit"] if how == "accept" else {"find": x["find"], "para": x["para"]}, "source": f"check {x['check']}", "unsettled": str(d["comment"]) if how == "comment" else None,
                         "words": not x["check"].startswith(MADE_BY_CODE)})
    # eta-squared intervals
    I, iv = {x["id"]: x for x in items["intervals"]}, dec.get("intervals") or {}
    errs += [f"intervals: there is no {k}" for k in iv if k not in I]
    about = re.compile(r"9[05]\s*%")
    for i, r in I.items():
        d = iv.get(i) or {}
        if set(d) - {"finding"}:
            errs.append(f"{i}: the interval rule is fixed and is not set aside; the only choice is {{finding: the pooled finding it belongs to}}")
        link = str(d.get("finding") or "")
        if link:
            handled(i, link, para=None)
            if D["absorbed"].get(link, link) in D["unsettled"] and r["kind"] == "certain":
                errs.append(f"{i}: {link} is listed as unsettled, but this is settled: the calculation reproduces the printed values, and the 90% interval is the rule. Take it out of unsettled, or put only its other points there")
        paras = {p for x in r["items"] for p in (x["para"], x.get("head"), x.get("note")) if p is not None}
        for j, x in D["row"].items() if r["kind"] == "certain" else ():
            top = D["absorbed"].get(j, j)
            if j not in D["refuted"] and top not in D["refuted"] and top != D["absorbed"].get(link, link) and paras & R.paras_of(x["where"]) and FIELD[r["doc"]] in (x["doc"], "supplementary" if x["doc"] == "both" else x["doc"], "main" if x["doc"] == "both" else x["doc"]) \
                    and about.search(x["fix"] + x["claim"]) and re.search(r"\u03b7|\beta\b|partial eta", x["fix"] + x["claim"] + x["quote"], re.I) and not link:
                errs.append(f"{i}: {j} is about the same intervals: write `intervals: {{{i}: {{finding: {top}}}}}`, and let its own edits leave them alone")
                break
        if r["kind"] == "comment":
            continue   # one comment per document, below
        gone = [f"{x['es']} [{x['lo']}, {x['hi']}]" for x in r["items"]]
        now = [f"{x['es']} [{x['new'][0]}, {x['new'][1]}]" if x["new"] else "?" for x in r["items"]]
        rows.append({"doc": r["doc"], "group": i, "severity": "must", "class": "number", "link": D["absorbed"].get(link, link) or None, "words": False, "source": "interval rule",
                     "claim": RULE + "these are 95% intervals", "why": "", "evidence": "; ".join(dict.fromkeys(e["derivation"] for e in r["edits"])),
                     "para": r["para"], "quote": gone[0], "fix": "90% intervals: " + "; ".join(f"{g} -> {n}" for g, n in zip(gone, now) if n != "?"), "edits": r["edits"], "unsettled": None})
    for tag in FIELD:
        rest = [r for r in items["intervals"] if r["doc"] == tag and r["kind"] == "comment"]
        if rest:
            told = [f"para {x['para']}: {x['es']} [{x['lo']}, {x['hi']}] ({x['why'] or 'its table keeps one level'}" +
                    (f"; its F({x['f'][0]}, {x['f'][1]}) = {x['f'][2]} gives a 90% interval of [{x['calc']['new'][0]}, {x['calc']['new'][1]}]" if x["calc"] and x["calc"]["es"] and x["calc"]["new"] else "") + ")"
                    for r in rest for x in r["items"]]
            at = rest[0]["items"][0]
            rows.append({"doc": tag, "group": "intervals left alone", "severity": "should", "class": "number", "link": None, "words": False, "source": "interval rule",
                         "claim": RULE + "code left these alone because it could not reproduce them safely", "why": "", "evidence": "; ".join(told), "para": at["para"], "quote": at["text"],
                         "fix": "the 90% interval, where these are this paper's own calculations: " + "; ".join(told)[:1200], "edit": {"find": at["text"], "at": at["span"][0], "para": at["para"]}, "unsettled": rest[0]["why"] or "not reproduced"})
    # no fix may turn a 90% eta-squared interval into a 95% one
    quoted = original_prints(texts)
    held = {(FIELD[r["doc"]], x["para"]) for r in items["intervals"] for x in r["items"]}
    for i, x in [*D["row"].items(), *added.items()]:
        top = D["absorbed"].get(i, i)
        if i in D["refuted"] or top in D["refuted"] or top != i or i in D["unsettled"] or x.get("unsettled"):   # a comment changes nothing
            continue
        for old, new in re.findall(r"([^\n;]*?)(?:->|\u2192)([^\n;]*)", plain(str(x.get("fix") or ""))):
            if not (re.search(r"90\s*%", old) and re.search(r"95\s*%", new)):
                continue
            its = re.search(r"\u03b7|\beta\b", old + new, re.I)
            there = any((d, q) in held for d in FIELD.values() if x.get("doc") in (d, "both") for q in R.paras_of(x.get("where")))
            if quoted(new):
                continue   # the original prints this very interval: quoting it right is not relabelling
            if its or there and not re.search(r"(?<![\w.])(?:r|d|g|b|V|OR|RR|\u03b2|\u03c9)\s*(?:\(\d+\)\s*)?=", old):
                errs.append(f"{i}: its fix turns 90% into 95%" + (" for eta-squared" if its else " in a paragraph that prints eta-squared intervals; name the other statistic it is meant for (`r = .30, 90% CI` -> ...)") +
                            ". The rule for eta-squared is the 90% interval: the bounds are corrected, not the label. (Quoting the original article's own interval? Write it whole, as printed there: 95% CI [lower, upper].)")
                break
    # a new number in a tracked correction exists somewhere in the sources
    here = os.path.join(out, "..", "computed")
    own = [open(f, encoding="utf-8", errors="replace").read() for f in glob.glob(os.path.join(here, "**", "*"), recursive=True) if os.path.isfile(f) and f.lower().endswith((".txt", ".csv", ".tsv", ".log", ".html", ".out"))]
    computed = [*own, *(" ".join(x["new"]) for r in items["intervals"] for x in r["items"] if x["new"])]   # code computed these bounds itself
    proof = Pile([*(t for n, t in texts.items() if not n.startswith("01-manuscript/")), *computed])   # the manuscript does not prove itself: which of its two values is right?
    every = Pile([*texts.values(), *computed])
    for i, x in [*D["row"].items(), *added.items()]:
        top = D["absorbed"].get(i, i)
        if top in D["refuted"] or i in D["unsettled"] or top in D["unsettled"] or x.get("unsettled") or i in D["same"].get(top, {}):
            continue
        new, turned, inside = unproven(str(x.get("fix") or ""), str(x.get("quote") or ""), proof, every)
        if turned:
            errs.append(f"{i}: {', '.join(turned)} in its correction stands in the sources only with the other sign: check which way the difference was taken, save the calculation in computed/, or list the finding under unsettled")
        if inside:
            errs.append(f"{i}: {', '.join(inside)} in its correction stands only elsewhere in the manuscript, which does not show which of the two values is right: name the source, save the calculation in computed/, or list the finding under unsettled")
        if new:
            errs.append(f"{i}: {', '.join(new)} in its correction is in no source and in no computed output: save the calculation in computed/, or list the finding under unsettled")
    # figures, checkers that did not run
    looked = collections.Counter()
    for kind, key in (("figures", "looked"), ("limits", "looked"), ("not_run", "blocked")):
        d = dec.get(kind) or {}
        ids = {x["id"]: x for x in items.get(kind) or []}
        d = {i: v for k, v in d.items() for i in re.split(r"\s*,\s*", str(k))}
        for s in {x.get("sheet") for x in ids.values()} - {None}:   # `sheet-3: {looked: ...}` answers its six, except those answered on their own
            if s in d:
                d = {**{x["id"]: d[s] for x in ids.values() if x.get("sheet") == s}, **{k: v for k, v in d.items() if k != s}}
        errs += [f"{kind}: there is no {k}" for k in d if k not in ids]
        for i in ids:
            x = d.get(i) if isinstance(d.get(i), dict) else {}
            how = next((k for k in ((key, "finding", "blocked") if kind != "not_run" else (key,)) if x.get(k)), None)
            if not how:
                errs.append(f"{i}: nobody decided: " + {"figures": "look at the picture, then {looked: what you compared with what}, {finding: ...} or {blocked: why}", "not_run": "{blocked: why it could not run}",
                                                        "limits": f"{ids[i].get('why', '')[:200]} -> {{looked: what you checked yourself, and against what}}, {{finding: ...}} or {{blocked: why it stays unchecked}}"}[kind])
            elif how != "finding" and not reason(x[how]):
                errs.append(f"{i}: {how} needs words: " + ("what you compared with what" if how == "looked" else "why"))
            elif how == "finding" and kind == "limits":
                handled(i, x["finding"], doc=ids[i]["doc"])
            elif how == "finding":
                fig = re.search(r"(?i)\bfig(?:ure|\.)\s*S?(\d+)", ids[i]["caption"])
                handled(i, x["finding"], about=f"Figure {fig[1]} or para {ids[i]['para']}" if fig else f"para {ids[i]['para']}", label=rf"(?i)\bfig(?:ure|\.)s?\s*S?{fig[1]}\b|\bpara {ids[i]['para']}\b" if fig else rf"\bpara {ids[i]['para']}\b")
            looked[(kind, how)] += 1
    # the coverage block
    L, one = [], lambda n, w: f"{n} {w}{'' if n == 1 else 's'}"
    for d in FIELD:
        g = [x for x in items["numbers"] if x["doc"] == d]
        if g:
            t, op = tally[d], sum(len(x["open"]) for x in g)
            L.append(f"Numbers with a decimal point, {FIELD[d]}: {sum(x['count'] for x in g)}. Value occurs in the analysis output: {sum(x['output'] for x in g)} (code looked up the value, not its label or sign); only in the original article: "
                     f"{sum(x['original'] for x in g)}; only in the pre-registration: {sum(x['prereg'] for x in g)}; nowhere: {op}" + (f", of which traced to a source line {t['source_file']}, named in a correction {t['finding']}, put to the authors as an open question {t['asked']}, not applicable {t['not_applicable']}, "
                     f"NOT CHECKED {t['blocked']}" if op else "") + ".")
            short |= bool(t["blocked"])
    if not items["output"]:
        L.append("There was no analysis output to look numbers up in.")
        short = True
    if items.get("not_looked_in"):
        L.append(f"Given as analysis but not printed output (code or data), so no number was looked up there: {', '.join(items['not_looked_in'])}.")
    for x in items.get("looked_at") or []:
        none = [k for k, n in x["candidates"].items() if not n]
        L.append(f"{x['checker']}, {FIELD[x['doc']]}: looked at {sum(x['candidates'].values())} places under {len(x['candidates']) - len(none)} rules" + (f"; found nothing to look at for {', '.join(none)}" if none else "") + ".")
    c = collections.Counter(seen.values())
    L.append(f"Checker proposals: {len(C)}. Changed by code: {c['accept']}; handled by a finding: {c['finding']}; shipped as a comment: {c['comment']}; rejected with a reason: {c['reject']}.")
    for x in items.get("limits") or []:
        a = (dec.get("limits") or {}).get(x["id"]) or {}
        if a.get("blocked"):
            L.append(f"NOT CHECKED: {x['id'][2:]}: {x['why'][:300]} ({str(a['blocked'])[:160]}).")
            short = True
        else:
            L.append(f"Not settled by the programs, {x['id'][2:]}: {x['why'][:300]} " + (f"A finding deals with it ({a['finding']})." if a.get("finding") else f"The session says it looked itself: {str(a.get('looked'))[:200]}."))
    k = collections.Counter(x["kind"] for x in items["intervals"])
    if k:
        L.append(f"Eta-squared intervals: {one(k['certain'], 'place')} moved to 90% by code; {one(k['comment'], 'place')} left alone with a comment, because code could not prove them.")
    if items["figures"]:
        L.append(f"Figures: {len(items['figures'])}. The session says it opened and compared {looked[('figures', 'looked')]} (its word, not checked by code); {looked[('figures', 'finding')]} have a finding; NOT CHECKED: {looked[('figures', 'blocked')]}.")
        short |= bool(looked[("figures", "blocked")])
    v = collections.Counter(x["verdict"] for x in items["links"])
    if v:
        L.append(f"Links and DOIs: {sum(v.values())}: " + ", ".join(f"{n} {w}" for w, n in v.items()) + ".")
        short |= bool(v["NOT FETCHED"]) and "links" not in (items.get("skipped") or [])
    for x in items.get("connected") or []:
        L.append(f"{x['tool']}, {FIELD[x['doc']]}: {x['did']}; {one(x['findings'], 'proposal')}; could not decide: {len(x['undecided'])}.")
    if items.get("skipped"):
        L.append(f"Switched off in the user's settings, so NOT RUN: {', '.join('links (their form was checked; no address was opened)' if x == 'links' else x for x in items['skipped'])}.")
    for x in items["not_run"]:
        L.append(f"NOT RUN: {x['id'][2:]} ({str((dec.get('not_run') or {}).get(x['id'], {}).get('blocked') or x['why'])[:160]}).")
        short = True
    return errs, rows, L, short


def findings(rows):
    """Code-made rows -> final findings: one per rule and document, each place with its ready edit."""
    out = collections.OrderedDict()
    for r in rows:
        out.setdefault((r["group"], r["doc"], bool(r["unsettled"])), []).append(r)
    done = []
    for (g, d, un), rs in out.items():
        tag, acts = "m" if d == "main" else "s", []
        for r in rs:
            for e in r.get("edits") or [r.get("edit") or {}]:
                p = e.get("para", r["para"])
                acts.append({"doc": FIELD[d], "where": f"para {p}", "quote": e.get("find") or r["quote"], "fix": f"{e['find']} -> {e['replace']}" if e.get("replace") is not None else r["fix"],
                             "places": [(tag, p, p)], **({"code_edit": {k: v for k, v in e.items() if k not in ("id", "para")}} if e else {})})
        r = rs[0]
        done.append({"class": r["class"], "severity": min((x["severity"] for x in rs), key=R.SEV.get), "doc": FIELD[d], "where": "paras " + ", ".join(dict.fromkeys(str(a["places"][0][1]) for a in acts)),
                     "quote": r["quote"], "claim": r["claim"] + (f" ({len(acts)} places)" if len(acts) > 1 else ""), "evidence": r["evidence"], "fix": "; ".join(dict.fromkeys(x["fix"] for x in rs))[:1500],
                     "confidence": "high", "from": [r["source"]], "ship": "comment" if un else "tracked", **({"unsettled": r["unsettled"]} if un else {}), "actions": acts, "link": r.get("link")})
    return done


def coverage(lines, rd):
    """The words the report uses about what was checked."""
    L = [f"Plain reads: {sum(r['status'] == 'ok' and r.get('kind') != 'original' for r in rd['reads'])} usable of {rd.get('wanted_plain', rd.get('wanted'))}, by {len(R.families(rd['reads']))} different model(s): {', '.join(R.families(rd['reads'])) or 'none'}."
         + ("" if len(R.families(rd["reads"])) > 1 else " Reads by two different models are needed: the verdict is INCONCLUSIVE.")]
    o = [r for r in rd["reads"] if r.get("kind") == "original"]
    ok = [r for r in o if r["status"] == "ok"]
    L.append(f"Original article: one separate read had the task of checking every statement about it; {ok[-1].get('original_pages') or 'it did NOT open the pages as images, only the text'}. Which statements it checked is not counted." if ok else f"Original article: {rd.get('no_target') or 'NOT READ separately'}.")
    shut = R.never_opened(rd)
    if shut:
        L.append(f"NOT CHECKED: no read opened {', '.join(shut)}.")
    some = [f"{r['read']} did not open {', '.join(x for x in r['not_opened'] if x not in shut)}" for r in rd["reads"] if r["status"] == "ok" and set(r.get("not_opened") or []) - set(shut)]
    if some:
        L.append("Documents some reads left shut: " + "; ".join(some) + ".")
    return "\n".join([START, "**What was checked (counted by code)**", "", *("- " + x for x in L + lines), END])


def status(a):
    ns = argparse.Namespace(out=a.out, decisions=os.path.join(a.out, "decisions.yaml"))
    if not os.path.isfile(ns.decisions):
        D, pool, rd = {"added": [], "absorbed": {}, "refuted": {}, "row": {}, "unsettled": {}, "same": {}}, {}, {"reads": []}
        print("(decisions.yaml does not exist yet, so no `finding:` can be checked)")
    else:
        pool, rd, D, errs = R.plan(ns)
        if errs:
            raise R.Refused("decisions.yaml first:\n  " + "\n  ".join(errs[:20]))
    errs, rows, lines, _ = plan(a.out, D, pool, rd)
    print("\n".join("- " + x for x in lines))
    if errs:
        print(f"UNDECIDED OR WRONG ({len(errs)}):\n  " + "\n  ".join(errs))
        return 1
    print(f"every item is decided; {len(rows)} code-made corrections or comments go into the final list")
    return 0


# ---------------------------------------------------------------- edits and the delivered copies
def edits(a):
    final = R.load(os.path.join(a.out, "FINDINGS-FINAL.yaml"))["findings"]
    pk, files = documents(a.out)
    f = next((x for x in files if x["role"] == ("main" if a.doc == "main" else "supp") and x.get("docx")), None)
    if not f:
        raise R.Refused(f"no .docx for {a.doc}")
    m = R.docxtext()
    paras = m.paragraphs(os.path.join(pk, f["docx"]))
    old = (R.load(a.into) if os.path.isfile(a.into) else None) or []
    wrap = old if isinstance(old, dict) else None
    old = [e for e in (wrap.get("edits") if wrap else old) or [] if e.get("made_by") != "item_list"]
    new, used = [], collections.Counter()
    for r in final:
        for x in r["actions"]:
            e = x.get("code_edit")
            if not e or x["doc"] != FIELD[f["role"]]:
                continue
            place = x["places"][0]
            used[place] += 1
            e = dict(e)
            at = e.pop("at", None)
            if "occurrence" not in e:
                e["occurrence"] = m.occurrence_of(paras, int(re.search(r"-[msp](\d+)$", place)[1]), e["find"], at)
                if e["occurrence"] is None:
                    raise R.Refused(f"{place}: {e['find']!r} is not in that paragraph")
            new.append({"id": place + (f"-{used[place]}" if used[place] > 1 else ""), "tier": {"must": 1, "should": 2, "nice": 3}[r["severity"]], "layer": "1-numbers-certain" if e.get("replace") is not None else "1-numbers-adjudicate", "what": r["claim"], "why": r["claim"],
                        "evidence": r["evidence"][:900], "remedy": "Accept the change; it was made by code and the calculation is stated here." if e.get("replace") is not None else x["fix"][:900], **e, "made_by": "item_list"})
            new[-1]["id"] = place + (f"-{used[place]}" if used[place] > 1 else "")
    clash, folded = [], {}
    for e in list(new):
        if e.get("replace") is None and not e.get("format"):
            continue
        at = m.resolve(paras, e["find"], e["occurrence"])
        for o in old:
            f = m.resolve(paras, str(o.get("find") or ""), o.get("occurrence") or 1) if o.get("find") and (o.get("replace") is not None or o.get("format")) else None
            if at and f and at[0] == f[0] and at[1] < f[1] + len(o["find"]) and f[1] < at[1] + len(e["find"]):
                if e.get("replace") is None:   # italics on words your edit rewrites: your edit carries them or they are gone
                    folded[e["id"]] = o["id"]
                    new.remove(e)
                    break
                clash.append(f"{o['id']} ({o['find'][:50]!r}) and code's {e['id']} ({e['find']!r} -> {e['replace']!r})")
    if clash:
        print(f"{len(clash)} of your edits touch the same words as a code-made one, and Word carries only one change there. Shorten your find to the rest of the words, or drop your edit:\n  " + "\n  ".join(clash))
    if folded:
        print(f"{len(folded)} italic-only changes fall on words your own edit rewrites, so they are left out there: " + ", ".join(f"{k} (in {v})" for k, v in folded.items()))
    json.dump(folded, open(os.path.join(a.out, f"folded-{a.doc}.json"), "w"))
    rows = old + new
    R.dump({**wrap, "edits": rows} if wrap is not None else rows, a.into)
    print(f"{len(new)} code-made edits written into {a.into} beside your {len(old)}")
    return 0


def alike(given, copy):
    """Share of non-empty paragraphs two documents have in common. Empty ones say nothing: a copy with a new table has hundreds."""
    a, b = (collections.Counter(x for x in t if x.strip()) for t in (given, copy))
    return 2 * sum((a & b).values()) / max(1, sum(a.values()) + sum(b.values()))


def aligned(base, old):
    """{paragraph of the package document: the same paragraph in the copy}; an inserted paragraph shifts what follows it."""
    if len(old) == len(base):
        return {i: i for i in range(len(base))}
    import difflib
    at = {}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, base, old, autojunk=False).get_opcodes():
        if tag == "equal" or i2 - i1 == j2 - j1:
            at.update({i1 + n: j1 + n for n in range(i2 - i1)})
    return at


def upright(path):
    """{(paragraph, symbol): how many times this statistical symbol stands upright}, as notation.py reads it."""
    R.docxtext()   # puts the tools on the path
    import notation
    text = {}
    for _, i, t, italic, _ in notation.runs_with_text(path):
        a, b = text.get(i, ("", []))
        text[i] = (a + t, b + [bool(italic)] * len(t))
    return collections.Counter((i, m[1]) for i, (t, ok) in text.items() for m in notation.symbol_operator().finditer(t) if not all(ok[m.start(1):m.end(1)]))


def untracked(given, copy):
    """Paragraphs that differ once every tracked change in the copy is undone: somebody typed there without tracking it."""
    a, b = (collections.Counter(" ".join(x.split()) for x in t if x.strip()) for t in (given, copy))
    return list((b - a).elements()) or list((a - b).elements())


def carried(path, source=None):
    """(the text of the comments of a Word file, does it hold a tracked change), without those that `source`, the authors' file, already had."""
    had = _marks(source) if source else (set(), set())
    said, changes = _marks(path)
    return "\n".join(c[-1] for c in said - had[0]), bool(changes - had[1])


def _marks(path):
    """({comments}, {tracked changes}) of a Word file, each with its id, author and date."""
    m = R.docxtext()
    who = lambda e: tuple(e.get(W + k) for k in ("id", "author", "date"))
    with m.open_docx(path) as z:
        names = z.namelist()
        said = {(*who(c), "".join(t.text or "" for t in c.iter(W + "t"))) for c in m.read_part(z, "word/comments.xml").iter(W + "comment")} if "word/comments.xml" in names else set()
        changes = {(n, e.tag, *who(e)) for n in names if re.match(r"word/(?:document|footnotes|endnotes|header\d*|footer\d*)\.xml$", n)
                   for e in m.read_part(z, n).iter(*(W + t for t in ("ins", "del", "rPrChange", "pPrChange", "moveTo")))}
    return said, changes


def not_made(final, doc, role, claims, folded, at, was, now, name):
    """Corrections in words whose own paragraph still reads as before, and edits whose new words are nowhere in the copy: the id alone proves nothing."""
    errs = []
    for r in final:
        for x in r["actions"]:
            if r["ship"] != "tracked" or x.get("code_edit") or x["doc"] not in (doc, "both"):
                continue
            for q in x["places"]:
                m = re.search(r"-([msp])(\d+)(?:\.\.(\d+))?$", q)
                mine = [v for k, v in claims.items() if R.at_place(k, q)]
                if not m or q in folded or not mine or m[1] == ("s" if role == "main" else "m"):
                    continue
                if any(v.get("fmt") for v in mine) or not any(v.get("ins") or v.get("del") for v in mine):   # a format shows in no text; one that made no change is reported elsewhere
                    continue
                rng = [i for i in range(int(m[2]), int(m[3] or m[2]) + 1) if i in at]
                if rng and all(was[at[i]] == now[at[i]] for i in rng):
                    errs.append(f"{q}: the edit with this id changed another paragraph; the one the finding names reads as before in {name} (if the correction belongs elsewhere, say so with `fold`)")
    text = [R.flat(t) for t in now]
    for k, v in claims.items():
        lost = [w for w in v.get("wrote") or [] if R.flat(w) and not any(R.flat(w) in t for t in text)]
        if lost and (v.get("ins") or v.get("del")) and not v.get("layered_with") and not v.get("absorbed"):
            errs.append(f"{name}: the edit {k} wrote {lost[0][:80]!r}, and the copy no longer reads that")
    return errs


def check_copies(out, copies):
    """The delivered Word files themselves: every change is tracked, every code-made one is there, and no eta-squared interval was made wrong.
    `copies`: {file: the edits its delivery record claims}; the record is only believed as far as the file bears it out."""
    errs, final = [], R.load(os.path.join(out, "FINDINGS-FINAL.yaml"))["findings"]
    pk, files = documents(out)
    quoted, given, matched, source_of = original_prints(raw_texts(out)), {}, set(), {}
    for f in files:
        if f.get("docx"):
            source_of[f["role"]] = os.path.join(pk, f["docx"])
            given[f["role"]] = Doc(os.path.join(pk, f["docx"]), before=True).paras   # as before the authors' own open changes, which the copy keeps
    views = {}
    for c in copies:
        try:
            views[c] = Doc(c, before=True)
        except (zipfile.BadZipFile, KeyError):
            errs.append(f"{os.path.basename(c)}: this is not a Word file that can be read")
    copies_of, copies = copies, list(views)
    for f in R.state(out)["files"]:   # recognised, though not listed: a reply letter, a second supplementary
        if f.get("docx") and f not in files:
            source_of[f["name"]] = os.path.join(pk, f["docx"])
            given[f["name"]] = Doc(source_of[f["name"]], before=True).paras
    whose = {c: max(given, key=lambda r: alike(given[r], views[c].paras)) for c in copies if given}
    for c in views:
        said, changed = carried(c, source_of.get(whose.get(c)))
        claims = {k: v for k, v in copies_of[c].items() if v.get("instances")}
        ghosts = [k for k in claims if not re.search(r"(?<![\w-])" + re.escape(k) + r"(?![\w-])", said)]
        if ghosts:
            errs.append(f"{os.path.basename(c)}: its delivery record lists {len(ghosts)} edit(s) that have no comment in the file: {', '.join(ghosts[:10])}")
        if not changed and any(v.get("ins") or v.get("del") or v.get("fmt") for v in claims.values()):
            errs.append(f"{os.path.basename(c)}: its delivery record claims changes, but the file holds no tracked change")
    folded = R.folded(out, declared=True)   # only what `fold` accepted: it asked for a reason when code's new value is not in the text
    for c, r in whose.items():
        if alike(given[r], views[c].paras) < 0.8:
            errs.append(f"{os.path.basename(c)}: this is not a copy of any document in the package, so nothing in it could be checked")
            continue
        loose = untracked(given[r], views[c].paras)
        if loose:
            errs.append(f"{os.path.basename(c)}: {len(loose)} paragraph(s) differ from the authors' file by a change that is not tracked: " + "; ".join(repr(x[:90]) for x in loose[:5]))
    here = os.path.join(out, "..", "computed")
    sources = Pile([*(t for n, t in raw_texts(out).items() if not n.startswith("01-")),
                    *(open(p, encoding="utf-8", errors="replace").read() for p in glob.glob(os.path.join(here, "**", "*"), recursive=True) if os.path.isfile(p) and p.lower().endswith((".txt", ".csv", ".tsv", ".log", ".html", ".out"))),
                    *(e["replace"] for r in final for x in r["actions"] for e in [x.get("code_edit") or {}] if e.get("replace"))])
    for f in files:
        if not f.get("docx"):
            continue
        base, source = given[f["role"]], Doc(os.path.join(pk, f["docx"]))
        for c in copies:
            if whose[c] != f["role"]:
                continue
            old, new = views[c], Doc(c)
            at = aligned(base, old.paras)
            errs += not_made(final, FIELD[f["role"]], f["role"], copies_of[c], folded, at, old.paras, new.paras, os.path.basename(c))
            for r in final:
                for x in r["actions"]:
                    e = x.get("code_edit") or {}
                    if e.get("replace") is None or x["doc"] != FIELD[f["role"]]:
                        continue
                    p = int(re.search(r"-[msp](\d+)$", x["places"][0])[1])
                    if p in at and old.paras[at[p]].strip() and not new.paras[at[p]].strip():
                        continue   # another change removes the whole paragraph
                    if p in at and x["places"][0] in folded and e.get("find") and R.flat(e["find"]) in R.flat(old.paras[at[p]]) and R.flat(e["find"]) not in R.flat(new.paras[at[p]]):
                        print(f"{x['places'][0]}: your edit {folded[x['places'][0]]} replaced {e['find']!r} instead of code; now {new.paras[at[p]][:120]!r}")
                        continue
                    if p not in at or not R.took(source.paras[p], new.paras[at[p]], e.get("find") or "", e["replace"]):
                        errs.append(f"{x['places'][0]}: the copy does not read {e['replace']!r} there")
            mark = collections.Counter((int(re.search(r"-[msp](\d+)$", x["places"][0])[1]), e["format"].get("span") or e["find"]) for r in final for x in r["actions"] for e in [x.get("code_edit") or {}]
                                       if x["doc"] == FIELD[f["role"]] and e.get("replace") is None and isinstance(e.get("format"), dict))
            if mark:
                had, has = upright(source.path), upright(c)
                errs += [f"{os.path.basename(c)} para {at[p]}: {s!r} was to be set italic here and still stands upright" for (p, s), n in mark.items() if p in at and has[at[p], s] > max(0, had[p, s] - n)]
            was, key = intervals(old), lambda x: (x["para"], float(x["es"]), float(x["lo"]), float(x["hi"]), x["level"])
            known = {key(x) for x in was} | {(at.get(k[0], -1), *k[1:]) for k in map(key, intervals(source))}   # also what the authors' own open changes print
            for x in intervals(new):
                here = f"{os.path.basename(c)} para {x['para']}: eta-squared {x['es']}, {x['level']}% [{x['lo']}, {x['hi']}]"
                calc = follows(x["f"][2], x["f"][0], x["f"][1], x["es"], x["lo"], x["hi"]) if x["f"] and eta().available() and float(x["f"][2].replace(",", "")) > 0 else None
                if key(x) in known or quoted(f"{x['level']}% [{x['lo']}, {x['hi']}]"):
                    continue
                if any((k[0], *k[2:]) == (key(x)[0], *key(x)[2:]) for k in known):
                    if not (calc["es"] if calc else sources.has(x["es"])):
                        errs.append(here + ": the effect size was changed and " + ("does not follow from the F and df beside it" if calc else "is in no source; there is no F beside it to compute it from"))
                    continue   # bounds and level are as the authors had them
                if x["level"] == "95" and (x["table"] is not None or x["credited"]) and calc and calc["es"] and calc[95] and not any(k[:4] == key(x)[:4] for k in known):
                    continue   # one cell of a column that stays at 95% was recomputed at 95%
                same = any(k[:4] == key(x)[:4] for k in known)
                if x["level"] == "95":
                    errs.append(here + ": an eta-squared interval was changed and is now labelled 95%; the rule is 90%")
                elif calc and calc["es"] and not calc[90]:
                    errs.append(here + ": the bounds are not the 90% interval of the F and df beside it")
                elif same and not (calc and calc[90]):
                    errs.append(here + ": only the label changed, and nothing shows that these bounds are 90% ones")
                elif calc and not calc["es"]:
                    errs.append(here + ": the effect size does not follow from the F and df beside it")
                elif not calc and [v for v in (x["es"], x["lo"], x["hi"]) if not sources.has(v)]:
                    errs.append(here + ": there is no F beside it, and " + ", ".join(v for v in (x["es"], x["lo"], x["hi"]) if not sources.has(v)) + " is in no source: save the calculation in computed/")
    return errs


def main(argv=None):
    if argv is None:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    P = {n: sub.add_parser(n) for n in ("make", "status", "edits")}
    for p in P.values():
        p.add_argument("--out", required=True)
    P["make"].add_argument("--no-fetch", action="store_true", help="do not fetch links; they are then reported as not fetched")
    P["edits"].add_argument("--doc", choices=("main", "supplementary"), required=True)
    P["edits"].add_argument("--into", required=True)
    a = ap.parse_args(argv)
    try:
        return {"make": make, "status": status, "edits": edits}[a.cmd](a) or 0
    except R.Refused as e:
        print("REFUSED:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
