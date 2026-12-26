import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "tools"))
import effectsize_ci as E                                        # noqa: E402
import numfmt                                                    # noqa: E402

# (F, df1, df2, eta2p, ci90_lo, ci90_hi, ci95_lo, ci95_hi) as R computed them.
R_GROUND_TRUTH = [
    (124.194, 1, 317, 0.2815, 0.2157, 0.3455, 0.2033, 0.3575),
    (73.667, 1, 317, 0.1886, 0.1286, 0.2513, 0.1178, 0.2634),
    (49.608, 1, 317, 0.1353, 0.0822, 0.1944, 0.0732, 0.2062),
    (40.397, 1, 317, 0.113, 0.064, 0.1696, 0.0558, 0.1811),
    (82.045, 1, 317, 0.2056, 0.144, 0.2689, 0.1328, 0.2811),
    (1182.127, 1, 317, 0.7885, 0.7588, 0.8132, 0.7526, 0.8175),
    (1.419, 1, 317, 0.0045, 0, 0.0248, 0, 0.0304),
    (202.086, 1, 317, 0.3893, 0.3237, 0.4497, 0.3108, 0.4607),
    (184.071, 1, 317, 0.3674, 0.3012, 0.4288, 0.2883, 0.4401),
    (97.132, 1, 317, 0.2345, 0.1709, 0.2985, 0.1591, 0.3107),
    (4.919, 1, 325, 0.0149, 9e-04, 0.044, 0, 0.0511),
    (0.858, 1, 325, 0.0026, 0, 0.0199, 0, 0.025),
    (0.263, 1, 325, 8e-04, 0, 0.0136, 0, 0.0181),
    (1.03, 1, 325, 0.0032, 0, 0.0213, 0, 0.0265),
    (1.113, 1, 325, 0.0034, 0, 0.0219, 0, 0.0272),
    (1.116, 1, 325, 0.0034, 0, 0.022, 0, 0.0272),
    (13.529, 1, 325, 0.04, 0.0123, 0.0806, 0.0088, 0.0896),
    (3.805, 1, 325, 0.0116, 0, 0.0383, 0, 0.045),
    (7.618, 1, 325, 0.0229, 0.0037, 0.0565, 0.0019, 0.0644),
    (0.015, 1, 325, 0, 0, 0.0042, 0, 0.0084),
    (0.612, 1, 280, 0.0022, 0, 0.0205, 0, 0.0261),
    (0.507, 1, 280, 0.0018, 0, 0.0193, 0, 0.0248),
    (0.553, 1, 280, 0.002, 0, 0.0198, 0, 0.0254),
    (0.136, 1, 280, 5e-04, 0, 0.0129, 0, 0.0179),
    (0.613, 1, 280, 0.0022, 0, 0.0205, 0, 0.0261),
    (0.631, 1, 280, 0.0022, 0, 0.0207, 0, 0.0263),
    (0.011, 1, 280, 0, 0, 0.0037, 0, 0.0086),
    (0.392, 1, 280, 0.0014, 0, 0.0178, 0, 0.0231),
    (0.024, 1, 280, 1e-04, 0, 0.0064, 0, 0.0113),
    (1.352, 1, 280, 0.0048, 0, 0.0274, 0, 0.0337),
]

pytestmark = pytest.mark.skipif(not E.available(),
                                reason="scipy is required to compute any interval at all")


def test_the_fixture_is_the_size_it_claims():
    """A shrinking fixture is a shrinking test."""
    assert len(R_GROUND_TRUTH) == 30


@pytest.mark.parametrize("row", R_GROUND_TRUTH, ids=lambda r: f"F={r[0]}")
def test_each_bound_satisfies_the_defining_equation(row):
    from scipy.stats import ncf
    f, df1, df2 = row[0], row[1], row[2]
    for level in (0.90, 0.95):
        alpha = 1 - level
        lo, hi = E.eta2p_ci(f, df1, df2, level)
        n = df2
        for bound, target in ((lo, 1 - alpha / 2), (hi, alpha / 2)):
            ncp = bound * n / (1 - bound)
            if bound == 0:
                assert ncf.cdf(f, df1, df2, 0.0) <= target + 1e-9
            else:
                assert abs(ncf.cdf(f, df1, df2, ncp) - target) < 1e-6


@pytest.mark.parametrize("row", R_GROUND_TRUTH, ids=lambda r: f"F={r[0]}")
def test_agrees_with_r_at_manuscript_precision(row):
    f, df1, df2, eta, l90, h90, l95, h95 = row
    assert abs(E.eta2p_point(f, df1, df2) - eta) < 5e-4
    for level, (rlo, rhi) in ((0.90, (l90, h90)), (0.95, (l95, h95))):
        lo, hi = E.eta2p_ci(f, df1, df2, level)
        assert abs(lo - rlo) < 5e-4, f"{level} lower bound"
        assert abs(hi - rhi) < 5e-4, f"{level} upper bound"


