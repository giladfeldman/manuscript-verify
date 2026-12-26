"""Stage 7b — what a table's CELLS say.

WHY THIS EXISTS
    The deterministic checkers walk every paragraph but their patterns are
    STATISTIC-shaped: they need `M = 14.53` in one string, and a table puts `M` in one
    paragraph and `14.53` in another. A model reader filtering to long paragraphs never
    sees cells either. `exhibits.py` reads the table's SHAPE (is there a body, is it empty,
    does the note define columns it has) and never its CONTENT.

THE FIX IS A UNIT, NOT A PATTERN
    A table's meaning lives in the ROW, and the row is what the document does not contain.
    So each row is flattened into one sentence (`Action identification: M = 14.53,
    SD = 7.53`) by `docpluck.flatten_table`, which also types the fields. The checks then
    read a row the way a reader does.

    docpluck's structured table extraction is `extract_pdf_structured`, which is PDF-only
    (camelot), and there is no docx equivalent. So the `w:tbl` reader stays
    `exhibits.read_exhibits`, which already aligns table paragraphs with the indices every
    other tool here means, and docpluck flattens the cells it produces.

CHECKS
    TBL-TOTAL-01        a row labelled as a total does not equal the sum of the cells it
                        totals (must). SHIPS THE CORRECTION: the document's own cells
                        determine it, and the tolerance is the printed precision, so a
                        correctly-rounded column is not a finding
    TBL-RANGE-01        a cell holds a value its quantity cannot take — a correlation
                        outside [-1, 1], a p outside [0, 1], a percentage outside
                        [0, 100], a negative SD (must). SHIPS THE CORRECTION when a
                        misplaced decimal point is the only repair that lands in range at
                        the precision the surrounding block prints, and a comment
                        otherwise
    TBL-HEADER-01       every filled cell under a numeric quantity's header is prose
                        (should)
    TBL-GAP-01          a cell empty in a column that is filled in every other row
                        (should)
    TBL-N-01            a whole-sample N stated in a table contradicts the one the Method
                        states (must, comment)
    TBL-PLACEHOLDER-01  the tables use a blank-marker no note defines (should, once for
                        the whole document)

WHAT IT REFUSES TO DO, AND WHY
    Every one of these fires on ARITHMETIC or on a RANGE, never on a judgement about
    whether a cell holds the right variable. "This column grabbed the wrong variable" is
    real and is not mechanically decidable. A finding an author is told is safe to accept
    in bulk has to be one arithmetic decides.

Usage:
    python tablecells.py --doc M.docx [--json out.json] [--emit-edits edits.yaml]
"""
import argparse, json, os, re, sys
from collections import Counter

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):   # a stream that cannot be reconfigured
    pass
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import docxtext                                                     # noqa: E402
import examined                                                     # noqa: E402
import exhibits                                                     # noqa: E402
import numfmt                                                       # noqa: E402
import provenance                                                   # noqa: E402

ALL_CHECKS = ("TBL-TOTAL-01", "TBL-RANGE-01", "TBL-HEADER-01", "TBL-GAP-01",
              "TBL-N-01", "TBL-PLACEHOLDER-01")

LAYER = "1-tables"

# What Word actually puts in the file. `docxtext` does no normalisation, and a minus sign
# autocorrected to U+2212 parses as a non-number — which would silently exempt every
# negative correlation in a matrix from the range check. Same map the rest of the project
# uses, one character to one character so offsets are unaffected.
MINUS = str.maketrans({"−": "-", "–": "-", "—": "-", "‑": "-"})

# A cell's numeric token, and the DECORATION a table legitimately hangs on it: significance
# stars, daggers, brackets round a standard deviation, a thousands separator, a percent
# sign. `.93 ***`, `(40)`, `[1,024]`, `12%`, `<.001` are all one value.
_DECOR = re.compile(r"^[\s(\[{<>=~]*([-+]?(?:\d[\d,]*)?\.?\d+)"
                    r"[\s)\]}%*†‡a-c]*$")

# A cell that is deliberately blank. A table says "we did not measure this" in words, and
# reading one as a lost value is a false positive.
#
# `/` IS IN THIS SET BECAUSE DOCUMENTS USE IT as a not-applicable marker in M, SD and df
# columns; without it TBL-HEADER-01 floods. What can be wrong there is that no table note
# says what the slash MEANS, which is one finding about the document (TBL-PLACEHOLDER-01).
NOT_APPLICABLE = re.compile(r"^\s*(?:-+|–|—|/|n/?a|not\s+(?:reported|applicable|available)"
                            r"|none|\.{2,})\s*$", re.I)

# A placeholder whose meaning a note is expected to state. The dash forms are universal and
# need no gloss; a slash is this author's own convention and a reader cannot tell "not
# applicable" from "not computed" without being told.
NEEDS_GLOSS = ("/",)

# A row or column that claims to be the sum of the others.
TOTAL_LABEL = re.compile(r"^\s*(?:total|totals|sum|overall|all)\b[\s:.]*", re.I)

