import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import numfmt                                                            # noqa: E402


def test_rounding_follows_the_manuscript_convention_not_the_binary_float():
    """`2.105` to two decimals is `2.11` in every style guide and `2.10` in IEEE 754."""
    assert numfmt.fmt_like("2.105", "1.23") == "2.11"
    assert numfmt.fmt_like("0.045", ".12") == ".05"


def test_a_value_is_never_written_to_more_decimals_than_its_source_has():
    """`.940` claims a digit nobody computed."""
    assert numfmt.fmt_like("0.94", ".214") == ".94"
    assert numfmt.fmt_like("0.914", ".157") == ".914"


def test_the_printed_style_is_kept():
    """Changing it turns one tracked change into an argument about formatting."""
    assert numfmt.fmt_like("0.28", "0.31") == "0.28"
    assert numfmt.fmt_like("0.28", ".31") == ".28"
    assert numfmt.fmt_like("-0.3455", "-.34") == "-.35"


def test_scientific_notation_from_r_is_read_as_the_precision_it_is():
    """`reference-values.R` writes small bounds as `9e-04`."""
    assert numfmt.fmt_like("9e-04", ".05") == ".00"
    assert numfmt.fmt_like("9e-04", "0") == "0"
    assert numfmt.decimals("9e-04") == 4
    assert numfmt.decimals("1.469e-24") == 27


def test_a_bare_zero_bound_stays_a_bare_zero():
    """`[0, .05]` is how this manuscript writes a bound at zero."""
    assert numfmt.fmt_like("0.0205", "0") == "0"


def test_an_integer_source_keeps_no_decimals():
    assert numfmt.fmt_like("280", "282") == "280"


def test_a_source_that_is_not_a_number_refuses_rather_than_guessing():
    """Every caller in this project treats None as "no correction"."""
    assert numfmt.fmt_like("n/a", ".12") is None
    assert numfmt.fmt_like("", ".12") is None
    assert numfmt.fmt_like("0.94", "not a number") is None


def test_a_bare_zero_bound_can_be_asked_for_the_documents_own_precision():
    """A confidence bound printed `0` means zero AT THE PRECISION THE DOCUMENT USES — `trace-manuscript.eq_bound`
    says so in as many words, and compares it at two decimals."""
    assert numfmt.fmt_like("0.006", "0") == "0"                    # unchanged default
    assert numfmt.fmt_like("0.006", "0", like=".02") == ".01"
    assert numfmt.fmt_like("0.0004", "0", like=".02") == ".00"
    assert numfmt.fmt_like("0.006", "0", like="0.02") == "0.01"


def test_min_decimals_never_exceeds_what_the_source_knows():
    assert numfmt.fmt_like("0.94", ".2", like=".123") == ".94"


def test_smallest_nonzero_names_the_threshold_a_value_rounds_below():
    """APA writes `p < .001`, never `p = .000`."""
    assert numfmt.smallest_nonzero(3) == ".001"
    assert numfmt.smallest_nonzero(2) == ".01"
    assert numfmt.smallest_nonzero(0) is None
