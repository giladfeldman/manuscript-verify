"""Stage 3 — cross-section coherence. The defects a numbers trace structurally cannot see.

WHY THIS EXISTS
    A numbers trace can give every statistic a verdict, be right about all of them, and
    still miss whole defect classes, because in each case NO NUMBER IS WRONG:

      * a rebuild drops the hypotheses table, leaving the Results referring to hypotheses
        that nothing states;
      * replication-outcome labels contradict the criteria the manuscript itself reproduces;
      * the Method describes an instrument that no analysis uses;
      * table notes declare a confidence level the tables' statistic cannot take.

    Every check here is deterministic and evidence-bearing: it reports the paragraph, the
    exact text, and what it compared against. Nothing here is a judgment call, and nothing
    here is a style preference.

EVERY FINDING SHIPS AS A PROPOSED TRACKED CHANGE.
    `--emit-edits` writes an edits.yaml consumable by redline.py, so a coherence finding
    reaches the author as a Word tracked change with an anchored comment, not as a line in
    a report they have to transcribe. A check that only prints is a check the author has to
    do twice.

CHECKS
    COH-PVAL-01    recompute p from the reported test statistic and df (statcheck-style),
                   and separately flag when the recomputation crosses alpha
    COH-DF-01      reported df2 disagrees with the sample size stated in the same table
    COH-CILEVEL-01 the CI level printed for a statistic is not the level that statistic takes
    COH-HYP-01     hypotheses referenced in the body but never stated, and vice versa
    COH-XREF-01    table/figure cross-references without a caption, captions never
                   referenced, and gaps in the numbering
    COH-ABSTRACT-01 a statistic in the Abstract that appears nowhere in the body
    COH-CAUSAL-01  causal verbs, reported WITH CONTEXT for adjudication, never asserted

Usage:
    python coherence.py --doc M.docx [--json out.json] [--emit-edits edits.yaml]
                        [--alpha .05] [--max-findings N]
"""
import argparse, json, os, re, sys
from collections import Counter, defaultdict

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):   # a stream that cannot be reconfigured
    pass
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

try:
    from scipy import stats as _st
except ImportError:                                              # pragma: no cover
    _st = None


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import docxtext                                                  # noqa: E402
import examined                                                  # noqa: E402
import provenance                                                # noqa: E402
import effectsize_ci                                             # noqa: E402
import numfmt                                                    # noqa: E402
import sections                                                  # noqa: E402



# A CROSS-REFERENCE IS SEPARATED BY A SPACE, NEVER BY A TAB OR A LINE BREAK. `docxtext`
# renders both, so a table-of-contents line such as `\tExtra Material\tFigures\t99` would
# read under `\s+` as a reference to "Figure 99". A tab is a leader or a cell boundary and
# a `w:br` is a hard line break; neither is how anybody writes "see Table 5".
#
# ONE DEFINITION, TWO CALL SITES (the companion-document pass and this document's), so a
# narrowing cannot be applied to only one of them.
# THE SERIAL COMMA IS ONE SEPARATOR: `Tables 1-6, and 8` must not stop at the comma, or
# Table 8 is reported as never referred to.
#
# A LABEL MAY CARRY A LETTER: supplements number `Table S1` and appendices `Table A2`.
_LABEL_NO = r"(?:(?!to\d)[A-Z]{1,2})?\d+"
XREF_RE = re.compile(
    r"\b(Table|Figure|Fig)(s?)\.?[  ]+"
    rf"({_LABEL_NO}(?:[  ]*(?:,[  ]*(?:and|&)|,|and|to|-|–|&)[  ]*{_LABEL_NO})*)", re.I)


def paragraphs(path):
    """Every story of the document, document.xml first — see docxtext for why."""
    return docxtext.Doc(path).paras


def part_spans(paras, parts):
    """For each paragraph, the (start, end) of its own part — the clamp for any window.

    A CHECK'S WINDOW MUST NOT CROSS A STORY BOUNDARY. Once footnotes, endnotes and
    headers are read, a flat paragraph list makes a footnote look like it is forty
    paragraphs after the last body sentence, so a footnote's "N = 200" could govern a
    body F statistic and a header could bound a table note's scope. Distance between
    stories is not distance in the manuscript.

    `parts=None` means a plain list of paragraphs with no story structure, which is what
    every unit test passes and what a single-part document amounts to.
    """
    if parts is None:
        return [(0, len(paras))] * len(paras)
    spans, i = [], 0
    while i < len(parts):
        j = i
        while j < len(parts) and parts[j] == parts[i]:
            j += 1
        spans += [(i, j)] * (j - i)
        i = j
    return spans


# ------------------------------------------------------------------------- typography
# WHAT WORD ACTUALLY PUTS IN THE FILE IS NOT WHAT THE REGEX AUTHOR TYPED.
# Word renders eta-squared as U+00B2, not the digit 2; autocorrects "-2.50" to a real
# MINUS SIGN; and writes ranges with a non-breaking hyphen. Matching only the ASCII forms
# means `η²p`, `χ²`, `R²`, `t(38) = −2.50` and "Tables 1‑3" produce no candidate at all
# on a real .docx while the check still passes its gate.
# EVERY MAPPING IS ONE CHARACTER TO ONE CHARACTER, and `normalise` asserts it. That is
# the whole design: offsets into the normalised text index the RAW text identically, so
# a match found on normalised text can cut its anchor out of the raw paragraph. The
# anchor has to be raw, because redline.py locates it by plain substring search inside
# the .docx -- an anchor reading "2" where the document holds "²" can never apply.
TYPO = str.maketrans({
    "²": "2", "³": "3",                    # superscript two / three
    "−": "-", "–": "-", "—": "-", "‑": "-",  # minus, en/em dash, nb hyphen
    " ": " ", " ": " ", " ": " ",     # (narrow) no-break space, thin space
    "’": "'", "‘": "'", "′": "'",
})


# A SUPERSCRIPT RIGHT AFTER A DIGIT IS A FOOTNOTE MARKER OR AN EXPONENT, NEVER A FURTHER
# DIGIT: folding it to `2` would read `p = .03²` as `.032`. It becomes a space, so the
# number ends where the author ended it.
SUPER_AFTER_DIGIT = re.compile(r"(?<=\d)[²³]")


def normalise(s):
    out = SUPER_AFTER_DIGIT.sub(" ", s).translate(TYPO)
    assert len(out) == len(s), (
        "typographic normalisation must be strictly 1:1 -- otherwise every anchor "
        "offset shifts and findings anchor on the wrong text")
    return out


def normalised(paras):
    return [normalise(t) for t in paras]


def dec(s):
    return numfmt.dec(s)


def val(s):
    """The printed number as a float. Raises ValueError where the text is not a number."""
    d = numfmt.number(s)
    if d is None:
        raise ValueError(f"not a printed number: {s!r}")
    return float(d)


# --------------------------------------------------------------------------- findings
class Findings:
    def __init__(self, document=None):
        # THE DOCUMENT'S NAME, so a finding whose correction is sourced from the manuscript
        # itself can cite it by name and paragraph. A citation reading "this document" is
        # not one the author can follow once the comment is exported or pasted.
        self.document = document or "this document"
        self.rows = []
        self.checked = Counter()
        # Things a check could NOT establish. A scope it failed to resolve, a document
        # it could not bound -- anything that makes a clean result mean less than it
        # looks. These are printed with the run and written into the JSON, because a
        # guess made silently is indistinguishable from a fact.
        self.notes = []
        # Explanations that take nothing away from the result: how a boundary was chosen,
        # what a check leaves out on purpose. Kept apart from `notes`, because the coverage
        # report reads those as things that were NOT established.
        self.remarks = []
        # WHERE each check found its candidates — see `examined.py`.
        self.examined = examined.Examined()

    def add(self, check, severity, para, text, what, why, evidence, verify,
            find=None, replace=None, at=None, block=None, all=False,
            source=None, source_ref=None, source_quote=None,
            alternatives=None, layer=None, derivation=None, fmt=None,
            choice=None, option=None):
        # PROVENANCE, WHEN THIS FINDING PROPOSES A CHANGE. `source` / `source_ref` /
        # `source_quote` are what let a correction ship at all: redline refuses a `replace`
        # that cannot quote where its value came from. `layer` is the Word revision author,
        # set per FINDING and not per file, because one checker emits both the determinate
        # and the adjudicable kind. Named in `provenance.CARRIED`, and copied onto the edit
        # by `provenance.carry` — a field a checker sets and an emitter drops is data
        # written to nowhere, which passes every unit test there is.
        # `at` IS WHICH MATCH, and (find, occurrence) is an ADDRESS no two findings may
        # share -- see docxtext.Anchors. A check that walks matches passes `m.start()`;
        # one that cannot say which instance it means passes nothing and its second
        # finding in that paragraph is reported REPORT-ONLY instead of silently merged
        # into the first.
        self.rows.append(dict(check=check, severity=severity, para=para, text=text,
                              what=what, why=why, evidence=evidence, verify=verify,
                              find=find if find is not None else text, replace=replace,
                              at=at,
                              # A BLOCK EDIT AND AN ALL-OCCURRENCES EDIT ARE CHANGES THIS
                              # STAGE MAKES. `COH-XREF-01` deletes an uncited exhibit,
                              # inserts a collective statement, and renumbers every
                              # cross-reference past a gap, none of which a `replace` on
                              # one occurrence can express. A field a checker sets and an
                              # emitter drops is data written to nowhere.
                              block=block, all=all,
                              source=source, source_ref=source_ref,
                              source_quote=source_quote,
                              alternatives=alternatives, layer=layer,
                              # Which choice group this repair belongs to, and what THIS
                              # candidate does. Carried by `provenance.CARRIED` onto the edit.
                              choice=choice, option=option,
                              # A COMPUTED CORRECTION HAS TO BE ABLE TO SAY SO. Without a
                              # `derivation` parameter `provenance.carry` has nothing to
                              # copy and every recomputed interval is REFUSED BY
                              # the merge step, which then fails the whole review copy.
                              derivation=derivation,
                              # A FORMATTING CHANGE IS A CHANGE. `fmt` is `{op, span}`;
                              # redline emits it as a `w:rPrChange`, which rejects back to
                              # the source. Named in `provenance.CARRIED` like every other
                              # field an emitter must not drop.
                              format=fmt))

    def ran(self, check, n=1, para=None, parsed=True):
        """A CANDIDATE, AND WHERE IT WAS.

        A candidate count tells "found nothing" from "looked at nothing" for a WHOLE CHECK.
        It is blind to a check with a non-zero count that examined a few percent of the
        document. `para` is the missing unit, read by the coverage accounting. A site that
        cannot name a paragraph passes None and is counted as unplaced rather than credited
        to paragraph 0.

        `parsed=False` mirrors the `ran` convention, and `notation.check_italics` is why
        it exists here: with `para=None` it records the CANDIDATE COUNT and no paragraph at
        all, because `examined.saw` returns before touching `unplaced` when nothing was
        extracted. That is the shape an OBJECT check needs for a unit it examined and found
        no candidate in: the count must survive (an absent key is not a zero) and the
        paragraph must not be recorded (a silence there is not an answer).
        """
        self.checked[check] += n
        self.examined.saw(check, para, extracted=parsed)

    def read(self, check, para):
        """THIS CHECK READ THIS PARAGRAPH AND ANSWERED, without extracting a candidate.

        A PROSE check's unit is the paragraph, so a paragraph
        it read and did not match is a checked silence that may refute a claim; an OBJECT
        check's unit is the quantity it parses, and a paragraph holding none was never in
        its scope. This records the first WITHOUT touching the candidate counter, which is
        how a regex that has died gets noticed.
        """
        self.examined.saw(check, para, extracted=False)

    def note(self, msg):
        self.notes.append(msg)

    def remark(self, msg):
        self.remarks.append(msg)


# --------------------------------------------------------------------------- p-values
# A reported test statistic, its df, and its p value are three numbers with one degree of
# freedom between them: given the statistic and the df, p is determined. Recomputing it is
# the single highest-yield deterministic check on any results section, and it needs no
# access to the data at all.
# df MAY BE FRACTIONAL. R's `oneway.test` and `t.test(var.equal = FALSE)` (the DEFAULT
# t-test) return Welch-corrected degrees of freedom, so a manuscript that corrects for
# unequal variances prints `t(38.4)` or `F(1, 42.31)`. Demanding `\d+` would skip those
# statistics with nothing recording it.
#
# EVERY NUMBER IS READ WHOLE OR NOT AT ALL. `p = 2.9e-4` read as `2.9`, or `F = 1,024` as
# `1`, is a wrong number this tool then objects to. So a number may carry thousands commas
# or an exponent, and `_END` refuses a match that stops in the middle of one (a decimal
# comma such as `p = 0,017` included). What is refused is counted in the run's limits.
_EXP = r"(?:[eE][-+]?\d+|\s*[x×*·]\s*10\s*(?:\^\s*[-+]?\d+|[-+⁻][\d⁰¹⁴-⁹]+))?"
_THOUSANDS = r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?"
_NUM = rf"(?:{_THOUSANDS}|\d*\.?\d+){_EXP}"
_END = r"(?!\d|[.,]\d|[eE][-+]?\d|\s*[x×*·]\s*10|\^|(?<=10)[-+⁻][\d⁰¹⁴-⁹])"
_OP = r"<=|>=|[<>=≤≥]"
_DF = rf"(?:{_THOUSANDS}|\d+(?:\.\d+)?)"
# APA PRINTS THE df IN SQUARE BRACKETS when the whole report is already in parentheses.
_OPEN, _CLOSE = r"\s*[(\[]\s*(?:df\s*=\s*)?", r"\s*[)\]]\s*"
_F_DF = _OPEN + rf"(?P<df1>\d+(?:\.\d+)?)\s*,\s*(?P<df2>{_DF})" + _CLOSE
# `χ2(1, N = 200)` IS THE APA FORM: the sample size travels inside the parenthesis.
_CHI = r"(?:χ|\b[Cc]hi|(?<!\w)X(?=\s*2))\s*-?\s*(?:2|squared?)?"
# THE p MUST STAND ALONE. Without the boundary the `p` of `η2p = .14` is read as a p value.
# The text between the statistic and its p may not run into another sentence.
# NOR INTO ANOTHER TEST: in `t(38) = 0.20; gender did, p < .01` the p is gender's. Such a p
# is counted as unchecked. `; p = .84` and `; d = 0.06, p = .84` still belong to the t.
_NEXT_TEST = (r"(?!;(?!\s*[^\s;,]{1,6}\s*[(<>=≤≥]))"
              r"(?!\b(?:but|whereas|while|although|and\s+(?:the|an?)|correlation|(?<!tailed\s)(?<!sided\s)tests?"
              r"|Mann|Fisher|Wilcoxon|Sobel|Kruskal|Friedman|McNemar)\b)"
              r"(?!(?<![A-Za-z])(?:[zZUWHQFtX]|χ)\s?[2²]?\s*(?:[(\[][^()\[\]]{0,40}[)\]])?\s*[<>=≤≥])")     # `z = 4.00, p < .001`: the p is z's
# `p < 10^-4`: a power of ten with nothing before it.
_TEN = r"10\s*(?:\^\s*[-+]?\d+|[-+⁻][\d⁰¹⁴-⁹]+)"
_P = (rf"(?:(?![.!?]\s+[A-Z])(?![Ftr]\[){_NEXT_TEST}[^)]){{0,40}}?(?<!\w)(?P<claim>(?P<sym>[pP](?:[ -]values?)?)\s*"
      rf"(?P<op>{_OP})\s*(?P<p>{_TEN}|\d*\.?\d+{_EXP}){_END})")


def _stat(sign="", loose=""):
    return rf"(?P<sop>{_OP})\s*{loose}(?P<stat>{sign}{_NUM}){_END}"


P_PATTERNS = [
    ("F", re.compile(r"\bF" + _F_DF + _stat() + _P)),
    ("t", re.compile(r"\bt" + _OPEN + rf"(?P<df1>{_DF})" + _CLOSE + _stat("-?", "(?:-\\s+)?") + _P)),      # `= - 0.20`: the sign is not needed
    ("r", re.compile(r"\br" + _OPEN + rf"(?P<df1>{_DF})" + _CLOSE + _stat("-?", "(?:-\\s+)?") + _P)),
    ("chi2", re.compile(_CHI + _OPEN + rf"(?P<df1>{_DF})\s*(?:,\s*[Nn]\s*=\s*{_DF})?"
                        + _CLOSE + _stat() + _P)),
]
# LOOSE, AND ONLY EVER USED TO COUNT: a p value, and a test statistic in any notation. A p
# printed after a statistic that no pattern above read is reported as unchecked.
P_SHAPED = re.compile(
    r"(?<!\w)[pP]s?(?:[ _-]?(?:values?|two|one|adj|bonf|unc|holm|corr|fdr|tukey|perm)[\w-]*)*"
    r"(?:\s*\([^()]{1,20}\))?\s*(?:<=|>=|[<>=≤≥≈~]|(?:of|was|is|were)\b)\s*-?\.?\d", re.I)
STAT_SHAPED = re.compile(
    r"(?<![A-Za-z])(?:[FtrzZUHWQ]|χ|[Cc]hi|X(?=\s*2))s?(?:\s*-?\s*(?:2|squared?))?"
    r"\s*(?:[(\[][^()\[\]]{1,40}[)\]])?\s*(?:<=|>=|[<>=≤≥≈~])\s*-?\.?\d")


def _p_from(kind, stat, dfs):
    if kind == "F":
        return float(_st.f.sf(stat, dfs[0], dfs[1]))
    if kind == "t":
        return float(2 * _st.t.sf(abs(stat), dfs[0]))
    if kind == "r":
        df, rv = dfs[0], abs(stat)
        if df <= 0 or rv >= 1:
            return None
        return float(2 * _st.t.sf(rv * (df / (1 - rv ** 2)) ** 0.5, df))
    if kind == "chi2":
        return float(_st.chi2.sf(stat, dfs[0]))
    return None


def recompute_p(kind, m):
    """The RANGE of p values consistent with the statistic AS PRINTED.

    THE REPORTED STATISTIC IS ROUNDED, SO p IS AN INTERVAL, NOT A POINT.
    Recomputing p from the rounded value and demanding an exact match manufactures
    findings out of rounding: a p that looks inconsistent with `r(158) = .06` or
    `F(1, 296) = .74` can be correct for the unrounded statistic, the disagreement being
    entirely the two decimals the statistic was printed to.

    So: take the statistic's rounding interval, propagate it through the
    distribution, and compare intervals. p is monotonically DECREASING in the
    magnitude of every statistic here, so the printed value's upper end gives the
    lower p. df are integers and exact.

    Returns (p_lo, p_hi), or None if not computable.
    """
    if _st is None:
        return None
    # float(), not int(): Welch corrections make df fractional, and scipy's
    # distributions take real-valued degrees of freedom directly.
    if kind == "F":
        dfs = (val(m["df1"]), val(m["df2"]))
    elif kind in ("t", "r", "chi2"):
        dfs = (val(m["df1"]),)
    else:
        return None
    if min(dfs) <= 0:
        return None
    s = m["stat"]
    half = 0.5 * (10 ** -dec(s))
    v = abs(val(s))
    lo_stat, hi_stat = max(v - half, 0.0), v + half
    # `F(1, 38) < 1` BOUNDS THE STATISTIC ON ONE SIDE, so p is bounded on the other.
    if m["sop"] in ("<", "<=", "≤"):
        lo_stat, hi_stat = 0.0, v
    elif m["sop"] in (">", ">=", "≥"):
        lo_stat, hi_stat = v, float("inf")
    if kind == "r":
        # A CORRELATION AT THE CEILING MUST NOT SWITCH THE CHECK OFF.
        # r = 1.00 puts the interval's top at 1.005; rejecting |r| >= 1 would drop the
        # candidate silently, although `r(30) = 1.00, p = .500` cannot be right. Clamp
        # instead: as |r| -> 1 the p value tends to 0, which is the honest limit.
        lo_stat, hi_stat = min(lo_stat, 1 - 1e-12), min(hi_stat, 1 - 1e-12)
    p_hi, p_lo = _p_from(kind, lo_stat, dfs), _p_from(kind, hi_stat, dfs)
    if p_lo is None or p_hi is None:
        return None
    return (p_lo, p_hi)


# A p VALUE IS NOT ALWAYS THE RAW TWO-TAILED ONE, AND THE SENTENCE SAYS SO.
# `_p_from` computes `2 * t.sf(...)`. A pre-registered DIRECTIONAL hypothesis reports the
# one-tailed p, which recomputes to twice itself, and a Holm- or Bonferroni-adjusted p is
# larger than the raw one. statcheck exempts on exactly these phrases.
#
# The exemption is deliberately a SKIP rather than a downgrade: the recomputation is not
# the right comparison for these tests, and a "should" finding built on the wrong
# comparison is still an accusation. The count is recorded instead.
# EVERY ALTERNATIVE HERE HAS TO BE ABOUT THE p VALUE. A bare `\bcorrected\b` would match
# "we corrected a typographical error" and switch the check off for that paragraph.
NOT_RAW_TWO_TAILED = re.compile(
    r"\b(?:one|1)[-\s]?(?:tail|side)(?:ed)?\b|\bsingle[-\s]?tail(?:ed)?\b"
    r"|\bdirectional (?:test|hypothes|prediction|alternative)"
    r"|\bbonferroni\b|\bholm\b|\btukey\b|\bscheff|\b[sš]id[aá]k\b|\bbenjamini\b"
    r"|\b(?:fdr|bh)[-\s]?(?:correct|adjust)|\bfalse discovery rate\b"
    r"|\b(?:p|alpha|values?)[-\s]?(?:were |was |is |are )?(?:corrected|adjusted)\b"
    r"|\b(?:corrected|adjusted) (?:for multiple|p[-\s]?values?|alpha)"
    r"|\bp[-\s]?adj|\bmultiplicity[-\s]?(?:correct|adjust)",
    re.I)


