"""Stage 6 — APA notation, checked deterministically against the document's FORMATTING.

WHY THIS EXISTS
    Every other stage reads the manuscript as text. Italicisation is not text: it lives
    in each run's `w:rPr/w:i`. Without this stage a manuscript could print every statistic
    in upright type, wrong in APA for every symbol that stands for a variable, and pass
    every gate.

    The checks here are the ones a machine can settle. Whether a sentence is well
    written is not one of them; whether `p` is italicised, whether a proportion carries
    a leading zero it cannot have, and whether the paper calls the same platform two
    different names, all are.

CHECKS
    NOT-ITALIC-01   a statistical symbol (t F r p M SD N d) set upright rather than italic
    NOT-ZERO-01     a leading zero on a statistic that cannot exceed 1 (p, r, beta,
                    eta-squared, alpha) -- APA 7 §6.36
    NOT-TERM-01     the same entity named two ways in one manuscript (terminology drift)
    NOT-SPACE-01    a missing space around an operator: "p<.001", "F(1,325)=4.51"
    NOT-PEXACT-01   a p value printed as an inequality other than `p < .001` -- APA 7
                    §6.44: p values are exact, to three decimals

EVERY FINDING SHIPS AS A PROPOSED TRACKED CHANGE, like every other stage.
    An italic finding ships as a formatting revision (`w:rPrChange`). Rejecting it restores
    the run's original properties, which is what makes it a tracked change rather than a
    silent restyle.

Usage:
    python notation.py --doc M.docx [--json out.json] [--emit-edits edits.yaml]
                       [--max-findings N]
"""
import argparse, decimal, json, os, re, sys
from collections import Counter, defaultdict


try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):   # a stream that cannot be reconfigured
    pass
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import docxtext                                                  # noqa: E402
import numfmt                                                    # noqa: E402
import provenance                                                # noqa: E402
from coherence import Findings, normalise, normalised            # noqa: E402

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# Symbols APA sets in italic. N and M are italic; Greek letters are NOT (alpha, eta,
# chi, beta as a population parameter stay upright).
#
# `R` IS THE MULTIPLE CORRELATION AND APA ITALICISES IT. The paragraph pattern is built
# only from this tuple, so a symbol left out is silently not a finding.
#
# THE OPERATOR IS WHAT KEEPS THE R LANGUAGE OUT, and it is why `R` can be listed at all:
# the pattern requires the symbol to be followed by `<`, `>` or `=` (optionally through a
# parenthesised df), so `Analyses used R (R Core Team, 2024)` matches nothing.
# `m` is listed too: APA italicises a Latin-letter statistical symbol whatever its case,
# and the operator rule keeps `5 m` (metres) out.
ITALIC_SYMBOLS = ("t", "F", "r", "R", "p", "M", "m", "SD", "N", "d", "n", "z", "U")


def symbol_operator():
    """THE ONE DEFINITION of an APA statistical symbol in use: one of `ITALIC_SYMBOLS`, its
    operator (optionally through a parenthesised df), and a number after it. Group 1 is the
    symbol. `check_italics` finds upright ones already in the document with it, and
    `redline` sets the ones a correction INSERTS italic with it."""
    # A UNIT IS NOT A SYMBOL: `1 m = 100 cm` is metres. A letter printed right after a
    # number is its unit, so `m` there is never a statistic.
    alts = [(r"(?<!\d)(?<!\d\s)m" if s == "m" else s) for s in ITALIC_SYMBOLS]
    return re.compile(r"(?<![A-Za-z])(" + "|".join(alts) +
                      r")(\s*(?:\(\s*[\d.,\s]+\))?\s*[<>=≤≥])"
                      # `[` OPENS A NUMBER only when one follows it: in `N = [not reported]`
                      # inserted by a repair, `N` must not be italicised.
                      r"(?=\s*(?:[-−–—+(]?[\d.]|\[\s*[-−–—+]?[\d.]))")
# A statistic bounded by 1 in absolute value cannot carry a leading zero (APA 7 §6.36).
# Both patterns match the CORRECT form as well as the defective one, so the candidate
# column counts opportunities rather than hits. Counting only hits makes candidates equal
# findings, and then "0 findings" always prints "extracted nothing" — a clean document
# becomes indistinguishable from an unchecked one, which is the confusion that column
# exists to prevent.
# BETA IS NOT BOUNDED BY 1. APA 7 §6.36 drops the leading zero only for statistics that
# CANNOT exceed 1, and a standardised regression coefficient can, routinely, whenever
# predictors are correlated, so `β = 0.53` is correct APA.
# DEFINED IN `provenance`, USED HERE. This stage finds the leading zeros already IN the
# document and `provenance.apa_style` refuses a correction that INTRODUCES one; a second
# copy of the pattern would drift, so this is the one definition, in the module that does
# not import this one.
BOUNDED_BY_ONE = provenance.BOUNDED_BY_ONE
# A SIGN IS PART OF THE VALUE AND `≤` IS AN OPERATOR, and the shared pattern reads neither:
# `r = -0.28` was no candidate at all. Both are folded to characters it does read, one for
# one, so every offset still indexes the paragraph.
SIGNED_VALUE = re.compile(r"([<>=≤≥]\s*)-(?=0?\.\d)")


def _unsigned(t):
    return SIGNED_VALUE.sub(r"\1 ", t).replace("≤", "<").replace("≥", ">")


# THE SYMBOL MAY BE GREEK (`β=.53`, `η2p=.28`) and the operator may be `≤`. `==` is code.
NO_SPACE = re.compile(r"(?:(?<![A-Za-z0-9_Α-Ωα-ω])([a-zA-Z]{1,3}|[Α-Ωα-ω](?:2\s?p?|p\s?2?)?|R2)"
                      r"|([)\]]))(\s*)(<=|>=|[<>≤≥]|=(?!=))(\s*)(-?\.?\d+(?:\.\d+)?)")


def runs_with_text(path):
    """(part, paragraph index, run text, italic?, run offset) for every run with text.

    Italic is inherited from the paragraph's style in real documents, which this cannot
    resolve without the style tree -- so a run is only called upright when it carries an
    EXPLICIT `w:i w:val="false"`, or no `w:i` at all AND some other run in the same
    paragraph does carry one. That comparison inside a paragraph is what makes the check
    evidence-bearing rather than a guess about the document's default style.

    THE INDEX IS GLOBAL AND THE ENUMERATION IS docxtext's. This walked raw `.//w:p` and
    numbered paragraphs PER PART, restarting at 0 for footnotes — while the emitter's
    paragraph list is one flat sequence with document.xml first. So a finding in a
    footnote carried a BODY paragraph's index, and the anchor was resolved against the
    wrong story whenever the string happened to occur in both. The raw walk also counted
    the legacy `mc:Fallback` copy of every text box, the disagreement fixed in redline on
    the same day and reintroduced here from the other side.

    The run OFFSET is what lets a check say which instance it means: `m.start()` inside a
    run is meaningless to `occurrence`, and without it two upright symbols in one
    paragraph are one address.
    """
    z = docxtext.open_docx(path)
    styles = _italic_styles(z)
    out, base = [], 0
    for part in docxtext.part_names(z):
        root = docxtext.read_part(z, part)
        elements = docxtext.paragraph_elements(root)
        for k, p in enumerate(elements):
            pstyle = p.find(f"{W}pPr/{W}pStyle")
            inherited = styles.get(pstyle.get(f"{W}val")) if pstyle is not None else None
            for text, rPr, at in docxtext.paragraph_runs(p):
                out.append((part, base + k, text, _italic(rPr, styles, inherited), at))
        base += len(elements)
    return out


