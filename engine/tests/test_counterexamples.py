"""Cases a third review built against the checkers and the source rules. Each one was accepted, or was a false alarm, before."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
sys.path.insert(0, HERE)
import coherence                                                     # noqa: E402
import docxtext                                                      # noqa: E402
import links                                                         # noqa: E402
import provenance                                                    # noqa: E402
import tablecells                                                    # noqa: E402
from test_redline import build_docx                                  # noqa: E402
from test_redline_output import P, accepted, edit, run               # noqa: E402


def said(find, replace, quote, paras=None, derivation="", **over):
    """What the source rules say about one correction of the paragraphs `paras`; the quote stands in the last of them."""
    paras = [*(paras or [find]), quote]
    e = dict(id="E1", layer="1-coherence", find=find, replace=replace, source="document", source_ref=f"m.docx:para {len(paras) - 1}",
             source_quote=quote, derivation=derivation, what="w", **over)
    return provenance.problems([e]) + provenance.unquoted([e], ".", paras=paras)


# ---------------------------------------------------------------- what a small edit does to its sentence
@pytest.mark.parametrize("find, replace, sentence, quote", [
    ("-", "", "The correlation was r = -.30 here.", "r = -.30"),
    ("not ", "", "We did not replicate the effect.", "We did not replicate the effect."),
    ("\u22126", "\u22123", "It was p = 3.2 \u00d7 10\u22126 here.", "p = 3.2 \u00d7 10\u22126"),
    ("<", ">", "The test gave p < .05 here.", "p < .05"),
    ("never ", "", "Scores never increased with age.", "Scores never increased"),
])
def test_a_small_edit_that_makes_another_number_or_claim_is_refused(find, replace, sentence, quote):
    assert said(find, replace, quote, ["Before", sentence])


@pytest.mark.parametrize("find, replace, sentence, quote", [
    ("-", "", "The correlation was r = -.30 here.", "r = .30"),                    # the source has no minus
    ("teh", "the", "In teh sample, r = -.30 did not differ.", "In teh sample"),
    ("  ", " ", "There were  40 people.", "There were  40 people."),
])
def test_a_small_edit_that_makes_none_still_ships(find, replace, sentence, quote):
    assert said(find, replace, quote, ["Before", sentence]) == []


def test_every_place_of_an_edit_everywhere_is_looked_at():
    assert said("not ", "", "It is not so.", ["We did not move.", "Scores did not increase."], all=True)


# ---------------------------------------------------------------- names, headings, places
@pytest.mark.parametrize("replace", [
    "In Study 1, 92 participants were recruited.", "In Studies 1 and 2, 92 participants were recruited.",
    "As Table 3, 92 people show.", "Under Hypothesis 2, 92 people."])
def test_a_sample_size_behind_a_name_is_a_value(replace):
    assert any("'92'" in x for x in said("We recruited 32 participants.", replace, "We recruited 32 participants."))


@pytest.mark.parametrize("replace", ["as shown in Studies 1, 2, and 3", "as shown (Tables S1, S2)", "as shown in Studies 1 and 3, too", "as shown in Section 3.2"])
def test_a_list_of_names_needs_no_source(replace):
    assert said("as shown", replace, "as shown") == []


@pytest.mark.parametrize("quote, ok", [
    ("Adjusted p: Yates = .030, V = .160", False), ("Adjusted p: Yates = .030, d = 0.2, Fisher = .160", False),
    ("Adjusted p: Yates = .030, Fisher = .160", True), ("p: uncorrected = .030, Holm = .160", True)])
def test_a_heading_gives_its_name_only_to_ways_of_getting_it(quote, ok):
    assert (said("p = .030", "p = .160", quote) == []) == ok


@pytest.mark.parametrize("derivation", ["Computed from missing.txt:12", "Computed from missing.txt:12-14", "see gone.docx:para 12"])
def test_the_line_number_of_a_place_is_no_value(derivation):
    assert said("N = 23", "N = 12", "N = 23", derivation=derivation)


def test_a_place_that_does_not_exist_is_refused_though_the_numbers_are_fine():
    assert any("missing.txt" in x for x in said("N = 23", "N = 12", "N = 12", derivation="counted again, missing.txt:4"))


# ---------------------------------------------------------------- claims that change places
@pytest.mark.parametrize("find, replace", [
    ("The effect was higher. The cost was lower.", "The effect was lower. The cost was higher."),
    ("The rate was higher in the treatment arm.", "The rate was lower in the intervention group."),
    ("Speed increased and errors decreased.", "Speed decreased and errors increased."),
])
def test_claims_that_trade_places_are_turned(find, replace):
    assert any("turns the claim round" in x for x in said(find, replace, find))


@pytest.mark.parametrize("find, replace", [
    ("The effect was higher. The cost was lower.", "The cost was lower. The effect was higher."),
    ("Speed increased and errors decreased.", "Errors decreased and speed increased."),
])
def test_claims_in_another_order_are_not(find, replace):
    assert said(find, replace, find) == []


# ---------------------------------------------------------------- numbers with spaces and powers
@pytest.mark.parametrize("text, find, cut", [
    ("N = 12\u202f345", "N = 12", True), ("N = 12\u00a0345", "N = 12", True), ("N = 10 000 people", "N = 10", True),
    ("p = 3.2 \u00d7 10\u22125", "p = 3.2", True), ("p = 3.2 \u00d7 10\u22125", "3.2 \u00d7 10", True), ("BIF 25 940", "BIF 25", False),
    ("N = 12 345 women", "345", True), ("Study 3 200 people", "Study 3", False), ("N = 12 people", "N = 12", False)])
def test_a_number_written_with_spaces_or_as_a_power_is_whole(text, find, cut):
    j = text.index(find)
    assert docxtext.cuts_number(text, j, j + len(find)) is cut


@pytest.mark.parametrize("text, find, new", [("We had N = 10 000 people", "N = 10", "N = 20"), ("A share of 4.5 percent", ".", ""), ("A share of 4.5 percent", "4", "3")])
def test_an_edit_does_not_land_inside_a_number(tmp_path, text, find, new):
    rc, out = run(tmp_path, P(text), edit(find, new, text + " " + new))
    assert rc == 2 and "part of a longer number" in out and accepted(tmp_path / "out.docx")[0] == text, out


# ---------------------------------------------------------------- blocks
def test_a_block_does_not_end_in_another_part(tmp_path):
    note = '<w:footnote w:id="2"><w:p><w:r><w:t>The end.</w:t></w:r></w:p></w:footnote>'
    build_docx(tmp_path / "src.docx", P("Start here.") + P("Keep this.") + P("References"), footnotes_xml=note)
    rc, out = run(tmp_path, "", {**edit("x", None), "block": {"op": "delete", "anchor": "Start here.", "until": "The end."}, "source_quote": "s", "why": "w"})
    assert rc and "ends in another" in out, out
    assert not (tmp_path / "out.docx").exists() or accepted(tmp_path / "out.docx")[1] == "Keep this."


def test_a_long_anchor_is_no_piece_of_a_number_either(tmp_path):
    long = "This caption is long enough to have been cut off by a program, " * 2
    rc, out = run(tmp_path, P(long + "Table 30") + P(long + "Table 3"), {**edit("x", None), "block": {"op": "delete", "anchor": long + "Table 3"}, "source_quote": "s", "why": "w"})
    assert "part of a longer number" in out and (not (tmp_path / "out.docx").exists() or accepted(tmp_path / "out.docx")[0] == long + "Table 30"), out


# ---------------------------------------------------------------- the checkers
def totals(head, *cells, label="Total"):
    rows = [["Group", head], *([f"g{n}", c] for n, c in enumerate(cells[:-1])), [label, cells[-1]]]
    F = tablecells.Findings()
    tablecells.check_totals(dict(rows=rows, number=1, cell_paras=[[[2 * j], [2 * j + 1]] for j in range(len(rows))]), sum(rows, []), F, "m")
    return [x["severity"] for x in F.rows], F.notes


@pytest.mark.parametrize("args, label, found, noted", [
    (("Mean", "3.00", "5.00", "4.00"), "Overall", 0, 1), (("Accuracy", "80", "90", "85"), "Total", 0, 1), (("SD", "1.1", "1.3", "1.4"), "Overall", 0, 1),
    (("n", "10", "20", "31"), "Total", 1, 0), (("n", "10", "20", "30"), "Overall", 0, 0), (("n", "10", "20", "32"), "Overall", 1, 0),
    (("n", "10", "20", "12", "18", "30"), "Total", 0, 0), (("Score", "10", "20", "33"), "Total", 1, 0)])
def test_only_what_adds_up_is_added_up(args, label, found, noted):
    rows, notes = totals(*args, label=label)
    assert (len(rows), len(notes)) == (found, noted), (rows, notes)


@pytest.mark.parametrize("text, found, noted", [
    ("t(38) = 0.20, z = 4.00, p < .001", 0, 1), ("t(38) = 0.20, U = 400, p < .001", 0, 1), ("t(38) = 0.20, F = 40, p < .001", 0, 1),
    ("t(38) = - 0.20, p < .001", 1, 0), ("p = .002, t(38) = 0.20", 0, 1), ("t(38) = 0.20, d = 0.06, p < .001", 1, 0),
    ("t(38) = 0.20, p = .84, t(38) = 0.30, p = .77", 0, 0)])
def test_a_p_belongs_to_the_test_next_to_it(text, found, noted):
    F = coherence.Findings()
    coherence.check_pvalues([text], F, .05)
    assert (len(F.rows), len(F.notes)) == (found, noted), (F.rows, F.notes)


# ---------------------------------------------------------------- links
SHARED = "ab" * 12


@pytest.mark.parametrize("name", ["%76iew_only", "view%5Fonly", "%2576iew_only", "VIEW%5fONLY", "a=1&%74oken", "%70assword"])
def test_a_key_is_hidden_however_its_name_is_written(name):
    url = f"https://osf.io/abc12/?{name}={SHARED}"
    assert SHARED not in links.shown(url) and SHARED not in links.up_to_key(url)


def test_only_the_very_parameter_is_a_private_link():
    assert links.view_only(f"https://osf.io/abc12/?%76iew_only={SHARED}")
    assert not links.view_only("https://example.org/?preview_only=1")
    assert links.shown("https://example.org/?preview_only=1&page=2") == "https://example.org/?preview_only=1&page=2"