def _true_threshold(op, p_lo, p_hi, printed):
    """`p < .001` when the whole consistent interval is below it, else None.

    APA 7 REPORTS EXACT p VALUES. `p < .001` is its single conventional inequality, so it is
    the only one this function may write. `p < .01`, `p < .05` and `p > .05` can be true of
    the statistic and are still style errors: fixing a wrong number by writing a different
    defect into the same sentence.

    AND THE EXACT VALUE DOES NOT COME FROM HERE. `check_pvalues` reads the DOCUMENT, where
    the statistic is rounded and p is therefore an interval (e.g. [0.0041, 0.0062]), so no
    exact p follows from it. The exact p is in the analysis output, which is the numbers
    trace's source. A value that cannot be grounded in the data is not written, and the
    finding travels as the comment that says the reported p does not follow from the
    statistic.
    """
    if p_hi < 0.001 and not (op == "<" and printed.strip() in (".001", "0.001")):
        return _unless_already_there("p < .001", op, printed)
    return None


def _unless_already_there(proposal, op, printed):
    """None when the proposal is what the manuscript already says.

    THE OPERATOR IS PART OF THE CLAIM. Comparing only the NUMBER made `p < .05` block the
    true `p = .05` — two different statements, one false and one determinate — so the
    borderline case this branch exists for shipped nothing. `find == replace` is an emitter
    defect the provenance gate refuses outright, and a tracked change that changes nothing
    is one the author must read and accept to arrive back where they started.
    """
    return None if proposal == f"p {op} {printed.strip()}" else proposal


def _dotted(t):
    """`.05` — the leading-dot form a manuscript prints, not `0.050000`."""
    text = f"{t:f}".rstrip("0")
    return text[1:] if text.startswith("0.") else text


TWO_TAILED = re.compile(r"\b(?:two|2)[-\s]?(?:tail|side)(?:ed)?\b", re.I)


# THE ALPHA THE PAPER SAYS IT USES. Values above .10 are read as a reliability (`α = .85`),
# a sentence with a citation as somebody else's proposal, and a paragraph that declares a
# correction as an adjusted level rather than the paper's own.
STATED_ALPHA = re.compile(
    # `reached significance at .001` describes a result; a level is called one, or is set.
    r"(?:α|\balpha\b|\bsignificance(?=\s+(?:levels?|criteri|thresholds?|(?:was|is)\s+(?:set|fixed))))"
    r"(?:\s+(?:level|criterion|threshold|value))?s?\s*"
    r"(?:(?:was|is|were)\s+(?:(?:set|fixed)\s+)?(?:(?:to|at)\s+)?|(?:set|fixed)?\s*(?:to|at|of|=)\s*)(0?\.\d+)", re.I)


def stated_alphas(npars, default=.05):
    """Every alpha the document declares for its own tests, or `(default,)` when it is silent."""
    found = set()
    for t in npars:
        if NOT_RAW_TWO_TAILED.search(t):
            continue
        for m in STATED_ALPHA.finditer(t):
            if (0 < val(m.group(1)) <= .10 and not CITATION.search(_sentence_around(t, m.start()))
                    and not re.search(r"\breliab|\binternal(?:ly)? consisten|\bcronbach|\bscales?\b",
                                      _sentence_around(t, m.start()), re.I)):
                found.add(val(m.group(1)))
    return tuple(sorted(found)) or (default,)


def _p_agrees(op, reported, half, p_lo, p_hi):
    """Can some p in [p_lo, p_hi] make the printed claim true?"""
    if op == "<":
        return p_lo < reported
    if op in ("<=", "≤"):
        return p_lo <= reported
    if op == ">":
        return p_hi > reported
    if op in (">=", "≥"):
        return p_hi >= reported
    # The reported p is rounded too, so compare its interval with the statistic's implied
    # interval and ask only whether they OVERLAP.
    return p_lo <= reported + half and p_hi >= reported - half


def _crosses(op, reported, p_lo, p_hi, alpha):
    """Does the whole consistent interval contradict what the printed p says about alpha?

    `p < .10` CLAIMS NOTHING ABOUT .05, AND NEITHER DOES `p > .01`: an inequality decides
    significance only when its threshold is on the right side of alpha.
    """
    claims_sig = reported <= alpha and op not in (">", ">=", "≥")
    claims_ns = (reported >= alpha and op in (">", ">=", "≥")) or (op == "=" and reported > alpha)
    return (p_lo > alpha and claims_sig) or (p_hi < alpha and claims_ns)


def check_pvalues(paras, F, alpha):
    """`alpha` is one value, or several when the paper declares more than one level."""
    alphas = tuple(alpha) if isinstance(alpha, (tuple, list, set)) else (alpha,)
    npars = normalised(paras)
    exempt, unread = [], []
    for i, t in enumerate(npars):
        m_ex = NOT_RAW_TWO_TAILED.search(t)
        if m_ex:
            # The paragraph declares its p is not the raw two-tailed value. Recomputing it
            # as though it were compares two different quantities.
            exempt.append((i, m_ex.group(0)))
            continue
        read = []
        for kind, pat in P_PATTERNS:
            for m in pat.finditer(t):
                op, p_str = m["op"], m["p"]
                rng = recompute_p(kind, m)
                if rng is None:
                    continue
                read.append(m.span())
                anchor = paras[i][m.start():m.end()]
                p_lo, p_hi = rng
                reported = val(p_str)
                half_p = 0.5 * (10 ** -dec(p_str))
                ok = _p_agrees(op, reported, half_p, p_lo, p_hi)
                if not ok and "," in m["stat"] and "." not in m["stat"]:
                    # `2,500` IS 2500 OR A DECIMAL COMMA, and the two give different p
                    # values. Nothing is decided on the reading that convicts.
                    read.pop()
                    unread.append((i, anchor))
                    read.append(m.span())
                    continue
                F.ran("COH-PVAL-01", para=i)
                if ok:
                    continue
                # A DECISION inconsistency -- the whole consistent range falls on the
                # other side of alpha from the claim -- changes what the paper concludes,
                # so it is a different severity from a rounding-level disagreement.
                decision = all(_crosses(op, reported, p_lo, p_hi, a) for a in alphas)
                # EXACTLY HALF THE TWO-TAILED p IS WHAT A ONE-TAILED TEST GIVES. The
                # paragraph does not say which was run, so the finding stays but does not
                # assert that the conclusion is wrong.
                one_tailed = (kind in ("t", "r") and not TWO_TAILED.search(t)
                              and _p_agrees(op, reported, half_p, p_lo / 2, p_hi / 2))
                decision = decision and not one_tailed
                # THE CHECKER HAS ALREADY COMPUTED p, so it must not ask the author to run
                # the same call.
                #
                # WHAT IS DETERMINATE IS THE INEQUALITY, NOT THE VALUE. At the manuscript's
                # own precision the two ends of the consistent interval usually round to
                # different digits, and writing either would invent precision the document
                # does not carry. An inequality the WHOLE interval satisfies is true of the
                # statistic as printed, so where the author wrote one, the tool can supply
                # the true one.
                fixed_p = _true_threshold(op, p_lo, p_hi, p_str)
                F.add("COH-PVAL-01", "must" if decision else "should", i, anchor,
                      ("the reported p value does not follow from the reported test "
                       "statistic and degrees of freedom" +
                       (" AND the correct p falls on the other side of alpha, so the "
                        "conclusion drawn from this test changes" if decision else "")),
                      ("Given the statistic and its df, p is determined up to the "
                       "rounding of the printed statistic. A disagreement wider than "
                       "that means the statistic, the df, or the p value is mistyped."),
                      f"p consistent with {kind} as printed lies in "
                      f"[{p_lo:.5g}, {p_hi:.5g}] (scipy.stats, propagating the printed "
                      f"statistic's rounding interval); reported p {op} {p_str}"
                      + ("; the reported p would follow from a ONE-TAILED test, which this "
                         "paragraph does not mention" if one_tailed else ""),
                      ("If the test was one-tailed, say so beside it. Otherwise correct "
                       "the p value." if one_tailed and not fixed_p else
                       "Accept the corrected threshold, or state p to the precision the "
                       "statistic supports." if fixed_p else
                       "The statistic as printed does not determine a single p, so no "
                       "value is proposed: check the statistic, its df and the p against "
                       "the analysis output."),
                      # ONLY THE p IS REPLACED. With the whole match as the anchor, the
                      # change would delete the statistic and its df from the sentence.
                      find=paras[i][m.start("claim"):m.end("claim")] if fixed_p else None,
                      replace=fixed_p and fixed_p.replace(
                          "p", paras[i][m.start("sym"):m.end("sym")], 1),
                      at=m.start("claim") if fixed_p else m.start(),
                      source="document" if fixed_p else None,
                      source_ref=f"{F.document}:para {i}" if fixed_p else None,
                      source_quote=anchor if fixed_p else None,
                      derivation=(
                          f"p consistent with the printed {kind} lies in "
                          f"[{p_lo:.5g}, {p_hi:.5g}]; every value in that interval "
                          f"satisfies {fixed_p} and none satisfies the printed "
                          f"p {op} {p_str}" if fixed_p else None))
        # A p PRINTED AFTER A TEST STATISTIC THAT NOTHING ABOVE READ. Counted by the p, so
        # one report is one entry however many symbols lead up to it.
        prev = 0
        for q in P_SHAPED.finditer(t):
            if any(lo <= q.start() < hi for lo, hi in read):
                prev = q.end()
                continue
            lo = max(prev, _sentence_bounds(t, q.start())[0], q.start() - 200)
            stats = [x for x in STAT_SHAPED.finditer(t, lo, q.start())
                     if not any(a <= x.start() < b for a, b in read)]
            if stats:
                tail = re.match(r"[\d.,eE]*\d", t[q.end():])
                unread.append((i, paras[i][stats[-1].start():
                                           q.end() + (tail.end() if tail else 0)]))
            elif not any(a < q.start() and b > lo for a, b in read):
                # `p = .002, t(38) = 0.20`: the test comes after its p, and no pattern reads that order.
                after = re.compile(r"[\d.eE-]*\s*[,;(]\s*(?:with\s+)?").match(t, q.end())
                stat = after and STAT_SHAPED.match(t, after.end())
                if stat and not any(a <= stat.start() < b for a, b in read) and not P_SHAPED.search(t[stat.end():stat.end() + 25]):
                    unread.append((i, paras[i][q.start():stat.end()]))
            prev = q.end()
    if unread:
        F.note(f"COH-PVAL-01 did not check {len(unread)} p value(s) printed with a test "
               f"statistic, because the statistic has no degrees of freedom beside it, is a "
               f"test this check does not recompute, or is written in a form it does not "
               f"read: "
               + "; ".join(f"para {i} ({w[:70]!r})" for i, w in unread[:6])
               + ("; ..." if len(unread) > 6 else ""))
    if exempt:
        # A SKIPPED PARAGRAPH IS PART OF THE RESULT. Without this note a paper reporting
        # directional tests throughout gets a clean COH-PVAL-01 and no statement that most
        # of it was skipped.
        F.note(f"COH-PVAL-01 SKIPPED {len(exempt)} paragraph(s) whose own wording says the "
               f"p is not the raw two-tailed value — recomputing those would compare two "
               f"different quantities. Nothing was established about the statistics in "
               f"them: " + "; ".join(f"para {i} ({w!r})" for i, w in exempt[:6]))
    if _st is None:
        # WITHOUT scipy THIS CHECK CANNOT RUN AT ALL, and it used to say nothing: it
        # returned before `F.ran`, so the candidate key never existed and the driver's
        # examined-nothing guard — which keys on a count of ZERO — could not see it either.
        F.note("COH-PVAL-01 DID NOT RUN: scipy is not installed, so no p value in this "
               "document was recomputed. This is not a clean result; it is no result.")


# ------------------------------------------------------------------------ df vs N
DF_WINDOW = 40
# A TABLE NOTE ANNOUNCES ITSELF IN ANY OF THE THREE SHAPES APA DEFINES, only one of which
# spells the word "Note". A SPECIFIC note ("aN = 342. bN = 350.") and a PROBABILITY note
# ("*p < .05. N = 340.") are table notes too, and an em dash ("Note— N = 143") is used.
# The word needs a terminator, so "Notes on the methodology show N = 40" is not one.
NOTE_SHAPED = re.compile(r"\s*(?:Notes?\s*[.:–—-]"          # Note. / Note: / Notes. / Note—
                         r"|[a-z](?-i:N)\s*=\s*\d"          # a specific note: aN = 342.
                         # An unmarked N opens a note only when nothing but the number
                         # follows: `N = 240 participants were recruited` is a sentence.
                         r"|(?-i:N)\s*=\s*[\d,]*\d\s*(?:[.;,]|$)"
                         r"|\*+\s*p\s*[<>=])", re.I)        # a probability note: *p < .05.

# THE SAMPLE SIZE A PARAGRAPH STATES. Uppercase N only — a lowercase `n = 40` is
# conventionally a GROUP size, and convicting an F because its df2 equals a group size is
# the very error this check reports.
#
# THE SUPERSCRIPT MARKER OF A SPECIFIC NOTE IS PART OF THE MARKER, NOT OF A WORD. `\bN`
# does not match the `N` of `aN = 342`, because `a` and `N` are both word characters. The
# lookbehind keeps `meanN = 5` out, and the case stays significant so `n = 40` is ignored.
STATED_N = re.compile(rf"(?<![A-Za-z0-9])[a-z]?N\s*=\s*({_THOUSANDS}|\d+)(?!\d|[.,]\d)")
DF_PAIR = re.compile(r"\bF" + _F_DF.rstrip(r"\s*"))
# DESIGNS WHOSE ERROR df IS NOT BOUNDED BY N. With repeated measures or a multilevel model
# the denominator counts observations or is estimated, so it can pass N, and equality with
# N can then be a coincidence.
NOT_BETWEEN = re.compile(
    r"\brepeated[-\s]measures?\b|\bwithin[-\s](?:subjects?|participants?|persons?)\b"
    r"|\bmulti-?level\b|\bmixed[-\s](?:effects?|models?|linear|design|anova)\b"
    r"|\bhierarchical linear\b|\bsatterthwaite\b|\bkenward\b"
    r"|\brandom (?:intercepts?|slopes?|effects?)\b", re.I)


def check_df_vs_n(paras, F, parts=None):
    """The reported residual df equals the sample size the table states.

    A manuscript may print the GROUP SIZE as the residual df, e.g. `F(1, 240)` where the
    stated sample is 240.

    WHAT CARRIES THE FINDING IS THE IDENTITY WITH THE GOVERNING NOTE'S N, not a bound that
    holds for every design. With independent observations the model estimates an intercept
    and df1 effects, so df2 <= N - df1 - 1. Repeated-measures and multilevel designs have
    no such bound, so a document that mentions one gets a flag and not a must. Neither
    case shows the CORRECT df2: `df1 == 1` fits a two-group one-way (N - 2), a 2x2
    interaction (N - 4) and a one-covariate ANCOVA (N - 3). No replacement is written.

    BETWEEN THE BOUND AND N THE READING IS WEAKER. `F(3, 238)` beside N = 240 is too large
    for independent groups and is flagged. `F(1, 239)` is what a within-participants
    contrast on 240 people prints, so it is only counted in the run's limits.

    THE ITERATION IS OVER F STATISTICS, NOT OVER NOTES. Otherwise:

      * the SAME F is re-reported once per note in range, so the must-count and the edit
        list disagree;
      * a note stating more than one N cannot convict at all, because a match may be a
        coincidence between this F and a sample the note does not describe;
      * a later note belonging to a different table could govern an F that its own
        immediately-following note shows to be correct;
      * scanning past a note that resolves nothing to reach a farther one that convicts is
        selecting the evidence by whether it agrees with a conclusion. The first note in
        scope is the one that governs, full stop.

    FIRST NOTE FORWARD, not the nearest note in either direction: an F in prose between
    the previous table's note and its own table's caption would otherwise take the note of
    the wrong table.
    """
    npars = normalised(paras)
    # UPPERCASE N ONLY. A lowercase `n = 40` in a note is conventionally a GROUP size, and
    # convicting an F because its df2 equals a group size would be the very error this
    # check reports. A manuscript that states only lowercase n is recorded as undecided,
    # which is the direction that misses rather than accuses.
    # A TABLE NOTE IS WHAT GOVERNS A TABLE, and it announces itself ("Note."). Taking every
    # paragraph containing `N = \d+` as a note would let an ordinary sentence ("the norming
    # sample (N = 350) is described elsewhere") between an F and its own table note clear
    # the F and leave no trace. A note-shaped paragraph is therefore preferred, and what
    # counts as note-shaped includes APA's specific and probability notes.
    notes, prose_notes = [], []
    for i, t in enumerate(npars):
        ns = [int(val(x)) for x in STATED_N.findall(t)]
        if not ns:
            continue
        (notes if NOTE_SHAPED.match(t) else prose_notes).append((i, ns))

    spans = part_spans(paras, parts)
    method_at = method_para(npars)
    undecided = 0
    cleared_by_prose = 0
    fractional = contrast = 0
    open_design = any(NOT_BETWEEN.search(t) for t in npars)
    for j, t in enumerate(npars):
        for m in DF_PAIR.finditer(t):
            df1, df2 = val(m["df1"]), val(m["df2"])
            # A Welch or Satterthwaite df is estimated, not counted, so it says nothing
            # about N. `240.0` is a whole number and is compared like any other.
            if df1 != int(df1) or df2 != int(df2):
                fractional += 1
                continue
            df1, df2 = int(df1), int(df2)
            # A CANDIDATE IS AN F THIS CHECK EXTRACTED, not one it managed to decide, and
            # not one whose numerator df happens to be 1. `F(2, 300)` beside a stated
            # N = 300 is exactly as impossible as `F(1, 300)`; returning before `F.ran`
            # for every other df1 left those statistics out of the candidate column, which
            # is the one place "0 findings" is distinguished from "nothing was examined".
            F.ran("COH-DF-01", para=j)
            # A table note's N governs its own table, and the note follows the statistics
            # it describes -- so the FIRST note forward, inside this paragraph's own story,
            # is the governing one. It is never stepped over.
            _, part_end = spans[j]
            hi = min(j + DF_WINDOW, part_end - 1)
            governing = next(((i, ns) for i, ns in notes if j <= i <= hi), None)
            from_prose = False
            if governing is None:
                # No table note in scope. A prose sentence stating an N is weaker evidence
                # about which analysis this F belongs to, so it is used only as a fallback
                # and the run reports how many statistics were decided that way.
                governing = next(((i, ns) for i, ns in prose_notes if j <= i <= hi), None)
                from_prose = governing is not None
            if governing is None:
                undecided += 1
                continue
            i, ns = governing
            if df2 not in ns and all(df2 > n for n in ns):
                # The governing note states fewer cases than the reported residual df.
                # Either it describes a different analysis, or the design is
                # repeated-measures, where the error df can exceed N. Undecided.
                undecided += 1
                continue
            # COUNTED ONCE THE STATISTIC IS ACTUALLY DECIDED: past the undecided branch and
            # before the clean one, so the two run notes partition the statistics they
            # describe, and statistics the prose CLEARED are still counted.
            if from_prose:
                cleared_by_prose += 1
            n_only = ns[0] if len(set(ns)) == 1 else None
            over = (df2 not in ns and n_only is not None and not from_prose
                    and not open_design and n_only - df1 - 1 < df2 < n_only)
            if over and df1 == 1:
                contrast += 1
                continue
            if df2 not in ns and not over:
                continue
            attrib = _attribution(npars, j, m.start(), method_at)
            if attrib == "stated":
                continue                      # explicitly another paper's value
            ambiguous = len(set(ns)) > 1
            evidence = (f"the governing {'table note' if not from_prose else 'sentence'} "
                        f"(paragraph {i}) states "
                        f"N = {', '.join(str(n) for n in dict.fromkeys(ns))}, and the "
                        + (f"reported residual df is {df2}, above the {n_only - df1 - 1} "
                           f"that {n_only} independent observations leave after an "
                           f"intercept and {df1} effect(s)" if over else
                           "reported residual df equals it")
                        + ("; it is PROSE rather than a table note, so which analysis "
                           "it describes is not established -- ADJUDICATE"
                           if from_prose else ""))
            if ambiguous:
                evidence += ("; the note states more than one sample size, so this may be "
                             "a coincidence between this F and a sample the note does not "
                             "describe -- ADJUDICATE")
            if attrib == "cited":
                evidence += ("; the sentence carrying this value attributes it to another "
                             "work, so the defect, if any, is in that article -- "
                             "ADJUDICATE before changing anything here")
            # ANOTHER STATED SAMPLE THAT FITS THIS F EXACTLY makes the note's N a
            # coincidence: in a paper with several studies the next table may describe
            # a different one.
            fits = next(((k, n) for k, more in notes + prose_notes for n in more
                         if n not in ns and df2 == n - df1 - 1), None)
            if fits and not over:
                evidence += (f"; but paragraph {fits[0]} states N = {fits[1]}, which gives "
                             f"exactly this df, so the F may describe that sample -- "
                             f"ADJUDICATE")
            if open_design and not over:
                evidence += ("; this document mentions a repeated-measures or multilevel "
                             "analysis, where the error df is not bounded by N -- "
                             "ADJUDICATE")
            F.add("COH-DF-01",
                  "flag" if (ambiguous or attrib == "cited" or from_prose or fits
                             or open_design or over) else "must",
                  j, paras[j][m.start():m.end()],
                  ("the reported residual df is larger than the stated sample size allows "
                   "for independent groups" if over else
                   "the reported residual df equals the sample size stated for this table"),
                  ("With independent observations the model uses up an intercept and one "
                   "df per effect, so the residual df is at most N - df1 - 1. (Repeated-"
                   "measures and multilevel designs are not bounded this way.) WHICH value "
                   "is correct depends on the design -- N - 2 for a two-group one-way, "
                   "N - 3 with one covariate, N - 4 for a 2x2 interaction -- and that "
                   "cannot be read off an F statistic, so no number is proposed."),
                  evidence,
                  "Read df off the fitted model rather than typing it.",
                  replace=None, at=m.start())
    if fractional:
        F.note(f"COH-DF-01 did not compare {fractional} F statistic(s) with a fractional "
               f"df: a corrected df is estimated and is not tied to the sample size.")
    if contrast:
        F.note(f"COH-DF-01 left {contrast} F statistic(s) undecided whose residual df is one "
               f"less than the stated N: that is right for a within-participants contrast "
               f"and wrong for two independent groups, and the text does not say which "
               f"it is.")
    if cleared_by_prose:
        F.note(f"COH-DF-01 decided {cleared_by_prose} of {F.checked['COH-DF-01']} F "
               f"statistics against a PROSE sentence stating an N rather than a table "
               f"note, because no note-shaped paragraph was in scope. Which analysis "
               f"such a sentence describes is not established.")
    if undecided:
        F.note(f"COH-DF-01 could not adjudicate {undecided} of "
               f"{F.checked['COH-DF-01']} F statistics: either no table note within "
               f"{DF_WINDOW} paragraphs of them states an N, or the first note that does "
               f"states fewer cases than the reported residual df and so cannot be "
               f"describing that analysis. Nothing about them was established either way")