def _italic_styles(z):
    """{styleId: True/False/None} — does this style set italic, follow `basedOn`, or say
    nothing? `None` means the style is silent and the question passes to whatever is
    outside it.

    A document may italicise its statistics through a CHARACTER STYLE. Reading only the
    direct `w:i` on the run would report every one of them as upright and license a
    tracked formatting change against text that is already italic.
    """
    if "word/styles.xml" not in z.namelist():
        return {}
    root = docxtext.read_part(z, "word/styles.xml")
    # `w:docDefaults` IS THE FLOOR EVERY RUN INHERITS. A document whose default run
    # properties set italic, with no run-level `w:i` anywhere, would otherwise be read as
    # upright. It is stored under the reserved key `""`, which no `w:styleId` can be, and
    # consulted last.
    dd = root.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr")
    raw = {}
    if dd is not None:
        i_el = dd.find(f"{W}i")
        if i_el is not None:
            raw[""] = (docxtext.on_off(i_el), None)
    for st in root.iter(f"{W}style"):
        sid = st.get(f"{W}styleId")
        if not sid:
            continue
        rpr = st.find(f"{W}rPr")
        i_el = rpr.find(f"{W}i") if rpr is not None else None
        based = st.find(f"{W}basedOn")
        raw[sid] = (None if i_el is None else docxtext.on_off(i_el),
                    based.get(f"{W}val") if based is not None else None)
    # `basedOn` RESOLVED WITH A VISITED SET. A style chain in a real .docx can be
    # self-referential — Word tolerates it — and an unguarded walk would hang the check on
    # a document it is meant to read.
    out = {}
    for sid in raw:
        seen, cur = set(), sid
        while cur in raw and cur not in seen:
            seen.add(cur)
            val, parent = raw[cur]
            if val is not None:
                out[sid] = val
                break
            cur = parent
        else:
            out.setdefault(sid, None)
        out.setdefault(sid, None)
    return out


def _italic(rPr, styles, inherited):
    """Is this run italic? Direct `w:i` wins; then its character style; then the
    paragraph's style. A direct `w:i w:val="0"` is a deliberate switch-OFF and must beat an
    italic style, which is why the direct property is read first and not last."""
    if rPr is not None:
        i_el = rPr.find(f"{W}i")
        if i_el is not None:
            return docxtext.on_off(i_el)
        rs = rPr.find(f"{W}rStyle")
        if rs is not None and styles.get(rs.get(f"{W}val")) is not None:
            return bool(styles[rs.get(f"{W}val")])
    if inherited is not None:
        return bool(inherited)
    # LAST: the document default. `""` is the reserved key `_italic_styles` files
    # `w:docDefaults` under, and it is only reached when neither the run nor its character
    # style nor its paragraph style has an opinion.
    return bool(styles.get(""))


def check_italics(path, F):
    """A statistical symbol set upright in a document that italicises statistical symbols.

    THE MATCH IS ON THE PARAGRAPH, NOT ON ONE RUN. A correctly formatted manuscript splits
    the symbol from its operator (an upright `M` in its own run, ` = 5.32` in another), so
    the paragraph is rebuilt from its runs with a per-character italic flag, and the
    verdict is on the SYMBOL's own characters.

    THE EVIDENCE GATE IS DOCUMENT-WIDE: this document must explicitly italicise at least
    one statistical symbol somewhere. A document whose base style is italic, or that
    expresses italic through a paragraph style, would otherwise draw a document-wide false
    accusation. The gate proves the convention is in use AND expressed at run level, which
    is what makes an upright symbol elsewhere a defect rather than a guess.

    NOT A PER-SYMBOL GATE. Requiring an italic `M` elsewhere before flagging an upright
    `M` would silence whole symbols. The convention is a property of the document, not of
    each letter.
    """
    by_para, typed = defaultdict(list), {}
    for part, pi, text, italic, at in runs_with_text(path):
        by_para[(part, pi)].append((text, italic))
    # THE OPERATOR IS NOT ENOUGH ON ITS OWN: A STATISTIC HAS A NUMBER ON THE RIGHT.
    # Without that, `Software: R = version 4.3.1.` would italicise the name of the R
    # language.
    #
    # `\s*` AND NOT `[ ]*`, unlike `coherence.XREF_RE`: a statistic can wrap, `M =` on one
    # line and `4.32` on the next. The right-hand side is a number, an operator's sign, or
    # a bracketed interval, never a word.
    # A LOOKAHEAD, SO THE ANCHOR IS UNCHANGED (`p <`, not `p < .`).
    pat = symbol_operator()
    sym_any = re.compile(r"(?<![A-Za-z])(" + "|".join(ITALIC_SYMBOLS) + r")(?![A-Za-z])")

    # THE PARAGRAPH, REBUILT, WITH ONE ITALIC FLAG PER CHARACTER. `normalise` is asserted
    # 1:1 in `coherence`, so every offset below is a real offset into the paragraph and
    # `at` addresses the same character the author sees.
    rebuilt = {}
    for key, runs in sorted(by_para.items()):
        text, flags = "", []
        for t, it in runs:
            text += t
            flags += [bool(it)] * len(t)
        rebuilt[key] = (normalise(text), flags)
        typed[key] = text

    # THE EVIDENCE GATE, AT DOCUMENT SCOPE, IN TWO TIERS.
    #
    # What it protects against has always been ONE thing: italic inherited from a paragraph
    # or character style, which `runs_with_text` cannot read, so every run reports upright
    # and a correctly formatted manuscript is accused hundreds of times. The evidence that
    # rules that out is that this document expresses italic AT RUN LEVEL somewhere.
    #
    # A STRONGER GATE WAS TRIED AND REJECTED BY MEASUREMENT, and the rejection is the point:
    # requiring an explicitly italic STATISTICAL SYMBOL is better evidence, and it goes
    # SILENT on the manuscript that sets every statistic upright — which is the worst
    # document this check exists for. The strong form is kept as the EVIDENCE SENTENCE
    # instead, so the author is told which of the two he is looking at and can reject the
    # weaker class as a block by filtering on the reviewer name.
    italic_sym = 0
    for (part, pi), (text, flags) in rebuilt.items():
        for m in pat.finditer(text):
            if all(flags[m.start(1):m.end(1)]):
                italic_sym += 1
    any_italic = any(any(flags) for _t, flags in rebuilt.values())
    if not any_italic:
        # THE BOOKKEEPING SAYS WHAT THE NOTE SAYS. The candidate count is kept (an absent
        # key is not a zero) and no paragraph is recorded, extracted or answered, because
        # the note below declares them NOT checked.
        for (part, pi), (text, _f) in rebuilt.items():
            n_sym = len(sym_any.findall(text))
            F.ran("NOT-ITALIC-01", n_sym, para=None, parsed=False)
        F.note("NOT-ITALIC-01: no run anywhere in this document carries an explicit italic "
               "property, so nothing in it could be compared and it was NOT checked. Italic "
               "inherited from a paragraph or character style is invisible here, and a "
               "manuscript that italicises nothing at run level cannot be told apart from "
               "one that does it a way this check cannot read.")
        return
    if italic_sym:
        basis = (f"this document italicises {italic_sym} other statistical symbol(s) at "
                 f"run level, so its base style is not the explanation")
    else:
        basis = ("this document expresses italic at run level elsewhere but italicises NO "
                 "statistical symbol anywhere, so this may be a document-wide convention "
                 "rather than a slip — APA 7 asks for italic either way, and rejecting "
                 "this reviewer's changes as a block restores every one of them")

    for (part, pi), (text, flags) in rebuilt.items():
        # THE PARAGRAPH IS RECORDED ONLY WHERE A SYMBOL WAS ACTUALLY EXTRACTED: a
        # paragraph holding no statistical symbol was never inside this check's scope, and
        # a credited paragraph can refute a real finding.
        n_sym = len(sym_any.findall(text))
        F.ran("NOT-ITALIC-01", n_sym, para=pi if n_sym else None, parsed=bool(n_sym))
        for m in pat.finditer(text):
            sym = m.group(1)
            if all(flags[m.start(1):m.end(1)]):
                continue                     # already italic: counted, not flagged
            # THE ANCHOR IS WHAT THE AUTHOR TYPED. Cut from the normalised text, `p <` with
            # a no-break space is not in the document, so the finding was moved to the
            # start of the paragraph and italicised whatever stood there.
            raw = typed[(part, pi)][m.start():m.end()]
            F.add("NOT-ITALIC-01", "should", pi, raw,
                  f"the statistical symbol {sym!r} is set upright, not italic",
                  ("APA 7 sets symbols standing for variables and statistics in "
                   "italic (t, F, r, p, M, SD, N, d). Greek letters stay upright, "
                   "which is why they are not in this list."),
                  f"in {part}, paragraph {pi}: this symbol carries no italic run "
                  f"property, and {basis}",
                  "Accept the change; it italicises the symbol only, not its value "
                  "or its parentheses.",
                  # A TRACKED FORMATTING CHANGE. `replace` stays None because no TEXT
                  # changes: redline emits the symbol as its own run carrying `w:i` and a
                  # `w:rPrChange` holding the properties it had. The anchor stays the
                  # distinctive `p <` (one address) while the property is applied to `p`
                  # alone, because APA italicises `M` and not `= 4.32`.
                  replace=None,
                  fmt={"op": "italic", "span": sym},
                  # THE MANUSCRIPT ITSELF IS THE EVIDENCE. The finding is that THIS
                  # symbol is upright while this document italicises others;
                  # `provenance.unquoted` opens the document redline is editing and
                  # confirms the anchor is at the paragraph named.
                  source="document",
                  source_ref=f"{F.document}:para {pi}",
                  source_quote=raw,
                  at=m.start())