# Headers whose cells must be numbers, and the range each quantity can take.
# `None` on either side means unbounded there. Cronbach's alpha is deliberately absent:
# it can be negative for a genuinely inconsistent scale, so an upper bound alone would be
# the only true half of the rule and a lower bound would manufacture findings.
RANGES = {
    "p": (0.0, 1.0), "r": (-1.0, 1.0), "ρ": (-1.0, 1.0), "rho": (-1.0, 1.0),
    "%": (0.0, 100.0), "percent": (0.0, 100.0), "percentage": (0.0, 100.0),
    "sd": (0.0, None), "se": (0.0, None), "sem": (0.0, None), "iqr": (0.0, None),
    "n": (0.0, None),
}
NUMERIC_HEADERS = set(RANGES) | {"m", "mean", "md", "mdn", "median", "t", "f", "d", "g",
                                 "z", "b", "β", "se(b)", "χ2", "df", "ci", "or", "rr"}

# The N a whole sample has, as a table or a Method sentence states it. `N` capital only:
# a lower-case `n` is a subgroup by APA convention, and comparing one with the sample N
# would report every well-formed group table as contradicting its own Method.
SAMPLE_N = re.compile(r"(?<![A-Za-z])N\s*[=:]\s*([\d,]{2,9})(?![\d.])")


def value(text):
    """The number a cell prints, or None when the cell is not a bare value.

    CONSERVATIVE ON PURPOSE. `50 (after exclusion)` is fifty to a reader and is refused
    here, because a rule loose enough to take it also takes `Study 1` and `Table 3` — and
    every arithmetic finding this file makes would then be computed over labels. A missed
    total is a gap; a total computed over row headings is an accusation.
    """
    s = (text or "").translate(MINUS).strip()
    if not s or NOT_APPLICABLE.match(s):
        return None
    m = _DECOR.match(s)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:                                               # pragma: no cover
        return None


def token(text):
    """The exact numeric SUBSTRING of a cell — what a tracked change must anchor on.

    Not `str(value(text))`: the anchor has to be the characters in the document, and
    `.93` is not `0.93`, `1,024` is not `1024`, and a replacement built from the parsed
    float would rewrite the author's own notation as a side effect of correcting a sum.
    """
    s = (text or "").translate(MINUS).strip()
    m = _DECOR.match(s)
    return m.group(1) if m else None


def _regroup(out, like):
    """`out` given the thousands separators `like` has. None passes through.

    A CORRECTION MAY NOT RESTYLE THE AUTHOR'S NUMBERS. `numfmt.fmt_like` already keeps the
    leading-dot convention for exactly this reason; a table that writes `1,086` and gets
    `1084` back has had its house style changed by a tool that was asked to fix a sum, and
    the author now has to decide about two things instead of one.
    """
    if out is None or "," not in (like or ""):
        return out
    sign, body = ("-", out[1:]) if out.startswith("-") else ("", out)
    whole, dot, frac = body.partition(".")
    return sign + f"{int(whole):,}" + dot + frac if whole.isdigit() else out


def norm_header(text):
    """A header cell reduced to the quantity it names, or ''."""
    s = re.sub(r"\s+", " ", (text or "").strip().lower())
    s = re.sub(r"^\d+\.\s*", "", s)
    s = s.strip(" .:()[]")
    return s


class Findings:
    def __init__(self, document=None):
        self.document = document or "this document"
        self.rows, self.checked, self.notes = [], Counter(), []
        self.examined = examined.Examined()

    def add(self, **kw):
        kw.setdefault("layer", LAYER)
        self.rows.append(kw)

    def ran(self, check, n=1, para=None):
        """A CANDIDATE, AND WHERE IT WAS. `para` feeds the coverage accounting: a check
        with a non-zero candidate count can still have examined almost none of the
        document."""
        self.checked[check] += n
        self.examined.saw(check, para)

    def note(self, msg):
        self.notes.append(msg)


def as_docpluck_table(tb, idx):
    """One `exhibits` table as a `docpluck.Table`, so docpluck's flattener can read it.

    Returns (Table, None) or (None, why). A REASON rather than an exception: docpluck not
    being importable must reach the report as a limit — a run that silently stopped
    flattening rows would report zero table findings for a document full of tables.
    """
    try:
        from docpluck import Cell, Table
    except ImportError as exc:                                       # pragma: no cover
        return None, f"docpluck is not importable ({exc})"
    rows = tb["rows"]
    if not rows:
        return None, "the table has no rows"
    header_rows = 1 if len(rows) > 1 else 0
    cells = [Cell(r=r, c=c, rowspan=1, colspan=1, text=(txt or "").strip(),
                  is_header=(r < header_rows), bbox=(0.0, 0.0, 0.0, 0.0))
             for r, row in enumerate(rows) for c, txt in enumerate(row)]
    return Table(id=f"t{idx}", label=(f"Table {tb['number']}" if tb["number"] else None),
                 page=0, bbox=(0.0, 0.0, 0.0, 0.0), caption=tb["caption"],
                 footnote=tb["note"], kind="results", rendering="grid",
                 confidence=None, accuracy=None, whitespace=None, camelot_flavor=None,
                 n_rows=len(rows), n_cols=max(len(r) for r in rows),
                 header_rows=header_rows, cells=cells, html=None, raw_text=""), None


def cell_anchor(tb, paras, r, c, want):
    """(paragraph index, anchor text, offset) for the cell at (r, c), or None.

    `want` is the exact substring the finding is about. A whole cell is a poor anchor for
    a correction — `Total: 55` must become `Total: 52`, not be replaced wholesale — so the
    address is the TOKEN and its offset inside the paragraph that prints it.
    """
    grid = tb.get("cell_paras")
    if not grid or r >= len(grid) or c >= len(grid[r]):
        return None
    for i in grid[r][c]:
        if 0 <= i < len(paras):
            at = paras[i].find(want)
            if at >= 0:
                return i, want, at
    return None