# ------------------------------------------------------------------- CI level per family
# The interval level is a property of the STATISTIC, not of the document. eta-squared,
# partial eta-squared, R^2 and f^2 are bounded at zero and F-derived, so the interval
# matching a two-sided alpha = .05 test is the 90% CI; a 95% CI around them can contain
# zero while p < .05. Correlations are signed and take 95%.
# The suffix is written every way there is: "eta2p", "eta-p-squared" with the p first,
# and either or both parts absent in a table header. `2` here is the NORMALISED form of
# U+00B2 (see TYPO) -- matching is always done on normalised text.
# THE LEADING BOUNDARY IS LOAD-BEARING. Without it the `eta` alternative matches the
# "eta" inside beta, details, interpretation and theta, so a correct regression
# coefficient `beta = .30, 95% CI [.10, .50]` would be rewritten to a 90% label.
BOUNDED_ES = r"(?<![A-Za-z])(?:(?:η|eta)\s*(?:2\s*p?|p\s*2?)?|R\s*2|f\s*2)"

# IS THE INTERVAL AROUND THE EFFECT SIZE, OR MERELY IN THE SAME TABLE?
# Co-occurrence in a note's scope is not attachment. Two ORDINARY layouts have correct
# notes: the mixed table (M, SD, a mean difference with its 95% CI, and a partial
# eta-squared column, where the interval belongs to the mean difference) and the
# regression table (b, SE, a 95% CI for b, and R-squared as the model's fit, which shares
# the F-derived family).
#
# A results table often heads its column "Eta squared η2 [95%CI]" (statistic and interval
# in one cell), so ADJACENCY keeps those findings while dropping both false shapes. A rule
# that merely counted other statistics would lose them.
ES_CI_ADJACENT = re.compile(
    rf"{BOUNDED_ES}(?:\s*squared)?[^A-Za-z]{{0,25}}?(?<![\d.])\d\d(?:\.\d+)?\s*%\s*"
    r"(?:CI|confidence)", re.I)
# The note naming the statistic its interval belongs to: "CI = 95% confidence intervals
# for partial eta squared". Attachment stated in words rather than by layout.
NOTE_NAMES_ES = re.compile(
    rf"(?:CI|confidence intervals?)[^.]{{0,20}}?\b(?:for|around|of)\b[^.]{{0,25}}?"
    rf"{BOUNDED_ES}", re.I)
# Statistics that legitimately carry a 95% interval and routinely share a table with a
# bounded effect size. Their presence is what makes an unattached note UNDECIDABLE rather
# than wrong: the interval most plausibly belongs to one of them.
OTHER_CI_STATISTIC = re.compile(
    r"(?<![A-Za-z])(?:M|Mean|means|mean difference|SD|SE|b|B|β|beta|OR|RR|HR|d|g|"
    r"Cohen|Hedges|slope|estimate|Pearson|r\s*\()(?![A-Za-z])", re.I)


# A CITATION INSIDE A PARENTHESIS HAS NO PARENTHESIS OF ITS OWN. The bracketed form
# `\([^()]*\b(19|20)\d{2}\)` cannot span nested brackets, and the narrative form demands
# an opening bracket before the year, so "(F(1, 40) = 6.10, p = .02; Rivera et al., 2006)"
# needs a comma to be accepted where the bracket was.
# PUNCTUATION IS REQUIRED, one form or the other. With the bracket merely optional,
# "Data were collected between January and March 2024" reads as a citation and every
# must-severity finding in that sentence is demoted. A widening that silences a real
# finding is worse than the miss it was written to fix.
#
# AND THE TWO-NAME FORM NEEDS A BRACKET, NOT A COMMA. `Propernoun and Propernoun, YEAR` is
# ordinary Method-section prose ("recruited in the United States and Canada, 2019 through
# 2020"). `et al.` is unambiguous and keeps either punctuation; two coordinated names must
# be followed by an opening bracket, which is how a narrative citation prints its year.
# The residual: a narrative "Smith and Jones, 2019" does not demote, so a must in that
# sentence stands for the author to adjudicate.
CITATION = re.compile(r"\([^()]*\b(?:19|20)\d{2}[a-z]?\s*\)|"
                      r"[A-Z][A-Za-z'’\-]+\s+et\s+al\.\s*(?:,\s*|\(\s*)(?:19|20)\d{2}|"
                      r"[A-Z][A-Za-z'’\-]+\s+and\s+[A-Z][A-Za-z'’\-]+\s*\(\s*(?:19|20)\d{2}")

# "Method", "Methods", "2. Method", "Materials and Methods", but NOT "Methodology", which
# is how a table-of-contents line begins and would move the boundary far too early.
# Matching only the exact string "method" would silently delete the prior-work boundary
# for the plural heading and make transcribed effect sizes look like this paper's own.
METHOD_HEADING = re.compile(r"^(?:\d+\.?\s+)?(?:materials\s+and\s+)?methods?$")


def method_para(paras):
    """Index of the Method heading; statistics before it describe prior work."""
    return next((i for i, t in enumerate(paras)
                 if METHOD_HEADING.match(t.strip().lower().rstrip(".:"))), 0)


# A sentence ends at .!? followed by whitespace and a capital or an opening bracket --
# NOT at the first "." after the value, which is the value's own decimal point. Common
# abbreviations are excluded so "Smith et al. (2020)" stays one sentence.
SENT_END = re.compile(r"(?<!\bal)(?<!e\.g)(?<!i\.e)(?<!\bvs)(?<!\bcf)[.!?](?=\s+[A-Z(]|\s*$)")


def _sentence_bounds(t, at):
    """(start, end) of the sentence containing offset `at`.

    `t.find(".", at)` would cut the sentence at the value's OWN decimal point, so a citation
    following the value (`η2 = .10, 95% CI [.01, .20] (Smith, 2020).`) would never be
    seen, and a number quoted from someone else's paper would be reported as a defect.
    """
    lo = 0
    for mm in SENT_END.finditer(t):
        if mm.end() <= at:
            lo = mm.end()
        else:
            break
    mm = SENT_END.search(t, at)
    return lo, (mm.end() if mm else len(t))


def _sentence_around(t, at):
    lo, hi = _sentence_bounds(t, at)
    return t[lo:hi]


# ------------------------------------------------- attribution by the HEADING above it
# THE SUPPLEMENTARY OFTEN HAS NO METHOD HEADING, so the positional rule cannot run on it
# and every value would fall through to "own". What such a document does have is an
# outline (`Analysis of the original article`, `Original article results`, then the
# replication's own material), so paragraphs describing SOMEBODY ELSE'S STUDY must be
# scoped by heading. A false accusation about another paper's numbers costs more than a
# missed finding. Main manuscripts have such headings too (`Original hypotheses and
# findings in target article`).
#
# THE NOUN LIST AFTER `original` IS SHORT ON PURPOSE. In a replication `original data` most
# often means THE DATA WE COLLECTED, so `data`, `sample`, `design`, `measures` and
# `authors` are left out: scoping `Original data analysis` as `original` would SUPPRESS a
# real finding about the replication's own numbers, and a suppressed finding leaves no
# trace.
#
# AND `target article` ALONE IS NOT ENOUGH. `Deviations from the target article` is a
# heading about THIS paper and appears in most replication manuscripts.
ORIGINAL_HEADING = re.compile(
    r"\b(?:the\s+)?original\s+(?:article|paper|stud(?:y|ies)|result|results|finding|"
    r"findings|effect|effects|analys[ei]s|method|methods|hypothes[ei]s)\b", re.I)
# A heading naming BOTH is a comparison and scopes nothing — `Original versus replication`
# introduces a table with a column each.
REPLICATION_HEADING = re.compile(
    r"\b(?:replication|extension|current\s+stud|present\s+stud|our\s+stud)\w*", re.I)
# A standard section heading RESETS the scope: whatever an outline said three sections ago
# does not reach across `Results`.
SECTION_HEADING = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+)?(?:abstract|introduction|literature review|background|"
    r"materials?\s+and\s+methods?|methods?|results?|findings|(?:general\s+)?discussions?|"
    r"conclusions?|references?|bibliography|appendix|appendices)\s*[.:]?$", re.I)
# THE CACHE HOLDS THE LIST ITSELF, NOT ITS `id()`. Keyed by `(id(paras), len(paras))`, a
# second document of the same length in the same process could land on a collected
# object's id and be scoped by the first one's OUTLINE, silently suppressing findings.
# Holding a reference makes the id unreusable while the entry lives, and the comparison is
# `is`, not `==`.
# A VERB ALONE IS NOT THE TELL: `Materials and scales used in the replication` is a heading
# (and ends the original-article section) although it contains `used`. What distinguishes
# a sentence is a SUBJECT: it opens with a determiner or a pronoun AND carries a verb. A
# heading is a noun phrase and opens with the noun.
FINITE_VERB = re.compile(
    r"\b(?:is|are|was|were|has|have|had|does|did|do|found|reported|showed|revealed|"
    r"indicated|suggested|observed|conducted|used|ran|failed|shows|reports|finds)\b", re.I)
SENTENCE_OPENER = re.compile(
    r"^(?:the|a|an|this|that|these|those|our|their|its|we|they|it|there|in|as|when|"
    r"although|because|however)\b", re.I)

_SCOPE_CACHE = {"paras": None, "scopes": None}


def _is_heading(s):
    """Is this paragraph a HEADING — a short noun phrase — rather than a sentence?

    ONE DEFINITION, USED TWICE. It was written twice inside `_heading_scope` (once to find
    the adjacent-disagreement pairs and once in the scoping walk), which is how a rule
    drifts and how a mutation guard on one copy comes back decoration.

    Twelve words is the ceiling because `Effect size calculations of the original study
    effects` is eight and `Materials and scales used in the replication + extension
    experiment` is nine. A statistic disqualifies it — `replication: our own value is
    eta2 = .28, 95%CI = [.20, .36].` is nine words. And so does a SUBJECT PLUS A VERB:
    real headings here do end in a full stop (`Summary of original results of Study 1.`),
    so punctuation cannot be the discriminator, but `The original study found no effect.`
    opens with a determiner and carries a verb, and a heading does neither.
    """
    return bool(s and len(s) <= 70 and len(s.split()) <= 12
                and not s.endswith((",", ";", ":"))
                and not re.search(r"[=<>%]", s)
                and not (SENTENCE_OPENER.match(s) and FINITE_VERB.search(s)))


def _heading_scope(paras, i):
    """`"original"`, `"replication"` or None — whose study the nearest heading above scopes.

    CACHED PER DOCUMENT because this is called once per candidate value and the walk is
    backwards over the whole document; on a 2 680-paragraph supplementary the uncached
    form is quadratic.
    """
    scopes = (_SCOPE_CACHE["scopes"] if _SCOPE_CACHE["paras"] is paras else None)
    if scopes is None:
        scopes, cur = [], None
        # A TABLE HEADER ROW IS TWO HEADINGS IN A ROW SAYING OPPOSITE THINGS. OOXML
        # serialises a table row-major, so `Original results | Replication results` arrives
        # as two consecutive paragraphs, and the second would overwrite the first's scope,
        # making the original article's published intervals checkable as this paper's own.
        # Two adjacent headings that disagree scope NOTHING, in either direction.
        heads = []
        for k, t in enumerate(paras):
            s = t.strip()
            if _is_heading(s):
                heads.append((k, s))
        muted = set()
        for (k1, s1), (k2, s2) in zip(heads, heads[1:]):
            if k2 - k1 > 2:
                continue
            a = ("original" if ORIGINAL_HEADING.search(s1)
                 else "replication" if REPLICATION_HEADING.search(s1) else None)
            b = ("original" if ORIGINAL_HEADING.search(s2)
                 else "replication" if REPLICATION_HEADING.search(s2) else None)
            if a and b and a != b:
                muted.update((k1, k2))
        for k, t in enumerate(paras):
            s = t.strip()
            if k in muted:
                scopes.append(cur)
                continue
            # A HEADING IS SHORT AND IS NOT A SENTENCE. Twelve words is the ceiling because
            # `Effect size calculations of the original study effects` is eight and
            # `Materials and scales used in the replication + extension experiment` is
            # nine; the sentences these patterns would otherwise catch run far longer.
            # AND A HEADING CARRIES NO STATISTIC. Without this, a short SENTENCE reporting
            # a value — `replication: our own value is eta2 = .28, 95%CI = [.20, .36].` —
            # is nine words and reads as a heading, so one reported number would rescope
            # everything under it.
            if _is_heading(s):
                # A HEADING NAMING BOTH STUDIES SCOPES NOTHING. `Original versus
                # replication` introduces a table with a column each, and the bare word is
                # what has to be tested: `ORIGINAL_HEADING` requires `original` to be
                # followed by `article`, `study`, `results`..., so this would otherwise slip
                # into the replication branch and attribute the original's column here.
                if REPLICATION_HEADING.search(s):
                    cur = (None if re.search(r"\b(?:original|target)\b", s, re.I)
                           else "replication")
                elif ORIGINAL_HEADING.search(s):
                    cur = "original"
                elif SECTION_HEADING.match(s):
                    cur = None
            scopes.append(cur)
        # ONE DOCUMENT AT A TIME, and the reference to `paras` is what makes the entry
        # safe: while it is held the list cannot be collected, so nothing else can take
        # its identity.
        _SCOPE_CACHE["paras"], _SCOPE_CACHE["scopes"] = paras, scopes
    return scopes[i] if 0 <= i < len(scopes) else None


def _attribution(paras, i, at, method_at=0):
    """Is this value THIS paper's, or transcribed from another one?

    A replication reports the original article's effect sizes at the level the original
    published them, which is frequently 95% for an eta-squared. Asserting a defect there
    would be telling the author to misquote a source. The tool cannot resolve attribution
    in general, so it distinguishes three states and never over-claims:

      "own"    -> no marker, no citation nearby: this paper's own statistic
      "stated" -> an explicit original:/replication: marker says whose it is
      "cited"  -> a citation sits in the same sentence; probably transcribed
    """
    t = paras[i]
    # THE MARKER LABELS ITS OWN CLAUSE, so it is read from the sentence, not from a fixed
    # 80-character window that one descriptive clause could push it out of. Reading the
    # whole PARAGRAPH would be the opposite error: one "original:" would exempt every later
    # value in it, including this paper's own.
    sent_lo, _ = _sentence_bounds(t, at)
    head = t[sent_lo:at].lower()
    i_orig, i_repl = head.rfind("original:"), head.rfind("replication:")
    if i_orig > i_repl:
        return "stated"
    if i_repl > i_orig:
        return "own"                        # explicitly THIS paper's value -- check it
    # THE OUTLINE, WHERE THERE IS ONE. A heading that says the pages under it describe the
    # ORIGINAL article is as explicit as an `original:` marker and covers a document that
    # has no Method boundary. Ranked below the in-sentence markers above, and ABOVE the
    # Method boundary: that boundary is a DEFAULT ("everything before Method is prior work
    # unless something says otherwise"), and such a heading is that something.
    #
    # ONE-DIRECTIONAL ON PURPOSE. Only the `original` verdict is promoted. A `replication`
    # outline does NOT make a pre-Method value this paper's own (a section such as `Choice
    # of study for replication` describes the target article's studies), so this ordering
    # can remove a false accusation and can never license a rewrite.
    if _heading_scope(paras, i) == "original":
        return "stated"
    # Everything before the Method heading is describing prior work unless a marker
    # says otherwise. This is the same boundary the numbers trace uses, and it is why
    # the Abstract's replication values stay checkable: they carry explicit markers,
    # which are consulted FIRST. Position alone would silently exclude them.
    if i < method_at:
        return "cited"
    return "cited" if CITATION.search(_sentence_around(t, at)) else "own"


# ------------------------------------------------ the interval the statistic should carry
# THE RULE IS OLD; THE REPLACEMENT IS NOT. A non-negative, F-derived effect size takes the
# 90% interval and a signed one takes 95% — agreed, written down, and until now delivered
# to the author as the sentence "Recompute the interval at 90%". That is homework for a
# number the manuscript's own F statistic determines completely, and the whole reason
# `provenance.py` exists is that a removal has to name its replacement.
#
# `effectsize_ci` is that replacement: Steiger's noncentral-F inversion, calibrated against
# 30 analyses R computed, refusing whenever the printed statistic's rounding interval does
# not pin the digits it would write.
#
# WHAT IS STILL A COMMENT, AND WHY. A correction ships only when ONE analysis can be shown
# to govern the interval:
#   * an F in the same sentence, before the value, whose df imply the printed effect size;
#   * failing that, the identical (effect size, level, bounds) triple somewhere else in the
#     same document WITH such an F — a supplementary that prints its results once with the
#     F and repeats them in a summary table is the ordinary case, not an edge;
#   * and every candidate found that way must yield the SAME interval, or the data does not
#     say which analysis this sentence reports.
# Anything else keeps `replace=None` and travels as a comment — but the comment now carries
# the computed interval whenever one could be computed at all, instead of the instruction.
ES_CI_BOUNDS = re.compile(
    rf"({BOUNDED_ES})\s*=\s*([-\d.]+)\s*,?\s*(?<![\d.])(\d\d(?:\.\d+)?)\s*%\s*"
    r"CI\s*=?\s*\[\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*\]")
# The same F pattern `check_pvalues` uses, without the p value: here the F is being read as
# the SOURCE of an effect size rather than checked against a p.
F_GOVERNING = re.compile(rf"\bF\s*[(\[]\s*(\d+(?:\.\d+)?)\s*,\s*({_DF})\s*[)\]]\s*=\s*"
                         rf"({_NUM}){_END}")
# A correlation with its interval. The bracketed bounds are OPTIONAL: a table header prints
# `r [95% CI]` with the bounds in the cells below it, and the finding is still real there —
# THE WHOLE LEVEL, NOT ITS LAST TWO DIGITS. `(\d\d)%` would read a Sidak-adjusted
# "99.17% CI" as a SEVENTEEN per cent interval and report it as a defect.
R_CI = re.compile(r"\br\s*\(\s*(\d+)\s*\)\s*=\s*(-?\.?\d*\.?\d+)\s*,?[^)]{0,20}?"
                  r"(?<![\d.])(\d\d(?:\.\d+)?)\s*%\s*CI"
                  r"(?:\s*=?\s*\[\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*\])?")


def _f_implies(fm, es):
    """Does this F, with its df, produce the printed effect size at its printed precision?

    THE DETERMINACY PROOF, and it is not a formality. An F in the same sentence is not
    automatically the F behind the interval — a Method sentence can carry a manipulation
    check's F and a DV's effect size — and rewriting an interval from the wrong analysis
    is the failure mode this project spends its time on. Requiring the F to reproduce the
    printed effect size is a check the sentence itself has to pass before its numbers are
    treated as one result.
    """
    df1, df2, f = val(fm.group(1)), val(fm.group(2)), val(fm.group(3))
    if df1 <= 0 or df2 <= 0 or f <= 0:
        return False
    implied = effectsize_ci.eta2p_point(f, df1, df2)
    try:
        printed = float(es)
    except ValueError:                                           # pragma: no cover
        return False
    return abs(implied - printed) <= 0.5 * (10 ** -dec(es))


def _es_ci_index(npars):
    """(effect size, level, lo, hi) -> [(para, F match)] for occurrences an F governs.

    Built once per document so a value printed twice — once in the Results with its F, once
    in a summary paragraph without — can be corrected in both places from the one sentence
    that states the analysis.
    """
    idx = defaultdict(list)
    for i, t in enumerate(npars):
        for m in ES_CI_BOUNDS.finditer(t):
            lo_s, _ = _sentence_bounds(t, m.start())
            fs = list(F_GOVERNING.finditer(t, lo_s, m.start()))
            if fs and _f_implies(fs[-1], m.group(2)):
                idx[(m.group(2), m.group(3), m.group(4), m.group(5))].append((i, fs[-1]))
    return idx


def _rewrite_at(raw, m, level, new_lo, new_hi):
    """The matched span with its LEVEL and BOTH BOUNDS replaced together.

    Rewriting either alone is the mislabelled-interval defect: bounds computed at 95%
    under a 90% label is a false sentence, and one click on Accept turns an inconsistent
    label into a wrong number.

    BUILT FROM THE MATCH'S OWN SPANS, NOT BY STRING REPLACE, and FROM THE RAW PARAGRAPH,
    not the normalised one. `m` matched the normalised text, where a no-break space is a
    space and U+2212 is a hyphen; rebuilding the untouched parts from `m.group(0)` would
    rewrite the author's typography inside a substantive tracked change. `normalise`
    asserts one character to one character, so the offsets index the raw text identically.

    ONE COPY, TWO CALLERS: the determinate branch and each of the options.
    """
    b, out, cursor = m.start(), [], 0
    for (s_i, e_i), new in sorted([(m.span(3), str(int(round(level * 100)))),
                                   (m.span(4), new_lo), (m.span(5), new_hi)]):
        out.append(raw[b + cursor:s_i])
        out.append(new)
        cursor = e_i - b
    out.append(raw[b + cursor:m.end()])
    return "".join(out)


# f-SQUARED IS IN THE FAMILY, NOT IN THE ARITHMETIC. `BOUNDED_ES` admits `f2` because its
# level rule is the same (`effectsize_ci.level_for`), but every recompute here is partial
# eta-squared's: for f2 = .20 beside F(1, 40) = 10 the determinacy check passes by
# coincidence and eta-squared bounds would be written into an f-squared sentence. So an
# f-squared interval is REFUSED, and says so.
F_SQUARED = re.compile(r"f\s*2", re.I)
F_SQUARED_WHY = ("it is an f-squared interval, and this tool recomputes only partial "
                 "eta-squared's; the level rule is the same but the bounds are not, so no "
                 "interval was written")