def check_leading_zero(paras, F):
    for i, t in enumerate(normalised(paras)):
        links = _link_spans(t)
        for m in BOUNDED_BY_ONE.finditer(_unsigned(t)):
            if _inside(links, m.start()):
                continue
            F.ran("NOT-ZERO-01", para=i)
            stat, op, val = m.group(1), m.group(2), m.group(3)
            if not val.startswith("0"):
                continue                   # already correct: counted, not flagged
            F.add("NOT-ZERO-01", "should", i, paras[i][m.start():m.end()],
                  f"a leading zero on {stat}, which cannot exceed 1",
                  ("APA 7 §6.36: no leading zero before a decimal for a statistic that "
                   "cannot be greater than 1 in absolute value."),
                  f"printed {paras[i][m.start():m.end()]!r}", "Drop the leading zero.",
                  # ONE CHARACTER GOES, at the value's own offset. A replace by value
                  # also rewrote the degrees of freedom of `r(0.28) = 0.28`.
                  replace=paras[i][m.start():m.start(3)] + paras[i][m.start(3) + 1:m.end()],
                  at=m.start(),
                  # THE SOURCE OF `.28` IS `0.28`. A notation fix takes its value from
                  # nowhere else: the correction is the anchor's own characters under a
                  # named rule, which is in `why`. Quoting the anchor is not circular
                  # here — it is the whole of what this correction claims, and the gate
                  # confirms the text really is in the paragraph the citation names.
                  source="document", source_ref=f"{F.document}:para {i}",
                  source_quote=paras[i][m.start():m.end()], layer="1-notation")


# ---------------------------------------------------------------- NOT-PEXACT-01
# APA 7 p values are exact, with `p < .001` the single conventional inequality.
# `provenance.apa_style` enforces that on values a CORRECTION introduces; this check
# covers the document's own inexact p values.
# MATCHES THE CORRECT FORM AS WELL AS THE DEFECTIVE ONE, so the candidate column counts
# OPPORTUNITIES rather than hits: counting only hits would make "0 findings" print as
# "extracted nothing", and a clean document would look like an unchecked one.
P_INEQUALITY = re.compile(r"(?<![^\W\d_])(?<!\w)p\s*(<=|>=|[<>=≤≥])\s*(0?\.\d+|0(?![.,\d]))")

# APA 7 §7.14 PERMITS THE ASTERISK PROBABILITY NOTE, and only there. `*p < .05. **p < .01.`
# under a table is correct APA and flagging it would be the "fixing a number by writing a
# style error" defect in reverse — a false accusation on a correctly formatted table. The
# marker is what distinguishes the note from prose: a probability note always carries one.
PROB_NOTE = re.compile(r"[*†‡§¶]+\s*p\s*(?:<=|>=|[<>≤≥])")


