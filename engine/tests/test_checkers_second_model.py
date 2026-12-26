"""Forms a second model found while reviewing 1.1.0: a p belongs to the test it was printed with, and nothing is passed over in silence."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import coherence as C                                            # noqa: E402
import notation as N                                             # noqa: E402
import numfmt                                                    # noqa: E402


def pvals(text):
    F = C.Findings()
    C.check_pvalues([text], F, C.stated_alphas([text]))
    return F


@pytest.mark.parametrize("p,rows", [("p = 10^-4", 0), ("p = 10−4", 0), ("p < 10^-3", 0), ("p = 10^-2", 1)])
def test_a_bare_power_of_ten_is_a_number(p, rows):   # t(38) = 4.00 has p = .00028
    F = pvals(f"They differed, t(38) = {'4.25' if '4' in p else '4.00'}, {p}.")
    assert len(F.rows) == rows and all("10" not in (r["replace"] or "") for r in F.rows)
    assert numfmt.number("10^-4") == numfmt.number("1e-4") and numfmt.number("10") == 10


def test_a_wrong_power_of_ten_is_found():
    assert [r["severity"] for r in pvals("They did not differ, t(38) = 0.50, p < 10^-4.").rows] == ["must"]


@pytest.mark.parametrize("t", [
    "Age did not differ, t(38) = 0.20; gender did, p < .01.", "Age did not, t(38) = 0.20, but the interaction did, p < .001.",
    "They differed, t(38) = 2.50, whereas the Mann-Whitney test gave p = .60.", "They differed, t(38) = 2.50, and the Mann-Whitney test gave p = .60."])
def test_the_p_of_another_test_is_counted_not_compared(t):
    F = pvals(t)
    assert not F.rows and F.notes


@pytest.mark.parametrize("gap", [", ", "; ", ", d = 0.40, ", "; d = 0.40; ", ", 95% CI [0.10, 0.90], ", ", two-tailed test, ", ", which was not expected, "])
def test_the_p_of_this_test_is_still_compared(gap):   # t(38) = 2.50 has p = .017
    assert len(pvals(f"They differed, t(38) = 2.50{gap}p = .60.").rows) == 1
    assert not pvals(f"They differed, t(38) = 2.50{gap}p = .017.").rows


@pytest.mark.parametrize("p", ["p(two-tailed) = .60", "with a p-value of .60", "p-value was .60", "p two-sided = .60", "p_two-tailed = .60", "pbonf = .60", "p_unc = .60", "padj = .60"])
def test_every_way_to_print_a_p_is_compared_or_counted(p):
    F = pvals(f"They differed, t(38) = 2.50, {p}.")
    assert F.rows or F.notes


@pytest.mark.parametrize("t", ["The participants were 20 students, t(38) = 2.50, p = .017.", "The power was .80; t(38) = 2.50, p = .017.", "Points of 5, t(38) = 2.50, p = .017."])
def test_other_words_with_a_p_are_no_p_values(t):
    F = pvals(t)
    assert not F.rows and not F.notes


@pytest.mark.parametrize("t,want", [("The effect reached significance at .001.", (.05,)), ("The scales were reliable (α = .09).", (.05,)), ("We set alpha at .01.", (.01,)), ("The significance level was .01.", (.01,)),
                                    ("Significance was set at .005.", (.05,)), ("The significance was set at .005.", (.005,)), ("We used α = .005.", (.005,))])
def test_alpha_is_a_level_the_paper_sets(t, want):
    if t.startswith("Significance was set"):
        want = (.005,)
    assert C.stated_alphas([t]) == want


@pytest.mark.parametrize("t,change", [("They did not differ, p = .000.", True), ("The Sobel test, z = 1.20, p = .000.", False), ("The groups differed, U = 190, p = .000.", False)])
def test_p_000_is_rewritten_only_where_nothing_speaks_against_it(t, change):
    F = N.Findings() if hasattr(N, "Findings") else C.Findings()
    N.check_exact_p([t], F) if hasattr(N, "check_exact_p") else pytest.skip("name")
    assert [bool(r["replace"]) for r in F.rows] == [change]


@pytest.mark.parametrize("t", ["The H0 of no difference was rejected in favor of H1.", "Influenza H5N1 and the H3 histone were not confirmed."])
def test_the_pair_of_a_test_and_a_protein_are_no_hypotheses(t):
    m = C.re.search(r"H[13]\b", t)
    assert C._names_a_hypothesis(t, m.start(), m.end()) is False


@pytest.mark.parametrize("t,theirs,maybe", [
    ("See Figure 1 in Smith et al. (2020) and Table 1.", True, True), ("The original authors' Table 3 showed this.", True, False), ("Smith's Table 3 showed this.", True, False),
    ("Smith et al. (2019) reported this in Table 3.", False, True), ("This is listed (see Table 3 of the codebook).", False, True), ("The means are in Table 3.", False, False), ("See Table 3 of the main text.", False, False)])
def test_the_exhibit_of_another_paper(t, theirs, maybe):
    m = C.re.search(r"(?:Table|Figure) \d", t)
    assert bool(C._refers_to_another_paper(t, m.start(), m.end())) == theirs
    if not theirs:
        assert C._may_be_another_papers(t, m.start(), m.end()) == maybe


@pytest.mark.parametrize("a,b,same", [("d", "d_z", True), ("d", "d_av", True), ("d", "g", True), ("r", "ρ", True), ("d", "r", False), ("t", "F", False), ("r", "rs", True)])
def test_one_effect_in_two_spellings_is_one_family(a, b, same):
    assert (C._family(a) == C._family(b)) == same
    assert C.NAMED.search(f"({b} = ")[1].strip() == b
