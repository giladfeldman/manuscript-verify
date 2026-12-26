"""Write a computed value the way the manuscript writes its own numbers.

This is the last inch before a number goes into an author's paper. It has two ways to be
quietly wrong, and neither shows up anywhere else in the pipeline: the tracked change
applies, preservation passes, the counts reconcile, and the published digit is different
from the one the analysis produced.

ROUND THE DECIMAL, NOT THE BINARY FLOAT. `f"{2.105:.2f}"` is `"2.10"`, because the double
nearest 2.105 is a hair below it. Every style guide, and every author, writes 2.11. A
check of a printed value accepts anything within half a unit of the last decimal, so
formatting with an f-string would let the CHECK and the CORRECTION disagree about the
convention, and a value the check calls consistent could be "corrected" to another digit.

NEVER WRITE MORE DECIMALS THAN THE SOURCE HAS. A source recording alpha as `0.94`, matched
to a manuscript printing three decimals, would give `.940`: a third decimal nobody
computed. The output is capped at the source's own precision.
"""
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

# A NUMBER AS A MANUSCRIPT PRINTS IT, beyond plain digits: a typographic minus, thousands
# commas (`1,024`), and the two ways scientific notation appears (`2.9e-4`, `2.9 × 10^-4`).
# The power of ten needs a sign or a caret: `3 × 104` may be a flattened 10⁴ or the integer
# 104, and nothing in the text says which.
_MINUS = str.maketrans({"−": "-", "–": "-", "‑": "-", "⁻": "-"})
_SUPER = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_POWER = re.compile(r"\s*[x×*·]\s*10\s*(?:\^\s*([-+]?\d+)|([-+]\d+))$")
_THOUSANDS = re.compile(r"[-+]?[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?(?:[eE][-+]?\d+)?")


def number(printed):
    """The Decimal a printed number denotes, or None when it is not one.

    The Decimal keeps the printed precision: `2.90e-4` is 2.90 × 10⁻⁴, with its last digit
    in the sixth decimal place.
    """
    s = str(printed).strip().translate(_MINUS)
    s = _POWER.sub(lambda m: "e" + (m.group(1) or m.group(2)), s.translate(_SUPER))
    ten = re.fullmatch(r"10\s*(?:\^\s*([-+]?\d+)|([-+]\d+))", s)   # `p < 10^-4`
    if ten:
        s = "1e" + (ten.group(1) or ten.group(2))
    if _THOUSANDS.fullmatch(s):
        s = s.replace(",", "")
    try:
        d = Decimal(s)
    except (InvalidOperation, ValueError, ArithmeticError):
        return None
    return d if d.is_finite() else None


def decimals(s):
    """How many decimal places the numeric STRING `s` actually carries, or None.

    Not `len(after the dot)`: `reference-values.R` writes small numbers in scientific
    notation, and `9e-04` has no dot at all while carrying four decimal places. Counting
    characters would round every such confidence bound to an integer.
    """
    try:
        d = Decimal(str(s).strip())
    except (InvalidOperation, ValueError, ArithmeticError):
        return None
    # Decimal's exponent IS the decimal-place count, negated, and it survives the
    # scientific-notation form: Decimal("9e-04").as_tuple().exponent is -4.
    return max(0, -d.as_tuple().exponent)


def dec(printed):
    """Decimal places in a number as a MANUSCRIPT printed it (`.214` -> 3, `0` -> 0).

    SCIENTIFIC NOTATION MOVES THE LAST DIGIT, so its places are read from the exponent and
    not from the characters after the dot: `5e-3` has 3, and `1.2e3` has -2, because its
    last printed digit counts hundreds. A plain `1200` keeps 0.
    """
    s = str(printed).strip().lstrip("-")
    if not re.fullmatch(r"[\d.,]*", s):
        d = number(s)
        if d is not None:
            return -d.as_tuple().exponent
    return len(s.split(".")[1]) if "." in s else 0


def smallest_nonzero(d):
    """`.001` for three decimals: the threshold a value rounds below, or None at zero.

    APA writes `p < .001` and never `p = .000`. When a computed value rounds to zero at the
    precision the manuscript prints, the honest correction is the INEQUALITY, and it is
    still DETERMINATE, so it can be written as a correction rather than a comment.
    """
    return ("." + "0" * (d - 1) + "1") if d and d > 0 else None


def fmt_like(source, printed, like=None):
    """`source` written the way `printed` is written, or None if either is not a number.

    `source` is passed as a STRING, never a float, because its precision is part of what
    it says and a float has already lost it. Returning None rather than a plausible string
    matters: every caller treats None as "no correction", and a guess here becomes a
    tracked change over a published number.

    `like` IS AN EXEMPLAR FOR A VALUE PRINTED AS A BARE `0` OR `1`, which carries neither
    a precision nor a leading-dot convention. In a confidence interval written
    `[0, .02]`, pass the sibling bound: it supplies both the precision and the style.

    It remains a floor under a CAP: the source's own precision always wins, because
    inventing a decimal is the defect this module exists to prevent.
    """
    d_src, d_pr = decimals(source), None
    if d_src is None:
        return None
    try:
        # A printed value must itself parse as a number; `fmt_like(x, "Table 3")` is a
        # caller bug and must not silently produce a formatted answer.
        Decimal(str(printed).strip())
    except (InvalidOperation, ValueError, ArithmeticError):
        return None
    d_pr = max(dec(printed), dec(like)) if like else dec(printed)
    d = min(d_pr, d_src)
    q = Decimal(str(source).strip()).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP)
    out = f"{abs(q):f}"
    # THE PRINTED STYLE IS THE AUTHOR'S, not ours. A manuscript that writes `.31` and one
    # that writes `0.31` are both correct APA; changing it turns a substantive tracked
    # change into an argument about house style, which is the fastest way to have a whole
    # layer rejected.
    style = str(printed).strip()
    if like and dec(style) == 0:
        # A bare `0` says nothing about house style either; the exemplar does.
        style = str(like).strip()
    if style.lstrip("-").startswith(".") and out.startswith("0."):
        out = out[1:]
    return ("-" if q < 0 else "") + out