def test_the_ninety_percent_interval_is_inside_the_ninety_five():
    """A wider level gives a wider interval. Cheap, and it catches a swapped tail."""
    for f, df1, df2, *_ in R_GROUND_TRUTH:
        lo90, hi90 = E.eta2p_ci(f, df1, df2, 0.90)
        lo95, hi95 = E.eta2p_ci(f, df1, df2, 0.95)
        assert lo95 <= lo90 and hi95 >= hi90


def test_the_agreed_rule_lives_in_one_place():
    for fam in ("eta2", "eta2p", "omega2", "R2", "f2"):
        assert E.level_for(fam) == 0.90
    for fam in ("r", "d", "g", "beta", "OR"):
        assert E.level_for(fam) == 0.95
    assert E.level_for("something-nobody-taught-it") is None


# ------------------------------------------------------------------ refusal behaviours
def test_both_bounds_are_written_at_two_decimals_whatever_the_document_printed():
    lo, hi = E.eta2p_ci_from_printed("3.93", 1, 59, 0.90, "0", ".22")
    assert (lo, hi) == (".00", ".18"), (lo, hi)


def test_no_bound_is_written_to_a_precision_the_printed_statistic_cannot_pin():
    """`[.0003, .39]` asks for four decimals; F(1, 59) = 9.43 does not determine them."""
    assert E.eta2p_ci_from_printed("9.43", 1, 59, 0.90, ".0003", ".39") is None


def test_a_sibling_bound_never_inflates_its_neighbours_precision():
    """`[.031, .49]` must come back as three decimals and two, not three and three."""
    got = E.eta2p_ci_from_printed("3.00", 1, 33, 0.90, ".031", ".49")
    assert got is not None, "the guard should let a two-decimal bound through"
    lo, hi = got
    assert numfmt.dec(lo) == 2 and numfmt.dec(hi) == 2, (lo, hi)


def test_a_bounded_statistic_drops_the_leading_zero_even_where_the_document_kept_it():
    lo, hi = E.eta2p_ci_from_printed("12.56", 1, 59, 0.90, "0.034", "0.36")
    assert not lo.startswith("0.") and not hi.startswith("0."), (lo, hi)
    assert (lo, hi) == (".05", ".32"), (lo, hi)


R_CORRELATIONS = [
    (0.174, 1086, 0.115, 0.231), (0.155, 1086, 0.096, 0.212),
    (0.115, 1086, 0.056, 0.173), (0.194, 1086, 0.136, 0.251),
    (0.373, 1086, 0.320, 0.423), (0.076, 1086, 0.016, 0.135),
    (0.926, 1086, 0.917, 0.934), (0.422, 1086, 0.372, 0.470),
    (0.580, 1086, 0.539, 0.618), (0.729, 1086, 0.700, 0.755),
]


@pytest.mark.parametrize("row", R_CORRELATIONS, ids=lambda r: f"r={r[0]}")
def test_a_correlation_interval_reproduces_r_cor_test(row):
    """r(317) means n = 319."""
    r, n, lo_r, hi_r = row
    lo, hi = E.r_ci(r, n, 0.95)
    assert abs(lo - lo_r) < 0.001 and abs(hi - hi_r) < 0.001, (lo, hi)


def test_a_correlation_interval_refuses_what_it_cannot_compute():
    assert E.r_ci(0.5, 3, 0.95) is None          # n - 3 would be zero
    assert E.r_ci(1.0, 100, 0.95) is None        # atanh diverges; refuse rather than clamp


def test_an_impossible_statistic_is_refused_and_not_approximated():
    assert E.eta2p_ci(0, 1, 30, 0.90) is None
    assert E.eta2p_ci(5, 0, 30, 0.90) is None
    assert E.eta2p_ci(5, 1, 0, 0.90) is None


def test_printed_range_reads_the_precision_the_author_actually_used():
    assert E.printed_range("54.89") == pytest.approx((54.885, 54.895))
    assert E.printed_range("3.9") == pytest.approx((3.85, 3.95))
    assert E.printed_range("12") == pytest.approx((11.5, 12.5))


