"""The confidence interval an effect size should have carried, computed rather than relabelled.

WHY THIS EXISTS
    An effect size takes a 95% interval, EXCEPT a non-negative one (partial eta-squared,
    eta-squared, R^2, f^2, omega^2), which is F-derived and bounded at zero and takes the
    90% interval, so that the interval and a two-sided alpha = .05 test agree. A 95%
    interval around a zero-bounded effect size can contain zero while p < .05, which is a
    paper contradicting itself.

    Finding the defect is not enough: rewriting only the LABEL `95%` -> `90%` leaves bounds
    computed at 95% under a label claiming 90%, which is worse. And a comment saying
    "recompute at 90%" leaves the author homework for a value the sentence's own F
    statistic determines completely. Where the manuscript prints the F and its df beside
    the effect size, the correct interval is a computation, not a judgement.

THE METHOD, AND WHY NOT A CLOSED FORM
    There is no closed form. The interval is Steiger's (2004): invert the noncentral F
    distribution for the noncentrality that puts the observed F at each tail, then map
    lambda to the effect size. `lambda_low` solves P(F <= f | lambda) = 1 - alpha/2 and
    `lambda_high` solves P(F <= f | lambda) = alpha/2 — the cdf DECREASES in lambda, so the
    larger target probability yields the smaller noncentrality. Where the observed F is not
    large enough for the cdf at lambda = 0 to reach the target, the bound is 0, which is
    what a lower bound of exactly zero in a published interval means.

    eta2_partial = lambda / (lambda + df_error).

    THE DENOMINATOR. Two conventions map the same noncentrality to partial eta-squared:
    lambda / (lambda + df1 + df2 + 1) (Steiger 2004's N) and lambda / (lambda + df_error),
    which is what R's `effectsize` uses (`F_to_eta2` passes ncp/df1 through the point
    formula df1*F / (df1*F + df_error)). Both invert the SAME noncentrality; they differ
    only in this last step. This module uses df_error, to match R.

THE PRINTED STATISTIC IS ROUNDED, SO THE INTERVAL IS ITSELF AN INTERVAL
    `F(1, 33) = 47.21` means F is somewhere in [47.205, 47.215). Recomputing from the
    midpoint and publishing the answer to three decimals asserts precision the manuscript
    never supplied. Every function here that starts from a printed string propagates that
    rounding interval and REFUSES — returns None — unless both ends agree at the precision
    the correction would be written to. It is the same discipline `coherence.recompute_p`
    uses for p values, for the same reason: a correction manufactured out of rounding is a
    wrong number over this tool's signature.
"""
from decimal import Decimal, ROUND_HALF_UP
import math

try:
    from scipy import stats as _st
    from scipy.optimize import brentq as _brentq
except ImportError:                                              # pragma: no cover
    _st = _brentq = None

import numfmt

# THE AGREED RULE, IN ONE PLACE. Every caller asks this function rather than writing `0.90`
# into its own branch, so the rule can be checked, cited and changed once. A statistic this
# module does not know is not silently assigned a level: `None` means "this module has no
# opinion", and a checker that gets None must not assert a defect.
#
#   bounded  — non-negative and F-derived: the interval matching a two-sided alpha = .05
#              test is the 90% one (Steiger 2004; Lakens, Statistical Inferences ch. 7).
#   signed   — can take either sign, so nothing is gained by the correspondence and the
#              conventional 95% interval is correct.
#
# BOTH LEVELS ASSUME alpha = .05, two-sided. A paper testing at another alpha takes other
# levels, so a caller that knows of one must not apply this rule to it.
BOUNDED_FAMILY = ("eta2", "eta2p", "omega2", "epsilon2", "R2", "f2")
SIGNED_FAMILY = ("r", "d", "g", "b", "beta", "OR", "RR", "HR", "mean difference")


def level_for(family):
    """The confidence level a statistic of this family takes, or None if unknown."""
    if family in BOUNDED_FAMILY:
        return 0.90
    if family in SIGNED_FAMILY:
        return 0.95
    return None


def available():
    """Can this module compute anything at all?

    A check that cannot run must SAY it did not run. Returning False here is what lets
    `coherence.py` record a limit instead of reporting a clean CI level for a document
    nothing was computed about.
    """
    return _st is not None and _brentq is not None