def _recompute_interval(paras, npars, i, m, level, idx):
    """(replacement, source_para, source_quote, why-not) for one effect-size interval.

    `m` is an `ES_CI_BOUNDS` match on `npars[i]`. Returns the fully rewritten span — level
    AND both bounds, because rewriting either alone is the mislabelled-interval defect —
    or `(None, None, None, reason)` naming, in the author's terms, what stopped it.
    """
    if not effectsize_ci.available():                            # pragma: no cover
        return None, None, None, ("scipy is not installed, so no interval was recomputed "
                                  "and this finding could not be turned into a correction")
    es, lo, hi = m.group(2), m.group(4), m.group(5)
    if F_SQUARED.fullmatch(m.group(1).strip()):
        return None, None, None, F_SQUARED_WHY
    lo_s, _ = _sentence_bounds(npars[i], m.start())
    here = list(F_GOVERNING.finditer(npars[i], lo_s, m.start()))
    # EVERY F IN THE SENTENCE THAT IMPLIES THIS EFFECT SIZE, not the nearest one. Two F
    # statistics can both reproduce a two-decimal effect size, and taking the last one
    # would ship the interval of whichever happened to be closer. They must agree, as in
    # the cross-paragraph branch below.
    implying = [x for x in here if _f_implies(x, es)]
    if implying:
        cands = [(i, x) for x in implying]
    elif here:
        return None, None, None, (
            f"no F statistic in this sentence implies the effect size printed here: "
            + "; ".join(
                f"{x.group(0)!r} gives "
                f"{effectsize_ci.eta2p_point(val(x.group(3)), val(x.group(1)), val(x.group(2))):.4f}"
                for x in here)
            + f", not {es}. None of them can be shown to be the analysis this interval "
              f"belongs to, so no interval was recomputed from it")
    else:
        cands = idx.get((es, m.group(3), lo, hi), [])
        if not cands:
            return None, None, None, (
                "no F statistic accompanies this effect size anywhere in this document, so "
                "the correct interval cannot be computed from the manuscript's own numbers "
                "— it has to be recomputed from the data")
    got = {}
    for j, fm in cands:
        new = effectsize_ci.eta2p_ci_from_printed(
            fm.group(3), val(fm.group(1)), val(fm.group(2)), level, lo, hi)
        got[new] = (j, fm)
    if None in got:
        return None, None, None, (
            f"the printed F does not determine the interval to the decimals used here "
            f"({'; '.join(sorted(set(x.group(0) for _, x in cands)))}), so no correction "
            f"is proposed")
    if len(got) > 1:
        # Several F statistics could govern this effect size and they give different
        # intervals: offer every one of them, not none. Each candidate is a finished
        # correction quoting the F it came from; the author accepts the right one.
        #
        # RETURNED, NOT EMITTED, because building the replacement span needs the raw
        # paragraph and the caller owns the finding. `_rewrite_at` below does one.
        return "OPTIONS", None, None, [
            (_rewrite_at(paras[i], m, level, new_lo, new_hi), j,
             paras[j][fm.start():fm.end()])
            for (new_lo, new_hi), (j, fm) in sorted(got.items())]
    (new_lo, new_hi), (j, fm) = next(iter(got.items()))
    # BUILT FROM THE MATCH'S OWN SPANS, never by string replace: the pattern allows `[\s*`
    # and `\s*]`, so anchoring on the literal `"[<lo>"` misses a bound whenever the
    # manuscript spaces its brackets and leaves one side at the old level.
    # BUILT FROM THE RAW PARAGRAPH, NOT THE NORMALISED ONE, so the author's typography is
    # not rewritten inside a substantive tracked change (see `_rewrite_at`).
    # The quote comes out of the RAW paragraph, because that is what `provenance.unquoted`
    # opens: normalisation is one character to one character, so the offsets index both.
    return (_rewrite_at(paras[i], m, level, new_lo, new_hi), j,
            paras[j][fm.start():fm.end()], None)


# ------------------------------------------- the same interval, printed as a table GRID
# THE PROSE PATTERN CANNOT SEE A RESULTS TABLE, and this is where most of these intervals
# actually live. `ES_CI_BOUNDS` needs `η2 = .28, 95% CI [.20, .36]` inside ONE paragraph.
#
#     header row   ...  F  |  df   |  p     |  Eta squared η2 [95%CI]     <- the LEVEL
#     data row     ... 98.3  | 1,210 | <.001 |  .32 [.22, .41]            <- the BOUNDS
#
# so the F, the df, the point estimate and the interval are four cells of one ROW, and the
# level is a fifth cell in the header. Everything needed to recompute is printed, so the
# checker reads the grid instead of asking the author to do the arithmetic.
TABLE_ES_CELL = re.compile(r"^\s*(-?[\d.]+)\s*\[\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*\]\s*$")
# A CELL THIS TOOL CANNOT READ IS NOT A CELL WITH NOTHING IN IT. `TABLE_ES_CELL` is
# anchored at both ends, so `.28 [.20, .36]*` (a significance star, an en-dash range, a
# footnote letter, a Unicode minus) matches nothing. Treating it as a LABEL ROW would make
# a column full of printed 95% bounds look EMPTY, and the vacuous branch below would
# relabel its header to 90%, mislabelling every interval in the table.
# Loose enough to RECOGNISE an interval, never used to read one.
TABLE_ES_CELL_LOOSE = re.compile(r"\d[^\[]*\[[^\]]*[,–—-][^\]]*\]")
TABLE_DF_CELL = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*$")
TABLE_LEVEL = re.compile(r"(?<![\d.])(\d\d(?:\.\d+)?)\s*%")


def _es_ci_columns(tb):
    """(es_col, level, level_span, f_col, df_col) for a table this rule governs, or None.

    Every one of them must be found in the HEADER ROW. A table that prints an effect size
    with no F to recompute it from, or no level to be wrong about, is not this check's
    business and returns None rather than a guess.
    """
    rows = tb.get("rows") or []
    if len(rows) < 2:
        return None
    head = [(c or "").strip() for c in rows[0]]
    es_c = lvl = lvl_span = None
    for c, h in enumerate(head):
        if re.search(BOUNDED_ES, h) and TABLE_LEVEL.search(h):
            m = TABLE_LEVEL.search(h)
            es_c, lvl, lvl_span = c, m.group(1), m.span(1)
            break
    if es_c is None:
        return None
    f_c = next((c for c, h in enumerate(head) if re.fullmatch(r"F", h)), None)
    df_c = next((c for c, h in enumerate(head) if re.fullmatch(r"df", h, re.I)), None)
    if f_c is None or df_c is None:
        return None
    return es_c, lvl, lvl_span, f_c, df_c


def _table_row_interval(row, es_c, f_c, df_c, level):
    """(cell text, recomputed cell text) for one data row, or (cell text, None) with a why.

    Returns `(cell, new_cell, why_not)`. `new_cell` is None whenever anything at all is
    uncertain — the F missing, the df unreadable, the F not implying the printed effect
    size, or the printed F not determining the bounds to the decimals used. Same refusal
    discipline as `_recompute_interval`, for the same reason.
    """
    cell = (row[es_c] or "").strip() if es_c < len(row) else ""
    m = TABLE_ES_CELL.match(cell)
    if not m:
        if TABLE_ES_CELL_LOOSE.search(cell):
            # AN INTERVAL IS PRINTED HERE AND THIS TOOL CANNOT READ IT EXACTLY. That is a
            # BLOCKED row, not an absent one. The caller SKIPS absent ones — they are
            # label and spanning rows — and skipping this one lets a column of printed
            # bounds be treated as empty by the branch that then moves its level.
            return cell, None, ("this cell prints an interval in a form this tool cannot "
                                "read exactly, so nothing establishes what its bounds are")
        return cell, None, "this cell does not print an estimate with its interval"
    es, lo, hi = m.group(1), m.group(2), m.group(3)
    f_str = (row[f_c] or "").strip() if f_c < len(row) else ""
    dfm = TABLE_DF_CELL.match((row[df_c] or "").strip() if df_c < len(row) else "")
    if not re.fullmatch(r"\d*\.?\d+", f_str) or not dfm:
        return cell, None, ("its row prints no F and df this tool can read, so the "
                            "interval cannot be recomputed from the table itself")
    df1, df2 = float(dfm.group(1)), float(dfm.group(2))
    if df1 <= 0 or df2 <= 0 or float(f_str) <= 0:
        return cell, None, "its row's F or df is not a positive number"
    # THE DETERMINACY PROOF, exactly as the prose branch applies it: the row's own F must
    # reproduce the effect size printed beside it before either is treated as one result.
    implied = effectsize_ci.eta2p_point(float(f_str), df1, df2)
    if abs(implied - float(es)) > 0.5 * (10 ** -dec(es)):
        return cell, None, (f"its row's F({dfm.group(1)}, {dfm.group(2)}) = {f_str} "
                            f"implies an effect size of {implied:.4f}, not the {es} "
                            f"printed beside it, so nothing establishes that they are "
                            f"one analysis")
    new = effectsize_ci.eta2p_ci_from_printed(f_str, df1, df2, level, lo, hi)
    if not new:
        return cell, None, ("the F printed in its row does not determine the bounds to "
                            "the decimals used in this cell")
    # BUILT FROM THE MATCH'S OWN SPANS. The cell's spacing is the author's and is kept.
    return cell, (cell[:m.start(2)] + new[0] + cell[m.end(2):m.start(3)]
                  + new[1] + cell[m.end(3):]), None


def _level_is(printed, level):
    """`90`, `90.0` and `90.00` are one level: compared as numbers, not as text."""
    return abs(float(printed) - level) < 1e-9


# AN INTERVAL PRINTED BESIDE A BOUNDED EFFECT SIZE, in any form. Used only to count the
# ones the patterns below do not read: no level, `CI95%`, "95% confidence interval".
ES_INTERVAL_SHAPED = re.compile(
    rf"{BOUNDED_ES}\s*[=≈]\s*-?\d*\.?\d+[^=]{{0,30}}?(?:\bCI|\d\s*%\s*conf|"
    r"\[\s*-?\d*\.?\d+\s*[,;-])")