def _label(tb):
    return f"Table {tb['number']}" if tb["number"] else "an uncaptioned table"


def _columns(rows):
    """Column index -> [(row index, text)] for the DATA rows (row 0 is the header)."""
    out = {}
    for r, row in enumerate(rows):
        if r == 0:
            continue
        for c, txt in enumerate(row):
            out.setdefault(c, []).append((r, txt))
    return out


#: Columns that hold how many there are.
COUNT_HEADER = re.compile(r"(?:n|no\.?|nr\.?|number(?: of .*)?|count|counts|frequency|frequencies|freq\.?|participants|people|sample size)$", re.I)


def check_totals(tb, paras, F, docname):
    """A column whose `Total` cell does not equal the sum of the cells above it.

    THE ONE CHECK HERE THAT SHIPS A CORRECTION, because the document's own cells determine
    it: the right value is arithmetic over text the author wrote, not a judgement. It
    therefore carries `source: document` and a `derivation` naming every addend and the
    sum: a computed value is traceable only by saying how it was computed.
    """
    rows = tb["rows"]
    if len(rows) < 3:
        return
    total_rows = [r for r in range(1, len(rows))
                  if rows[r] and TOTAL_LABEL.match(rows[r][0] or "")]
    for tr in total_rows:
        for c in range(1, len(rows[tr])):
            printed = rows[tr][c]
            got = value(printed)
            tok = token(printed)
            if got is None or tok is None:
                continue
            addends = [(r, value(rows[r][c])) for r in range(1, len(rows))
                       if r != tr and r not in total_rows and c < len(rows[r])]
            if any(v is None for _, v in addends) or len(addends) < 2:
                continue
            F.ran("TBL-TOTAL-01",
                  para=(cell_anchor(tb, paras, tr, c, tok) or (None,))[0])
            total = sum(v for _, v in addends)
            head_ = norm_header(rows[0][c] if c < len(rows[0]) else "")
            counts = bool(COUNT_HEADER.match(head_))
            nums = [v for _, v in addends]
            whole = all("." not in (token(rows[r][c]) or ".") for r, _ in addends) and "." not in tok
            percent = "%" in head_ or "percent" in head_ or "%" in printed
            # NOT EVERY COLUMN ADDS UP. The overall mean, rate or SD lies between those of the
            # groups, and `Overall` may head any statistic. Only a count, or a `Total` that
            # cannot be such a middle value, is held to the sum.
            middle = min(nums) - 1e-9 <= got <= max(nums) + 1e-9 or re.match(r"\s*(?:overall|all)\b", rows[tr][0] or "", re.I)
            if not counts and middle:
                if abs(total - got) > 1e-9:
                    F.note(f"TBL-TOTAL-01 did not check {tok!r} in the {rows[tr][0].strip()!r} row of {_label(tb)} ({head_ or f'column {c + 1}'}): "
                           f"it may be a mean or a rate, which is no sum")
                continue
            # A TABLE MAY SPLIT ONE SAMPLE TWICE (by gender, then by age). When the first rows
            # add up to the total, the rest is another split of the same people.
            if any(abs(sum(nums[:k]) - got) <= 1e-9 for k in range(2, len(nums))):
                continue
            # THE PRINTED PRECISION IS THE TOLERANCE. Each addend is rounded before it is
            # printed, so a column of five one-decimal percentages can legitimately miss
            # its own total by a quarter of a point. Comparing exactly would report every
            # correctly-rounded table in the manuscript, which is how a check earns its
            # way out of the pipeline.
            # `numfmt.dec`, NOT `numfmt.decimals`: the second parses the string as a
            # Decimal, and a cell printed `1,024` is not a Decimal — it returns None and
            # the tolerance arithmetic raises. `dec` counts what the author printed, which
            # is the question being asked.
            places = numfmt.dec(tok.replace(",", ""))
            # A count is not rounded, so one person too many is an error.
            tol = 0 if whole and not percent and (counts or places == 0) else len(addends) * 0.5 * 10 ** -places
            if abs(total - got) <= tol + 1e-9:
                continue
            fixed = _regroup(numfmt.fmt_like(str(total), tok.replace(",", "")), tok)
            where = cell_anchor(tb, paras, tr, c, tok)
            if where is None or fixed is None or fixed == tok:
                continue
            i, anchor, at = where
            head = (rows[0][c] or "").strip() if c < len(rows[0]) else ""
            sums = " + ".join(token(rows[r][c]) or "?" for r, _ in addends)
            F.add(check="TBL-TOTAL-01", severity="must", para=i, text=anchor,
                  find=anchor, replace=fixed, at=at, label=_label(tb),
                  what=f"{_label(tb)}'s total for "
                       f"{head or f'column {c + 1}'} is not the sum of that column",
                  why=("A total that does not add is read by every reader as the "
                       "authoritative figure, and it is the one number in the table "
                       "nobody recomputes. It is also the cheapest sign that a row was "
                       "added, removed or re-ordered after the total was typed."),
                  evidence=f"the column's {len(addends)} data cells are {sums}, which "
                           f"sum to {fixed}; the total row prints {tok}. The printed "
                           f"precision allows a rounding slack of {tol:.4g} and the gap "
                           f"is {abs(total - got):.4g}",
                  verify="Accept the change, or correct whichever cell is wrong.",
                  source="document", source_ref=f"{docname}:para {i}",
                  source_quote=anchor,
                  derivation=f"the sum of this column's other data cells, each printed in "
                             f"this table: {sums} = {fixed}")