def load_reference(paths, source_root=None, F=None):
    """The analysis output, as rows this check can match a printed statistic against.

    Where the statistic printed beside a p is rounded too coarsely for the consistent p
    values to agree at three decimals, no p can be written from the document. The analysis
    output has the value, so a finding should quote it rather than send the author to look
    it up.

    Returns {("r", df): [p, ...], ("F", df1, df2): [...], ("t", df): [...]} keyed WITHOUT
    the statistic, because the document's copy is rounded: the caller compares the printed
    value against each row at the precision the document printed it to.
    """
    import csv
    out = {}
    dropped, unread = [], []
    for path in paths or []:
        if not os.path.isfile(path):
            sys.exit(f"REFUSED: --reference {path} does not exist. A reference file that "
                     f"is not there would make this check silently fall back to the "
                     f"comment it exists to replace.")
        # THE RAW LINES, so a correction can QUOTE the row it came from: a `source_ref`
        # naming the file and a `source_quote` holding the line, which `provenance` checks
        # is really in the cited file.
        # `split("\n")`, NOT `splitlines()`: THE TWO LINE COUNTS HAVE TO BE ONE COUNT.
        # `str.splitlines()` also breaks on vertical tab, form feed and other separators;
        # `csv.reader.line_num`, which is where `start` and `end` come from, does not. One
        # such character would shift every later index and cite a DIFFERENT row's text.
        # The file is read with universal newlines, so splitting on \n is csv's count.
        text = open(path, encoding="utf-8-sig").read()
        raw = text.split("\n")
        if raw and raw[-1] == "":
            raw.pop()                   # a trailing newline does not open a further line
        # THE FORM THE CALLER CAN RESOLVE, which is not the basename: `provenance.unquoted`
        # joins the citation onto `--source-root`. So: relative to the source root when it
        # is given and the file is under it, ABSOLUTE otherwise (`os.path.join(root, abs)`
        # returns the absolute path).
        # `realpath`, NOT `abspath`: a symlink or Windows junction would otherwise make the
        # relative path start with `..`, and the citation would be refused as outside the
        # package.
        shown = os.path.realpath(path)
        if source_root:
            rel = os.path.relpath(shown, os.path.realpath(source_root))
            if not rel.startswith(".."):
                shown = rel.replace(os.sep, "/")
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rdr = csv.DictReader(fh)
            # THE PHYSICAL LINE, NOT THE RECORD INDEX. `csv.DictReader` respects quoting,
            # so ONE quoted field containing a newline desynchronises the two and every
            # later row would be cited to the wrong line, with `provenance.unquoted`
            # passing because it reads the same wrong index.
            #
            # `reader.line_num` is physical lines consumed, so the record occupies
            # `prev + 1 .. line_num`. The line CITED is the one inside that span carrying
            # the `p` as written.
            # A REPEATED COLUMN NAME IS AN AMBIGUITY, AND IT IS REFUSED.
            # `csv.DictReader` keeps the LAST of two `p` columns while `pcol` below is the
            # FIRST, so the value and its citation would disagree silently. Which column
            # is `p` is not determined by the file, so no value may be written from it.
            # This covers every column a statistic is read out of.
            _read = {"p", "df", "df1", "df2", "r", "f", "t"}
            _seen, _dupes = set(), []
            for k in (rdr.fieldnames or []):
                low_k = (k or "").strip().lower()
                if low_k in _read and low_k in _seen:
                    _dupes.append(low_k)
                _seen.add(low_k)
            if _dupes:
                sys.exit(f"REFUSED: {shown} names the column(s) "
                         f"{', '.join(sorted(set(_dupes)))} more than once in its header. "
                         f"`csv` keeps the LAST such column and this tool's line lookup "
                         f"names the FIRST, so the p value that would ship and the line "
                         f"it would be quoted to come from different columns -- a true "
                         f"number under a fabricated citation. Which column is the "
                         f"statistic is not determined by the file, so no value may be "
                         f"written from it. Give the columns distinct names.")
            # A FILE WHOSE COLUMNS ARE NOT RECOGNISED ANSWERS NOTHING, AND SAYING NOTHING
            # LOOKS LIKE "no matching analysis". A semicolon-separated export is the
            # common case: its whole header is one column named `df;r;p`.
            if not ("p" in _seen and ({"df", "r"} <= _seen or {"df", "t"} <= _seen
                                      or {"df1", "df2", "f"} <= _seen)):
                semi = any(";" in (k or "") or "\t" in (k or "") for k in rdr.fieldnames or [])
                sys.exit(f"REFUSED: {shown} has no usable columns. A reference file needs "
                         f"`p` together with `df`+`r`, `df`+`t` or `df1`+`df2`+`F`; this "
                         f"one has: {', '.join(repr(k) for k in rdr.fieldnames or [])}."
                         + (" It looks separated by semicolons or tabs: export it as "
                            "comma-separated, with a point as the decimal mark."
                            if semi else ""))
            prev = rdr.reader.line_num if rdr.fieldnames is not None else 0
            # WHICH COLUMN THE `p` IS, by the same normalisation `low` uses below. Not
            # assumed to be the last one: a reference file whose `p` is the FIRST column
            # and whose last column spans a newline would be cited to the wrong line by
            # any end-of-span rule.
            pcol = next((i for i, k in enumerate(rdr.fieldnames or [])
                         if (k or "").strip().lower() == "p"), None)
            for row in rdr:
                end = rdr.reader.line_num
                start = prev + 1
                prev = end
                # `k is not None`: THE UNNAMED REMAINDER IS NOT A COLUMN. A row with more
                # fields than the header (one trailing comma is enough) puts the extras
                # under `restkey=None` as a LIST, which `_num` cannot strip. The named
                # columns are mapped from the left and are unaffected.
                low = {k.strip().lower(): _num(v) for k, v in row.items()
                       if k is not None}
                p = low.get("p")
                if not p:
                    continue
                try:
                    pv = float(p)
                except ValueError:
                    unread.append((os.path.basename(shown), start, p))
                    continue
                # A PROBABILITY IS IN [0, 1]. Otherwise `NaN` ships as `p = nan`, `1.2` as
                # `p = 1.200` and a NEGATIVE p as `p < .001`, which looks plausible. A row
                # outside the interval is a broken reference file: refuse, do not publish.
                if not (0.0 <= pv <= 1.0) or pv != pv or pv in (float("inf"),
                                                                float("-inf")):
                    # COUNTED, NOT ONLY SKIPPED: a BROKEN reference file (for example a
                    # `p` column on a 0-100 scale) must not look like one holding no
                    # matching analysis.
                    dropped.append((shown, start, p))
                    continue
                # THE LINE THAT CARRIES THE `p`, inside the record's physical span. For an
                # ordinary one-line record this is the record itself and nothing changes.
                # THE COLUMN'S OWN LINE, FOUND BY PARSING RATHER THAN BY MATCHING. Every
                # earlier version searched the span for something that LOOKS like the
                # value — a record index, a substring, then a delimited cell — and each
                # one could be satisfied by a different column that happens to contain the
                # same digits. `_field_start_lines` asks where the `p` FIELD begins, which
                # no other column can answer. See that function for the three defects.
                cite, text = end, (raw[end - 1] if 0 < end <= len(raw) else "")
                if pcol is not None and 0 < start <= len(raw):
                    off = _field_start_lines(
                        "\n".join(raw[start - 1:min(end, len(raw))])).get(pcol)
                    # A SHORT ROW HAS NO SUCH FIELD, and the fallback then cites the span's
                    # last line exactly as before rather than inventing one.
                    if off is not None and 0 < start + off <= len(raw):
                        cite, text = start + off, raw[start + off - 1]
                where = (shown, cite, text)
                if low.get("df") and low.get("r"):
                    out.setdefault(("r", _df(low["df"])), []).append(
                        (low["r"], pv, path, row, where))
                elif low.get("df1") and low.get("df2") and low.get("f"):
                    out.setdefault(("F", _df(low["df1"]), _df(low["df2"])), []).append(
                        (low["f"], pv, path, row, where))
                elif low.get("df") and low.get("t"):
                    out.setdefault(("t", _df(low["df"])), []).append(
                        (low["t"], pv, path, row, where))
    if dropped:
        # NAMED, AND LOUD ENOUGH TO ACT ON: a `p` column on the wrong scale is an
        # authoring mistake, and silently returning `{}` would hide it.
        head = ", ".join(f"{f}:{n} p={v!r}" for f, n, v in dropped[:5])
        sys.exit(f"REFUSED: {len(dropped)} reference row(s) carry a `p` outside "
                 f"[0, 1] and were not loaded ({head}"
                 f"{', ...' if len(dropped) > 5 else ''}). A probability outside "
                 f"that interval is a broken reference file -- a `p` column on a "
                 f"0-100 scale, or a column misread -- and continuing would ship "
                 f"'Report the exact p from your analysis output' for every "
                 f"statistic those rows answer, with nothing saying why. Fix the "
                 f"file, or drop --reference for it.")
    if unread and F is not None:
        F.note(f"NOT-PEXACT-01 did not use {len(unread)} reference row(s) whose `p` is not "
               f"a plain number: "
               + "; ".join(f"{f} line {n} ({v[:20]!r})" for f, n, v in unread[:6])
               + ("; ..." if len(unread) > 6 else ""))
    return out


# U+2212 MINUS SIGN, U+2013 EN DASH, U+2010/2011 HYPHENS. A spreadsheet export, a LaTeX
# table and several R printers write one of these where a CSV reader expects ASCII `-`,
# and `float()` raises on every one, so the row would be dropped. `coherence.normalise`
# does the same to the DOCUMENT side.
_MINUS = str.maketrans({"−": "-", "–": "-", "‐": "-", "‑": "-",
                        " ": "", " ": "", " ": ""})


def _field_start_lines(text):
    """For ONE csv record's raw text, the 0-based physical line each field STARTS on.

    A CHARACTER SCAN, NOT A DELIMITER REGEX. A correction ships an exact p-value quoting
    the analysis line it came from, so a citation to a line that does not carry the number
    is a FABRICATED provenance under a TRUE value, and `provenance.unquoted` cannot catch
    it. Assuming one line per record, searching a line for the digits, or matching
    delimited cells with a regex all fail on quoted fields.

    Only the QUOTING STATE tells a delimiter from a character inside a field, so that is
    what this tracks. A QUOTE OPENS A FIELD ONLY AT THE FIELD'S START, which is `csv`'s own
    rule: an unquoted field may hold a literal quote.
    """
    starts, line, i, inq, field, at_start = {0: 0}, 0, 0, False, 0, True
    while i < len(text):
        c = text[i]
        if inq:
            if c == '"':
                if text[i + 1:i + 2] == '"':        # an escaped quote, still inside
                    i += 1
                else:
                    inq = False
            elif c == "\n":
                line += 1
        elif c == '"' and at_start:
            inq, at_start = True, False
        elif c == ",":
            field += 1
            starts[field] = line
            at_start = True
        elif c == "\n":
            line += 1
            at_start = True
        else:
            at_start = False
        i += 1
    return starts