def check_ci_level(paras, F, parts=None, tables=None, alphas=None):
    npars = normalised(paras)
    # BOTH LEVELS BELONG TO alpha = .05: 90% for the bounded family, 95% for the rest. A
    # paper that tests only at another alpha takes other levels (98% and 99% at .01), so
    # none of its intervals may be judged by this rule.
    alphas = stated_alphas(npars) if alphas is None else tuple(alphas)
    if .05 not in alphas:
        n = (sum(len(ES_INTERVAL_SHAPED.findall(t)) + len(R_CI.findall(t)) for t in npars)
             + sum(_es_ci_columns(tb) is not None for tb in tables or []))
        F.ran("COH-CILEVEL-01", n, para=None, parsed=False)
        F.note(f"COH-CILEVEL-01 did not judge the {n} interval(s) it found: this document "
               f"tests at alpha = {', '.join(_dotted(a) for a in alphas)}, and the 90% and "
               f"95% levels this check expects belong to alpha = .05.")
        return
    unread = []
    spans = part_spans(paras, parts)
    method_at = method_para(npars)
    idx = _es_ci_index(npars)
    # WHAT ACTUALLY HAPPENED TO EVERY F-DERIVED INTERVAL, paragraph -> [(state, why)].
    #
    # The table-note branch at the bottom of this function rewrites a note from 95% to 90%,
    # and that rewrite is TRUE ONLY IF every interval the note governs is itself moving to
    # 90% in the same run. So it may not decide on its own: it reads what this branch did.
    # A LEDGER RATHER THAN A SECOND COMPUTATION. Recomputing the scope's intervals down
    # here would be two independent answers to one question, free to drift the moment
    # either branch grows an exemption the other lacks. The note asserts "every interval in
    # this table is being corrected", so it reads the corrections.
    #
    #   ok           already at 90%, nothing to move
    #   corrected    this run rewrites it to 90%
    #   <anything>   NOT moving, and the string says why, in the author's terms
    es_state = defaultdict(list)
    for i, t in enumerate(npars):
        # `(?<![\d.])(\d\d(?:\.\d+)?)` -- the WHOLE level. `(\d\d)` reads an adjusted
        # "99.17% CI" as a seventeen per cent interval, i.e. the tool invents a number
        # that is not in the manuscript and then objects to it.
        level_ms = list(re.finditer(
            rf"({BOUNDED_ES})\s*=\s*[-\d.]+\s*,?\s*(?<![\d.])(\d\d(?:\.\d+)?)\s*%\s*CI",
            t))
        starts = {m.start() for m in level_ms}
        unread += [(i, paras[i][x.start():x.end()]) for x in ES_INTERVAL_SHAPED.finditer(t)
                   if x.start() not in starts]
        for m in level_ms:
            anchor = paras[i][m.start():m.end()]
            F.ran("COH-CILEVEL-01", para=i)
            # AN ADJUSTED INTERVAL IS THE CORRECT INTERVAL FOR AN ADJUSTED TEST, and once
            # the paragraph says the level was adjusted this tool cannot say what the right
            # one is: the 90% rule is the correspondence with an UNADJUSTED two-sided
            # alpha of .05.
            if NOT_RAW_TWO_TAILED.search(t):
                es_state[i].append(("adjusted", "its own sentence declares the level was "
                                    "adjusted, so it stays as printed", anchor))
                continue
            attrib = _attribution(npars, i, m.start(), method_at)
            if attrib == "stated":
                es_state[i].append(("stated", "it is explicitly attributed to another work, "
                                  "so it stays as printed", anchor))
                continue                      # explicitly another paper's value
            if _level_is(m.group(2), 90):
                es_state[i].append(("ok", None, anchor))
                continue
            # RELABELLING IS NOT RECOMPUTING, and the answer is to RECOMPUTE, not to stop
            # proposing anything. `_recompute_interval` rewrites the level AND both bounds
            # together from the F the sentence prints, or explains why it could not.
            # Replacing only "95%" with "90%" would leave a MISLABELLED interval.
            full = ES_CI_BOUNDS.match(t, m.start())
            fixed = src_para = src_quote = None
            why_not = "this occurrence prints no interval bounds to recompute"
            if full:
                fixed, src_para, src_quote, why_not = _recompute_interval(
                    paras, npars, i, full, effectsize_ci.level_for("eta2p"), idx)
            # SEVERAL CANDIDATE INTERVALS ARE SEVERAL CORRECTIONS. When more than one F
            # could govern this effect size and they disagree, every finished rewrite ships
            # as its own tracked change in one `choice` group and the author says which
            # analysis this sentence reports.
            options = why_not if fixed == "OPTIONS" else None
            if options:
                fixed = None
            computed = (f"; recomputing from {src_quote!r} in paragraph {src_para} gives "
                        f"{fixed[fixed.index('['):]}" if fixed else
                        f"; {len(options)} F statistic(s) could govern it and they give "
                        f"different intervals, so each is offered below as a tracked "
                        f"change" if options else
                        f"; no correction is proposed because {why_not}")
            if options and attrib != "cited":
                gid = f"COH-CILEVEL-01:{i}:{m.start()}"
                for alt, j_src, q_src in options:
                    F.add("COH-CILEVEL-01", "must", i,
                          paras[i][full.start():full.end()],
                          f"an F-derived, zero-bounded effect size reported with a "
                          f"{m.group(2)}% confidence interval",
                          ("eta-squared, partial eta-squared, R-squared and f-squared are "
                           "bounded at zero and derived from an F test, so the interval "
                           "corresponding to a two-sided alpha = .05 test is the 90% CI. "
                           "A 95% interval around them can contain zero while p < .05, "
                           "which is self-contradictory (Lakens, Statistical Inferences "
                           "ch. 7)."),
                          f"printed level {m.group(2)}%; correct level 90%" + computed
                          + f". THIS one is recomputed from {q_src!r} in paragraph "
                            f"{j_src}",
                          "Accept the one whose analysis this sentence reports and reject "
                          "the others. Each was computed by inverting the noncentral F "
                          "distribution from the F statistic its own comment quotes. "
                          + EFFECTSIZE_NOTE,
                          find=paras[i][full.start():full.end()],
                          replace=alt, at=full.start(),
                          source="document",
                          source_ref=f"{F.document}:para {j_src}", source_quote=q_src,
                          layer="1-numbers-adjudicate",
                          choice=gid,
                          option=f"the interval implied by {q_src}: "
                                 f"{alt[alt.index('['):]}",
                          derivation=(f"the interval {alt[alt.index('['):]} was computed "
                                      f"from {q_src} by inverting the noncentral F "
                                      f"distribution (Steiger 2004)"))
                es_state[i].append(("corrected", None, anchor))
                continue
            es_state[i].append(
                ("corrected", None, anchor) if fixed and attrib != "cited" else
                ("cited", "it appears in a sentence citing another work, which is never "
                          "rewritten, so it stays as printed", anchor)
                if attrib == "cited" else ("no-recompute", why_not, anchor))
            if attrib == "cited":
                # A SENTENCE THAT CITES ANOTHER WORK IS NOT REWRITTEN, however determinate
                # the arithmetic is. Telling an author to alter a number they attribute to
                # someone else is the one error in this family that cannot be undone by
                # rejecting a tracked change — it would have been accepted as a correction.
                # The computed value still travels, in the comment, so the finding is
                # actionable rather than an instruction to go and do the work.
                F.add("COH-CILEVEL-01", "flag", i, anchor,
                      f"an F-derived effect size printed with a {m.group(2)}% interval, "
                      f"in a sentence that cites another work",
                      ("90% is the correct level for a zero-bounded, F-derived effect "
                       "size computed HERE. A value transcribed from another article "
                       "should keep the level that article published and say so. This "
                       "tool cannot tell which case this is -- adjudicate it."),
                      f"a citation appears in the same sentence as this value" + computed,
                      "If it is this paper's own result, use the recomputed 90% interval "
                      "above. If it is transcribed, label the level and attribute it.",
                      replace=None, at=m.start())
                continue
            F.add("COH-CILEVEL-01", "must", i,
                  paras[i][full.start():full.end()] if fixed else anchor,
                  f"an F-derived, zero-bounded effect size reported with a "
                  f"{m.group(2)}% confidence interval",
                  ("eta-squared, partial eta-squared, R-squared and f-squared are "
                   "bounded at zero and derived from an F test, so the interval "
                   "corresponding to a two-sided alpha = .05 test is the 90% CI. A "
                   "95% interval around them can contain zero while p < .05, which is "
                   "self-contradictory (Lakens, Statistical Inferences ch. 7)."),
                  f"printed level {m.group(2)}%; correct level 90%" + computed,
                  ("The bounds and the level in this change were computed together from "
                   "the F statistic quoted above, by inverting the noncentral F "
                   "distribution. " + EFFECTSIZE_NOTE
                   if fixed else
                   "Recompute with effectsize::eta_squared(..., ci = .90, "
                   "alternative = 'two.sided') -- the default is ONE-sided."),
                  replace=fixed, at=m.start(),
                  source="document" if fixed else None,
                  source_ref=f"{F.document}:para {src_para}" if fixed else None,
                  source_quote=src_quote if fixed else None,
                  layer="1-numbers-certain" if fixed else None,
                  # THE DERIVATION NAMES THE VALUES IT COVERS, not the category. The level
                  # and both bounds are computed rather than copied, so they are in neither
                  # the text replaced nor the quoted F, and `provenance.problems` refuses a
                  # correction it cannot find in its own evidence. Stating them here is
                  # what makes the computation followable — the reader has the F, the
                  # method and the answer in one sentence.
                  derivation=(f"the {int(round(effectsize_ci.level_for('eta2p') * 100))}% "
                              f"interval {fixed[fixed.index('['):]} was computed from "
                              f"{src_quote} by inverting the noncentral F distribution "
                              f"(Steiger 2004)" if fixed else None))
        for m in R_CI.finditer(t):
            anchor = paras[i][m.start():m.end()]
            F.ran("COH-CILEVEL-01", para=i)
            # A replication quotes the original's correlation at the level the original
            # published, so this branch consults `_attribution` like the one above:
            # calling that quotation wrong is an accusation about somebody else's paper.
            attrib_r = _attribution(npars, i, m.start(), method_at)
            if attrib_r == "stated":
                continue
            # A LEVEL OTHER THAN 95 IS DELIBERATE WHEN THE PAPER SAYS SO. A
            # family-wise-corrected interval is the correct interval for a
            # family-wise-corrected test, and telling its author to "compare against
            # cor.test(conf.level = 0.95)" is telling them to undo the correction.
            if NOT_RAW_TWO_TAILED.search(t):
                continue
            if _level_is(m.group(3), 95):
                continue
            # THE OTHER HALF OF THE AGREED RULE. A correlation is signed, so nothing is
            # gained by the 90% correspondence and the conventional 95% interval is the
            # right one — and here too the answer to "relabelling is not recomputing" is to
            # RECOMPUTE. r and its df determine the Fisher-z interval completely; `r(210)`
            # means n = 212, and using the df as the sample size would misstate every
            # interval in the paper.
            #
            # FOR A SIMPLE CORRELATION. A partial correlation controlling for k variables
            # has df = n - 2 - k and standard error 1 / sqrt(n - k - 3), so with
            # `df + 2` in the place of n the same formula gives its interval too. A rank
            # correlation's standard error differs, so its bounds are not written.
            fixed = None
            ranked = re.search(r"spearman|rank[-\s](?:order\s+)?correlation|kendall", t, re.I)
            if m.group(4) is not None and effectsize_ci.available() and not ranked:
                new = effectsize_ci.r_ci_from_printed(
                    m.group(2), int(m.group(1)) + 2, effectsize_ci.level_for("r"),
                    m.group(4), m.group(5))
                if new:
                    # RAW, not normalised — see `_recompute_interval`. A guard that exists
                    # in one branch and not its sibling is this codebase's most common
                    # defect shape, and these two branches are forty lines apart.
                    raw_p = paras[i]
                    b, out, cursor = m.start(), [], 0
                    for (s_i, e_i), rep in sorted([(m.span(3), "95"), (m.span(4), new[0]),
                                                   (m.span(5), new[1])]):
                        out.append(raw_p[b + cursor:s_i])
                        out.append(rep)
                        cursor = e_i - b
                    out.append(raw_p[b + cursor:m.end()])
                    fixed = "".join(out)
            F.add("COH-CILEVEL-01", "flag" if attrib_r == "cited" else "should", i, anchor,
                  f"a correlation reported with a {m.group(3)}% confidence interval"
                  + (", in a sentence that cites another work" if attrib_r == "cited"
                     else ""),
                  ("r is signed and is not bounded at zero, so it is not in the "
                   "F-derived family; the conventional 95% interval is correct."),
                  f"printed level {m.group(3)}%; expected 95%"
                  + (f"; recomputed from r = {m.group(2)} and its df = {m.group(1)} "
                     f"(Fisher z) the 95% interval is {fixed[fixed.index('['):]}"
                     if fixed else
                     "; no correction is proposed because the paragraph names a rank "
                     "correlation, whose interval the Fisher z formula used here does not "
                     "give exactly" if ranked else
                     "; no correction is proposed because this occurrence prints no "
                     "interval bounds to recompute" if m.group(4) is None else
                     f"; no correction is proposed because r printed to "
                     f"{dec(m.group(2))} decimal(s) does not determine the bounds to the "
                     f"{max(dec(m.group(4)), dec(m.group(5)))} printed here — a "
                     f"correlation's rounding interval propagates almost unchanged into "
                     f"its Fisher-z bounds, so the interval has to come from the data"),
                  # RELABELLING IS NOT RECOMPUTING -- see the note above. Worse here:
                  # a deliberate Bonferroni-adjusted 99% interval around a correlation
                  # was rewritten to "95%" while its bounds stayed 99% bounds. So the
                  # bounds move with the label or nothing moves at all.
                  ("The level and both bounds in this change were computed together from "
                   "the r and the df printed here, by the Fisher z transform — the same "
                   "computation as cor.test(..., conf.level = 0.95)."
                   if fixed else "Compare against cor.test(..., conf.level = 0.95)."),
                  # A SENTENCE THAT CITES ANOTHER WORK IS NEVER REWRITTEN, however
                  # determinate the arithmetic — the same rule the sibling branch applies.
                  replace=None if attrib_r == "cited" else fixed, at=m.start(),
                  source="document" if fixed and attrib_r != "cited" else None,
                  source_ref=(f"{F.document}:para {i}"
                              if fixed and attrib_r != "cited" else None),
                  source_quote=anchor if fixed and attrib_r != "cited" else None,
                  layer=("1-numbers-certain" if fixed and attrib_r != "cited" else None),
                  derivation=(f"the 95% interval {fixed[fixed.index('['):]} was computed "
                              f"from r = {m.group(2)} and df = {m.group(1)} by the "
                              f"Fisher z transform"
                              if fixed and attrib_r != "cited" else None))

    if unread:
        F.note(f"COH-CILEVEL-01 did not check {len(unread)} interval(s) printed beside a "
               f"zero-bounded effect size, because the level is missing or written in a form "
               f"this check does not read: "
               + "; ".join(f"para {i} ({w[:60]!r})" for i, w in unread[:6])
               + ("; ..." if len(unread) > 6 else ""))
    # THE SAME RULE WHERE THESE INTERVALS ACTUALLY LIVE — the results table. The level is
    # in the column header and the bounds are in the cells, so the header, every cell and
    # the note move TOGETHER or nothing moves: a header reading `[90%CI]` over cells still
    # holding 95% bounds is the mislabelled-interval defect one column to the left.
    for tb in (tables or []):
        cols = _es_ci_columns(tb)
        if cols is None:
            continue
        es_c, lvl, _lvl_span, f_c, df_c = cols
        head_text = (tb["rows"][0][es_c] or "").strip()
        # `or 0` HERE WOULD CREDIT PARAGRAPH 0, putting the manuscript's TITLE into this
        # check's examined set. `examined.saw` counts an un-nameable paragraph as
        # `unplaced`, which is the honest record.
        F.ran("COH-CILEVEL-01", para=tb.get("first_para"))
        # An adjusted level is deliberate — same exemption as all three other branches.
        if NOT_RAW_TWO_TAILED.search(head_text + " " + (tb.get("note") or "")):
            continue
        if re.search(r"(?<![A-Za-z])" + F_SQUARED.pattern, head_text, re.I):
            F.note(f"COH-CILEVEL-01: the table at paragraph {tb.get('first_para')} reports "
                   f"f-squared: {F_SQUARED_WHY}.")
            # A NOTE IS NOT A FINDING: the level is still wrong and the author must see it.
            # It reaches the author as a comment on the header; no bound is written, for the
            # reason the note gives.
            from tablecells import cell_anchor  # noqa: E402  (imported where it is used)
            spot = cell_anchor(tb, paras, 0, es_c, head_text) if not _level_is(lvl, 90) else None
            if spot:
                label = f"Table {tb['number']}" if tb.get("number") else "an uncaptioned table"
                F.add("COH-CILEVEL-01", "must", spot[0], head_text,
                      f"{label} reports f-squared with a {lvl}% confidence interval",
                      ("f-squared, like eta-squared, is bounded at zero and derived from an "
                       "F test, so the interval corresponding to a two-sided alpha = .05 "
                       "test is the 90% CI (Lakens, Statistical Inferences ch. 7)."),
                      f"printed level {lvl}%; correct level 90%; {F_SQUARED_WHY}, so "
                      f"neither the level nor any bound in this column was changed",
                      "No cell in this column was changed: the level and its bounds move "
                      "together, and this tool does not recompute f-squared bounds.",
                      replace=None, at=spot[1])
            continue
        # ATTRIBUTION REACHES THE TABLES TOO. A table REPRODUCED from the article being
        # replicated, with the original's own F and df in its cells, must not be rewritten
        # as though its numbers were this paper's.
        # AND A TABLE THAT NAMES NO PARAGRAPH IS NOT CLASSIFIED FROM PARAGRAPH 0, i.e. from
        # the manuscript's title. Where the table cannot be placed, the check REFUSES it
        # rather than guessing whose numbers they are.
        first = tb.get("first_para")
        if first is None:
            F.note("COH-CILEVEL-01: a table carries no first paragraph, so it could "
                   "not be decided whether it belongs to the original article, which is "
                   "what says if its interval level may be rewritten at all. It was NOT "
                   "rewritten. Unchecked, not conforming.")
            continue
        if _heading_scope(paras, first) == "original":
            F.note(f"COH-CILEVEL-01: the table at paragraph {first} sits "
                   f"under a heading that scopes it to the ORIGINAL article, so its "
                   f"interval level was NOT rewritten. A value credited to another "
                   f"work keeps the level that work published.")
            continue
        from tablecells import cell_anchor      # noqa: E402  (exhibits imports this module)
        moves, already, blocked_rows = [], [], []
        for r in range(1, len(tb["rows"])):
            # A ROW CAN SAY WHAT THE HEADER DOES NOT. A data row labelled
            # `Bonferroni-corrected` or `Original study`, or carrying a citation, BLOCKS the
            # table: it is not rewritten, and because it keeps its own level the header may
            # not move over it either.
            row_text = " ".join(c or "" for c in tb["rows"][r])
            # ATTRIBUTION, NOT THE WORD. A bare `original` would block a paper's OWN
            # condition (`Original wording condition`); `ORIGINAL_HEADING` names the
            # attribution phrases (original study, article, results, ...).
            if (NOT_RAW_TWO_TAILED.search(row_text)
                    or ORIGINAL_HEADING.search(row_text)
                    or CITATION.search(row_text)):
                blocked_rows.append((r, "the row itself says its interval is adjusted, or "
                                        "that it belongs to the original article or a cited "
                                        "work, so its level is not this paper's to rewrite"))
                continue
            cell, new_cell, why = _table_row_interval(
                tb["rows"][r], es_c, f_c, df_c, effectsize_ci.level_for("eta2p"))
            if not cell or (why and "does not print an estimate" in why):
                continue                      # a label or spanning row, not a data cell
            spot = cell_anchor(tb, paras, r, es_c, cell)
            if new_cell is None or spot is None:
                blocked_rows.append((r, why or "its cell could not be located in the "
                                                "document, so no correction could be "
                                                "anchored to it"))
            elif new_cell == cell:
                # THE 90% INTERVAL ROUNDS TO WHAT IS ALREADY PRINTED. A wide interval at
                # two decimals can be identical at both levels, and emitting it would be a
                # tracked change the author must read, weigh and accept to arrive back
                # where they started — which `provenance.problems` refuses outright, so
                # ONE of these fails the whole document's merge. It is not a blocker
                # either: this cell is correct at 90%, so the header may still move.
                already.append((r, spot, cell))
            else:
                moves.append((r, spot, cell, new_cell))
        label = f"Table {tb['number']}" if tb.get("number") else "an uncaptioned table"
        if not moves and not already and not blocked_rows:
            # THE COLUMN PRINTS NO INTERVAL AT ALL. Where nothing reached significance,
            # every cell of the eta-squared column may read `-` while the column HEADER
            # still declares `[95%CI]`.
            #
            # THIS IS THE ONE CASE WHERE THE LEVEL MOVES ON ITS OWN, and it is safe for the
            # precise reason the general case is not: the hazard is a header reading 90%
            # over bounds computed at 95%, and NO BOUND IS PRINTED. `blocked_rows` being
            # empty is what makes it exactly vacuous: a single unrecomputable interval in
            # the column lands there instead and the header keeps its level.
            if _level_is(lvl, 90):
                continue
            spot = cell_anchor(tb, paras, 0, es_c, head_text)
            m_lvl = TABLE_LEVEL.search(head_text)
            if spot is None or m_lvl is None:
                continue
            F.add("COH-CILEVEL-01", "must", spot[0], head_text,
                  f"{label} declares a {lvl}% confidence interval over an F-derived, "
                  f"zero-bounded effect size",
                  ("eta-squared and its family are bounded at zero and derived from an F "
                   "test, so the interval corresponding to a two-sided alpha = .05 test "
                   "is the 90% CI (Lakens, Statistical Inferences ch. 7)."),
                  f"printed level {lvl}%; correct level 90%; no cell in this column "
                  f"prints an interval, so the level is corrected on its own — there is "
                  f"no bound under it that relabelling could misdescribe",
                  "The column header is the only place this table states a level, and "
                  "the statistic it names takes the 90% interval.",
                  replace=head_text[:m_lvl.start(1)] + "90" + head_text[m_lvl.end(1):],
                  at=spot[1], source="document",
                  source_ref=f"{F.document}:para {spot[0]}", source_quote=head_text,
                  layer="1-numbers-certain",
                  derivation=("90% is the level an F-derived, zero-bounded effect size "
                              "takes (the correspondence with an unadjusted two-sided "
                              "alpha of .05); this column prints no interval, so no "
                              "bound moves with the label"))
            # THE NOTE MAY ONLY FOLLOW THE HEADER WHEN THE HEADER IS THE ONLY LEVEL IN THE
            # TABLE. A table printing `Mean difference [95% CI]` with real bounds beside an
            # empty eta-squared column has ONE note covering both columns, and rewriting it
            # to 90% would make it false for every mean difference. The header is still
            # corrected and the note is held back with its reason named.
            other = [(r, c) for r in range(1, len(tb["rows"]))
                     for c, cell in enumerate(tb["rows"][r])
                     if c != es_c and TABLE_ES_CELL_LOOSE.search((cell or "").strip())]
            if other:
                es_state[spot[0]].append(
                    ("other-interval",
                     f"column {other[0][1]} of {label} prints its own interval "
                     f"({(tb['rows'][other[0][0]][other[0][1]] or '').strip()[:40]}) and "
                     f"this note describes that column too", head_text))
            else:
                es_state[spot[0]].append(("header-only", None, head_text))
            continue
        if _level_is(lvl, 90):
            for _r, spot, _c, _n in moves:
                es_state[spot[0]].append(("ok", None, _c))
            for _r, spot, _c in already:
                es_state[spot[0]].append(("ok", None, _c))
            continue
        if blocked_rows:
            # `P5`: NAMED, with the row and the reason. The header keeps its level because
            # a level is only true of a column every one of whose cells matches it.
            for _r, spot, cell in [(a, b, c) for a, b, c, _ in moves] + already:
                es_state[spot[0]].append(
                    ("blocked-by-sibling",
                     f"another row of {label} could not be recomputed, and a column's "
                     f"level is only true if every cell in it matches", cell))
            spot = cell_anchor(tb, paras, 0, es_c, head_text)
            if spot:
                F.add("COH-CILEVEL-01", "must", spot[0], head_text,
                      f"{label} reports an F-derived, zero-bounded effect size with a "
                      f"{lvl}% confidence interval",
                      ("eta-squared and its family are bounded at zero and derived from "
                       "an F test, so the interval corresponding to a two-sided "
                       "alpha = .05 test is the 90% CI (Lakens, Statistical Inferences "
                       "ch. 7)."),
                      f"the level is printed in this column header and the bounds in the "
                      f"cells below it, so both move together or neither does; "
                      + "; ".join(f"row {r} is not recomputed because {w}"
                                  for r, w in blocked_rows[:3]),
                      # THE SENTENCE MUST BE TRUE ON THIS PATH: no row is emitted here, so
                      # it may not say that other rows are corrected above.
                      "No cell in this column was changed: its level and its bounds "
                      "move together or not at all, and the rows named here keep their "
                      "own level, so the header keeps its level too.",
                      replace=None, at=spot[1])
            continue
        # EVERY ROW MOVES. Header first, then each cell, then the note branch below sees
        # them in `es_state` and corrects the note that describes them.
        spot = cell_anchor(tb, paras, 0, es_c, head_text)
        if spot is None:
            continue
        m_lvl = TABLE_LEVEL.search(head_text)
        F.add("COH-CILEVEL-01", "must", spot[0], head_text,
              f"{label} reports an F-derived, zero-bounded effect size with a {lvl}% "
              f"confidence interval",
              ("eta-squared, partial eta-squared, R-squared and f-squared are bounded at "
               "zero and derived from an F test, so the interval corresponding to a "
               "two-sided alpha = .05 test is the 90% CI. A 95% interval around them can "
               "contain zero while p < .05, which is self-contradictory (Lakens, "
               "Statistical Inferences ch. 7)."),
              f"printed level {lvl}%; correct level 90%; every one of the "
              f"{len(moves) + len(already)} interval(s) in this column is recomputed "
              f"from the F and df printed in its own row"
              + (f", {len(moves)} of them changing and {len(already)} already correct "
                 f"at 90% to the decimals printed" if already else ", in this same run"),
              "The level and every bound below it were computed together from this "
              "table's own F and df by inverting the noncentral F distribution.",
              replace=head_text[:m_lvl.start(1)] + "90" + head_text[m_lvl.end(1):],
              at=spot[1], source="document",
              source_ref=f"{F.document}:para {spot[0]}", source_quote=head_text,
              layer="1-numbers-certain",
              derivation=(f"90% is the level an F-derived, zero-bounded effect size takes "
                          f"(the correspondence with an unadjusted two-sided alpha "
                          f"of .05); every bound in this column is recomputed to it below"))
        for r, spot, cell, new_cell in moves:
            f_str = (tb["rows"][r][f_c] or "").strip()
            df_str = (tb["rows"][r][df_c] or "").strip()
            quote = f"{f_str}"
            F.add("COH-CILEVEL-01", "must", spot[0], cell,
                  f"an F-derived effect size interval printed at {lvl}% in {label}",
                  ("The interval belongs to the 90% family; its bounds are recomputed "
                   "rather than relabelled, because a relabelled bound is a false "
                   "number under a true heading."),
                  f"recomputed at 90% from this row's own F = {f_str} on df = {df_str}, "
                  f"by inverting the noncentral F distribution (Steiger 2004)",
                  "The bounds and the column heading were computed together; accepting "
                  "one without the other leaves the table inconsistent.",
                  replace=new_cell, at=spot[1], source="document",
                  source_ref=f"{F.document}:para {spot[0]}", source_quote=cell,
                  layer="1-numbers-certain",
                  derivation=(f"the 90% interval {new_cell[new_cell.index('['):]} was "
                              f"computed from F = {f_str} on df = {df_str}, printed in "
                              f"this same table row, by inverting the noncentral F "
                              f"distribution (Steiger 2004)"))
            es_state[spot[0]].append(("corrected", None, cell))
        for _r, spot, cell in already:
            es_state[spot[0]].append(("ok", None, cell))

    # A table NOTE declaring a level ("CI = 95% confidence intervals") governs a table
    # whose statistic may be of the other family.
    #
    # THE SCOPE IS THE NOTE'S OWN TABLE. A flat look-back reaches earlier tables, so a
    # correct 95% note under a table of group means would be convicted by a DIFFERENT
    # table's eta-squared. The look-back is bounded by the nearest preceding caption. Where
    # no caption delimits it the tool cannot say which table the note describes, so it
    # flags and writes no replacement.
    # NO DISTANCE CAP ON THE CAPTION: every cell is its own paragraph, so even a small
    # table can span 60 paragraphs. The caption, not an arbitrary distance, is the boundary.
    caption_at = [i for i, t in enumerate(npars)
                  if re.match(r"^(?:Table|Figure)\s+\d+\b", t.strip())]
    note_at = [i for i, t in enumerate(npars)
               if re.search(r"CI\s*(?:=|indicates?|are)\s*\d\d(?:\.\d+)?\s*%\s*confidence", t, re.I)]
    for i, t in enumerate(npars):
        mnote = re.search(r"CI\s*(?:=|indicates?|are)\s*(?<![\d.])(\d\d(?:\.\d+)?)"
                          r"\s*%\s*confidence", t, re.I)
        if not mnote:
            continue
        F.ran("COH-CILEVEL-01", para=i)
        # The note's own story bounds everything: a caption in the body must never be
        # allowed to delimit a note that lives in a footnote or a header.
        part_lo, _ = spans[i]
        prev_cap = max((c for c in caption_at if part_lo <= c < i), default=None)
        delimited = prev_cap is not None
        # A preceding note ENDS the preceding table, so it bounds the scope more
        # tightly than the caption when both are present.
        prev_note = max((n for n in note_at if part_lo <= n < i), default=None)
        lo = max([x for x in (prev_cap, prev_note) if x is not None]
                 or [max(part_lo, i - 60)])
        body = " ".join(npars[lo:i])
        has_eta = re.search(BOUNDED_ES, body) is not None
        lvl = mnote.group(1)
        # An adjusted level is deliberate, and this tool cannot compute the adjusted
        # equivalent of the 90% correspondence. Same exemption as the two value branches.
        if NOT_RAW_TWO_TAILED.search(t) or _level_is(lvl, 90) or not has_eta:
            continue
        # ATTACHMENT, NOT CO-OCCURRENCE. Either the table prints the interval next to the
        # effect size, or the note names the statistic it describes. Anything else is the
        # tool guessing which column a note is about.
        attached = (ES_CI_ADJACENT.search(body) is not None
                    or NOTE_NAMES_ES.search(t) is not None)
        other = OTHER_CI_STATISTIC.search(body)
        if not attached and other is not None:
            # A statistic that legitimately takes a 95% interval shares the table, and
            # nothing ties the interval to the effect size. The note is most plausibly
            # correct, and asserting otherwise here is what flagged the standard APA
            # table. Silence, not a quieter wrong finding.
            continue
        anchor = paras[i][mnote.start():mnote.end()]
        if attached:
            severity, evidence = (
                ("must", f"the note's own table (caption at paragraph {prev_cap}, scope "
                         f"paragraphs {lo}-{i}) prints an interval alongside an F-derived "
                         f"effect size")
                if delimited else
                ("flag", f"no table caption precedes this note, so the tool cannot "
                         f"establish which table it governs; an interval is printed "
                         f"alongside an F-derived effect size in the preceding {i - lo} "
                         f"paragraphs -- ADJUDICATE"))
        else:
            # The genuinely undecidable middle: an F-derived effect size is the only
            # estimate in the table, so the note is probably about it -- but nothing in
            # the document says so, and a must-severity accusation needs more than
            # "probably". Reported as what it is.
            severity = "flag"
            evidence = (f"the note's scope (paragraphs {lo}-{i}) contains an F-derived "
                        f"effect size and no other statistic that takes a 95% interval, "
                        f"but nothing in the table attaches the interval to it -- the "
                        f"tool cannot establish which column this note describes; "
                        f"ADJUDICATE")
        # RELABELLING IS NOT RECOMPUTING (see check_ci_level's note). A table note rewritten
        # to "90%" over columns still holding 95% bounds is false about every row, so ask
        # whether the columns are moving and ship the note's correction exactly when they are.
        governed = [e for j in range(lo, i) for e in es_state.get(j, [])]
        # `header-only` IS A MOVING LABEL WITH NOTHING UNDER IT: the column declares a level
        # and prints no interval, so the header is corrected above and the note describing
        # it may move with it. It is neither `ok` nor `corrected` (no bound was recomputed).
        blocked = [(j, e) for j in range(lo, i) for e in es_state.get(j, [])
                   if e[0] not in ("ok", "corrected", "header-only")]
        note_fix = src_j = src_q = None
        if severity == "must" and governed and not blocked:
            # BUILT FROM THE MATCH'S OWN SPANS, never by string replace: `CI = 95%` and
            # `CI indicates 95 %` both match, and anchoring on a literal would miss the
            # second. Same rule as `_recompute_interval`, forty lines of which exist
            # because a sibling branch did not have it.
            src_j, src_q = next((j, e[2]) for j in range(lo, i)
                                for e in es_state.get(j, []))
            raw, b = paras[i], mnote.start()
            note_fix = (raw[b:mnote.span(1)[0]] + "90"
                        + raw[mnote.span(1)[1]:mnote.end()])
        if blocked:
            # `P5`: the refusal is REPORTED, with the paragraph and the reason, so the
            # author can see what would have to change for the note to be correctable —
            # not merely performed by a silently absent `replace`.
            evidence += ("; the note is not rewritten because "
                         + "; ".join(f"the interval in paragraph {j} is not moving to "
                                     f"90% — {e[1]}" for j, e in blocked[:3]))
        elif not governed:
            evidence += ("; the note is not rewritten because no interval under it could "
                         "be read as an F-derived effect size with a printed level, so "
                         "this tool cannot say the columns are moving with the label")
        F.add("COH-CILEVEL-01", severity, i, anchor,
              f"a table note declares {lvl}% intervals over a table of an F-derived "
              f"effect size, whose correct level is 90%",
              "The note must describe the statistic the table actually contains.",
              evidence,
              ("The note moves with the column header it describes, which declares the "
               "level for a column this table prints no interval in."
               if note_fix and all(e[0] == "header-only" for e in governed) else
               "The note moves with the columns it describes: every interval in its "
               "scope is at 90% once this run's changes are accepted."
               if note_fix else
               "Recompute the interval at 90%, then correct the note."),
              replace=note_fix, at=mnote.start(),
              source="document" if note_fix else None,
              source_ref=f"{F.document}:para {src_j}" if note_fix else None,
              source_quote=src_q if note_fix else None,
              layer="1-numbers-certain" if note_fix else None,
              derivation=(
                  f"90% is the level an F-derived, zero-bounded effect size takes "
                  f"(the correspondence with an unadjusted two-sided alpha of .05); "
                  f"every interval this note governs is at 90% once this run's changes "
                  f"are accepted, {len([e for e in governed if e[0] == 'corrected'])} of "
                  f"them by a correction in this same run and "
                  f"{len([e for e in governed if e[0] == 'ok'])} already"
                  if note_fix and any(e[0] != "header-only" for e in governed) else
                  "90% is the level an F-derived, zero-bounded effect size takes (the "
                  "correspondence with an unadjusted two-sided alpha of .05); this "
                  "note's table prints no interval, so the level lives only in the "
                  "column header, which is corrected in this same run"
                  if note_fix else None))


