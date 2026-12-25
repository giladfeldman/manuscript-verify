"""APA 7 section 6.36 for statistics that cannot exceed 1: no leading zero on the value or on its CI bounds.

Why: a text can still print "r(18) = 0.86 ... 95% CI [0.67, 0.94]", "V/phi = 0.31" and "r = -0.05". notation.py
(NOT-ZERO-01) catches "r = 0.86" but not a negative value, "V/phi" or the CI bounds, and replacement text written by
edits can carry leading zeros too. One rule, applied at both sources: `norm()` rewrites the `replace` text of every merged
edit (`python apa_bounded.py ALL.yaml`), and an edit-building script can use it to propose tracked changes for base text no
edit touches.

Bounded statistics: r, V, phi, V/phi, eta-squared (plain and partial), R-squared. NOT beta, d, g, t, F, means or
mediation coefficients (they can exceed 1). A CI is treated as the statistic's CI when its bracket follows the
statistic's value within the same clause (no parenthesis or semicolon in between).

A CI alone in its own paragraph or table cell ("r = .33" in one cell, "[0.26, 0.39]" in the next) is the bounded
statistic's CI when the previous non-empty paragraph ENDS with that statistic's value.

Usage: python apa_bounded.py edits.yaml        rewrites `replace` in place and lists every change
       python apa_bounded.py --check-text accepted.txt [...]   gate: exit 1 on any leading zero left
       python apa_bounded.py --selftest
"""
import re
import sys

STAT = r"(?:\bV/[ϕφ]|\br|\bV|[ϕφ]|η²|ηp²|η2|ηp2|η²p|ηG²|ω²|ωp²|ε²|R²|\bR2\b|adj\. R²)"
EQ = r"[ \u00a0]*=[ \u00a0]*"                         # any run of spaces: the base has "r  = .59", "V/ϕ =  0.07"
VALUE = rf"({STAT}(?:\(\d+\))?{EQ})(-?)0(\.\d)"
# The gap between the value and "[" may hold "p < .001" or "95% CI" but NOT another statistic's "x =": in
# "r = .33, d = 0.40, 95% CI [0.10, 0.70]" the CI is d's. The estimate may be
# an integer ("r = 0, 95% CI [0.00, 0.10]").
OTHER = r"(?<![\w.])(?!p\b|n\b|N\b|CI\b)[A-Za-zβδηωεχϕφΔ][A-Za-z²]*(?:\([^()]*\))?[ \u00a0]*[=≈]"
GAP = rf"(?:(?!{OTHER})[^\[\]();]){{0,70}}?"
WITH_CI = rf"({STAT}(?:\(\d+\))?{EQ}-?(?:\d+(?:\.\d+)?|\.\d+){GAP}\[)([^\]]*)(\])"
# The reverse rule: statistics that CAN exceed 1 keep the zero (d, g, beta, b, M, SD, SE, t, F, OR).
UNBOUNDED = r"(?<![\w.])(?:d|g|β|b|B|M|SD|SE|t|F|OR)"
ADD_ZERO = rf"({UNBOUNDED}(?:\([^()]*\))?{EQ})(-?)\.(\d)"


def _bounds(m):
    inside = re.sub(r"(^|[\s,])(-?)0(\.\d)", r"\1\2\3", m.group(2))
    return m.group(1) + inside + m.group(3)


SECOND = rf"(V/[ϕφ]{EQ}-?0?\.\d+/)(-?)0(\.\d)"          # "V/phi = .38/0.37": the second value


CI_ALONE = r"\s*\[[^\[\]]*\]\s*"                                  # a paragraph that is only "[a, b]"
ENDS_BOUNDED = rf"{STAT}(?:\(\d+\))?{EQ}[-−]?0?\.\d+\s*$"       # "... r = -.01" at the end of a paragraph


def norm_ci(text):
    """The bounds of a CI that stands alone (caller has checked the previous paragraph ends with a bounded stat)."""
    return re.sub(r"(^|[\s,\[])(-?)0(\.\d)", r"\1\2\3", text)


def norm_para(prev, text):
    """norm() plus the CI-alone rule; prev = the previous non-empty paragraph."""
    if re.fullmatch(CI_ALONE, text) and re.search(ENDS_BOUNDED, prev or ""):
        return norm_ci(text)
    return norm(text)


def check_text(path):
    """Gate on the accept-all text: every paragraph, with the previous non-empty one as context."""
    prev, bad = "", []
    for i, line in enumerate(open(path, encoding="utf-8").read().split("\n"), 1):
        if not line.strip():
            continue
        if norm_para(prev, line) != line:
            bad.append((i, line.strip()[:90]))
        prev = line
    for i, line in bad:
        print(f"   {path}:{i}: APA leading zero wrong (dropped on d/beta/b/M/t, or kept on r/V/phi/eta2/R2): {line!r}")
    print(f"apa_bounded check-text: {len(bad)} paragraph(s) with an APA leading-zero error in {path}")
    return len(bad)