def _num(v):
    """A reference cell, with typographic minus signs and thin spaces made ordinary."""
    return (v or "").strip().translate(_MINUS)


def _df(s):
    """The dict key for a degrees-of-freedom cell, canonical across SPELLINGS.

    `df=156.0` and a document printing `r(156)` are the SAME analysis; R and pandas both
    print a whole-numbered df as `156.0`.

    NUMERIC, NOT LOOSE: `156` and `157` stay different, and a genuinely fractional df
    (`38.4`) keeps its fraction. A non-numeric cell falls back to its own text rather
    than collapsing every unparseable df onto one key.
    """
    t = _num(s).replace(",", "")
    try:
        f = float(t)
    except (TypeError, ValueError):
        return t
    # `nan` AND `inf` PARSE AS FLOATS AND WOULD KILL THE STAGE: `int(nan)` raises
    # ValueError and `int(inf)` OverflowError. They fall back to their own text, which
    # matches no printed df.
    if f != f or f in (float("inf"), float("-inf")):
        return t
    return str(int(f)) if f == int(f) else repr(f)


def _p_from_reference(kind, s, ref):
    """The exact p the ANALYSIS holds for this printed statistic, or (None, why not).

    EVERY CANDIDATE MUST AGREE AT THREE DECIMALS — agreement, not uniqueness. On paragraph
    559 two rows, `control` and `control_0`, are the same analysis recorded twice with the
    identical `p = 0.03374`; refusing on a bare count would withhold a correction the data
    determines exactly, which is the defect this rule was written to fix in the numbers
    trace. Two rows that genuinely disagree are two analyses, and which one the sentence
    reports is not determined by the value — so nothing is written and the reason says so.
    """
    # `F(1, 38) < 1` states a bound, so it identifies no single analysis.
    if not ref or s["sop"] != "=":
        return None, None
    # `_df` ON BOTH SIDES. The document prints `r(156)` and a reference written by R or
    # pandas records `156.0`; keying on the raw strings made those different analyses and
    # the correction was lost. It is applied HERE as well as in `load_reference` because a
    # key canonicalised on one side only is the same bug with more code.
    if kind == "r":
        key = ("r", _df(s["df1"]))
    elif kind == "F":
        key = ("F", _df(s["df1"]), _df(s["df2"]))
    elif kind == "t":
        key = ("t", _df(s["df1"]))
    else:
        return None, None
    # Without its thousands commas: the reference file writes plain numbers.
    printed = s["stat"].replace(",", "")
    rows = ref.get(key) or []
    if not rows:
        return None, None
    # THE DOCUMENT'S COPY IS ROUNDED, so a row matches when it rounds to what is printed.
    #
    # SIGNED: `r(156) = -.17` and a reference row at `df=156, r=+.1723` are DIFFERENT
    # ANALYSES, and comparing `abs()` would write that row's p into the manuscript. `F` is
    # non-negative and its pattern captures no sign; `t` and `r` capture one, so comparing
    # signed is exact for all three.
    d = numfmt.dec(printed)
    want = _half_up(printed, d)
    if want is None:
        return None, None
    hits = [(v, p, path, row, where) for v, p, path, row, where in rows
            if _rounds_to(v, want, d)]
    if not hits:
        return None, None
    shown = {f"{p:.3f}" for _v, p, _path, _row, _w in hits}
    if len(shown) != 1:
        return None, (f"{len(hits)} analyses in the reference output print this same "
                      f"statistic and their p values disagree at three decimals "
                      f"({', '.join(sorted(shown))}), so which one this sentence reports "
                      f"is not determined by the value")
    p = hits[0][1]
    if p < 0.0005:
        return ("p < .001", hits[0]), None
    return (f"p = {p:.3f}".replace("0.", "."), hits[0]), None


def _half_up(v, d):
    """`v` quantized to `d` decimals the way APA rounds, or None if it is not a number.

    PYTHON'S `round()` IS BANKER'S ROUNDING: `round(0.125, 2)` is `0.12`, while APA,
    `numfmt.fmt_like` and `provenance._rounds_to` quantize `ROUND_HALF_UP` and give `.13`.
    The check and the formatter must agree about the digit.
    """
    try:
        return decimal.Decimal(str(v).strip()).quantize(
            decimal.Decimal(1).scaleb(-d), rounding=decimal.ROUND_HALF_UP)
    except (TypeError, ValueError, ArithmeticError):
        return None


def _rounds_to(v, want, d):
    """SIGNED, and HALF-UP.

    SIGNED: `abs()` would match a negative correlation to a positive one at the same df.
    HALF-UP: see `_half_up`; disagreeing about `.125` silently loses corrections.
    """
    got = _half_up(v, d)
    return got is not None and want is not None and got == want


NO_STATISTIC = ("no test statistic and degrees of freedom are printed with this p, "
                "so the exact value cannot be recomputed from the document")


def _exact_p(t, m, ref=None):
    """The exact p this inequality should carry, or (None, why not).

    THE INTERVAL IS THE REASON FOR REFUSING. The statistic beside the p is ROUNDED, so the
    p consistent with it is an INTERVAL (`coherence.recompute_p` is the one implementation
    and this imports it). A value is proposed only where BOTH ends round to the same three
    decimals; anything else would invent precision the document does not carry.
    """
    import coherence
    best = None
    for kind, pat in coherence.P_PATTERNS:
        for s in pat.finditer(t):
            # THE STATISTIC THAT GOVERNS *THIS* p, which is the one whose match CONTAINS
            # it. A sentence reporting two tests would otherwise take the first.
            if not (s.start() <= m.start() and m.end() <= s.end()):
                continue
            rng = coherence.recompute_p(kind, s)
            if rng is None:
                continue
            best = (kind, s, rng)
    if best is None:
        return None, NO_STATISTIC, None
    kind, s, (p_lo, p_hi) = best
    if p_hi < 0.001:
        return "p < .001", None, None
    # THE ANALYSIS OUTPUT ANSWERS EVERY CASE BELOW, WHERE IT IS SUPPLIED, and it is asked
    # FIRST because the two refusals underneath are only about what the DOCUMENT cannot
    # determine. Where the reference is absent, holds no row for this statistic, or holds
    # rows that disagree, the refusals stand and say which.
    got, why_ref = _p_from_reference(kind, s, ref)
    if got:
        return got[0], None, got[1]
    # A THRESHOLD INSIDE THE INTERVAL IS NOT A ROUNDING QUESTION. Where the consistent
    # values fall on both sides of .05 or .01, writing a single p — however well rounded —
    # states which side of a conventional threshold the result lands on, and the document
    # does not determine that. `P1` over `P3`, the same rule `COH-PVAL-01` follows.
    for edge in (0.05, 0.01):
        if p_lo < edge < p_hi:
            return None, (f"the consistent values straddle {str(edge).lstrip('0')} "
                          f"([{p_lo:.4f}, {p_hi:.4f}]), so a single p would decide which "
                          f"side of a conventional threshold this result falls on — which "
                          f"the printed statistic does not determine"), None
    # THREE DECIMALS. APA 7 §6.44 also permits two, but falling back to two produces
    # values like `p = .03`, which reads as a threshold rather than a result.
    lo_s, hi_s = f"{p_lo:.3f}", f"{p_hi:.3f}"
    if lo_s == hi_s and float(hi_s) > 0:
        return f"p = {hi_s.lstrip('0')}", None, None
    return None, (f"the statistic printed beside it is rounded, so p is the interval "
                  f"[{p_lo:.4f}, {p_hi:.4f}] — which does not round to one value at "
                  f"three decimals, so writing either end would invent precision "
                  f"the document does not carry"
                  + (f"; and {why_ref}"
                     if why_ref else
                     ". The reference output supplied with --reference holds no analysis "
                     "printing this statistic, so the exact p is not in anything this run "
                     "can read"
                     if ref else
                     ". The exact p is in the ANALYSIS OUTPUT, which this run was not "
                     "given: pass --reference <analysis.csv> and this finding becomes a "
                     "tracked change carrying the value")), None