R_DF1_GT_1 = [
    (2.5, 2, 30, 0.1429, 0.0000, 0.3202, 0.0000, 0.3587),
    (4.32, 2, 30, 0.2236, 0.0213, 0.4074, 0.0022, 0.4431),
    (11.13, 2, 30, 0.4259, 0.1848, 0.5864, 0.1422, 0.6133),
    (25.7, 2, 30, 0.6314, 0.4340, 0.7427, 0.3892, 0.7600),
    (2.5, 3, 30, 0.2000, 0.0000, 0.3669, 0.0000, 0.4051),
    (4.32, 3, 30, 0.3017, 0.0507, 0.4703, 0.0214, 0.5039),
    (11.13, 3, 30, 0.5267, 0.2840, 0.6609, 0.2361, 0.6836),
    (25.7, 3, 30, 0.7199, 0.5537, 0.8047, 0.5141, 0.8180),
    (2.5, 5, 30, 0.2941, 0.0000, 0.4391, 0.0000, 0.4756),
    (4.32, 5, 30, 0.4186, 0.1181, 0.5595, 0.0741, 0.5891),
    (11.13, 5, 30, 0.6497, 0.4314, 0.7494, 0.3837, 0.7666),
    (25.7, 5, 30, 0.8107, 0.6884, 0.8679, 0.6581, 0.8770),
    (2.5, 2, 60, 0.0769, 0.0000, 0.1884, 0.0000, 0.2157),
    (4.32, 2, 60, 0.1259, 0.0134, 0.2518, 0.0035, 0.2796),
    (11.13, 2, 60, 0.2706, 0.1131, 0.4058, 0.0885, 0.4315),
    (25.7, 2, 60, 0.4614, 0.3018, 0.5771, 0.2705, 0.5972),
    (2.5, 3, 60, 0.1111, 0.0000, 0.2211, 0.0000, 0.2494),
    (4.32, 3, 60, 0.1776, 0.0315, 0.3013, 0.0161, 0.3293),
    (11.13, 3, 60, 0.3575, 0.1835, 0.4818, 0.1540, 0.5054),
    (25.7, 3, 60, 0.5624, 0.4137, 0.6587, 0.3830, 0.6753),
    (2.5, 5, 60, 0.1724, 0.0047, 0.2748, 0.0000, 0.3040),
    (4.32, 5, 60, 0.2647, 0.0747, 0.3786, 0.0510, 0.4059),
    (11.13, 5, 60, 0.4812, 0.3029, 0.5847, 0.2701, 0.6048),
    (25.7, 5, 60, 0.6817, 0.5592, 0.7527, 0.5329, 0.7651),
    (2.5, 2, 120, 0.0400, 0.0000, 0.1033, 0.0000, 0.1200),
    (4.32, 2, 120, 0.0672, 0.0075, 0.1427, 0.0024, 0.1608),
    (11.13, 2, 120, 0.1565, 0.0634, 0.2508, 0.0500, 0.2705),
    (25.7, 2, 120, 0.2999, 0.1874, 0.3980, 0.1673, 0.4166),
    (2.5, 3, 120, 0.0588, 0.0000, 0.1231, 0.0000, 0.1409),
    (4.32, 3, 120, 0.0975, 0.0176, 0.1751, 0.0096, 0.1943),
    (11.13, 3, 120, 0.2177, 0.1071, 0.3117, 0.0901, 0.3314),
    (25.7, 3, 120, 0.3912, 0.2747, 0.4814, 0.2530, 0.4984),
    (2.5, 5, 120, 0.0943, 0.0039, 0.1570, 0.0000, 0.1764),
    (4.32, 5, 120, 0.1525, 0.0424, 0.2296, 0.0299, 0.2498),
    (11.13, 5, 120, 0.3168, 0.1893, 0.4047, 0.1686, 0.4235),
    (25.7, 5, 120, 0.5171, 0.4070, 0.5920, 0.3858, 0.6062),
]


@pytest.mark.parametrize("row", R_DF1_GT_1, ids=lambda r: f"F({r[1]},{r[2]})={r[0]}")
def test_more_than_one_numerator_df_agrees_with_the_definition_in_r(row):
    f, df1, df2, eta, l90, h90, l95, h95 = row
    assert abs(E.eta2p_point(f, df1, df2) - eta) < 5e-4
    for level, (rlo, rhi) in ((0.90, (l90, h90)), (0.95, (l95, h95))):
        lo, hi = E.eta2p_ci(f, df1, df2, level)
        assert abs(lo - rlo) < 5e-4 and abs(hi - rhi) < 5e-4, (level, lo, hi)


@pytest.mark.parametrize("row", R_DF1_GT_1, ids=lambda r: f"F({r[1]},{r[2]})={r[0]}")
def test_the_defining_equation_holds_at_more_than_one_numerator_df(row):
    from scipy.stats import ncf
    f, df1, df2 = row[0], row[1], row[2]
    for level in (0.90, 0.95):
        alpha = 1 - level
        lo, hi = E.eta2p_ci(f, df1, df2, level)
        n = df2
        for bound, target in ((lo, 1 - alpha / 2), (hi, alpha / 2)):
            ncp = bound * n / (1 - bound)
            if bound == 0:
                assert ncf.cdf(f, df1, df2, 0.0) <= target + 1e-9
            else:
                assert abs(ncf.cdf(f, df1, df2, ncp) - target) < 1e-6


def test_printed_range_reads_scientific_notation_at_its_own_precision():
    assert E.printed_range("5e-3") == pytest.approx((.0045, .0055))
    assert E.printed_range("1.2e3") == pytest.approx((1150, 1250))
    assert E.printed_range("1,024") == pytest.approx((1023.5, 1024.5))


def test_no_line_of_the_module_is_garbled():
    """Half sentences pasted twice made this file claim something it does not do."""
    for doc in (E.__doc__, E._exemplar.__doc__):
        lines = [x.strip() for x in doc.splitlines() if x.strip()]
        assert not any(a.split()[0] == b.split()[0] and a[:25] == b[:25]
                       for a, b in zip(lines, lines[1:]))
    assert "accepting that\n" not in E.__doc__
    assert "carries neither a\n    NOT" not in E._exemplar.__doc__