def check_ranges(tb, paras, F):
    """A cell holding a value the quantity in its header cannot take."""
    rows = tb["rows"]
    if len(rows) < 2:
        return
    corr = correlation_columns(rows)
    for c, cells in _columns(rows).items():
        head = norm_header(rows[0][c] if c < len(rows[0]) else "")
        lo, hi = RANGES.get(head, (None, None))
        if c in corr:
            lo, hi = -1.0, 1.0
            head = head or f"column {c + 1} of a correlation matrix"
        if lo is None and hi is None:
            continue
        for r, txt in cells:
            v, tok = value(txt), token(txt)
            if v is None or tok is None:
                continue
            where = cell_anchor(tb, paras, r, c, tok)
            F.ran("TBL-RANGE-01", para=(where or (None,))[0])
            if (lo is None or v >= lo - 1e-12) and (hi is None or v <= hi + 1e-12):
                continue
            if where is None:
                continue
            i, anchor, at = where
            bound = (f"[{lo:g}, {hi:g}]" if lo is not None and hi is not None
                     else f">= {lo:g}" if hi is None else f"<= {hi:g}")
            # THE PRECISION OF THE CELLS THAT ARE IN RANGE, from the whole BLOCK of
            # like-quantity columns rather than from this one. A correlation matrix is
            # lower-triangular, so the last column holds one real value and column-only
            # siblings would give no precision for it. One matrix prints one precision
            # throughout, so the block is the right population.
            block = [cc for cc in (corr if c in corr else [c])]
            sibs = [(rr, token(tt))
                    for cc in block for rr, tt in _columns(rows).get(cc, [])
                    if not (cc == c and rr == r) and token(tt) and value(tt) is not None
                    and (lo is None or value(tt) >= lo) and (hi is None or value(tt) <= hi)]
            prec = Counter(numfmt.dec(t.replace(",", "")) for _, t in sibs)
            places = prec.most_common(1)[0][0] if prec else None
            fixed = (decimal_point_repair(tok, lo, hi, places)
                     if places and len(sibs) >= 2 else None)
            if fixed is not None and fixed.startswith("0.") and \
                    any(t.startswith(".") or t.startswith("-.") for _, t in sibs):
                fixed = fixed[1:] if not fixed.startswith("-") else "-" + fixed[2:]
            row = dict(
                check="TBL-RANGE-01", severity="must", para=i, text=anchor,
                find=anchor, replace=fixed, at=at, label=_label(tb),
                what=f"{_label(tb)} prints {tok} for {head}, which is outside the "
                     f"range that quantity can take",
                why=("A value outside its own possible range is certainly wrong, and it "
                     "is the kind of wrong a reader assumes is a typo and a "
                     "meta-analyst silently includes."),
                evidence=f"row {r} of {_label(tb)}, column headed "
                         f"{(rows[0][c] if c < len(rows[0]) else '')!r}: {tok}. "
                         f"A {head} must lie in {bound}"
                         + (f". The other cells of this block print "
                            f"{', '.join(t for _, t in sibs[:5])} — {places} decimal "
                            f"place(s) — and moving the point to that precision is the "
                            f"ONLY placement that lands in range, so the correction is "
                            f"determinate" if fixed else
                            # TWO DIFFERENT REFUSALS, SAID APART. "Nothing was tried" and
                            # "everything was tried and nothing was unique" read the same
                            # to an author and mean opposite things about how much the
                            # tool established.
                            f". Only {len(sibs)} other in-range cell(s) share this "
                            f"quantity, which is too few to establish the precision a "
                            f"misplaced decimal point would be repaired to, so no change "
                            f"is proposed" if len(sibs) < 2 else
                            ". No placement of a decimal point brings it into range "
                            "uniquely at this block's precision, so the document does not "
                            "determine the right value and no change is proposed"),
                verify=("Accept the change." if fixed else
                        "Check the cell against the analysis output; either the value or "
                        "the column it sits under is wrong."))
            if fixed is not None:
                # THE CITATION IS THE CELL ITSELF, and it is a real one: what makes this
                # correction determinate is the digits the document already prints here,
                # so the paragraph the quote lives in is the paragraph being corrected.
                # The `derivation` carries the other half — the precision, and where it
                # came from — because the corrected value is not in the quote.
                row.update(source="document",
                           source_ref=f"{F.document}:para {i}",
                           source_quote=anchor,
                           derivation=f"the digits this cell already prints ({tok}) with "
                                      f"the decimal point at the {places}-place precision "
                                      f"the rest of the column uses "
                                      f"({', '.join(t for _, t in sibs[:3])}): {fixed}")
            F.add(**row)