def check_exact_p(paras, F, method_at=0, ref=None):
    """`NOT-PEXACT-01` — an inequality where APA 7 requires an exact p.

    AND NEVER ONE THE SENTENCE CREDITS TO ANOTHER WORK. A p value is a VALUE, so rewriting
    the ORIGINAL article's `p < .001` into an exact p recomputed from its own F would state
    a number that paper never published, as a tracked change the author can accept with
    one click. Under headings such as `Original article results` the finding is not raised.

    `NOT-ITALIC-01` is deliberately NOT gated this way: italicising `F` in a sentence that
    quotes another paper corrects THIS document's typography and states nothing about
    anybody's numbers.
    """
    import coherence
    for i, t in enumerate(normalised(paras)):
        if PROB_NOTE.search(t):
            continue                      # a table's probability note: correct APA 7
        links = _link_spans(t)
        for m in P_INEQUALITY.finditer(t):
            if _inside(links, m.start()):
                continue
            F.ran("NOT-PEXACT-01", para=i)
            op, printed = m.group(1), m.group(2)
            # `p = .000` IS WHAT SOFTWARE PRINTS FOR A SMALL p, not an exact value: no
            # probability of an observed result is zero.
            zero = not printed.strip("0.")
            if op == "=" and not zero:
                continue                  # already exact: counted, not flagged
            if op == "<" and printed.lstrip("0") == ".001":
                continue                  # the one inequality APA 7 allows
            if coherence._attribution(paras, i, m.start(), method_at) != "own":
                continue
            anchor = paras[i][m.start():m.end()]
            fixed, why_not, hit = _exact_p(t, m, ref)
            # A ZERO TO THREE DECIMALS OR MORE IS BELOW .0005, whatever the test was. With a
            # statistic beside it the statistic decides, because the two can disagree.
            from_zero = (zero and op == "=" and not fixed and numfmt.dec(printed) >= 3
                         and why_not == NO_STATISTIC
                         # `z = 1.20, p = .000` contradicts itself: nothing to rewrite
                         and not coherence.STAT_SHAPED.search(coherence._sentence_around(t, m.start())))
            if from_zero:
                fixed = "p < .001"
            if fixed == anchor:
                continue
            # WHERE THE VALUE ACTUALLY CAME FROM. A value read out of a reference CSV must
            # cite that file and quote its line, not claim it was recomputed from the
            # document (it is read from the file precisely BECAUSE the document does not
            # determine it). `provenance` checks the quote is really there.
            if fixed and hit:
                _v, _p, _path, _row, (rpath, rline, rtext) = hit
                # `rpath` AND NOT ITS BASENAME: the citation has to RESOLVE against
                # `--source-root`. The prose below uses the basename, which is what the
                # author reads.
                prov = {"source": "analysis",
                        "source_ref": f"{rpath}:{rline}",
                        "source_quote": rtext}
                verify = (f"Accept the change: the value is the p your own analysis "
                          f"output records for this statistic, at "
                          f"{os.path.basename(rpath)} line {rline}. The row is quoted "
                          f"above — check it against the analysis you ran.")
                evidence = (f"printed {anchor!r}; {os.path.basename(rpath)} line {rline} "
                            f"records this analysis as {rtext!r}, which gives {fixed}")
                derivation = (f"{fixed} is the `p` column of {os.path.basename(rpath)} "
                              f"line {rline}, matched to this sentence on the test "
                              f"statistic and degrees of freedom it prints; every "
                              f"reference row matching them agrees at three decimals")
            else:
                prov = {"source": "document",
                        "source_ref": f"{F.document}:para {i}",
                        "source_quote": anchor}
                verify = (f"Accept the change: {anchor!r} is a rounded value, and any p "
                          f"that rounds to it is below .001."
                          if from_zero else
                          "Accept the change: the value is recomputed from the test "
                          "statistic and degrees of freedom printed in this same "
                          "sentence."
                          if fixed else
                          f"Report the exact p from your analysis output. No value is "
                          f"proposed because {why_not} — writing one would be this tool "
                          f"inventing a number, which it may not do.")
                evidence = (f"printed {anchor!r}"
                            + ("; a p printed as zero to three decimals is below .0005"
                               if from_zero else
                               f"; the statistic printed with it gives {fixed}" if fixed
                               else f"; {why_not}"))
                derivation = (f"{fixed} holds for every p that rounds to the printed value"
                              if from_zero else
                              f"{fixed} is recomputed from the test statistic and degrees "
                              f"of freedom printed in this same sentence, by the same "
                              f"interval method `COH-PVAL-01` uses; both ends of the "
                              f"consistent interval round to it at three decimals"
                              if fixed else None)
            F.add("NOT-PEXACT-01", "should", i, anchor,
                  f"an inexact p value ({anchor!r}) where APA 7 requires the exact value",
                  ("APA 7 §6.44: report exact p values to two or three decimals. "
                   "`p < .001` is the single conventional inequality it keeps, because "
                   "below that the exact value carries no information a reader uses. "
                   "An inequality above it hides how far the result is from the "
                   "threshold, which is the whole of what a p value tells anybody."),
                  evidence, verify,
                  replace=fixed, at=m.start(), layer="1-notation",
                  derivation=derivation, **prov)


# Spans where an unspaced operator is CORRECT and respacing it is corruption. A URL is
# not prose, and neither is a line of R.
#
# AN ADDRESS NEEDS NO SCHEME: `example.com/search?id=42` is a link too. A bare host is
# recognised by the slash or query after its top-level name, so `t.test(x = 3)` is not one.
URLISH = re.compile(r"(?:https?://|www\.|doi\.org/|osf\.io/)\S+"
                    r"|\b(?:[\w-]+\.)+[a-z]{2,}(?::\d+)?(?:[/?#]\S*)"
                    r"|\b10\.\d{4,}/\S+|\S*[?&][\w.-]+=\S*"
                    r"|\b(?:[\w-]+\.)+(?:com|org|net|edu|io|gov)\b", re.I)


def _link_spans(t):
    """Where the addresses are. No check in this file may rewrite a character inside one."""
    return [m.span() for m in URLISH.finditer(t)]


def _inside(spans, at):
    return any(lo <= at < hi for lo, hi in spans)