# ------------------------------------------------------------------------ hypotheses
# "Hypotheses 6, 7 and 8", "Hypotheses 5-8", "Hypotheses 5 to 8" -- all three refer to
# every number in the run. Accepting only the list form would leave every number after the
# first of a range unreferenced. Same shape as the `Tables 12 and 13` run in check_xrefs.
# The dash is the NORMALISED en dash: matching is always on normalised text.
HYP_REF = re.compile(r"\bHypothes[ie]s\s+"
                     r"((?:\d+[a-z]?)(?:\s*(?:,|and|to|-|&)\s*\d+[a-z]?)*)", re.I)

# A STATEMENT is the identifier introducing its own text. Three forms, all real: a bare
# cell in a hypotheses table ("H2a"), the identifier with its description on one line
# ("H1: Participants will ..."), and the long form with an explicit separator
# ("Hypothesis 1. Participants will ...").
# An explicit separator is required for the long form, so that the reporting sentence
# "Hypothesis 1 was supported" is not mistaken for a statement of it, while the ordinary
# `H1: Participants will ...` layout is accepted.
#
# GROUP 1 IS THE IDENTIFIER AS PRINTED, and it is load-bearing twice over: it is the text
# the finding anchors on, and its span is what stops a statement from counting as a
# REFERENCE to itself.
HYP_STATED = [re.compile(p, re.I | re.M) for p in (
    r"^\s*(H\s*(\d+[a-z]?))\s*$",
    r"^\s*(H\s*(\d+[a-z]?))\s*[:.\-]\s+\S",
    r"^\s*(Hypothes[ie]s\s+(\d+[a-z]?))\s*[:.]\s+\S",
    # STATED IN A SENTENCE: "We predicted that ... (H1)". The authors must be the ones predicting, and
    # what they predict must stand between the verb and the label: "As predicted, ... (H1)" is a result.
    r"\b(?:we|I|the authors)\s+(?:\w+\s+){0,3}?(?:predict|hypothesi[sz]e|expect|propose)(?:e?d)?\b"
    r"[^.;?!()]{20,400}\(((?:H|Hypothesis\s)\s*(\d+[a-z]?))\)")]


HYP_HEAD = re.compile(r"(?:Hypothes[ie]s|H)\s*(?:#|no\.?|number)?", re.I)


# `H1` IS ALSO A HISTAMINE RECEPTOR, a heading level and a virus protein. A bare label is
# read as a hypothesis for certain only when its sentence talks about one, or when the
# paper states hypotheses under such labels; a label followed by one of these nouns is none.
H_OTHER = re.compile(r"\s*-?\s*(?:receptors?|(?:receptor )?(?:ant)?agonis\w+|blockers?|"
                     r"(?:anti)?histamin\w*|histones?|headings?|tags?|proteins?|subunits?|strains?)\b", re.I)
H_CONTEXT = re.compile(r"\bhypothes|\bsupport|\bconfirm|\bcorroborat|\breject|\bpredict|"
                       r"\bpre-?regist", re.I)
H_BIOLOGY = re.compile(r"\bhiston|\binfluenza|\bvirus|\bantigen|\bhistamin|\bantihistamin|\breceptor|\bantagonist|\bblocker", re.I)


def _names_a_hypothesis(t, start, end):
    """True for certain, False when the sentence is about something else, None if unclear."""
    sent = _sentence_around(t, start)
    if H_BIOLOGY.search(sent) or re.search(r"\bH\s?0\b", sent):   # H0 against H1 is the test's own pair
        return False
    # `[H1]` and `(H1)` are how a paper tags a result or a prediction with its label.
    tagged = t[:start].rstrip()[-1:] in ("(", "[") and t[end:].lstrip()[:1] in (")", "]")
    return True if tagged or H_CONTEXT.search(sent) else None


# A RANGE IS EXPANDED ONLY SO FAR. `Tables 1-20000` in a document nobody has vetted would
# otherwise become twenty thousand findings; no paper numbers this many exhibits.
MAX_RANGE = 200


def tabled_hypotheses(tables):
    """[(paragraph, id)] of a table whose column `Hypothesis` holds plain numbers and whose rows say what each one is."""
    out = []
    for tb in tables or []:
        rows, where = tb.get("rows") or [], tb.get("cell_paras") or []
        col = next((c for c, x in enumerate(rows[0] if rows else []) if HYP_HEAD.fullmatch(x.strip())), None)
        for row, at in zip(rows[1:], where[1:]) if col is not None else ():
            if col < len(row) and re.fullmatch(r"\d+[a-z]?", row[col].strip()) and max(map(len, row)) > 25 and at[col]:
                out.append((at[col][0], row[col].strip().lower()))
    return out


def check_hypotheses(paras, F, context=None, tables=None):
    """Hypotheses referenced in the body but never stated, and vice versa.

    A Results section may refer to hypotheses that are never stated, and a reader cannot
    evaluate "we found support for Hypothesis 6" against nothing.

    EVERY FINDING ANCHORS ON THE TEXT THAT PRODUCED IT, never on a reconstructed
    identifier: a body writing "Hypotheses 6, 7 and 8" contains no `Hypothesis 6`, so
    redline could not place the edit.
    """
    ref = defaultdict(list)          # id -> [(paragraph, offset, text as printed, certain)]
    wide = []
    stated = {}                      # id -> (paragraph, offset, text as printed)
    # A hypothesis is routinely STATED in the main manuscript and TESTED in the
    # supplement, or the reverse. Scanning one file alone reports both halves as defects.
    # Context contributes statements and references; findings stay with the primary.
    n_primary = len(paras)
    raw = list(paras) + list(context or [])
    for i, t in enumerate(normalised(raw)):
        # STATEMENTS FIRST: their spans are what the reference scan must not re-read.
        # A paragraph reading "Hypothesis 2. Participants will comply" STATES H2; it does
        # not refer to it. Only the bare-cell layout was guarded against this, so a
        # hypothesis stated in either of the other two forms and never mentioned again
        # registered as its own reference and the "stated but never referred to" branch
        # could not fire for it at all -- a check unable to report the defect it exists for.
        spans = []
        for pat in HYP_STATED:
            for m in pat.finditer(t):
                spans.append((m.start(1), m.end(1)))
                stated.setdefault(m.group(2).lower(),
                                  (i, m.start(1), raw[i][m.start(1):m.end(1)]))

        def is_statement(at):
            return any(lo <= at < hi for lo, hi in spans)

        for m in HYP_REF.finditer(t):
            if is_statement(m.start()):
                continue
            span = m.group(1)
            # A RANGE MEANS EVERY NUMBER IN IT, wherever it sits in the list: each `N-M`
            # inside "Hypotheses 1, 3-5" is expanded on its own. Only pure-digit
            # endpoints, and A LETTER ABUTTING EITHER ENDPOINT MEANS THIS IS NOT A PLAIN
            # RANGE ("Hypotheses 3-5a" names a lettered series this tool cannot enumerate).
            ids, at = [], 0
            for rng in re.finditer(r"(?<![0-9a-z])(\d+)\s*(?:to|-)\s*(\d+)(?![a-z])", span):
                ids += re.findall(r"\d+[a-z]?", span[at:rng.start()])
                lo_, hi_ = sorted((int(rng.group(1)), int(rng.group(2))))
                if hi_ - lo_ > MAX_RANGE:
                    wide.append((i, m.group(0)))
                else:
                    ids += [str(n) for n in range(lo_, hi_ + 1)]
                at = rng.end()
            ids += re.findall(r"\d+[a-z]?", span[at:])
            # `Hypothesis 1, 20 participants` IS NOT A LIST: a number after a bare comma
            # that runs straight into a word may belong to the next clause.
            loose = (ids[-1] if len(ids) > 1 and re.search(r",\s*\d+$", span)
                     and re.match(r"\s+[A-Za-z]|\s*%", t[m.end():]) else None)
            for k, hid in enumerate(ids):
                ref[hid.lower()].append((i, m.start(), raw[i][m.start():m.end()],
                                         not (hid == loose and k == len(ids) - 1)))
        # `H1` in running prose REFERS to Hypothesis 1. Without this a paper that states
        # H1 in its table and writes "H1 was supported" was told its hypothesis is
        # "never tested or referred to again" (mine, D3). The identifier must be glued
        # to its number, so H2O and H1N1 -- where a word character follows -- do not match.
        for m in re.finditer(r"\bH(\d+[a-z]?)\b", t):
            if is_statement(m.start()):
                continue
            if H_OTHER.match(t, m.end()):
                continue
            ref[m.group(1).lower()].append(
                (i, m.start(), raw[i][m.start():m.end()],
                 _names_a_hypothesis(t, m.start(), m.end())))
    for i, hid in tabled_hypotheses(tables):
        stated.setdefault(hid, (i, 0, raw[i].strip()))
    for hid in sorted(set(ref) | set(stated)):
        # THE HYPOTHESIS ID IS THE CANDIDATE AND A PARAGRAPH IS WHERE IT WAS SEEN.
        # `stated` maps id -> ONE (paragraph, offset, text); `ref` maps id -> a LIST of
        # them. Two shapes, so the paragraph is taken from each in its own way.
        F.ran("COH-HYP-01",
              para=(stated[hid][0] if hid in stated
                    else (ref[hid][0][0] if ref.get(hid) else None)))
    unsure = []
    for hid, where in sorted(ref.items()):
        if hid in stated:
            continue
        seen = [w for w in where if w[0] < n_primary]
        # None = a bare label whose sentence says nothing about hypotheses. It counts when
        # the paper does state hypotheses, so that the labels are known to be in use.
        here = [w for w in seen if w[3] or (w[3] is None and stated)]
        if not here:
            unsure += [(w[0], w[2]) for w in seen]
            continue                    # or referenced only in a companion document
        i, at, text, _ = here[0]
        F.add("COH-HYP-01", "must", i, text,
              f"Hypothesis {hid} is referred to in the body but is stated nowhere",
              ("A reader cannot evaluate a claim of support for a hypothesis the paper "
               "never states. Every hypothesis tested must be stated."),
              f"referenced in {len(here)} paragraph(s): "
              f"{', '.join(str(w[0]) for w in here[:6])}; no line of the document "
              f"declares it as a hypothesis identifier",
              "Add it to the hypotheses table, or renumber the reference.",
              replace=None, at=at)
    if unsure:
        F.note(f"COH-HYP-01 could not tell whether {len(unsure)} label(s) name a hypothesis, "
               f"so none was reported as unstated: "
               + "; ".join(f"para {i} ({w[:40]!r})" for i, w in unsure[:6])
               + ("; ..." if len(unsure) > 6 else ""))
    if wide:
        F.note(f"COH-HYP-01 did not expand {len(wide)} range(s) of more than {MAX_RANGE} "
               f"hypotheses: " + "; ".join(f"para {i} ({w[:40]!r})" for i, w in wide[:6]))
    for hid, (p, at, text) in sorted(stated.items()):
        if p >= n_primary:
            continue                    # stated in a companion document
        if hid not in ref:
            F.add("COH-HYP-01", "should", p, text,
                  f"Hypothesis {hid} is stated but never tested or referred to again",
                  "A stated hypothesis with no result leaves the reader unable to tell "
                  "whether it was dropped, forgotten, or silently disconfirmed.",
                  f"declared at paragraph {p}; no reference anywhere in the body",
                  "Report its result, or say why it was not tested.",
                  replace=None, at=at)


# ------------------------------------------------------------- table / figure cross-refs
def caption_label(kind, s):
    """(letter prefix, number) if `s` is the caption of `kind` N, else None: is it a caption
    rather than a sentence about it?

    Three accepted layouts, in decreasing order of certainty:

        "Table 1"                     APA 7 -- the number alone on its line
        "Table 1. Descriptives"       an explicit separator
        "Table 1 Descriptives"        Word's caption style -- NO separator

    Only the first two were recognised, so an APA-7 or Word-captioned table drew a
    MUST-severity "referred to in the text but has no caption" against a manuscript
    that captions it correctly (mine, E).

    The third layout is ambiguous with an ordinary sentence, so it is accepted only
    when the word after the number is CAPITALISED and the line is short -- a title, not
    a sentence. "Table 9 shows the means" keeps its lowercase verb and is correctly not
    a caption; without that guard, adding this layout would have quietly retired the
    check by inventing a caption for every table the text merely mentions.
    """
    # A DASH BEFORE A NUMBER IS A RANGE, NOT A CAPTION SEPARATOR: a paragraph opening
    # "Table 26 - 32 shows a summary" refers to tables and does not caption Table 26.
    if re.match(rf"^{kind}\s+[A-Z]{{0,2}}\d+\s*[-–—]\s*[A-Z]{{0,2}}\d", s):
        return None
    # A LIST OF TABLES IS AN INDEX, NOT A PAGE OF CAPTIONS. "Table 1. Descriptive
    # statistics ........ 12" matches the separator layout exactly, so a contents page
    # would double every caption and raise mass must-findings.
    #
    # NARROW: what marks a contents page is the LEADER (dotted, a tab, or a run of spaces
    # holding the page number out to the right margin). "Table 3. Correlations among
    # variables in Study 2" is a real caption; a single space before a trailing number is
    # ordinary prose. Missing a TOC line costs a phantom caption; rejecting a real caption
    # costs an accusation.
    if (re.search(r"(?:\.\s?){3,}|…", s)
            or re.search(r"(?:\t|[ ]{2,})\d{1,4}\s*$", s)):
        return None
    m = re.match(rf"^{kind}\s+([A-Z]{{0,2}})(\d+)\s*[:.\-]?\s*$", s) \
        or re.match(rf"^{kind}\s+([A-Z]{{0,2}})(\d+)\s*[:.\-]\s+\S", s)
    if m:
        return m.group(1), int(m.group(2))
    m = re.match(rf"^{kind}\s+([A-Z]{{0,2}})(\d+)\s+[A-Z]", s)
    if m and len(s.split()) <= 20:
        return m.group(1), int(m.group(2))
    return None


def caption_number(kind, s):
    """The number of a caption that carries no letter (`Table 3`), or None."""
    lab = caption_label(kind, s)
    return lab[1] if lab and not lab[0] else None


# "of the original article", "in Rivera et al. (2006)", "reported by Smith (2019)": the
# phrase that says an exhibit belongs to somebody else's paper. Looked for in the SENTENCE
# around the reference, not in a fixed character window, which lands mid-clause.
ANOTHER_PAPER = re.compile(
    r"\bof the (?:original|target|source) (?:article|paper|study|studies)\b"
    r"|\bin the (?:original|target) (?:article|paper|study)\b"
    r"|\b(?:their|his|her|authors['’]|\w+['’]s)\s+(?:Table|Figure)\b", re.I)
IN_A_WORK = re.compile(r"\s*,?\s*(?:of|in|from|by)\s+[A-Z][\w'’-]+(?:,?\s+(?:(?:and|&)\s+[A-Z][\w'’-]+|et\s+al\.?))?,?\s*\(?\s*(?:19|20)\d\d")


def _refers_to_another_paper(t, start, end):
    """Does the sentence carrying the cross-reference at [start, end) attribute the exhibit
    elsewhere? The whole printed span is one reference, so `Tables 3 and 4 of the original
    article` attributes both."""
    # The sentence around the reference: from the previous full stop to the next.
    lo = max(t.rfind(". ", 0, start) + 2, 0)
    hi = t.find(". ", end)
    # ATTRIBUTION, NOT THE PRESENCE OF A BRACKET. "Consistent with Cohen (1988),
    # Table 2 shows medium-to-large effects." is about THIS paper's Table 2.
    if ANOTHER_PAPER.search(t[lo:hi if hi > 0 else len(t)]):
        return True
    # A citation IMMEDIATELY AFTER the reference is attribution ("Table 4 (Rivera et
    # al., 2006)"). Anywhere else it is just a sentence that happens to cite something.
    if IN_A_WORK.match(t[end:end + 80]):   # `Figure 1 in Smith et al. (2020)`
        return True
    tail = t[end:end + 30].split(". ")[0]
    return bool(re.match(r"\s*(?:of|in|from)?\s*\(", tail) and CITATION.search(tail))


# `Supplementary Table 3` AND `Table 3 in the supplement` POINT AT ANOTHER DOCUMENT'S
# numbering, which this file cannot confirm or refute.
SUPPLEMENT_BEFORE = re.compile(r"(?:\bsupplement\w*|\bsupporting|\bonline|\bappendix)\s+$", re.I)
SUPPLEMENT_AFTER = re.compile(r"\s*,?\s*(?:in|of|from)\s+(?:the|our)\s+(?:online\s+)?"
                              r"(?:supplement|appendi|supporting)", re.I)


def _may_be_another_papers(t, start, end):
    """Is there any sign that the exhibit is somebody else's? Enough not to rewrite its number, not to call it theirs."""
    return bool(CITATION.search(_sentence_around(t, start)) or
                re.match(r"\s+(?:of|in|from)\s+the\s+(?!(?:main|present|current|manuscript|text|paper)\b)", t[end:end + 60]))


LABEL_TOKEN = re.compile(r"([A-Za-z]{1,2})?(\d+)")


class Xref:
    """One printed cross-reference: its span and the exhibits it names.

    `items` is [(key, start, end, certain)] for the labels as printed and `inside` the keys a
    range covers without printing them. CERTAIN means the text can only be naming that
    exhibit. `Table 1, 2020 participants` cannot: the second number may open the next
    clause, so it may satisfy a caption and never convicts for a missing one.
    """

    def __init__(self, para, t, m):
        self.para, self.start, self.end = para, m.start(), m.end()
        kind = "Table" if m.group(1).lower() == "table" else "Figure"
        # `Fig. 3` is read as a reference; captions so abbreviated are not read as captions.
        abbreviated = m.group(1).lower() == "fig"
        base, span, after = m.start(3), m.group(3), t[m.end():]
        self.elsewhere = _refers_to_another_paper(t, m.start(), m.end())
        outside = bool(SUPPLEMENT_BEFORE.search(t[:m.start()]) or SUPPLEMENT_AFTER.match(after))
        toks = list(LABEL_TOKEN.finditer(span))
        seps = [span[x.end():y.start()].strip().lower() for x, y in zip(toks, toks[1:])]
        # THE LAST NUMBER RUNS INTO A WORD, A PER CENT SIGN OR MORE DIGITS.
        runs_on = re.match(r"\s+[A-Za-z]|\s*%|[.,]\d", after)
        glued = re.match(r"[.,]\d", after)
        loose = bool(len(toks) > 1 and runs_on
                     and (seps[-1] == "," or (not m.group(2) and seps[-1] in ("and", "&"))
                          or glued))
        self.items, self.inside, self.wide = [], [], False
        prev = None
        for k, x in enumerate(toks):
            prefix, n = (x.group(1) or "").upper(), int(x.group(2))
            ranged = k > 0 and seps[k - 1] in ("to", "-", "–")
            if ranged and not prefix and prev:
                prefix = prev[1]                       # `Figures S1-3`
            key = (kind, prefix, n)
            sure = not (outside or abbreviated
                        # `Table 3.1` is a chapter's numbering, which is not read here.
                        or (glued and k == len(toks) - 1)
                        or (loose and (k == len(toks) - 1 or (k > 0 and not m.group(2)))))
            # NO EXHIBIT IS NUMBER 2020: after a comma it is a year or a count.
            if k > 0 and not ranged and (n >= 1000 or x.group(2).startswith("0")):
                prev = None
                continue
            self.items.append((key, base + x.start(), base + x.end(), sure))
            if ranged and prev and prev[1] == prefix:
                lo, hi = sorted((prev[2], n))
                if hi - lo > MAX_RANGE:
                    self.wide = True
                    self.items = [(a, b, c, False) if a in (prev, key) else (a, b, c, d)
                                  for a, b, c, d in self.items]
                else:
                    self.inside += [((kind, prefix, j), sure) for j in range(lo + 1, hi)]
            prev = key

    def keys(self):
        return [(k, sure) for k, _s, _e, sure in self.items] + self.inside


def _exhibit(key):
    return f"{key[0]} {key[1]}{key[2]}"