def decimal_point_repair(tok, lo, hi, places):
    """The one placement of a decimal point that brings `tok` into range, or None.

    WHY THIS SHIPS A CORRECTION AND THE REST OF TBL-RANGE-01 DOES NOT.
        The skill does its best effort to fix an issue instead of telling the author to.
        A correlation printed `57` in a column of `.31`, `.44`, `.22` has one answer.

        It is determinate on the same standard as any digit-preserving repair: the DIGITS are
        unchanged and only the point moves, and the column's own printed precision says
        where it goes. `places` is that precision, taken from the sibling cells rather
        than assumed.

        Everything else TBL-RANGE-01 finds stays a comment. A `p` of 1.4 has no determinate
        repair, and inventing one would be false precision.
    """
    digits = (tok or "").lstrip("-+").replace(",", "").replace(".", "")
    if not digits.isdigit() or not digits.strip("0"):
        return None
    sign = "-" if (tok or "").startswith("-") else ""
    # EVERY placement, then require exactly one to land in range. Two candidates means the
    # document does not say which was meant.
    # A SORTED LIST, NOT A SET: `set.pop()` depends on hash order, and a tool that puts a
    # number in a manuscript may not be order-dependent.
    cand = sorted({(v, s) for v, s in (
        (float(f"{sign}{digits[:-k] or '0'}.{digits[-k:]}"),
         f"{sign}{digits[:-k]}.{digits[-k:]}")
        for k in range(1, len(digits) + 1))
        if (lo is None or v >= lo) and (hi is None or v <= hi)})
    if len(cand) != 1:
        return None
    v, plain = cand[0]
    if len(plain.split(".")[1]) != places:
        # THE COLUMN'S OWN PRECISION IS THE TEST, not a preference. `82` in a two-decimal
        # column is `.82`; in a three-decimal column the same digits would be `.082`, and
        # both are in range. Refusing when the placement disagrees with the siblings is
        # what keeps this from choosing between two defensible answers.
        return None
    return plain


def correlation_columns(rows):
    """Columns of a correlation matrix, by the shape APA gives one.

    The header cells are bare integers `1 2 3 …` and the row labels are numbered to match
    (`Variables | M | SD | 1 | 2 | 3`). Detecting it by SHAPE rather than by the word
    "correlation" is what makes the range check apply to the matrix and not to the M and
    SD columns beside it.
    """
    if not rows:
        return set()
    head = rows[0]
    idx = {c for c, t in enumerate(head) if re.fullmatch(r"\s*\d{1,2}\s*", t or "")}
    if len(idx) < 2:
        return set()
    numbered = sum(1 for r in rows[1:] if r and re.match(r"^\s*\d{1,2}[.)]\s+\S", r[0] or ""))
    return idx if numbered >= 2 else set()


def check_headers(tb, paras, F):
    """A column headed with a numeric quantity whose cells are not numbers."""
    rows = tb["rows"]
    if len(rows) < 3:
        return
    for c, cells in _columns(rows).items():
        head = norm_header(rows[0][c] if c < len(rows[0]) else "")
        if head not in NUMERIC_HEADERS:
            continue
        filled = [(r, t) for r, t in cells
                  if (t or "").strip() and not NOT_APPLICABLE.match(t or "")]
        if len(filled) < 2:
            continue
        F.ran("TBL-HEADER-01",
              para=(cell_anchor(tb, paras, filled[0][0], c, (filled[0][1] or "").strip())
                    or (None,))[0])
        bad = [(r, t) for r, t in filled if value(t) is None]
        if len(bad) < 2 or len(bad) < len(filled):
            # EVERY filled cell, not merely two of them. One prose cell under a numeric
            # header is a footnote marker or a range the author wrote out; a whole column
            # of them is a column that took the wrong field. Requiring all of them is what
            # keeps this off the ordinary table that prints `Not reported` in one row.
            continue
        r0, t0 = bad[0]
        where = cell_anchor(tb, paras, r0, c, (t0 or "").strip()[:80])
        if where is None:
            continue
        i, anchor, at = where
        F.add(check="TBL-HEADER-01", severity="should", para=i, text=anchor,
              find=anchor, replace=None, at=at, label=_label(tb),
              what=f"{_label(tb)}'s column headed "
                   f"{(rows[0][c] or '').strip()!r} holds no numbers at all",
              why=("A column header is a promise about what is under it. When every cell "
                   "beneath a statistic's name is prose, the column was populated from "
                   "the wrong field, or the header belongs to a column that was moved."),
              evidence=f"{len(filled)} filled cell(s) under {(rows[0][c] or '').strip()!r} "
                       f"and none parses as a number: "
                       + "; ".join(repr((t or '').strip()[:24]) for _, t in bad[:5]),
              verify="Compare the column against the analysis output that produced it.")


def check_gaps(tb, paras, F):
    """A cell empty in a column that every other row fills.

    THE COLUMN, NOT THE ROW, IS THE UNIT, which keeps this off a correlation matrix: a
    triangular table is empty in a systematic BLOCK, so its columns are empty in many rows
    and none of them is the lone hole this looks for.
    """
    rows = tb["rows"]
    if len(rows) < 4:
        return
    for c, cells in _columns(rows).items():
        if c == 0:
            continue                               # the row-label column
        blank = [r for r, t in cells if not (t or "").strip()]
        filled = [r for r, t in cells if (t or "").strip()]
        # THE CANDIDATE IS THE COLUMN, NOT THE HOLE. Counting only columns with a hole
        # would make a document with no gaps report `extracted nothing`.
        first = cells[0] if cells else None
        F.ran("TBL-GAP-01", para=(
            (cell_anchor(tb, paras, first[0], c, (first[1] or "").strip()) or (None,))[0]
            if first and (first[1] or "").strip() else None))
        if len(blank) != 1 or len(filled) < 3:
            continue
        # AND THE ROW MUST OTHERWISE BE COMPLETE. A blank in the one column of an
        # otherwise-blank row is a spacer or a section divider, which every real table has.
        r0 = blank[0]
        if not rows[r0]:
            continue
        row_filled = sum(1 for t in rows[r0][1:] if (t or "").strip())
        if row_filled < max(1, len(rows[r0]) - 2):
            continue
        head = (rows[0][c] or "").strip() if c < len(rows[0]) else f"column {c + 1}"
        anchor = (rows[r0][0] or "").strip()
        where = cell_anchor(tb, paras, r0, 0, anchor) if anchor else None
        if where is None:
            continue
        i, a, at = where
        F.add(check="TBL-GAP-01", severity="should", para=i, text=a, find=a,
              replace=None, at=at, label=_label(tb),
              what=f"{_label(tb)} has an empty cell for {a!r} under {head!r}, and every "
                   f"other row fills that column",
              why=("A hole in one cell of an otherwise complete column is either a value "
                   "that was lost in a paste or one the study did not collect. Both need "
                   "saying: the second belongs in the note, and a reader cannot tell them "
                   "apart from the table."),
              evidence=f"column {head!r} is filled in {len(filled)} row(s) and empty only "
                       f"in row {r0} ({a!r})",
              verify="Fill the cell, or say in the table's note why it is empty.")