def norm(text):
    out = re.sub(ADD_ZERO, r"\1\g<2>0.\3", text)
    out = re.sub(VALUE, r"\1\2\3", out)
    out = re.sub(SECOND, r"\1\2\3", out)
    return re.sub(WITH_CI, _bounds, out)


def selftest():
    cases = {
        "(r(18) = 0.86, p < .001, 95% CI [0.67, 0.94])": "(r(18) = .86, p < .001, 95% CI [.67, .94])",
        "(r = -0.05, 95% CI [-0.48, 0.40])": "(r = -.05, 95% CI [-.48, .40])",
        "V/ϕ = 0.37[0.24, 0.50]": "V/ϕ = .37[.24, .50]",
        "V/ϕ = 0.38/0.37\n[0.24, 0.51]": "V/ϕ = .38/.37\n[.24, .51]",
        "ϕ= 0.27)": "ϕ= .27)",
        "η² = 0.003": "η² = .003",
        # unchanged: d, beta, means, mediation effects, a CI in another clause
        "(d = 0.04, 95% CI [-0.18, 0.27])": "(d = 0.04, 95% CI [-0.18, 0.27])",
        "(β = 0.43, 95% CI [0.37, 0.49])": "(β = 0.43, 95% CI [0.37, 0.49])",
        "indirect effect = 0, SE = 0.01, 95% CI [-0.03, 0.03]": "indirect effect = 0, SE = 0.01, 95% CI [-0.03, 0.03]",
        "r = .33; M = 0.50 [0.40, 0.60]": "r = .33; M = 0.50 [0.40, 0.60]",
        "M = 24.6, SD = 30.7": "M = 24.6, SD = 30.7",
        "r  = .59[0.45, 0.70]": "r  = .59[.45, .70]",
        "V/ϕ =  0.07[0.00, 0.15]": "V/ϕ =  .07[.00, .15]",
        "V/ϕ  = 0.09": "V/ϕ  = .09",
        # another statistic between the value and the CI; integer estimate; more symbols; the reverse
        "r = 0.33, d = 0.40, 95% CI [0.10, 0.70]": "r = .33, d = 0.40, 95% CI [0.10, 0.70]",
        "r = .33, β = 0.43, 95% CI [0.37, 0.49]": "r = .33, β = 0.43, 95% CI [0.37, 0.49]",
        "r = 0, 95% CI [0.00, 0.10]": "r = 0, 95% CI [.00, .10]",
        "R2 = 0.12": "R2 = .12", "ω² = 0.05 [0.01, 0.09]": "ω² = .05 [.01, .09]",
        "d = .14, 95% CI [-0.08, 0.37]": "d = 0.14, 95% CI [-0.08, 0.37]",
        "β = -.09, t(96)": "β = -0.09, t(96)", "b = .59": "b = 0.59", "d = .41[0.04, 0.69]": "d = 0.41[0.04, 0.69]",
        "p = .220; d = .14": "p = .220; d = 0.14",
        "SD = 30.7": "SD = 30.7",
    }
    alone = {("r = -.01", "[-0.09, 0.06]"): "[-.09, .06]",
             ("η² = .03", "[0.00, 0.11]"): "[.00, .11]",
             ("d = 0.14", "[-0.08, 0.37]"): "[-0.08, 0.37]",            # d: unchanged
             ("p < .001", "[0.26, 0.39]"): "[0.26, 0.39]",              # no statistic before it: unchanged
             ("r = .33 (Table 3)", "[0.26, 0.39]"): "[0.26, 0.39]"}     # statistic not at the end: unchanged
    for (prev, k), v in alone.items():
        cases[f"{prev} || {k}"] = v
    def run(k):
        if " || " in k:
            prev, t = k.split(" || ")
            return norm_para(prev, t)
        return norm(k)
    bad = [(k, run(k), v) for k, v in cases.items() if run(k) != v]
    for k, got, want in bad:
        print(f"FAIL {k!r}: got {got!r}, want {want!r}")
    print(f"selftest: {len(cases) - len(bad)}/{len(cases)} ok")
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    if sys.argv[1:2] == ["--check-text"]:
        sys.exit(1 if sum(check_text(p) for p in sys.argv[2:]) else 0)
    import yaml
    path = sys.argv[1]
    edits = yaml.safe_load(open(path, encoding="utf-8")) or []
    n = 0
    for e in edits:
        r = e.get("replace")
        if isinstance(r, str) and norm(r) != r:
            e["replace"] = norm(r); n += 1
            print(f"   {e['id']}: leading zeros dropped on bounded statistics (APA 7 6.36)")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(edits, f, allow_unicode=True, sort_keys=False, width=110)
    print(f"apa_bounded: {n} replacement(s) normalised in {path}")