def check_xrefs(paras, F, context=None, parts=None):
    """Cross-references, resolved across the WHOLE SUBMISSION PACKAGE.

    A SUPPLEMENT'S FIGURES ARE REFERENCED FROM THE MAIN MANUSCRIPT. Checking one file in
    isolation reports dozens of exhibits as "captioned but never referred to" although they
    are referenced, just not in the file being read. Equally, a supplement that says "as
    reported in Table 5" means the main manuscript's Table 5.

    So `context` (the package's other documents) contributes both captions and references
    for RESOLUTION, while findings are only ever reported against the primary document.
    NUMBERING GAPS still come from the primary document alone: main and supplementary
    number their exhibits independently, so merging the two namespaces would invent gaps.

    An exhibit's key is (kind, letter prefix, number); `Table S1` and `Table 1` are two.
    `parts` names each paragraph's story: a running header that reads like a caption is
    not one.
    """
    caps, refs, caps_ctx = {}, defaultdict(list), {}
    repeated = set()
    nctx = normalised(context or [])
    # PASS ONE: what the companion documents caption themselves.
    for i, t in enumerate(nctx):
        s = t.strip()
        for kind in ("Table", "Figure"):
            lab = caption_label(kind, s)
            if lab is not None:
                caps_ctx.setdefault((kind, *lab), i)
    # A CROSS-REFERENCE IS SEPARATED BY A SPACE, NEVER BY A TAB OR A LINE BREAK (see the
    # pattern's definition above).
    # PASS TWO: their references, but ONLY for numbers they do not caption themselves.
    #
    # MAIN AND SUPPLEMENTARY NUMBER THEIR EXHIBITS INDEPENDENTLY, both from 1. A one-pass
    # merge would let the supplement's "Table 6", which means its own, satisfy the main
    # manuscript's quite different Table 6, and a real finding would disappear. A
    # reference resolves inside its own document first; only a number that document does
    # not caption can be pointing outward.
    for i, t in enumerate(nctx):
        for m in XREF_RE.finditer(t):
            for key, _sure in Xref(-1, t, m).keys():
                if key not in caps_ctx:
                    refs[key].append(None)              # None = "in another document"
    npars, printed = normalised(paras), []
    for i, t in enumerate(npars):
        s = t.strip()
        in_body = parts is None or parts[i] == "word/document.xml"
        own = None
        for kind in ("Table", "Figure"):
            lab = caption_label(kind, s)
            if lab is not None:
                own = (kind, *lab)
                if not in_body:
                    continue
                if own in caps:
                    repeated.add(own)
                caps.setdefault(own, i)
        # "Tables 12 and 13", "Tables 7, 8 and 9", "Tables 16 to 19" all reference EVERY
        # number in the run; matching only the first would report correctly-referenced
        # tables as unreferenced. Case-insensitive, because manuscripts write "please check
        # table 5" mid-sentence.
        for m in XREF_RE.finditer(t):
            if own is not None and not t[:m.start()].strip():
                continue                                # the caption's own label
            x = Xref(i, t, m)
            printed.append(x)
            for key, _sure in x.keys():
                refs[key].append(x)

    for k in set(list(caps) + list(refs)):
        first = next((x.para for x in refs.get(k, []) if x), None)
        F.ran("COH-XREF-01", para=caps.get(k) if k in caps else first)
    lettered = {(k[0], k[1]) for k in list(caps) + list(caps_ctx)}
    unsure = []
    for k, where in sorted(refs.items()):
        if k in caps or k in caps_ctx:
            continue
        # A CITED PAPER'S EXHIBITS ARE NOT THIS PAPER'S. "from the means in Table 4 of the
        # original article (Rivera et al., 2006)" is not a reference to a missing exhibit,
        # and a replication cites the target article's table numbers constantly.
        seen = [x for x in where if x and not x.elsewhere]
        # A LETTERED EXHIBIT USUALLY LIVES IN THE SUPPLEMENT. Where no document read here
        # captions any exhibit of that letter, the supplement was simply not supplied.
        here = [x for x in seen if (k, True) in x.keys()
                and (not k[1] or (k[0], k[1]) in lettered)]
        if not here:
            unsure += [(x.para, _exhibit(k)) for x in seen[:1]]
            continue
        at = here[0]
        F.add("COH-XREF-01", "must", at.para, _exhibit(k),
              f"{_exhibit(k)} is referred to in the text but has no caption",
              "A cross-reference to a non-existent exhibit is a dead end for the reader.",
              f"referred to at paragraph(s) "
              f"{', '.join(str(w) for w in list(dict.fromkeys(x.para for x in here))[:6])}; "
              f"no caption line matches, in this document or in any companion "
              f"document supplied",
              "Add the exhibit, or correct the reference.",
              # ANCHORED ON THE TEXT AS PRINTED: `Tables 3 and 9` contains no `Table 9`.
              find=paras[at.para][at.start:at.end], replace=None, at=at.start)
    if unsure:
        F.note(f"COH-XREF-01 could not decide whether {len(unsure)} exhibit(s) named in the "
               f"text exist: the reference points at a supplement that was not supplied, or "
               f"its number may not be an exhibit's: "
               + "; ".join(f"{w} (para {i})" for i, w in unsure[:8])
               + ("; ..." if len(unsure) > 8 else ""))
    wide = [x for x in printed if x.wide]
    if wide:
        F.note(f"COH-XREF-01 did not expand {len(wide)} range(s) of more than {MAX_RANGE} "
               f"exhibits, so the numbers inside them were not checked: "
               + "; ".join(f"para {x.para} ({paras[x.para][x.start:x.end][:40]!r})"
                           for x in wide[:6]))
    # A SYSTEMIC PATTERN IS ONE FINDING, NOT NINETY. A supplement may lay out dozens of
    # captioned figures (study materials) that the main manuscript points at collectively.
    # Reported per exhibit that buries the real defects; reported once it is a navigability
    # observation about the document as a whole.
    UNREF_CLASS = 5
    unref = defaultdict(list)
    for k, where in sorted(caps.items()):
        if k not in refs:
            unref[k[:2]].append((k[2], where))
    for (kind, prefix), items in sorted(unref.items()):
        if len(items) < UNREF_CLASS:
            continue
        nums = ", ".join(f"{prefix}{n}" for n, _ in items[:20]) + ("…" if len(items) > 20 else "")
        # ONLY ONE OF THE TWO REMEDIES IS WRITABLE, so this is a correction: referencing
        # each exhibit where discussed needs placements the document does not determine;
        # one sentence saying they are laid out in order can be written from the captions.
        first_para = items[0][1]
        lo, hi = min(n for n, _ in items), max(n for n, _ in items)
        head = docxtext.cut_at_word(paras[first_para], 120)
        F.add("COH-XREF-01", "should", first_para, f"{kind} {prefix}{items[0][0]}",
              f"{len(items)} captioned {kind.lower()}s are never referred to in the text",
              "An exhibit no text points at cannot be navigated to. At this scale it is "
              "one structural observation about the document, not one defect per exhibit: "
              "a materials supplement legitimately lays exhibits out in order and is "
              "pointed at collectively — but it has to SAY so, or a reader meeting "
              "eighty-one uncited figures cannot tell that from an editing accident.",
              f"{kind}s {nums} have captions; no in-text reference here or in any "
              f"companion document supplied",
              "Accept the inserted sentence if these exhibits really are meant to be read "
              "in order and referred to collectively. Reject it and add the individual "
              "cross-references if each is discussed somewhere — that placement is not "
              "something this tool can read off the document, which is why it is not "
              "offered as a second tracked change.",
              find=head, at=0,
              block={"op": "insert", "after": head,
                     "occurrence": docxtext.occurrence_of(paras, first_para, head, 0),
                     "content": [{"type": "paragraph",
                                  "text": f"{kind}s {prefix}{lo} to {prefix}{hi} are presented in order "
                                          f"and are referred to collectively rather than "
                                          f"individually."}]},
              source="document", source_ref=f"{F.document}:para {first_para}",
              source_quote=head,
              derivation=f"{prefix}{lo} and {prefix}{hi} are the lowest and highest numbers "
                         f"on this document's {kind.lower()} captions")
    for k, where in sorted(caps.items()):
        if k not in refs and len(unref[k[:2]]) < UNREF_CLASS:
            # OFFER EVERY OPTION: the reference goes at the end of the nearest body
            # paragraph BEFORE the caption, which is where a reader meets the exhibit, and
            # the removal is a tracked deletion of the caption.
            prev = next((j for j in range(where - 1, -1, -1)
                         if len(paras[j].strip()) > 60
                         and caption_label("Table", paras[j]) is None
                         and caption_label("Figure", paras[j]) is None), None)
            label = _exhibit(k)
            gid = f"COH-XREF-01:{k[0]}-{k[1]}{k[2]}"
            common = dict(check="COH-XREF-01", severity="should", para=where,
                          text=f"{label}",
                          what=f"{label} has a caption but is never referred to in "
                               f"the text",
                          why="An exhibit the text never points at is either redundant or "
                              "the reference was lost in editing. A reader has no route "
                              "to it and a typesetter has nowhere to place it.",
                          evidence=f"caption at paragraph {where}; no in-text reference "
                                   f"here or in any companion document supplied",
                          verify=f"Accept exactly one and reject the other."
                                 + ("" if prev is not None else
                                    " Only the removal is offered: no body paragraph "
                                    "before this caption is long enough to carry a "
                                    "cross-reference without guessing where it belongs."),
                          choice=gid if prev is not None else None,
                          source="document",
                          source_ref=f"{F.document}:para {where}")
            if prev is not None:
                tail = paras[prev].rstrip()
                cut = tail[-60:]
                # ITS `para` IS THE PARAGRAPH THE ANCHOR IS IN, not the caption's.
                # `docxtext.Anchors` checks the anchor against the paragraph the row NAMES,
                # and a row whose `find` is elsewhere is RELOCATED, which strips `replace`
                # by design and would turn this option into one that changes nothing.
                F.add(option=f"keep it and point at it: add a cross-reference to the "
                             f"paragraph before the caption",
                      find=cut, at=len(tail) - len(cut),
                      replace=f"{cut.rstrip('.')} (see {label}).",
                      # THE EXHIBIT'S NUMBER IS THE ONLY VALUE THIS INSERTS, and it comes
                      # from the caption this finding is about — not from the sentence it
                      # is inserted into, which is why `provenance.problems` cannot find
                      # it there and is right to ask.
                      derivation=f"the only value inserted is {k[1]}{k[2]}, the number on the "
                                 f"caption at paragraph {where}; nothing else in the "
                                 f"sentence changes",
                      **{key: v for key, v in common.items()
                         if key not in ("para", "text", "source_ref")},
                      para=prev, text=cut,
                      source_ref=f"{F.document}:para {prev}", source_quote=cut)
            F.add(option=f"remove it: {label} is not discussed anywhere",
                  find=docxtext.cut_at_word(paras[where], 120), at=0,
                  # WHICH MATCH: the caption's words can also occur earlier, and a block
                  # edit with no `occurrence` strikes the first paragraph holding them.
                  block={"op": "delete", "anchor": docxtext.cut_at_word(paras[where], 120),
                         "occurrence": docxtext.occurrence_of(
                             paras, where, docxtext.cut_at_word(paras[where], 120), 0)},
                  source_quote=docxtext.cut_at_word(paras[where], 120), **common)
    for kind, prefix in sorted({k[:2] for k in caps}):
        nums = sorted(n for (k, p, n) in caps if (k, p) == (kind, prefix))
        missing = nums[-1] - nums[0] + 1 - len(nums)
        if missing <= 0:
            continue
        if missing > MAX_RANGE:
            F.note(f"COH-XREF-01 did not check the {kind.lower()} numbering for gaps: the "
                   f"captions run from {prefix}{nums[0]} to {prefix}{nums[-1]}, which is not "
                   f"one numbered series.")
            continue
        gaps = [n for n in range(nums[0], nums[-1]) if n not in nums]
        skipped = ", ".join(f"{prefix}{g}" for g in gaps)
        common = dict(
            check="COH-XREF-01", severity="should",
            what=f"{kind} numbering skips {skipped}",
            why="A gap means an exhibit was deleted without renumbering, so every "
                "later cross-reference may point at the wrong one.")
        present = ", ".join(f"{prefix}{x}" for x in nums)
        twice = sorted(k for k in repeated if k[:2] == (kind, prefix))
        if twice:
            # A NUMBER USED TWICE BESIDE A GAP: 1, 1, 3 is most likely 1, 2, 3 with one
            # caption mistyped, and closing the gap would move the right one.
            k = min(k for k in caps if k[:2] == (kind, prefix) and k[2] > gaps[0])
            F.add(**common, para=caps[k], text=_exhibit(k),
                  evidence=f"captions present: {present}; {_exhibit(twice[0])} is captioned "
                           f"more than once, so the missing number may belong to one of "
                           f"those captions and no renumbering is proposed",
                  verify="Settle the repeated number first, then close any gap that is left.")
            continue
        # THE RENUMBERING IS DETERMINATE: each exhibit after a gap moves down by the
        # number of gaps below it.
        #
        # ONE EDIT PER PLACE, NEVER `all: true`. That edit is a plain substring
        # replacement: it turns `Table 30` into `Table 20` while renaming Table 3, misses
        # the 5 of `Tables 1, 2 and 5`, and would renumber another paper's Table 5. Every
        # place is therefore rewritten from the numbers read there, all at once.
        new = {(kind, prefix, n): n - len([g for g in gaps if g < n]) for n in nums}
        moved = {k: v for k, v in new.items() if v != k[2]}
        places = []
        for k in sorted(moved):
            i = caps[k]
            m = re.match(rf"\s*({kind}\s+)([A-Z]{{0,2}})(\d+)", npars[i])
            places.append((i, m.start(1), m.end(), [(k, m.start(3), m.end(3))], "caption"))
        left = []
        for x in printed:
            hit = [(k, s_ + len(re.match(r"[A-Za-z]*", npars[x.para][s_:e_]).group(0)), e_, sure)
                   for k, s_, e_, sure in x.items if k in moved]
            if not hit:
                continue
            # A SENTENCE THAT NAMES ANOTHER PAPER'S EXHIBITS may name this paper's too, so
            # its references are handed over by name rather than rewritten.
            if (not x.elsewhere and all(sure for *_x, sure in hit)
                    and not _may_be_another_papers(npars[x.para], x.start, x.end)):
                places.append((x.para, x.start, x.end, [h[:3] for h in hit], "reference"))
            else:
                left.append(x)
        for i, start, end, hits, role in places:
            raw, out, cur = paras[i], [], start
            for k, s_, e_ in hits:
                out += [raw[cur:s_], str(moved[k])]
                cur = e_
            out.append(raw[cur:end])
            moves = "; ".join(f"{_exhibit(k)} moves down {k[2] - moved[k]} to "
                              f"{prefix}{moved[k]}" for k, _s, _e in hits)
            F.add(**common, para=i, text=raw[start:end],
                  evidence=f"captions present: {present}; {moves}",
                  verify=f"Accept the whole renumbering or none of it: this {role} is one of "
                         f"{len(places)} places that change together, and accepting only "
                         f"some would recreate the mismatch this fixes.",
                  find=raw[start:end], replace="".join(out), at=start,
                  source="document", source_ref=f"{F.document}:para {i}",
                  source_quote=raw[start:end],
                  derivation="; ".join(
                      f"{moved[k]} is {k[2]} less the {k[2] - moved[k]} missing number(s) "
                      f"below it ({', '.join(str(g) for g in gaps if g < k[2])})"
                      for k, _s, _e in hits))
        if left:
            F.note(f"COH-XREF-01 left {len(left)} reference(s) out of the proposed "
                   f"{kind.lower()} renumbering because their wording is ambiguous or their "
                   f"sentence names another paper's exhibits; check them by hand if you accept "
                   f"it: "
                   + "; ".join(f"para {x.para} ({paras[x.para][x.start:x.end][:40]!r})"
                               for x in left[:6]))


# -------------------------------------------------------------- abstract vs body
# ONE PARTITION, WRITTEN ONCE. These three patterns are a partition of "headings that can
# end an abstract" into the half only a body section carries and the half a structured
# abstract may carry itself — and they were three hand-maintained copies of it. The
# structured-abstract report fires only when the ending heading is an ABSTRACT_LABEL, so a
# term added to ABSTRACT_END alone would silently stop it firing, removing a note whose
# whole purpose is to say the check established nothing. Deriving ABSTRACT_END from the
# two halves makes that drift impossible. (Noticed by all three round-five passes; both
# models judged the redundancy harmless, which it is until someone edits one of them.)
_HARD_END = r"introduction|keywords?|key\s+words"
_LABEL = r"background|methods?|materials\s+and\s+methods"
ABSTRACT_END = re.compile(rf"^(?:\d+\.?\s*)?(?:{_HARD_END}|{_LABEL})$")
# "Background", "Method" and "Materials and Methods" are ALSO the section labels of a
# STRUCTURED ABSTRACT. Cutting the abstract at its own first label would turn the rest of
# it into the body corpus, so every abstract statistic would clear itself with nothing
# recording it. A heading that only a body section carries ends the abstract for certain;
# a label the abstract may carry itself only does so when no such heading follows.
ABSTRACT_HARD_END = re.compile(rf"^(?:\d+\.?\s*)?(?:{_HARD_END})$")
# The labels a STRUCTURED abstract carries, which are also body headings — which is
# exactly why they cannot end an abstract on their own.
ABSTRACT_LABEL = re.compile(rf"^(?:\d+\.?\s*)?(?:{_LABEL})$")
NUMERAL = re.compile(rf"-?{_THOUSANDS}(?![\d,])|-?\d*\.\d+(?:[eE][-+]?\d+)?|-?\d+")
# THE NAME A NUMBER CARRIES, when one is printed right before it: `p = .35`, `r(38) = .35`.
# A body number with no name (a table cell, "a correlation of .35") may be any statistic.
NAMED = re.compile(r"((?:(?<![^\W\d_])[dgr]_[a-zA-Z]{1,4}|[^\W\d_]+)(?:\s*2\s*p?|\s*p\s*2)?)[\s*]*(?:[(\[][^()\[\]]{0,30}[)\]]\s*)?"
                   r"(?:<=|>=|[<>=≤≥≈])\s*$")


def _family(name):
    """One key per statistic however it is written: every zero-bounded effect size is one."""
    name = re.sub(r"\s", "", name)
    if re.fullmatch(BOUNDED_ES, name, re.I) or name.lower() in ("eta", "η", "ηp", "etap"):
        return "bounded"
    if name.lower().endswith("squared"):
        return "bounded"
    if re.fullmatch(r"(?:d|g)(?:_\w+|[a-z]{0,2})", name):
        return "d"   # d, dz, d_av and Hedges' g print one effect in close variants
    if name in ("ρ", "rho", "rs"):
        return "r"
    return name[:1] if name[:1] in "rFt" and (len(name) <= 3 or "_" in name) else name


def _heading(t):
    return t.strip().lower().rstrip(".:")


def _as_printed(v, decimals):
    """A body value written the way a manuscript writes it, for an evidence line.

    `repr(0.35)` is `0.35`; psychology prints `.35`, and quoting a number back in a form
    the document does not contain invites the author to search for it and fail.
    """
    if v is None:
        return "nothing"
    s = f"{v:.{max(0, decimals or 0)}f}"
    return s.replace("0.", ".", 1) if s.startswith("0.") else s