def _note_paragraph(tb, paras):
    """(paragraph index, the note's last 80 characters) for this table's note, or None.

    THE TAIL, NOT THE WHOLE NOTE. A clause is appended to the END of the note, and
    anchoring on the whole paragraph would make the tracked change span text the edit does
    not touch — which reads, in Word, as a rewrite of the note rather than an addition to
    it. `at` is computed from `rindex` so the address is the tail's own offset.
    """
    if not tb.get("note"):
        return None
    for i in range(tb["first_para"],
                   min(tb["first_para"] + tb["n_paras"] + 3, len(paras))):
        if paras[i].strip().lower().startswith("note") and paras[i].strip():
            tail = paras[i].rstrip()[-80:]
            return (i, tail) if tail.strip() else None
    return None


def check_placeholder(tables, paras, F):
    """A blank-marker the tables use and no note explains, ONCE for the document.

    Said per column this would be many findings about a convention applied deliberately
    and consistently; said per document it is the one thing actually wrong, which is that
    a reader cannot tell "not applicable" from "not computed".
    """
    for mark in NEEDS_GLOSS:
        used, notes = [], []
        for tb in tables:
            hits = [(r, c) for r, row in enumerate(tb["rows"])
                    for c, t in enumerate(row) if (t or "").strip() == mark]
            if hits:
                used.append((tb, hits))
                notes.append(tb["note"] or "")
        if not used:
            continue
        first_tb, first_hits = used[0]
        r0, c0 = first_hits[0]
        where = cell_anchor(first_tb, paras, r0, c0, mark)
        F.ran("TBL-PLACEHOLDER-01", n=len(used), para=(where or (None,))[0])
        # DEFINED ANYWHERE IS DEFINED. An author who glosses the marker in one table's
        # note has told the reader what it means; demanding it in every note would be a
        # style opinion, and this check is not one.
        if any(mark in (n or "") for n in notes) or where is None:
            continue
        i, anchor, at = where
        labels = ", ".join(_label(tb) for tb, _ in used[:8])
        n_cells = sum(len(h) for _, h in used)
        # OFFER EVERY OPTION: which of three meanings a placeholder carries is known only
        # to the author, and all three clauses are writable; the author accepts one.
        #
        # ONE GROUP PER TABLE, NOT ONE PER DOCUMENT, because each note is a separate place
        # in the file and an edit has to land on one of them. The FINDING is still stated
        # once, in `what`.
        #
        # This does not contradict `NOT_APPLICABLE`: classifying a bare `/` as a blank
        # marker stops `TBL-HEADER-01` flooding, and this check says the CONVENTION IS
        # UNDEFINED.
        for tb, hits in used:
            note_at = _note_paragraph(tb, paras)
            gid = f"TBL-PLACEHOLDER-01:{mark}:{_label(tb)}"
            common = dict(check="TBL-PLACEHOLDER-01", severity="should",
                          label=_label(tb), choice=gid,
                          what=f"{n_cells} cell(s) across {len(used)} table(s) print "
                               f"{mark!r} as a blank marker and no table note says what "
                               f"it means",
                          why=("A reader cannot tell 'not applicable' from 'not computed' "
                               "from 'lost in the paste', and the three have different "
                               "consequences for whether the analysis is complete. Every "
                               "other symbol in these tables is defined in a note; this "
                               "one is not."),
                          evidence=f"{mark!r} appears in {n_cells} cell(s) of {labels}"
                                   + (" and more" if len(used) > 8 else "")
                                   + f"; none of those {len(used)} note(s) mentions it. "
                                     f"This proposal is for {_label(tb)}, which uses it "
                                     f"in {len(hits)} cell(s)",
                          verify=f"Accept the one that is true of {_label(tb)} and reject "
                                 f"the others. The same choice is offered on every table "
                                 f"that uses {mark!r}; they need not all be the same, "
                                 f"which is why it is asked once per table.",
                          source="document")
            for meaning in ("not applicable", "not available", "zero"):
                clause = f" {mark} indicates {meaning}."
                if note_at is not None:
                    j, tail = note_at
                    F.add(option=f"{mark!r} means {meaning} in {_label(tb)}",
                          para=j, text=tail, find=tail, at=paras[j].rindex(tail),
                          replace=tail.rstrip() + clause,
                          source_ref=f"{F.document}:para {j}", source_quote=tail, **common)
                else:
                    # NO NOTE AT ALL, so the clause needs a note to live in. A block
                    # insertion after the table's last paragraph is the same change one
                    # layer out, and it is still a tracked one.
                    last = min(tb["first_para"] + tb["n_paras"] - 1, len(paras) - 1)
                    anchor_text = docxtext.cut_at_word(paras[last], 120)
                    if not anchor_text.strip():
                        continue
                    F.add(option=f"{mark!r} means {meaning} in {_label(tb)}",
                          para=last, text=anchor_text, find=anchor_text, at=0,
                          block={"op": "insert", "after": anchor_text,
                                 "content": [{"type": "paragraph",
                                              "text": f"Note.{clause}"}]},
                          source_ref=f"{F.document}:para {last}",
                          source_quote=anchor_text, **common)