# --------------------------------------------------------------- partial eta-squared
def eta2p_point(f, df1, df2):
    """The effect size the F statistic itself implies: df1*F / (df1*F + df2)."""
    return (f * df1) / (f * df1 + df2)


def f_p(f, df1, df2):
    """The p of an F test, or None when it cannot be computed."""
    return float(_st.f.sf(f, df1, df2)) if available() and f >= 0 and df1 > 0 and df2 > 0 else None


def _ncp_at(f, df1, df2, target):
    """The noncentrality lambda with P(F_{df1,df2,lambda} <= f) = target, or 0.0.

    The cdf is strictly decreasing in lambda, so it is bracketed by doubling upward from
    the observed F's own scale rather than by guessing a constant ceiling — a fixed bracket
    silently returns its endpoint for a large F, which is a wrong bound rather than a
    refusal.
    """
    if _st.ncf.cdf(f, df1, df2, 0.0) <= target:
        # Even a central F is already past the target: the bound is zero, and a published
        # interval whose lower bound is exactly 0 is usually this and not a typo.
        return 0.0
    hi = max(f * df1, 1.0)
    for _ in range(60):
        if _st.ncf.cdf(f, df1, df2, hi) <= target:
            break
        hi *= 2
    else:                                                        # pragma: no cover
        return None
    return _brentq(lambda x: _st.ncf.cdf(f, df1, df2, x) - target, 0.0, hi, xtol=1e-9)


def eta2p_ci(f, df1, df2, level=0.90):
    """(lo, hi): the two-sided `level` interval for partial eta-squared, or None.

    `level` is the interval's own coverage. The tail probabilities are alpha/2 on each
    side — a ONE-sided interval is what `effectsize::eta_squared` returns by DEFAULT
    (`alternative = "greater"`), and it is not the interval a paper reporting a two-sided
    test should print. Getting that default wrong is the commonest way this number is
    published incorrectly, which is why it is spelled out at every call site.
    """
    if not available() or f <= 0 or df1 <= 0 or df2 <= 0:
        return None
    alpha = 1.0 - level
    lo_ncp = _ncp_at(f, df1, df2, 1 - alpha / 2)
    hi_ncp = _ncp_at(f, df1, df2, alpha / 2)
    if lo_ncp is None or hi_ncp is None:                         # pragma: no cover
        return None
    # lambda / (lambda + df_error): matches R's `effectsize` (see the docstring).
    return lo_ncp / (lo_ncp + df2), hi_ncp / (hi_ncp + df2)


# ------------------------------------------------------------------------ correlation
def r_ci(r, n, level=0.95):
    """(lo, hi): the Fisher-z interval for a correlation, or None.

    `n` is the SAMPLE SIZE, not the degrees of freedom. A manuscript prints `r(210)`, which
    is df = n - 2; the caller converts, and this function refuses n < 4 rather than
    returning an interval from a negative standard error.
    """
    if not available() or n < 4 or abs(r) >= 1:
        return None
    z = math.atanh(r)
    se = 1.0 / math.sqrt(n - 3)
    crit = _st.norm.ppf(1 - (1 - level) / 2)
    return math.tanh(z - crit * se), math.tanh(z + crit * se)


# --------------------------------------------------- rounding intervals of printed values
def printed_range(s):
    """The interval a printed number actually denotes: `"47.21"` -> (47.205, 47.215).

    Returned as a closed pair because both ends are evaluated; the half-open subtlety at
    the top is far below the precision anything downstream is written to. Scientific
    notation is read at its own last digit: `"5e-3"` -> (.0045, .0055).
    """
    half = 0.5 * (10 ** -numfmt.dec(s))
    d = numfmt.number(s)
    v = float(str(s).strip()) if d is None else float(d)
    return v - half, v + half