def check_abstract(paras, F, context=None):
    """Every statistic the Abstract reports must reappear in the body.

    An Abstract-only number is either a result that was dropped from the Results during
    revision, or a typo -- and it is the number most readers will see.

    SCOPE, STATED HONESTLY: this compares the values printed after `r`, `F`, `t`, `d` and
    the bounded effect-size family (see STAT below). p values, sample sizes, percentages
    and interval bounds in the Abstract are NOT checked, and the run says so with a count.

    A VALUE IS CLEARED BY THE SAME STATISTIC, NOT BY ANY EQUAL NUMBER: `r = .35` is not
    restated by `p = .35`, nor by a number in the reference list.
    """
    npars = normalised(paras)
    start = next((i for i, t in enumerate(npars) if _heading(t) == "abstract"), None)
    if start is None:
        # A SILENT RETURN IS A CLEAN RESULT NOBODY EARNED. With no paragraph reading
        # exactly "Abstract" -- the ordinary inline layout "Abstract: We examined ..." is
        # one -- this check produced no candidates, no findings and no note, which reads
        # from the outside exactly like an abstract with nothing wrong in it.
        F.note("COH-ABSTRACT-01 DID NOT RUN: no paragraph in this document is the "
               "heading 'Abstract', so the abstract could not be located. Nothing was "
               "established about the values it reports.")
        return
    # WHERE THE ABSTRACT ENDS DECIDES BOTH SIDES OF THIS CHECK, so it must not be
    # guessed. The old fallback of `start + 6` failed in two directions at once on a
    # document with no Introduction heading: abstract paragraphs past the sixth were
    # never checked, AND those same paragraphs became the "body" corpus, so an
    # abstract-only value could be cleared by its own second mention (mine, J).
    # Fall back to a one-paragraph abstract -- the common case, and the direction that
    # misses rather than accuses -- and RECORD that the boundary was not found.
    ends = [i for i, t in enumerate(npars[start + 1:], start + 1)
            if ABSTRACT_END.match(_heading(t))]
    hard = [i for i in ends if ABSTRACT_HARD_END.match(_heading(npars[i]))]
    end = ends[0] if ends else None
    if ends and hard and end not in hard:
        # The first heading that could end the abstract is one a structured abstract
        # carries itself, and a heading only a body section carries follows it. Read the
        # abstract to the latter, and say so: this is a judgment, not a measurement.
        F.remark(f"paragraph {start} appears to open a STRUCTURED abstract: its own section "
               f"labels ({', '.join(_heading(npars[i]) for i in ends if i < hard[0])}) "
               f"were skipped and the Abstract was read to paragraph {hard[0]}. Cut at "
               f"the first label instead, the rest of the abstract would have become the "
               f"body corpus and cleared its own values.")
        end = hard[0]
    elif ends and not hard and ABSTRACT_LABEL.match(_heading(npars[ends[0]])):
        # THE RESCUE NEEDS SOMEWHERE TO READ TO. With no Introduction or Keywords heading,
        # a structured abstract is cut at its own first label. That cannot be fixed without
        # guessing where the abstract stops, so it is REPORTED.
        F.note(f"paragraph {start} may open a STRUCTURED abstract — paragraph {ends[0]} is "
               f"{_heading(npars[ends[0]])!r}, which is both a body heading and a "
               f"structured abstract's own label — and no Introduction or Keywords "
               f"heading follows it, so the Abstract was cut there. If it IS a structured "
               f"abstract, everything after that label became the body corpus and cleared "
               f"its own values: COH-ABSTRACT-01 established nothing about them.")
    if end is None:
        # `start` is the paragraph that IS the heading, so `start + 1` scanned the word
        # "Abstract" and nothing else: zero candidates, zero findings, and a note saying
        # it "checked only paragraph N" -- true, useless, and indistinguishable from a
        # clean abstract. One paragraph of actual abstract is the fallback.
        end = start + 2
        F.note(f"the end of the Abstract could not be located (no Introduction / "
               f"Keywords / Method heading follows paragraph {start}); COH-ABSTRACT-01 "
               f"checked paragraph {start + 1} only and may have missed abstract values")
    # A value the Abstract reports may be carried in the supplement rather than
    # the main Results. That is a reporting choice, not a missing number.
    #
    # THE CORPUS IS NORMALISED, BECAUSE THE VALUES ARE. An Abstract printing a U+2212 MINUS
    # is extracted as ASCII and must be searched for in a body normalised the same way, or
    # it never matches its own restatement.
    def without_references(ps):
        lo, hi = sections.sections(ps).get("references", (0, 0))
        return ps[:lo] + ps[hi:]

    body_values = []
    refs_lo, refs_hi = sections.sections(npars).get("references", (0, 0))
    corpus = [t for i, t in enumerate(npars) if i >= end and not refs_lo <= i < refs_hi]
    corpus += without_references(normalised(list(context or [])))
    for t in corpus:
        for x in NUMERAL.finditer(t):
            name = NAMED.search(t[max(0, x.start() - 60):x.start()])
            body_values.append((val(x.group(0)), dec(x.group(0)),
                                _family(name.group(1)) if name else None))

    def best_match(s, family=None):
        """The finest precision at which some body value equals this printed one.

        NUMBERS, NOT STRINGS. "0.28" in the Abstract and ".28" in a table are the same
        value, and an Abstract often rounds what the Results print in full (`r = .35` and
        `r = .354`). So compare at the COARSER of the two printed precisions. Equal to the
        Abstract's own precision means the body carries the value as printed; fewer means
        the body carries only a rounder version of it, which is reported as such.

        AN ORDINAL IS NOT A ROUNDED STATISTIC. `body_values` holds every numeral in the
        document, including the `1` of "Study 1". An integer has zero decimals, so the
        coarser-precision rule would use a tolerance of +/- 0.5 and any Abstract value
        near any integer would "match". A body integer may satisfy an Abstract integer,
        and nothing else.

        With `family`, a body number printed under ANOTHER statistic's name is passed over.

        Returns (decimals matched at, the body value that matched, an equal whole number).
        """
        va, da = val(s), dec(s)
        best, best_v, integer_v = None, None, None
        for vb, db, name in body_values:
            if family and name and name != family:
                continue
            if db == 0 and da > 0:
                # AN INTEGER IS RECORDED SEPARATELY, NOT DISCARDED, so `d = 4.0` in the
                # Abstract, printed `d = 4` in the body, is not reported as absent. An
                # exact integer match is reported at flag severity, saying what it is.
                if vb == va and integer_v is None:
                    integer_v = vb
                continue
            d = min(da, db)
            if abs(vb - va) <= 0.5 * 10 ** -d + 1e-9:
                if best is None or d > best:
                    best, best_v = d, vb
                    if best == da:
                        break
        return best, best_v, integer_v

    # A LEFT BOUNDARY ON THE SINGLE-LETTER ALTERNATIVES: without it "power = .96" matches
    # at the `r` of *power* and a must finding lands mid-word on a correct sentence.
    STAT = re.compile(rf"(?P<name>{BOUNDED_ES}|(?<![A-Za-z])(?:r|F|t|d))\s*"
                      rf"(?:[(\[]\s*[\d.,\s]+[)\]])?\s*=\s*(?P<v>-?{_NUM}){_END}")
    others = 0
    for i in range(start, end):
        taken = [m.span() for m in STAT.finditer(npars[i])]
        others += sum(1 for x in NUMERAL.finditer(npars[i])
                      if not any(lo <= x.start() < hi for lo, hi in taken)
                      and not re.search(r"[A-Za-z]$", npars[i][:x.start()]))
        for m in STAT.finditer(npars[i]):
            # A value the Abstract explicitly attributes to the ORIGINAL study ("original:"
            # versus "replication:") is not expected to recur in this paper's Results.
            head = npars[i][max(0, m.start() - 60):m.start()].lower()
            if "original:" in head and "replication:" not in head.split("original:")[-1]:
                continue
            F.ran("COH-ABSTRACT-01", para=i)
            v = m["v"]
            matched, matched_v, integer_v = best_match(v, _family(m["name"]))
            if matched is not None and matched >= dec(v):
                continue
            if matched is None and integer_v is None and best_match(v)[0] is not None:
                # THE NUMBER IS THERE UNDER ANOTHER NAME. Either the Abstract names the
                # wrong statistic or this one was never reported; the text does not say.
                F.add("COH-ABSTRACT-01", "flag", i, paras[i][m.start():m.end()],
                      "the body reports this value only as a different statistic",
                      ("The Abstract and the body print the same number under different "
                       "names. One of the two is mislabelled, or the Abstract's result is "
                       "missing from the body and the match is a coincidence."),
                      f"{v!r} occurs after the Abstract only beside another statistic's "
                      f"symbol, never beside {m['name']!r}",
                      "Check which statistic this number is, and name it the same way in "
                      "both places.",
                      replace=None, at=m.start())
                continue
            if matched is None and integer_v is not None:
                # The body prints the same number without the Abstract's decimals. That is
                # a precision mismatch, not a missing result, and the reader is told which
                # of the two it is rather than being accused of dropping a value.
                F.add("COH-ABSTRACT-01", "flag", i, paras[i][m.start():m.end()],
                      "the Abstract reports this value with decimals the body does not",
                      ("The body carries the value as a whole number. Nothing is missing, "
                       "but the two printings differ and a reader comparing them sees a "
                       "discrepancy."),
                      f"{v!r} appears after the Abstract as the integer "
                      f"{int(integer_v)!r}; this check will not accept an integer as a "
                      f"rounded decimal, because every ordinal in the document — the 1 of "
                      f"'Study 1', the 2 of 'Table 2' — is one, and doing so cleared "
                      f"Abstract values against them",
                      "Print the value to the same precision in both places.",
                      replace=None, at=m.start())
                continue
            if matched is not None:
                F.add("COH-ABSTRACT-01", "flag", i, paras[i][m.start():m.end()],
                      "the Abstract reports this value to a precision the body never does",
                      ("The number does occur in the body, rounded. That is not a missing "
                       "result, but the body cannot verify the digits the Abstract adds, "
                       "and a reader comparing the two sees a discrepancy."),
                      # `best_match` returns the BEST-precision match, not the sole one,
                      # and the value is quoted as printed (`.35`, not `0.35`).
                      f"{v!r} matches a body value of {_as_printed(matched_v, matched)} "
                      f"at {matched} decimal place(s); the Abstract prints {dec(v)} — the "
                      f"extra precision appears nowhere after the Abstract",
                      "Report the value at the same precision in both places.",
                      replace=None, at=m.start())
                continue
            F.add("COH-ABSTRACT-01", "must", i, paras[i][m.start():m.end()],
                  "a value reported in the Abstract appears nowhere in the body",
                  ("The Abstract is the part most readers see. A number in it that the "
                   "Results do not contain cannot be checked by anyone."),
                  # An evidence line may not describe a comparison the code does not make.
                  f"no value after the Abstract equals {v!r} at the precision either is "
                  f"printed to (the body was searched as numbers, so 0.28/.28/.280 all "
                  f"count; a body value carrying FEWER decimals counts too, but a whole "
                  f"number does not, and would be reported separately)",
                  "Locate the result in the Results, or remove the claim.",
                  replace=None, at=m.start())


    if others:
        F.note(f"COH-ABSTRACT-01 compares only r, F, t, d and zero-bounded effect sizes: "
               f"{others} other number(s) in the Abstract (such as p values, sample sizes, "
               f"percentages and interval bounds) were not compared with the body.")


# ---------------------------------------------------------------------- causal language
# `results in` IS A VERB PHRASE, AND `the results in Table 24` IS NOT IT. A check
# reporting candidates for adjudication lives or dies on the noise ratio. Requiring that
# `results` NOT be preceded by an article, possessive or `summarized` keeps every real use
# ("higher liking results in ...") and drops the noun reading.
CAUSAL = re.compile(r"\b(caused|causes|causing|led to|leads to|resulted in|"
                    r"(?<!the )(?<!these )(?<!those )(?<!our )(?<!their )"
                    r"(?<!summarized )(?<!reported )results in|"
                    r"due to|because of|drives|driven by|produced|increases? the|"
                    r"decreases? the|affects?|influences?|impacts?)\b", re.I)


def check_causal(paras, F, correlational_hint):
    """Causal verbs, REPORTED WITH CONTEXT, never asserted as defects.

    Whether a causal verb is licensed depends on the design, which this tool cannot
    determine. It reports candidates for adjudication; that is the honest contract. A
    tool that asserted these would be manufacturing findings.
    """
    if not correlational_hint:
        return
    npars = normalised(paras)
    # THE REFERENCE LIST IS NOT THE AUTHOR'S PROSE: causal verbs in the titles of cited
    # papers are not for the author to adjudicate. Where the list starts is stated, because
    # a document with no References heading is checked to the end.
    refs = next((i for i, t in enumerate(npars)
                 if _heading(t) in ("references", "reference list", "works cited")), None)
    if refs is None:
        F.note("COH-CAUSAL-01 found no 'References' heading, so the causal sweep read the "
               "WHOLE document. A causal verb inside a cited paper's title is not a claim "
               "this manuscript makes, and any such candidate below is one of those.")
    else:
        F.remark(f"COH-CAUSAL-01 stopped at the 'References' heading (paragraph {refs}): "
               f"{len(npars) - refs} paragraph(s) of reference entries were not swept, "
               f"because a causal verb in somebody else's title is not this manuscript's "
               f"claim.")
    for i, t in enumerate(npars):
        if refs is not None and i >= refs:
            break
        # READ, NOT MATCHED. This sweep asks whether the author used a causal verb, so a
        # paragraph carrying none is one this check answered, and that silence may refute
        # an overclaim candidate. The `break` above is why the reference list is NOT
        # recorded: those paragraphs really were not swept.
        F.read("COH-CAUSAL-01", i)
        for m in CAUSAL.finditer(t):
            F.ran("COH-CAUSAL-01", para=i)
            F.add("COH-CAUSAL-01", "flag", i, paras[i][m.start():m.end()],
                  "causal verb — verify the design licenses it",
                  ("Correlational and cross-sectional comparisons do not license causal "
                   "verbs. This is a candidate for adjudication, not an established "
                   "defect: only the design decides."),
                  f"paragraph {i}: ...{t[max(0, m.start()-70):m.end()+70]}...",
                  "Confirm the sentence describes a manipulated contrast; otherwise "
                  "rephrase as an association.", replace=None,
                  # `3-overclaim`, NOT `1-coherence`. The layer is the KIND of claim, and
                  # this one is about what the design licenses rather than about the
                  # document contradicting itself. It reaches the author beside the
                  # authored overclaim edits, which is where they will weigh it — and it
                  # is strictly better than those, because a rule decided it. The spec
                  # calls layer 3 authored; a deterministic check covering part of it is
                  # not a departure from that, it is the same claim with better evidence.
                  layer="3-overclaim")


# ---------------------------------------------------------------------------- main
# WHAT THE COMMENT MAY SAY ABOUT R. `effectsize_ci` maps the noncentrality as
# lambda / (lambda + df_error), matching R's `effectsize`, so the note must not call R's
# result approximate. It says only what is true of both, and names the one-sided default
# that does mislead.
EFFECTSIZE_NOTE = ("The interval inverts the noncentral F distribution (Steiger 2004) and "
                   "maps the noncentrality to partial eta-squared as lambda / (lambda + "
                   "df_error), as R's effectsize::eta_squared(..., ci = .90, "
                   "alternative = 'two.sided') does. Its default is ONE-sided.")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc", required=True)
    ap.add_argument("--companion", action="append", default=[],
                    help="another document in the SAME submission package (repeatable): "
                         "the supplementary, the reply letter. Its text resolves "
                         "cross-references, hypothesis statements and Abstract values, "
                         "but findings are only ever reported against --doc. Checking a "
                         "supplement alone reported dozens of exhibits as never "
                         "referenced; every one is referenced from the main manuscript.")
    ap.add_argument("--json")
    ap.add_argument("--emit-edits", help="write an edits.yaml for redline.py")
    ap.add_argument("--alpha", type=float, default=None,
                    help="the significance level the paper uses. Default: what the document "
                         "itself states, or .05 when it states none.")
    ap.add_argument("--causal", action="store_true",
                    help="run the causal-language sweep (reports candidates for "
                         "adjudication; off by default because it is not a defect list)")
    ap.add_argument("--max-findings", type=int, default=None,
                    help="exit non-zero above this many must-severity findings")
    # `--only` RUNS SELECTED CHECKS ALONE. It lets one deterministic check (for example
    # COH-CILEVEL-01, which recomputes both bounds by inverting the noncentral F from the
    # row's own F and df) be added to a review without the others.
    ap.add_argument("--only", action="append", default=[], metavar="CHECK",
                    help="run only these checks (repeatable), e.g. --only COH-CILEVEL-01. "
                         "An unknown name is a REFUSAL, never a silent no-op.")
    a = ap.parse_args()
    KNOWN = {"COH-PVAL-01", "COH-DF-01", "COH-CILEVEL-01", "COH-HYP-01", "COH-XREF-01",
             "COH-ABSTRACT-01", "COH-CAUSAL-01"}
    bad = sorted(set(a.only) - KNOWN)
    if bad:
        sys.exit(f"REFUSED: --only names check(s) this tool does not have: "
                 f"{', '.join(bad)}. Known: {', '.join(sorted(KNOWN))}.")

    def wanted(check):
        return not a.only or check in a.only

    doc = docxtext.Doc(a.doc)
    paras, parts = doc.paras, doc.parts
    context, companions = [], []
    for c in a.companion:
        cd = docxtext.Doc(c)
        context += cd.paras
        companions.append((c, len(cd.paras)))
    F = Findings(os.path.basename(a.doc))
    # THE RESULTS TABLES, for the branch of the CI-level rule that reads a GRID rather than
    # a sentence — where most of these intervals are actually printed. Imported here rather
    # than at module scope because `exhibits` imports `caption_number` from this file, so a
    # top-level import is a cycle. Its paragraph indices are docxtext's, which it keeps
    # aligned on purpose; a run where they diverged would anchor every cell correction to
    # the wrong paragraph, so the two lists are compared in `test_coherence_tables.py`.
    tables = None
    try:
        import exhibits                                            # noqa: E402
        ex = exhibits.read_exhibits(a.doc)
        # THE INDEX IS THE WHOLE CONTRACT. `cell_paras` holds paragraph NUMBERS, and this
        # function anchors corrections into `paras`. If those two lists ever stop being
        # the same list, every cell correction lands on the wrong paragraph — silently,
        # and looking exactly like a correct run. `read_exhibits` builds its paragraphs
        # with `docxtext.Doc` precisely so they agree; this refuses rather than trusting
        # that it still does.
        if len(ex.paras) != len(paras):                            # pragma: no cover
            F.note(f"COH-CILEVEL-01: the table reader and this checker disagree about "
                   f"how many paragraphs this document has ({len(ex.paras)} vs "
                   f"{len(paras)}), so no confidence level printed as a column header "
                   f"was checked. A cell correction anchored through a mismatched index "
                   f"would land on the wrong paragraph.")
        else:
            tables = ex.tables
    except Exception as exc:                                       # pragma: no cover
        F.note(f"COH-CILEVEL-01: this document's tables could not be read ({exc}), so no "
               f"confidence level printed as a column header was checked. That is an "
               f"unchecked column, not a clean one.")
    alphas = (a.alpha,) if a.alpha is not None else stated_alphas(normalised(paras))
    if wanted("COH-PVAL-01"):
        check_pvalues(paras, F, alphas)
    if wanted("COH-DF-01"):
        check_df_vs_n(paras, F, parts)
    if wanted("COH-CILEVEL-01"):
        check_ci_level(paras, F, parts, tables, alphas)
    if wanted("COH-HYP-01"):
        check_hypotheses(paras, F, context, tables)
    if wanted("COH-XREF-01"):
        check_xrefs(paras, F, context, parts)
    if wanted("COH-ABSTRACT-01"):
        check_abstract(paras, F, context)
    if wanted("COH-CAUSAL-01"):
        check_causal(paras, F, a.causal)

    by_check = Counter(r["check"] for r in F.rows)
    by_sev = Counter(r["severity"] for r in F.rows)
    print(f"document : {a.doc}")
    # WHICH STORIES WERE READ, printed before any result. Every check here used to read
    # word/document.xml alone, so a statistic in a footnote, an endnote or a header was
    # invisible and the run still said "0 findings" and passed its gate.
    for line in doc.manifest_lines():
        print(line)
    for c, n in companions:
        print(f"companion (context only, never reported against): {c} [{n} paragraphs]")
    if not companions:
        F.note("no companion document supplied — cross-references, hypothesis "
               "statements and Abstract values were resolved against THIS FILE ONLY. "
               "If this manuscript ships with a supplementary, pass it with --companion.")
    print(f"paragraphs: {len(paras)}\n")
    ALL = ["COH-PVAL-01", "COH-DF-01", "COH-CILEVEL-01", "COH-HYP-01",
           "COH-XREF-01", "COH-ABSTRACT-01"] + (["COH-CAUSAL-01"] if a.causal else [])
    ALL = [c for c in ALL if wanted(c)]
    print(f"{'check':<18}{'candidates':>11}{'findings':>10}")
    for c in ALL:
        # Printing the CANDIDATE count next to the finding count is what stops "0
        # findings" from being confusable with "the check extracted nothing".
        print(f"  {c:<16}{F.checked.get(c, 0):>11}{by_check.get(c, 0):>10}"
              f"{'   <- extracted nothing' if not F.checked.get(c) else ''}")
    print(f"\nfindings: {len(F.rows)}  (must={by_sev.get('must',0)} "
          f"should={by_sev.get('should',0)} flag={by_sev.get('flag',0)})")

    # WHAT THE RUN COULD NOT ESTABLISH, printed next to what it found. A scope a check
    # failed to resolve makes its clean result mean less than it looks, and the one
    # thing that must never happen is for that to be invisible.
    if F.notes:
        print(f"\nLIMITS OF THIS RUN ({len(F.notes)}):")
        for n in F.notes:
            print(f"  ! {n}")
    if F.remarks:
        print(f"\nNOTES ({len(F.remarks)}):")
        for n in F.remarks:
            print(f"  - {n}")

    for r in F.rows:
        print(f"\n[{r['severity'].upper():<6}] {r['check']}  para {r['para']}")
        print(f"  text     : {r['text'][:150]}")
        print(f"  what     : {r['what']}")
        print(f"  evidence : {r['evidence'][:220]}")

    # THE EDITS ARE BUILT FIRST, so that anything the emitter learns (above all, a finding
    # it could NOT anchor) is in `F.notes` before the JSON serialises them.
    if a.emit_edits:
        import yaml
        # ONE FINDING, ONE PLACE. Collapsing every row sharing an anchor into one
        # `all: true` edit would rewrite EVERY body paragraph containing the string,
        # including ones this checker examined and VINDICATED.
        edits, unanchored, seen_ids = [], [], set()
        place = docxtext.Anchors(paras)
        for n, r in enumerate(F.rows, 1):
            wanted_find = r["find"]
            anchor, why_not = place.fields(r)
            if r["find"] != wanted_find:
                r["format"] = None      # a moved comment may not restyle where it landed
            if anchor is None:
                unanchored.append((r["check"], r["para"],
                                   f'{(r["find"] or "")[:50]} — {why_not}'))
                continue
            eid = f"{r['check']}-{n:03d}"
            assert eid not in seen_ids, f"duplicate edit id {eid}"
            seen_ids.add(eid)
            e = {"id": eid,
                 "tier": {"must": 1, "should": 2, "flag": 3}[r["severity"]],
                 "find": r["find"], **anchor,
                 "what": r["what"], "why": r["why"],
                 "evidence": r["evidence"], "remedy": r["verify"]}
            # EVERY EDIT NAMES ITS LAYER. The layer is the Word revision author, and an
            # edit without one cannot be filtered in the review pane. A finding that set
            # its own keeps it; `carry` runs after and wins.
            e["layer"] = "1-coherence"
            provenance.carry(e, r)
            # `is not None`, NOT truthiness. `replace: ""` is a proposed DELETION, and
            # redline emits a real w:del for it.
            if r["replace"] is not None:
                e["replace"] = r["replace"]
            # A BLOCK EDIT AND AN ALL-OCCURRENCES EDIT REACH THE FILE TOO. Without these
            # two lines each would be computed, stored on the row, and dropped here.
            if r.get("block"):
                e["block"] = {k: v for k, v in r["block"].items() if v is not None}
            if r.get("all"):
                # `all` AND `occurrence` ARE MUTUALLY EXCLUSIVE. `Anchors.fields` returns
                # an occurrence for every row; leaving it beside `all: true` gives redline
                # two contradictory addresses for one edit.
                e["all"] = True
                e.pop("occurrence", None)
            edits.append(e)
        # A group that lost a member on the way stops being a choice, together.
        for g in provenance.close_broken_choices(edits):
            F.remark(f"`choice` group {g} lost a member before it could be shipped, "
                   f"so its remaining repair travels alone rather than as a choice.")
        os.makedirs(os.path.dirname(a.emit_edits) or ".", exist_ok=True)
        with open(a.emit_edits, "w", encoding="utf-8") as f:
            yaml.safe_dump(edits, f, sort_keys=False, allow_unicode=True, width=100)
        print(f"-> {a.emit_edits}  ({len(edits)} proposed tracked changes)")
        if unanchored:
            # NEVER A SILENT DROP, AND NEVER ONLY ON STDOUT, which a pipeline may discard
            # on success. It goes into `limits`, which the JSON carries.
            F.note(f"{len(unanchored)} finding(s) could NOT be anchored to any paragraph "
                   f"and are REPORT-ONLY: they are in this JSON and will NOT appear in the "
                   f"review copy — "
                   + "; ".join(f"{c} para {p}" for c, p, _ in unanchored[:6]))
            print(f"   ! {len(unanchored)} finding(s) could NOT be anchored and are in "
                  f"the JSON only:")
            for check, para, txt in unanchored[:10]:
                print(f"     - {check} para {para}: {txt!r}")

    if a.json:
        os.makedirs(os.path.dirname(a.json) or ".", exist_ok=True)
        json.dump({"document": a.doc, "checks": list(ALL),
                   "candidates": dict(F.checked),
                   # WHERE, not only how many: the coverage report reads this.
                   "examined_paras": F.examined.payload(),
                   "limits": F.notes, "notes": F.remarks, "findings": F.rows},
                  open(a.json, "w", encoding="utf-8"), indent=1)
        print(f"\n-> {a.json}")

    if a.max_findings is not None and by_sev.get("must", 0) > a.max_findings:
        print(f"\nFAIL: {by_sev.get('must', 0)} must-severity findings, "
              f"limit is {a.max_findings}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