def check_sample_n(tb, paras, F, method_n, where_n):
    """A whole-sample N in a table that is not the one the Method states."""
    if not method_n:
        return
    rows = tb["rows"]
    hay = [(None, tb["note"] or "")] + [(r, " ".join(row)) for r, row in enumerate(rows)]
    for r, text in hay:
        for m in SAMPLE_N.finditer(text or ""):
            raw = m.group(1)
            try:
                n = int(raw.replace(",", ""))
            except ValueError:                                       # pragma: no cover
                continue
            # THE ANCHOR IS THE CELL, and a note is a paragraph of its own. A finding
            # about a number this tool cannot locate is REPORT-ONLY, never re-anchored to
            # somewhere the string happens to occur.
            where = None
            if r is not None:
                for c in range(len(rows[r])):
                    if raw in (rows[r][c] or ""):
                        where = cell_anchor(tb, paras, r, c, raw)
                        break
            elif tb["note"]:
                for i in range(tb["first_para"], min(tb["first_para"] + tb["n_paras"] + 3,
                                                     len(paras))):
                    at = paras[i].find(raw)
                    if at >= 0 and paras[i].strip().lower().startswith("note"):
                        where = (i, raw, at)
                        break
            F.ran("TBL-N-01", para=(where or (None,))[0])
            if n == method_n or where is None:
                continue
            i, anchor, at = where
            F.add(check="TBL-N-01", severity="must", para=i, text=anchor, find=anchor,
                  replace=None, at=at, label=_label(tb),
                  what=f"{_label(tb)} states N = {raw}; the Method states N = {method_n}",
                  why=("A capital N is the whole sample by APA convention, so two "
                       "different ones in one paper are a contradiction rather than a "
                       "subgroup. A reader who notices cannot tell which analysis used "
                       "which, and a meta-analyst weights by the wrong one."),
                  evidence=f"this table prints N = {raw}; the Method states N = "
                           f"{method_n} (paragraph {where_n}). Which is right is not "
                           f"decidable from the table, so no change is proposed",
                  verify="Reconcile the two, or use a lower-case n if this table "
                         "describes a subgroup.")