def check_spacing(paras, F):
    for i, t in enumerate(normalised(paras)):
        links = _link_spans(t)
        for m in NO_SPACE.finditer(t):
            word = 1 if m.group(1) else 2
            if m.group(word).lower() in ("no", "if", "as"):
                continue
            # INSIDE A URL, `?id=42` IS THE ADDRESS. Respacing it to `?id = 42` breaks the
            # link, and this check emits a `replace`.
            if _inside(links, m.start()):
                continue
            # `n<-100` IS R'S ASSIGNMENT OPERATOR, and `n < -100` is a comparison against
            # a negative number: a different statement, proposed as a tracked change. A
            # genuine "d < -0.42" carries its spaces and is skipped below as already
            # spaced; an unspaced `<` immediately followed by a negative number is
            # assignment far more often than it is prose.
            if not m.group(3) and m.group(4) == "<" and m.group(6).startswith("-"):
                continue
            F.ran("NOT-SPACE-01", para=i)
            if m.group(3) and m.group(5):
                continue                   # already spaced: counted, not flagged
            raw = paras[i][m.start():m.end()]
            # THE REPLACEMENT IS BUILT FROM THE RAW TEXT, NOT THE NORMALISED CAPTURE.
            # `normalise` folds U+2212 MINUS to a hyphen and curly quotes to straight ones
            # so that matching works; building the replacement out of those groups handed
            # the author a tracked change that also retypes their characters. Invisible to
            # preservation.py, which compares the rejected view — where the author's
            # original characters are exactly what sits.
            def raw_group(k):
                return paras[i][m.start(k):m.end(k)]
            F.add("NOT-SPACE-01", "should", i, raw,
                  "an operator with no space around it",
                  "APA 7 spaces mathematical operators as it spaces words.",
                  f"printed {m.group(0)!r}",
                  "Space both sides of the operator.",
                  replace=f"{raw_group(word)} {raw_group(4)} {raw_group(6)}", at=m.start(),
                  source="document", source_ref=f"{F.document}:para {i}",
                  source_quote=raw, layer="1-notation")


# Pairs that name ONE entity two ways. Only unambiguous pairs belong here: a checker
# that guesses at synonyms manufactures findings about the author's vocabulary.
#
# THE THIRD FIELD SAYS WHO DECIDES. `style` means either spelling is correct English and
# the MANUSCRIPT'S OWN MAJORITY wins; `correctness` means one of them is simply wrong (a
# misspelled proper noun) and the canonical form wins whatever the count. Without the
# distinction a manuscript writing one form forty times and the other twice could get
# forty tracked changes rewriting the forty to match the two. `comment` means the variant is
# an incomplete name that the canonical form cannot simply replace: `Amazon Turk (MTurk)`
# would become `MTurk (MTurk)`. It is reported and nothing is written.
TERMS = [
    # CASE IS THE DISTINCTION for several of these, so matching is CASE-SENSITIVE.
    # Under re.I the variant for "MTurk" matched the CORRECT spelling, so the check
    # flagged every properly spelled occurrence in the manuscript -- a linter
    # complaining about the very form it is asking for. Caught by its own unit test.
    (r"\bMTurk\b", r"\bM[Tt]uck\b|\bMturk\b|\bmturk\b", "correctness"),
    (r"\bMTurk\b", r"\bAmazon Turk\b", "comment"),
    (r"\bfirst-person\b", r"\b1-?st[ -]person\b", "correctness"),
    (r"\bthird-person\b", r"\b3-?rd[ -]person\b", "correctness"),
    (r"\bpre-registration\b", r"\bpreregistration\b", "style"),
    (r"\bperspective-taking\b", r"\bperspective taking\b", "style"),
]


def literal_of(pattern):
    """The plain string a `\\bword\\b` pattern matches, or None if it matches several.

    A replacement has to be TEXT. Stripping `\\b` off an alternation such as
    `\\bMTuck\\b|\\bMturk\\b` leaves `MTuck|Mturk`, which as a tracked change proposes
    typing a pipe character into the manuscript.
    """
    bare = re.sub(r"\\b", "", pattern)
    return None if re.search(r"[|\[\]()?*+.^$\\{}]", bare) else bare