def eta2p_ci_from_printed(f_str, df1, df2, level, like_lo, like_hi):
    """The recomputed bounds, formatted the way this manuscript writes numbers, or None.

    THE REFUSAL IS THE POINT. Three separate things have to hold before a correction is
    allowed out of here, and any one of them failing returns None rather than a
    best guess:

      1. the interval is computable at all (scipy present, F and df usable);
      2. BOTH ends of the printed F's rounding interval give the same formatted bounds;
         otherwise the digits being written are digits the manuscript's own precision does
         not determine, and the honest output is a comment saying so;
      3. `numfmt.fmt_like` can render each bound in the document's own style; it returns
         None rather than inventing a precision, and that refusal is passed straight on.

    `like_lo` / `like_hi` are the bounds AS PRINTED. Each is written back at ITS OWN
    precision; the sibling is consulted ONLY when a bound carries none (see `_exemplar`).
    """
    f_lo, f_hi = printed_range(f_str)
    a = eta2p_ci(f_lo, df1, df2, level)
    b = eta2p_ci(f_hi, df1, df2, level)
    return _agree(a, b, like_lo, like_hi)


def r_ci_from_printed(r_str, n, level, like_lo, like_hi):
    """The same refusal discipline for a correlation's interval. See above."""
    r_lo, r_hi = printed_range(r_str)
    a = r_ci(max(r_lo, -0.999999), n, level)
    b = r_ci(min(r_hi, 0.999999), n, level)
    return _agree(a, b, like_lo, like_hi)


def _exemplar(printed, sibling):
    """The sibling bound, but ONLY for a bound that carries no precision of its own.

    `numfmt.fmt_like` takes the MAXIMUM of the printed value's precision and the
    exemplar's, so handing it the sibling unconditionally would raise `[.031, .49]` to
    three decimals and publish `.490`, a digit the author never wrote and nothing computed
    to that precision. The parameter is NOT for that: it exists for a bound printed as a
    bare `0` or `1`, which carries neither a precision nor a leading-dot convention and has
    to borrow both.
    """
    return sibling if numfmt.dec(printed) == 0 else None


def _two_dp(lo_end, hi_end):
    """One bound at exactly two decimals, in the leading-dot form APA uses, or None.

    Both ends of the statistic's own rounding interval are rounded to two places and must
    AGREE there too: a digit the manuscript's precision does not determine is not written,
    which is the same rule as `_agree` applied at the style's precision rather than the
    document's. `-.04` keeps its sign; `0.94` becomes `.94` because the quantity cannot
    exceed 1 and APA drops the leading zero for those.
    """
    a = Decimal(repr(lo_end)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    b = Decimal(repr(hi_end)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if a != b:
        return None
    text = f"{a:.2f}"
    neg = text.startswith("-")
    text = text.lstrip("-")
    if text.startswith("0."):
        text = text[1:]
    return ("-" if neg else "") + text


def _agree(a, b, like_lo, like_hi):
    """Both ends of the statistic's rounding interval, formatted — or None if they differ.

    `a` and `b` are the intervals computed at the two ends of the printed statistic's
    rounding interval. A digit they do not agree on is a digit the manuscript's own
    precision does not determine, and writing it would be this tool inventing precision.
    """
    if a is None or b is None:
        return None
    out = []
    for i, (printed, sibling) in enumerate(((like_lo, like_hi), (like_hi, like_lo))):
        # The source is passed as a STRING at more precision than any manuscript prints,
        # because `numfmt.fmt_like` caps the output at the SOURCE's precision and a float
        # rendered short would cap the correction short with it.
        ex = _exemplar(printed, sibling)
        # TWELVE DECIMALS, NOT SIX. The bound is solved to 1e-9 and then handed to
        # `fmt_like` as a STRING; truncating it to six places first is a second rounding,
        # so a bound a hair below a half-boundary could format differently.
        # TWO DECIMALS, BOTH BOUNDS, ALWAYS (APA 7). Formatting each bound at the precision
        # the document printed it at produces pairs disagreeing with themselves, such as
        # `[.043, .39]` or `[0, .304]`. A confidence interval is ONE pair at ONE
        # precision. The agreement test below still runs at the document's own precision
        # first, so a bound the manuscript's precision does not determine is still refused.
        one = numfmt.fmt_like(f"{a[i]:.12f}", printed, like=ex)
        two = numfmt.fmt_like(f"{b[i]:.12f}", printed, like=ex)
        if one is None or one != two:
            return None
        out.append(_two_dp(a[i], b[i]))
        if out[-1] is None:
            return None
    return out[0], out[1]