def method_sample_n(paras, sections):
    """(N, paragraph) the Method states for the whole sample, or (None, None).

    THE DOMINANT ONE, and only when it is unambiguous. A Method that states two different
    capital-N sample sizes is describing more than one study, and picking one of them
    would charge every table in the paper with contradicting a number the tool chose.
    """
    span = sections.get("method")
    if not span:
        return None, None
    seen = Counter()
    first = {}
    for i in range(span[0], min(span[1], len(paras))):
        for m in SAMPLE_N.finditer(paras[i]):
            try:
                n = int(m.group(1).replace(",", ""))
            except ValueError:                                       # pragma: no cover
                continue
            seen[n] += 1
            first.setdefault(n, i)
    if not seen:
        return None, None
    top = seen.most_common()
    if len(top) > 1 and top[0][1] == top[1][1]:
        return None, None
    return top[0][0], first[top[0][0]]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc", required=True)
    ap.add_argument("--json")
    ap.add_argument("--emit-edits")
    ap.add_argument("--rows-out", help="write every flattened table row here. This is "
                                       "what the 4-tables authored layer reads, and what "
                                       "a reader opens to check a finding against.")
    ap.add_argument("--max-findings", type=int, default=None)
    a = ap.parse_args()

    ex = exhibits.read_exhibits(a.doc)
    paras = ex.paras
    docname = os.path.basename(a.doc)
    F = Findings(docname)

    # The section map, for the Method's N. Imported rather than re-derived: two section
    # detectors in one project drift, and the day they disagree one tool reports a Method
    # the other says is a Discussion.
    import sections as _sections
    sections = _sections.sections(paras)
    method_n, where_n = method_sample_n(paras, sections)
    if method_n is None:
        F.note("TBL-N-01: this document states no single unambiguous whole-sample N in "
               "its Method, so no table's N was compared with one. That is an unchecked "
               "result, not a consistent one.")

    flat_rows, mapped, unmapped = [], [], 0
    for k, tb in enumerate(ex.tables):
        if tb.get("cell_paras") is None:
            # A TABLE WHOSE CELLS CANNOT BE ADDRESSED IS NOT A TABLE THAT IS CLEAN. Its
            # findings could not be anchored, so it is named here rather than skipped in
            # silence.
            unmapped += 1
            continue
        t, why = as_docpluck_table(tb, k)
        if t is None:
            if "docpluck" in why:
                F.note(f"{_label(tb)}: {why}. Row flattening is docpluck's, so no row "
                       f"sentence was produced for this document")
            continue
        try:
            from docpluck import flatten_table
            for fr in flatten_table(t):
                flat_rows.append(dict(fr, table=_label(tb),
                                      first_para=tb["first_para"]))
        except Exception as exc:                                     # pragma: no cover
            F.note(f"{_label(tb)}: docpluck could not flatten it ({exc})")
        check_totals(tb, paras, F, docname)
        check_ranges(tb, paras, F)
        check_headers(tb, paras, F)
        check_gaps(tb, paras, F)
        check_sample_n(tb, paras, F, method_n, where_n)
        mapped.append(tb)
    check_placeholder(mapped, paras, F)
    if unmapped:
        F.note(f"{unmapped} table(s) could not have their cells mapped to paragraphs "
               f"(a content control wrapping a row is how that happens), so NONE of the "
               f"five cell checks ran on them. They are unchecked, not clean.")

    print(f"document : {a.doc}")
    print(f"tables   : {len(ex.tables)}   rows flattened: {len(flat_rows)}   "
          f"cells read: {sum(len(r) for t in ex.tables for r in t['rows'])}")
    by_check = Counter(r["check"] for r in F.rows)
    by_sev = Counter(r["severity"] for r in F.rows)
    print(f"\n{'check':<18}{'candidates':>11}{'findings':>10}")
    for c in ALL_CHECKS:
        print(f"  {c:<16}{F.checked.get(c, 0):>11}{by_check.get(c, 0):>10}"
              f"{'   <- extracted nothing' if not F.checked.get(c) else ''}")
    print(f"\nfindings: {len(F.rows)}  (must={by_sev.get('must', 0)} "
          f"should={by_sev.get('should', 0)})")
    for r in F.rows:
        print(f"\n[{r['severity'].upper():<6}] {r['check']}  para {r['para']}  "
              f"[{r['label']}]")
        print(f"  what     : {r['what']}")
        print(f"  evidence : {r['evidence'][:240]}")
        if r.get("replace") is not None:
            print(f"  proposes : {r['find']!r} -> {r['replace']!r}")

    if a.rows_out:
        os.makedirs(os.path.dirname(a.rows_out) or ".", exist_ok=True)
        with open(a.rows_out, "w", encoding="utf-8") as f:
            for fr in flat_rows:
                f.write(f"[{fr['table']} row {fr['row_idx']} @para {fr['first_para']}] "
                        f"{fr['sentence']}\n")
        print(f"\n-> {a.rows_out}  ({len(flat_rows)} flattened rows)")

    edits, unanchored = [], []
    if a.emit_edits:
        import yaml
        place = docxtext.Anchors(paras)
        for n, r in enumerate(F.rows, 1):
            anchor, why_not = place.fields(r)
            if anchor is None:
                unanchored.append((r["check"], r.get("para"), why_not))
                continue
            e = provenance.carry({
                "id": f"{r['check']}-{n:03d}",
                "tier": {"must": 1, "should": 2, "flag": 3}[r["severity"]],
                "find": r["find"], **anchor,
                "what": r["what"], "why": r["why"], "evidence": r["evidence"],
                "remedy": r["verify"], "layer": r.get("layer", LAYER)}, r)
            if r.get("replace") is not None:
                e["replace"] = r["replace"]
            # A NOTE THAT DOES NOT EXIST IS INSERTED, not written into: a table with no
            # note at all gets one.
            if r.get("block"):
                e["block"] = {k: v for k, v in r["block"].items() if v is not None}
            edits.append(e)
        # A group that lost a member on the way stops being a choice, together.
        for g in provenance.close_broken_choices(edits):
            F.note(f"`choice` group {g} lost a member before it could be shipped, "
                   f"so its remaining repair travels alone rather than as a choice.")
        bad = provenance.problems(edits)
        if bad:
            print(f"\nREFUSED: {len(bad)} edit(s) do not satisfy the provenance rule:")
            for b in bad:
                print(f"   ! {b}")
            return 1
        os.makedirs(os.path.dirname(a.emit_edits) or ".", exist_ok=True)
        with open(a.emit_edits, "w", encoding="utf-8") as f:
            yaml.safe_dump(edits, f, sort_keys=False, allow_unicode=True, width=100)
        print(f"-> {a.emit_edits}  ({len(edits)} proposed tracked changes)")
        if unanchored:
            F.note(f"{len(unanchored)} finding(s) have no locatable anchor and are "
                   f"REPORT-ONLY — they will NOT appear in the review copy: "
                   + "; ".join(f"{c} para {p}" for c, p, _ in unanchored[:6]))

    if F.notes:
        print(f"\nLIMITS OF THIS RUN ({len(F.notes)}):")
        for n in F.notes:
            print(f"  ! {n}")

    if a.json:
        os.makedirs(os.path.dirname(a.json) or ".", exist_ok=True)
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"document": a.doc, "checks": list(ALL_CHECKS),
                       "candidates": dict(F.checked),
                       "examined_paras": F.examined.payload(),
                       "tables": len(ex.tables), "flattened_rows": len(flat_rows),
                       "limits": F.notes, "findings": F.rows}, f, indent=1,
                      ensure_ascii=False)
        print(f"-> {a.json}")

    if a.max_findings is not None and by_sev.get("must", 0) > a.max_findings:
        print(f"\nFAIL: {by_sev.get('must', 0)} must-severity findings, "
              f"limit is {a.max_findings}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