def check_terms(paras, F):
    """The same thing called two names. Only reported when BOTH forms occur."""
    # A CITED TITLE AND AN ADDRESS KEEP THEIR OWN SPELLING. Both are blanked, one character
    # for one, so they neither vote on the majority form nor get rewritten to it.
    import sections
    npars = normalised(paras)
    lo, hi = sections.sections(npars).get("references", (0, 0))
    npars = ["" if lo <= i < hi else URLISH.sub(lambda m: " " * len(m.group(0)), t)
             for i, t in enumerate(npars)]
    text = "\n".join(npars)
    for canon, variant, kind in TERMS:
        a = re.findall(canon, text)
        b = re.findall(variant, text)
        # NO PARAGRAPH: this check asks whether the WHOLE document uses both names, so
        # there is no one paragraph it examined. Counted unplaced rather than charged to
        # a paragraph it did not read.
        F.ran("NOT-TERM-01")
        if not (a and b):
            continue
        # WHICH FORM WINS, AND WHY — stated, because the author is being asked to accept a
        # tracked change over their own prose.
        if kind == "style" and len(b) > len(a):
            drop, keep_pat, target = canon, variant, "the majority form in this manuscript"
            n_keep, n_drop = len(b), len(a)
        else:
            drop, keep_pat, target = variant, canon, (
                "the canonical spelling" if kind in ("correctness", "comment")
                else "the majority form in this manuscript")
            n_keep, n_drop = len(a), len(b)
        replacement = None if kind == "comment" else literal_of(keep_pat)
        # EVERY INSTANCE, EVERYWHERE. This was `re.search` (one match per paragraph)
        # followed by a `break` (one PARAGRAPH per term pair), so a manuscript writing
        # "perspective taking" in forty places produced exactly ONE finding and the
        # author was never shown the other thirty-nine. A consistency check that reports
        # one instance of an inconsistency has not reported the inconsistency.
        # WHERE THE KEPT FORM ACTUALLY IS. The correction's value comes from the
        # manuscript's own usage, so the comment quotes the sentence that uses it rather
        # than asserting a majority the author would have to go and count. `None` when the
        # kept form occurs only in a part this checker did not read, which is a real
        # possibility and must not be papered over with a fabricated citation.
        keep_at = next(((j, p) for j, p in enumerate(npars) if re.search(keep_pat, p)),
                       (None, None))
        for i, t in enumerate(npars):
            for m in re.finditer(drop, t):
                km = re.search(keep_pat, keep_at[1]) if keep_at[1] else None
                F.add("NOT-TERM-01", "should", i, paras[i][m.start():m.end()],
                      "the same entity is named two ways in this manuscript"
                      + ("" if replacement else
                         "; the full name is Amazon Mechanical Turk, so no replacement is "
                         "proposed" if kind == "comment"
                         else "; the form to keep is written several ways, so no "
                              "replacement is proposed"),
                      ("One spelling per entity. Two spellings make the text unsearchable "
                       "and suggest two things where there is one."),
                      f"{n_keep} occurrence(s) of {target} and {n_drop} of this one",
                      f"Apply {replacement!r} throughout." if replacement
                      else "Apply one form throughout.",
                      replace=replacement, at=m.start(),
                      source="document" if replacement and km else None,
                      source_ref=(f"{F.document}:para {keep_at[0]}"
                                  if replacement and km else None),
                      # The paragraph that uses the form being kept, quoted. `raw`, not
                      # normalised: the gate compares against the document's own
                      # characters, and `normalise` folds several of them.
                      source_quote=(paras[keep_at[0]][max(0, km.start() - 30):km.end() + 30]
                                    if replacement and km else None),
                      layer="1-notation")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc", required=True)
    ap.add_argument("--json")
    ap.add_argument("--emit-edits")
    ap.add_argument("--max-findings", type=int, default=None)
    ap.add_argument("--reference", action="append", default=[], metavar="CSV",
                    help="the ANALYSIS OUTPUT, as a CSV carrying one row per analysis "
                         "with its `p` and the statistic that identifies it "
                         "(`df`+`r`, `df1`+`df2`+`F`, or `df`+`t`). Repeatable. "
                         "Without it `NOT-PEXACT-01` cannot write a p the printed "
                         "statistic does not determine, and only asks the author for it. "
                         "See `load_reference`.")
    # `--only` RUNS SELECTED CHECKS ALONE. `NOT-ITALIC-01` is the class where a checker
    # beats a model reader: it reads `w:rPr` run by run across the whole document. It also
    # cannot write a wrong value (it emits a `format` operation, never a `replace`), so it
    # can be added to a review by itself.
    ap.add_argument("--only", action="append", default=[], metavar="CHECK",
                    help="run only these checks (repeatable), e.g. --only NOT-ITALIC-01. "
                         "Default: all five. An unknown name is a REFUSAL, never a silent "
                         "no-op -- a typo that ran nothing would report a clean document.")
    ap.add_argument("--source-root", metavar="DIR",
                    help="the directory a `source_ref` is written relative to — the SAME "
                         "one given to redline.py as `--source-root`, because that is what "
                         "`provenance.unquoted` joins a citation onto. Without it a "
                         "`--reference` citation is written as an ABSOLUTE path, which "
                         "still resolves; it is never written as a bare filename, which "
                         "would not.")
    a = ap.parse_args()

    doc = docxtext.Doc(a.doc)
    paras = doc.paras
    F = Findings(os.path.basename(a.doc))
    # THE METHOD BOUNDARY the attribution rule reads. A document with no Method heading
    # contributes 0; `_attribution` then falls through to the outline and to the
    # in-sentence citation test.
    import sections as _sections
    method_at = _sections.sections(paras).get("method", (0, 0))[0]
    RUNNABLE = {
        "NOT-ITALIC-01": lambda: check_italics(a.doc, F),
        "NOT-ZERO-01": lambda: check_leading_zero(paras, F),
        "NOT-PEXACT-01": lambda: check_exact_p(
            paras, F, method_at, load_reference(a.reference, a.source_root, F)),
        "NOT-SPACE-01": lambda: check_spacing(paras, F),
        "NOT-TERM-01": lambda: check_terms(paras, F),
    }
    unknown = [c for c in a.only if c not in RUNNABLE]
    if unknown:
        sys.exit(f"REFUSED: --only names {', '.join(unknown)}, which is not a check here. "
                 f"Known: {', '.join(sorted(RUNNABLE))}. A name that ran nothing would "
                 f"print a clean document.")
    for name, fn in RUNNABLE.items():
        if not a.only or name in a.only:
            fn()

    by_check = Counter(r["check"] for r in F.rows)
    by_sev = Counter(r["severity"] for r in F.rows)
    print(f"document : {a.doc}")
    for line in doc.manifest_lines():
        print(line)
    print(f"\n{'check':<18}{'candidates':>11}{'findings':>10}")
    # EVERY CHECK THIS TOOL CAN RUN, written into the JSON so the driver can
    # compare DECLARED against EXAMINED. A candidate count of zero is visible;
    # an ABSENT key is not, and absent is what a check that returned before its
    # first `F.ran` looks like.
    ALL_CHECKS = ("NOT-ITALIC-01", "NOT-ZERO-01", "NOT-TERM-01", "NOT-SPACE-01",
                  "NOT-PEXACT-01")
    for c in ALL_CHECKS:
        print(f"  {c:<16}{F.checked.get(c, 0):>11}{by_check.get(c, 0):>10}"
              f"{'   <- extracted nothing' if not F.checked.get(c) else ''}")
    print(f"\nfindings: {len(F.rows)}  (must={by_sev.get('must',0)} "
          f"should={by_sev.get('should',0)} flag={by_sev.get('flag',0)})")
    if F.notes:
        print(f"\nLIMITS OF THIS RUN ({len(F.notes)}):")
        for n in F.notes:
            print(f"  ! {n}")
    if F.remarks:
        print(f"\nNOTES ({len(F.remarks)}):")
        for n in F.remarks:
            print(f"  - {n}")

    # A NOTATION REPORT IS THE ONE MOST LIKELY TO BE AN UNDIFFERENTIATED DUMP, because
    # its findings are numerous and individually trivial. Group them: the author fixes a
    # CLASS in one pass, and a list of 300 identical lines hides the two that matter.
    if F.rows:
        print("\nby class, most frequent first — fix a class at a time:")
        for c, n in by_check.most_common():
            ex = next(r for r in F.rows if r["check"] == c)
            print(f"  {c:<16} {n:>4}   e.g. para {ex['para']}: {ex['text'][:60]!r}")

    # THE EDITS ARE BUILT FIRST, so that anything the emitter learns (above all, a finding
    # it could NOT anchor) is in `F.notes` before the JSON serialises them.
    if a.emit_edits:
        import yaml
        # ONE FINDING, ONE PLACE — see the note in coherence.py's emitter. An `all: true`
        # edit here was the worst of the three: NOT-ITALIC-01 anchors on a fragment of one
        # run (`p =`), so the group commented on every paragraph containing that fragment,
        # including every correctly italicised one.
        edits, unanchored = [], []
        place = docxtext.Anchors(paras)
        for n, r in enumerate(F.rows, 1):
            wanted = r["find"]
            anchor, why_not = place.fields(r)
            if r["find"] != wanted:
                # MOVED TO ANOTHER SPAN, SO IT IS A COMMENT ONLY: a format operation left on
                # the row would restyle text this check never looked at.
                r["format"] = None
            if anchor is None:
                unanchored.append((r["check"], r["para"],
                                   f'{(r["find"] or "")[:50]} — {why_not}'))
                continue
            e = {"id": f"{r['check']}-{n:03d}",
                 "tier": {"must": 1, "should": 2, "flag": 3}[r["severity"]],
                 "find": r["find"], **anchor, "what": r["what"], "why": r["why"],
                 "evidence": r["evidence"], "remedy": r["verify"]}
            # EVERY EDIT NAMES ITS LAYER. The layer is the Word revision author, and an
            # edit without one cannot be filtered in the review pane. A finding that set
            # its own keeps it; `carry` runs after and wins.
            e["layer"] = "1-notation"
            provenance.carry(e, r)
            if r["replace"] is not None:      # "" is a DELETION, not "no replacement"
                e["replace"] = r["replace"]
            # A PURE FORMATTING OPERATION IS PART I-A BAND 5, BY CONSTRUCTION: an edit that
            # carries a `format` and no `replace` changes no character of the text. It is
            # stamped here because these edits are written separately and merged in later,
            # so nothing else bands them.
            if e.get("format") is not None and e.get("replace") is None:
                e["band"] = 5
            edits.append(e)
        os.makedirs(os.path.dirname(a.emit_edits) or ".", exist_ok=True)
        with open(a.emit_edits, "w", encoding="utf-8") as f:
            yaml.safe_dump(edits, f, sort_keys=False, allow_unicode=True, width=100)
        print(f"-> {a.emit_edits}  ({len(edits)} proposed tracked changes)")
        if unanchored:
            F.note(f"{len(unanchored)} finding(s) could NOT be anchored and are "
                   f"REPORT-ONLY — they will NOT appear in the review copy")
            print(f"   ! {len(unanchored)} finding(s) could NOT be anchored and are in "
                  f"the JSON only:")
            for check, para, txt in unanchored[:10]:
                print(f"     - {check} para {para}: {txt!r}")

    if a.json:
        os.makedirs(os.path.dirname(a.json) or ".", exist_ok=True)
        json.dump({"document": a.doc, "checks": list(ALL_CHECKS),
                   "candidates": dict(F.checked),
                   "examined_paras": F.examined.payload(),
                   "limits": F.notes, "notes": F.remarks, "findings": F.rows},
                  open(a.json, "w", encoding="utf-8"), indent=1)
        print(f"\n-> {a.json}")

    if a.max_findings is not None and by_sev.get("must", 0) > a.max_findings:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
