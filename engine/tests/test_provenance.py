import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import provenance                                                        # noqa: E402


@pytest.fixture(autouse=True)
def no_house_rules(monkeypatch):
    """The wording rules of the person who runs the tests are not what is tested here."""
    monkeypatch.setattr(provenance.housestyle, "introduced", lambda replace, find=None: [])


def sourced(**over):
    e = {"id": "E1", "tier": 1, "find": "alpha = .214", "replace": "alpha = .940",
         "what": "reproduces the simulated dataset",
         "layer": "1-numbers-certain",
         "source": "analysis",
         "source_ref": "ref-reliabilities.csv:BIF",
         "source_quote": "BIF,25,0.9401,collected"}
    e.update(over)
    return {k: v for k, v in e.items() if v is not _DROP}


_DROP = object()


def test_a_comment_only_edit_needs_no_provenance():
    """`replace: None` proposes nothing, so there is no value to source."""
    assert provenance.problems([{"id": "E1", "find": "F(1, 282)", "what": "df is wrong",
                                 "layer": "1-coherence"}]) == []


def test_a_replace_without_provenance_refuses():
    for missing in ("source", "source_ref", "source_quote"):
        probs = provenance.problems([sourced(**{missing: _DROP})])
        assert probs, f"a replace with no {missing} was allowed through"
        assert missing in probs[0], probs


def test_an_empty_provenance_field_is_not_provenance():
    """A key present and blank satisfies `in e` and proves nothing."""
    for blank in ("", "   "):
        probs = provenance.problems([sourced(source_quote=blank)])
        assert probs and "source_quote" in probs[0], (blank, probs)


def test_a_proposed_deletion_still_needs_provenance():
    probs = provenance.problems([sourced(replace="", source=_DROP)])
    assert probs and "source" in probs[0], probs


def test_the_source_vocabulary_is_closed():
    assert provenance.problems([sourced(source="vibes")])
    for good in provenance.SOURCES:
        assert provenance.problems([sourced(source=good, **_alts(good))]) == [], good


def _alts(source):
    return ({"alternatives": "considered X (rejected: overstates)", "layer": "3-overclaim"}
            if source == "judgement" else {})


def test_a_judgement_correction_must_state_its_alternatives():
    """Spec §5: judgement layers gain ALTERNATIVES."""
    probs = provenance.problems([sourced(source="judgement", layer="3-overclaim")])
    assert probs and "alternatives" in probs[0], probs
    assert provenance.problems([sourced(source="judgement", layer="3-overclaim",
                                        alternatives="considered X (rejected: too weak)")]) == []


def test_source_ref_must_locate_something():
    """`source_ref` is file AND location."""
    assert provenance.problems([sourced(source_ref="ref-reliabilities.csv")])
    assert provenance.problems([sourced(source_ref="ref-reliabilities.csv:")])
    assert provenance.problems([sourced(source_ref=":BIF")])
    assert provenance.problems([sourced(source_ref="Miller2006.pdf:p547")]) == []


def test_every_problem_names_the_edit_it_is_about():
    probs = provenance.problems([sourced(id="TRACE-RELIABILITY-01-006", source=_DROP)])
    assert probs and "TRACE-RELIABILITY-01-006" in probs[0], probs


def test_a_quote_that_is_not_in_the_cited_file_refuses(tmp_path):
    """THE POINT OF THE WHOLE RULE."""
    (tmp_path / "ref-reliabilities.csv").write_text(
        "scale,k,alpha_real,dataset\nBIF,25,0.9401,collected\n", encoding="utf-8")
    ok = provenance.unquoted([sourced()], str(tmp_path))
    assert ok == [], ok
    bad = provenance.unquoted([sourced(source_quote="BIF,25,0.2140,collected")], str(tmp_path))
    assert bad and "not in" in bad[0].lower(), bad


def test_a_numeric_locator_must_be_the_line_the_quote_is_on(tmp_path):
    """`file.csv:12` is a promise about line 12."""
    (tmp_path / "r.csv").write_text("a\nb\nBIF,25,0.9401\n", encoding="utf-8")
    assert provenance.unquoted([sourced(source_ref="r.csv:3",
                                        source_quote="BIF,25,0.9401")], str(tmp_path)) == []
    bad = provenance.unquoted([sourced(source_ref="r.csv:2",
                                       source_quote="BIF,25,0.9401")], str(tmp_path))
    assert bad and "line 2" in bad[0], bad


def test_a_cited_file_that_does_not_exist_is_reported_not_skipped(tmp_path):
    """An unreadable citation must never read as a verified one."""
    out = provenance.unquoted([sourced(source_ref="nowhere.csv:BIF")], str(tmp_path))
    assert out and "nowhere.csv" in out[0], out
    assert "does not exist" in out[0], out


def test_a_pdf_is_reported_as_unreadable_rather_than_silently_passed(tmp_path):
    (tmp_path / "t.pdf").write_bytes(b"%PDF-1.4\n<binary>")
    out = provenance.unquoted([sourced(source="external", source_ref="t.pdf:p547",
                                       source_quote="M = 3.12")], str(tmp_path))
    assert out and "could not" in out[0].lower(), out
    assert "t.pdf" in out[0]


def test_unquoted_reports_every_failure_not_only_the_first(tmp_path):
    out = provenance.unquoted([sourced(id="A", source_ref="a.csv:1"),
                               sourced(id="B", source_ref="b.csv:1")], str(tmp_path))
    assert len(out) == 2, out


def doc_edit(**over):
    e = {"id": "NOT-TERM-01-003", "find": "MTuck", "replace": "MTurk",
         "source": "document", "source_ref": "main.docx:para 42",
         "source_quote": "participants recruited on MTurk completed the survey"}
    e.update(over)
    return e


PARAS = ["Introduction."] * 42 + [
    "participants recruited on MTurk completed the survey", "Later, MTuck was written."]


def test_a_document_sourced_quote_must_be_in_the_document(tmp_path):
    assert provenance.unquoted([doc_edit()], str(tmp_path), paras=PARAS) == []
    bad = provenance.unquoted([doc_edit(source_quote="recruited on Prolific")],
                              str(tmp_path), paras=PARAS)
    assert bad and "not in" in bad[0].lower(), bad


def test_a_document_sourced_quote_must_be_in_the_paragraph_it_names(tmp_path):
    """`para 42` is a promise."""
    bad = provenance.unquoted([doc_edit(source_ref="main.docx:para 7")],
                              str(tmp_path), paras=PARAS)
    assert bad and "para 7" in bad[0], bad


def test_a_document_sourced_correction_with_no_document_refuses(tmp_path):
    """Never verified must not read as verified."""
    out = provenance.unquoted([doc_edit()], str(tmp_path))
    assert out and "document" in out[0].lower(), out


def test_a_file_sourced_correction_is_unaffected_by_the_document(tmp_path):
    (tmp_path / "ref-reliabilities.csv").write_text(
        "scale,k,alpha_real,dataset\nBIF,25,0.9401,collected\n", encoding="utf-8")
    assert provenance.unquoted([sourced()], str(tmp_path), paras=PARAS) == []


def test_the_layer_vocabulary_is_closed():
    """A layer name IS a Word revision author."""
    assert provenance.problems([{"id": "E1", "find": "x", "layer": "1-numebrs-certain"}])
    for good in provenance.LAYERS:
        assert provenance.problems([{"id": "E1", "find": "x", "layer": good}]) == [], good


def test_a_layer_join_from_a_merge_is_still_valid():
    assert provenance.problems(
        [{"id": "E1", "find": "x", "layer": "1-coherence+1-numbers-certain"}]) == []


def test_a_comment_only_edit_still_needs_a_layer_that_exists():
    assert provenance.problems([{"id": "E1", "find": "x", "layer": "made-up"}])


def judged(**over):
    e = {"id": "OVER-001", "find": "proves that framing causes choice",
         "replace": "is consistent with framing influencing choice",
         "source": "judgement", "source_ref": "m.docx:para 12",
         "source_quote": "This proves that framing causes choice.",
         "alternatives": "considered 'suggests' (rejected: still causal)",
         "layer": "3-overclaim"}
    e.update(over)
    return e


def test_a_judgement_may_only_ship_in_an_authored_layer():
    assert provenance.problems([judged()]) == []
    for authored in ("3-overclaim", "4-argument", "5-prose"):
        assert provenance.problems([judged(layer=authored)]) == [], authored
    probs = provenance.problems([judged(layer="1-coherence")])
    assert probs and "judgement" in probs[0], probs


def test_an_authored_layer_may_not_ship_a_correction_as_a_checkers_finding():
    probs = provenance.problems([judged(source="analysis", alternatives=None)])
    assert probs and "3-overclaim" in probs[0], probs


def test_a_comment_in_an_authored_layer_needs_no_source():
    """An authored layer may also just raise a question."""
    assert provenance.problems(
        [{"id": "ARG-001", "find": "x", "layer": "4-argument", "what": "unsupported"}]) == []


def test_an_edit_with_no_layer_is_refused():
    for e in ({"id": "E1", "find": "x", "what": "w"},
              {"id": "E1", "find": "x", "what": "w", "layer": ""},
              {"id": "E1", "find": "x", "what": "w", "layer": "   "}):
        probs = provenance.problems([e])
        assert probs and "layer" in probs[0], (e, probs)
    assert provenance.problems([{"id": "E1", "find": "x", "what": "w",
                                 "layer": "1-coherence"}]) == []


def test_a_correction_whose_number_is_not_in_its_evidence_must_derive_it(tmp_path):
    assert provenance.problems([sourced(replace="alpha = .94",
                                        source_quote="BIF,25,0.9401,collected")]) == []
    probs = provenance.problems([sourced(replace="alpha = .86",
                                         source_quote="BIF,25,0.9401,collected")])
    assert probs and "nor in the source it quotes" in probs[0], probs
    # A computed value is legitimate provenance — it just has to say so.
    assert provenance.problems([sourced(
        replace="alpha = .86", source_quote="BIF,25,0.9401,collected",
        derivation="re-keying the two reverse-coded items gives .86")]) == []
    probs = provenance.problems([sourced(
        replace="alpha = .86", source_quote="BIF,25,0.9401,collected",
        derivation="recomputed after the two reverse-coded items were re-keyed")])
    assert probs and "nor named in its `derivation`" in probs[0], probs


def test_a_change_that_changes_nothing_is_refused():
    probs = provenance.problems([sourced(find="alpha = .214", replace="alpha = .214")])
    assert probs and "with itself" in probs[0], probs


def test_a_citation_that_resolves_outside_the_source_root_is_refused(tmp_path):
    inside = tmp_path / "pkg"
    inside.mkdir()
    (tmp_path / "elsewhere.csv").write_text("BIF,25,0.9401\n", encoding="utf-8")
    bad = provenance.unquoted([sourced(source_ref="../elsewhere.csv:1",
                                       source_quote="BIF,25,0.9401")], str(inside))
    assert bad and "outside the source root" in bad[0], bad


def test_a_quote_that_is_a_number_must_match_it_as_a_whole_token(tmp_path):
    """`0.94` occurs inside `0.9412`."""
    (tmp_path / "ref-reliabilities.csv").write_text(
        "scale,k,alpha_real\nBIF,25,0.9412\n", encoding="utf-8")
    bad = provenance.unquoted([sourced(source_ref="ref-reliabilities.csv:2",
                                       source_quote="0.94", replace="alpha = .94")],
                             str(tmp_path))
    assert bad and "is not on line 2" in bad[0], bad


def test_a_named_row_locator_must_be_the_row_the_quote_is_on(tmp_path):
    """`ref-reliabilities.csv:BIF` names a ROW."""
    (tmp_path / "ref-reliabilities.csv").write_text(
        "scale,k,alpha_real\nBIF,25,0.9401\nMAO,10,0.9180\n", encoding="utf-8")
    ok = provenance.unquoted([sourced(source_ref="ref-reliabilities.csv:BIF",
                                      source_quote="BIF,25,0.9401")], str(tmp_path))
    assert ok == [], ok
    bad = provenance.unquoted([sourced(source_ref="ref-reliabilities.csv:BIF",
                                       source_quote="MAO,10,0.9180",
                                       replace="alpha = .918")], str(tmp_path))
    assert bad and "not in any line" in bad[0], bad


def test_a_locator_that_is_nowhere_in_the_file_is_refused(tmp_path):
    """`ref.csv:NOSUCHROW` fell through to a search of the whole file and verified."""
    (tmp_path / "notes.txt").write_text("alpha for the BIF scale was 0.9401\n", encoding="utf-8")
    for loc, quote, good in (("BIF", "0.9401", True), ("1", "0.9401", True),
                             ("section-9", "0.9401", False), ("BI", "0.9401", False),
                             ("BIF", "0.2140", False)):
        got = provenance.unquoted([sourced(source_ref=f"notes.txt:{loc}", source_quote=quote)],
                                  str(tmp_path))
        assert (got == []) is good, (loc, quote, got)


def test_a_correction_may_not_print_more_decimals_than_its_source():
    probs = provenance.problems([sourced(replace="alpha = .940",
                                         source_quote="BIF,25,0.94")])
    assert probs and ".940" in probs[0], probs
    assert provenance.problems([sourced(replace="alpha = .94",
                                        source_quote="BIF,25,0.94")]) == []


def test_a_ci_written_into_the_manuscript_is_two_decimals_on_both_bounds():
    """So, always exact p-values, no p < .01 or p < .05, and CIs should always be 2 decimal."*"""
    assert provenance.apa_style("η2 = .22, 90% CI [.043, .39]")
    assert provenance.apa_style("η2 = .22, 90% CI [.0003, .39]")
    assert provenance.apa_style("η2 = .22, 90% CI [0, .304]")
    assert not provenance.apa_style("η2 = .22, 90% CI [.04, .39]")


def test_the_rule_only_looks_at_intervals_not_every_bracket():
    assert not provenance.apa_style("see Table 3 [1]")
    assert not provenance.apa_style("as LeBel et al. [2019] showed")


def test_an_inequality_p_is_refused_except_below_point_zero_zero_one():
    assert provenance.apa_style("p < .01")
    assert provenance.apa_style("p < .05")
    assert provenance.apa_style("p > .05")
    assert not provenance.apa_style("p < .001")
    assert not provenance.apa_style("p = .023")


def test_the_style_rule_reaches_problems_so_no_layer_can_bypass_it():
    """A rule only its own unit test believes is not shipped."""
    import ast, inspect
    tree = ast.parse(inspect.getsource(provenance))
    fn = next(n for n in tree.body
              if isinstance(n, ast.FunctionDef) and n.name == "problems")
    called = {n.func.id for n in ast.walk(fn)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "apa_style" in called, sorted(called)


def test_an_interval_carried_through_unchanged_is_the_documents_defect_not_the_editions():
    carried = provenance.apa_style("we found no effect, 90% CI [0, .22], across studies",
                                   find="we found nothing, 90% CI [0, .22], across studies")
    assert carried == [], carried
    introduced = provenance.apa_style("we found no effect, 90% CI [0, .22]",
                                      find="we found no effect")
    assert introduced, "an interval the correction INTRODUCES must still be flagged"


def _comment(**kw):
    base = {"id": "X-001", "layer": "1-coherence", "find": "a sentence", "replace": None}
    base.update(kw)
    return base


def test_a_models_reading_may_not_arrive_as_a_comment_in_a_deterministic_layer():
    """`D07-judgement-says-so` has no exemption for comments."""
    bad = _comment(source="judgement", source_ref="m.docx:para 3", source_quote="a")
    assert any("judgement" in p for p in provenance.problems([bad])), \
        provenance.problems([bad])


def test_an_authored_comment_must_still_name_the_alternatives_it_rejected():
    bad = _comment(layer="4-argument", source="judgement", source_ref="m.docx:para 3",
                   source_quote="a")
    assert any("alternative" in p for p in provenance.problems([bad])), \
        provenance.problems([bad])


def test_an_authored_comment_that_names_its_alternatives_is_accepted():
    ok = _comment(layer="4-argument", source="judgement", source_ref="m.docx:para 3",
                  source_quote="a", alternatives="considered X, rejected because Y")
    assert provenance.problems([ok]) == [], provenance.problems([ok])


def test_a_plain_deterministic_comment_carrying_no_source_is_still_fine():
    assert provenance.problems([_comment()]) == [], provenance.problems([_comment()])


def test_a_correction_may_not_introduce_a_leading_zero():
    assert provenance.apa_style("the effect was significant, p = 0.03")
    assert provenance.apa_style("the correlation was r(317) = 0.17")
    assert provenance.apa_style("95% CI [0.06, 0.28]")
    assert provenance.apa_style("the interval was [-0.52, -0.34]")
    assert provenance.apa_style("p = .03") == []
    assert provenance.apa_style("r(317) = .17, 95% CI [.06, .28]") == []
    # A standardised beta CAN exceed 1 and legitimately keeps its zero (APA 7 §6.36).
    assert provenance.apa_style("β = 0.53") == []


def test_a_leading_zero_the_correction_only_carried_is_the_documents_defect():
    """`P1` outranks `P4`: an authored edit rewriting a sentence that already prints `p = 0.03` must carry it
    through UNCHANGED (`D08`), and flagging what it copied would force it to choose between two rules."""
    assert provenance.apa_style("p = 0.03 and the design held", find="p = 0.03") == []
    assert provenance.apa_style("95% CI [0.06, 0.28] held",
                                find="95% CI [0.06, 0.28]") == []


_BLOCK = {"id": "BLK-R0184", "tier": 2, "what": "w", "evidence": "-",
          "source": "judgement", "source_ref": "doc:para 0",
          "source_quote": "Reliability was acceptable, alpha = .81 here.",
          "layer": "1-notation",
          "block": {"op": "delete", "anchor": "Reliability was acceptable"}}


def test_a_block_edit_may_not_file_a_reading_under_a_rules_layer():
    said = [str(x) for x in provenance.problems([dict(_BLOCK)])]
    assert any("source: judgement" in x and "1-notation" in x for x in said), said


def test_a_block_edits_source_ref_must_name_a_location():
    said = [str(x) for x in provenance.problems(
        [dict(_BLOCK, source="document", source_ref="ref-anovas.csv")])]
    assert any("FILE:LOCATION" in x for x in said), said


def test_a_block_edits_source_must_be_one_of_the_known_kinds():
    said = [str(x) for x in provenance.problems([dict(_BLOCK, source="vibes")])]
    assert any("not one of" in x for x in said), said


def test_a_sound_block_edit_still_passes():
    """THE CONTROL."""
    assert provenance.problems(
        [dict(_BLOCK, source="document", layer="1-coherence")]) == []


def test_an_edit_carrying_both_a_replacement_and_a_restyle_is_refused():
    probs = provenance.problems([sourced(find="alpha = .214", replace="alpha = .22",
                                         format={"op": "italic", "span": "alpha"})])
    assert probs and "both a `replace` and a `format`" in probs[0], probs
    assert provenance.problems([sourced(find="alpha = .214", replace=None,
                                        format={"op": "italic", "span": "alpha"})]) == []


# ---------------------------------------------------------------- the change follows from the quote
def refused(find, replace, quote, says="", **over):
    probs = provenance.problems([sourced(find=find, replace=replace, source_quote=quote, **over)])
    assert probs, f"passed: {find!r} -> {replace!r} on {quote!r}"
    assert says in " ".join(probs), probs


def allowed(find, replace, quote, **over):
    probs = provenance.problems([sourced(find=find, replace=replace, source_quote=quote, **over)])
    assert probs == [], probs


NUMBERS_REFUSED = [
    ("p = .04, r = .20", "p = .20, r = .04", "p = .04, r = .20"),                 # swapped labels
    ("p = .04, r = .20", "p = .20, r = .04", "row,0.04,0.20"),
    ("40 women and 60 men", "60 women and 40 men", "40 women and 60 men"),
    ("women 40, men 60", "men 40, women 60", "women 40, men 60"),
    ("fell from 3.2 to 3.5", "fell from 3.5 to 3.2", "fell from 3.2 to 3.5"),
    ("F(1, 282) = 5.10", "F(282, 1) = 5.10", "F(1, 282) = 5.10"),                 # degrees of freedom
    ("90% CI [.04, .39]", "90% CI [.39, .04]", "90% CI [.04, .39]"),              # bounds
    ("r = .11", "r = .94", "p = .94, r = .21"),                                   # another label's value
    ("N = 0", "N = 1,000", "group 1"),                                            # was read as 1 and 0
    ("N = 5", "N = 1", "N = 1,000"),
    ("a .21 b .23 c .24", "a .22 b .22 c .22", "value 0.22"),                     # one value, written thrice
    ("r = .11", "r = -.35", "r = .35"), ("r = .11", "r = .35", "r = \u2212.35"),   # sign
    ("p = .2", "p = 3.2 \u00d7 10\u22125", "p = 3.2 \u00d7 10\u22124"),              # power of ten
    ("p = .2", "p = 3.2e-5", "3.2 and 5"),
    ("see Table 3", "see Table S3", "Table 3"),
    ("N = 5", "N = 1", "alpha 0.94"),                                             # a fraction is not 1
    ("two studies", "three studies", "two studies"),                              # written in words
    ("as Study 1 showed", "as Study 3 showed", "as Study 1 showed"),              # one name for another
    ("Smith (1999) showed", "Smith (2001) showed", "Smith (1999) showed"),
    ("the mean was high", "the mean was high (N = 2001)", "the mean was high"),   # not a year
    ("p = .2", "p = .161", "adjusted r: Yates = .161; p = .3"),
    ("a (4.1), again 4.1", "a (4.2), again 4.2, and 4.2", "x = 4.2"),
]


@pytest.mark.parametrize("find, replace, quote", NUMBERS_REFUSED)
def test_a_number_the_quote_does_not_give_is_refused(find, replace, quote):
    refused(find, replace, quote, "writes")


NUMBERS_ALLOWED = [
    ("p = .04, r = .20", "p = .20, r = .04", "p = .20, r = .04"),                 # the output says so
    ("N = 90", "N = 1,000", "n: 1000"), ("N = 90", "N = 1000", "N = 1,000"),
    ("N = 90", "N = 940", "BIF,25,940,collected"),                                # cells, not 25,940
    ("r = .11", "r = \u2212.35", "r = -0.3512"),
    ("p = .2", "p = 3.2 \u00d7 10\u22125", "p = 3.2e-05"),
    ("pp. 299-300", "pp. 299-308", "pages 299\u2013308"),
    ("\u03b72 = .11", "\u03b7p2 = .22", "eta 0.2157"),                              # the 2 is part of the name
    ("M = 23.1", "M = 24", "23.61"),
    ("two studies", "three studies", "there were 3 studies"),
    ("two studies", "2 studies", "two studies"),
    ("In 40 participants, the mean was 3.2", "The mean was 3.2 in 40 participants", "mean 3.2"),
    ("Study 1 and Study 2 differ", "Study 2 and Study 1 differ", "Study 1 and Study 2 differ"),
    ("M = 3.2, SD = 1.1", "SD = 1.1, M = 3.2", "M = 3.2, SD = 1.1"),
    ("alpha = .80", "\u03b1 = .80", "alpha = .80"),                                # only the symbol changes
    ("as shown", "as shown (Table S5, Figures S1 and S2)", "as shown"),            # a name, not a value
    ("All results", "The results of Studies 1 and 2, but not Study 3", "All results"),
    ("a control", "a control, as in Smith et al. (1999) and Jones (2001)", "a control"),
    ("a control", "a control (Smith & Jones, 1999; Lee, 2001a)", "a control"),
    ("(opposite)", "against Hypothesis 2", "(opposite)"),
    ("any comparison", "any comparison (p = .161, Fisher\u2019s p = .140)",
     "\u03c7(1) = 7.2, p = .007; adjusted p: Yates = .161, uncorrected = .108, Fisher = .140"),
    ("(B = 8.59), so 8.59 times", "(B = 8.62), so 8.62 times", "B = 8.62"),       # it was written twice
]


@pytest.mark.parametrize("find, replace, quote", NUMBERS_ALLOWED)
def test_a_number_the_quote_gives_still_ships(find, replace, quote):
    allowed(find, replace, quote)


def test_a_derivation_must_say_what_the_value_was_computed_from():
    k = dict(find="p = .04", replace="p = .99", quote="F(1, 282) = 0.001")
    refused(**k, derivation="the value is .99", says="computed from")
    refused(**k, derivation=".99", says="computed from")
    allowed(**k, derivation=".99 follows from F = 0.001 with df 1 and 282")
    allowed(**k, derivation=".99 is recomputed from the statistic in this sentence")


def test_a_name_put_in_the_place_of_another_only_has_to_be_named():
    allowed("see Figure 1", "see Figure S1", "see Figure 1", derivation="Figure S1: supplement")
    allowed("Smith (1999)", "Smith (2001)", "Smith (1999)", derivation="Smith (2001), the reference list")
    allowed("the form", "the form AB12345", "the form", derivation="AB12345: consent form")
    refused("the form", "the form AB12345", "the form", "writes")
    refused("paid \u00a370", "paid \u00a380", "paid \u00a370", "computed from", derivation="\u00a380 in the survey file")


def test_swapped_numbers_ship_when_the_derivation_explains_them():
    allowed("p = .04, r = .20", "p = .20, r = .04", "row,0.04,0.20",
            derivation="columns are r then p: r = .04 and p = .20")


REVERSED = [
    ("scores increased", "scores decreased sharply", "alpha for the scale"),
    ("scores were higher", "scores were lower", "scores were higher"),
    ("a positive correlation", "a negative correlation", "r is printed"),
    ("H1 was supported", "H1 was not supported", "H1 was supported"),
    ("the effect was not significant", "the effect was significant", "p is printed"),
    ("a non-significant effect", "a significant effect", "p is printed"),
    ("more accurate", "less accurate", "x"),
    ("was successful", "was unsuccessful", "x"), ("the sample was measured", "the sample was not measured", "x"),
    ("higher in men and lower in women", "lower in men and higher in women", "x"),
    ("fewer than 30", "more than 30", "x"), ("r < 30", "r > 30", "x"),
    ("above the midpoint", "below the midpoint", "x"),
    ("the scores increased", "the scores decreased", "Before, the scores increased. Later they rose."),
    ("We did not find support for the effect in men.", "We found support for the effect in men.", "p = .01"),
    ("We did not find a difference in recall.", "We found a difference in recall.", "p = .01"),
    ("the absence of a difference in recall", "a difference in recall", "p = .01"),
    ("Age was measured. Sex was measured.", "Age was measured. Sex was not measured.", "x"),
    ("H1 was supported.", "H1 was not supported, because nobody read the cue in the second task.", "x"),
    ("Scores increased in all four conditions and in both samples.", "Scores decreased.", "x"),
    ("We ran a test. Scores increased with age in men. The task took an hour.",
     "We ran four new tests of the plan. Scores decreased with age in men. Nobody left.", "x"),
]


@pytest.mark.parametrize("find, replace, quote", REVERSED)
def test_a_reversed_claim_needs_the_quote_or_a_reason(find, replace, quote):
    refused(find, replace, quote, "turns the claim round")
    refused(find, replace, quote, "turns the claim round", source="judgement", layer="3-overclaim",
            alternatives="keeping the sentence")
    allowed(find, replace, replace)                                              # the quote says it
    allowed(find, replace, quote, derivation=f"{replace}, as Table 2 shows: M = 3.1 before and 2.4 after")


HONEST_REWORDING = [
    ("proves that framing causes choice", "suggests that framing may influence choice"),
    ("we failed to find support for H1", "we did not find support for H1"),
    ("scores were higher in A", "scores were greater in A"),
    ("the effect was not significant", "the effect was non-significant"),
    ("it is not likely that", "it is unlikely that"),
    ("significantly increased", "increased"),
    ("There was a increase", "There was an increase"),
    ("participants whom completed the survey", "participants who completed the survey"),
    ("no effect was found in the sample", "we did not find an effect in the sample"),
    ("not only increased", "increased"),
    ("The results was clear.", "The results were clear, and the two conditions differed."),
    ("The effect was not large, and it was small.", "The effect was small."),
    ("fewer than expected", "less than expected"),
    ("we did not find such differences in recall", "we did not find support for such differences in recall"),
    ("evidence for absence of difference in recall", "evidence for the hypothesis of no difference in recall"),
    ("Smith reported the share", "Age was not reported by Jones; Smith reported the share"),
    ("The share of choices for red and blue, excluding the spare one, across all old and new conditions.",
     "Panel A shows one bar per task. Panel B shows every answer, including the spare one."),
    ("We ran a test to compare the first liking for the two goods in each task, on each day and in each sample.",
     "We give the first liking for the two goods as percentages, and did not test it further here."),
]


@pytest.mark.parametrize("find, replace", HONEST_REWORDING)
def test_honest_rewording_is_not_blocked(find, replace):
    """Words that changed are not demanded from the quote; only a turned claim is."""
    allowed(find, replace, find, source="judgement", layer="5-prose",
            alternatives="keeping the sentence (rejected: unclear)")
    allowed(find, replace, find, source="document", layer="1-coherence", source_ref="m.docx:para 3")


# ---------------------------------------------------------------- inserted blocks
def block(*content, **over):
    return sourced(find=_DROP, replace=_DROP, source_ref="out.txt:2", source_quote="N = 128, p = .031",
                   block={"op": "insert", "after": "Results", "content": list(content)}, **over)


def test_the_numbers_of_an_inserted_block_need_a_source():
    probs = provenance.problems([block({"text": "N = 99999, p = .99, a made-up sentence."})])
    assert probs and "'99999'" in probs[0] and "'.99'" in probs[0], probs
    assert provenance.problems([block({"type": "table", "rows": [["N", "p"], ["128", ".77"]]})])
    assert provenance.problems([block({"text": "p = .128, N = 31"})])


def test_a_paragraph_from_the_authors_own_output_ships(tmp_path):
    (tmp_path / "out.txt").write_text("Study 2\nN = 128, p = .031\nmean A 3.21\nmean B 2.87\n", encoding="utf-8")
    text = {"text": "We recruited 128 people (N = 128; p = .031). The means were 3.21 and 2.87."}
    assert provenance.problems([block(text)]), "3.21 and 2.87 are on other lines, and nothing says so"
    good = block(text, derivation="the means are printed at out.txt:3-4")
    assert provenance.problems([good]) == [] and provenance.unquoted([good], str(tmp_path)) == []
    for wrong in ("out.txt:1", "out.txt:3-400", "gone.txt:3"):
        assert provenance.unquoted([block(text, derivation=f"the means are printed at {wrong}")], str(tmp_path)), wrong
    assert provenance.problems([block({"text": "The design was between subjects."})]) == []


def test_a_derivation_may_cite_paragraphs_of_the_document(tmp_path):
    e = block({"text": "The mean was 4.20."}, source="document", layer="1-coherence",
              derivation="taken from main.docx:para 1")
    e.update(source_ref="main.docx:para 0", source_quote="Results")
    assert provenance.problems([e]) == []
    assert provenance.unquoted([e], str(tmp_path), paras=["Results", "M = 4.20"]) == []
    assert provenance.unquoted([e], str(tmp_path), paras=["Results", "M = 4.30"])


# ---------------------------------------------------------------- the shape of an edit
@pytest.mark.parametrize("over", [dict(replace=123), dict(replace=.22), dict(find=5), dict(source_quote=0.94),
                                  dict(derivation=["a"]), dict(layer=1), dict(source_ref=12)])
def test_a_field_that_is_not_text_is_refused_not_a_crash(over, tmp_path):
    e = sourced(**over)
    probs = provenance.problems([e])
    assert probs and "not text" in probs[0], probs
    assert provenance.unquoted([e], str(tmp_path)) == []
    assert provenance.problems(["not a mapping"])


def test_a_format_only_edit_owes_a_reason_and_no_source():
    e = {"id": "E1", "layer": "1-apa7", "find": "p = .03", "replace": None, "format": {"op": "italic", "span": "p"}}
    assert any("no reason" in x for x in provenance.problems([e]))
    assert provenance.problems([dict(e, what="APA sets p in italics")]) == []
    assert provenance.problems([dict(e, why="APA sets p in italics")]) == []


def test_a_link_out_of_the_source_root_is_refused(tmp_path):
    root = tmp_path / "pkg"
    root.mkdir()
    (tmp_path / "secret.csv").write_text("BIF,25,0.9401\n", encoding="utf-8")
    try:
        os.symlink(tmp_path / "secret.csv", root / "ref.csv")
    except OSError:
        pytest.skip("this account may not make symbolic links")
    bad = provenance.unquoted([sourced(source_ref="ref.csv:1", source_quote="BIF,25,0.9401")], str(root))
    assert bad and "outside the source root" in bad[0], bad


def test_a_path_on_another_drive_is_refused_not_a_crash(tmp_path):
    bad = provenance.unquoted([sourced(source_ref="Q:/x/ref.csv:1")], str(tmp_path))
    assert bad and ("outside" in bad[0] or "does not exist" in bad[0]), bad


# ---------------------------------------------------------------- style rules read signs and every operator
@pytest.mark.parametrize("text", [
    "r = -0.28", "r = \u22120.28", "r(215) = \u20130.21", "p \u2264 0.001", "alpha \u2265 0.70", "r = 0.28",
    "p \u2264 .05", "p <= .05", "p < .05", "CI [\u22120.10, .20]", "CI [\u2212.1, .20]"])
def test_a_style_error_behind_a_sign_or_another_operator_is_refused(text):
    assert provenance.apa_style(text, "old"), text
    assert not provenance.apa_style(text, text), "what the document already prints is not the edit's doing"


@pytest.mark.parametrize("text", [
    "r = -.28", "r = \u2212.28", "p < .001", "p = .032", "alpha \u2265 .70", "\u03b2 = -0.53", "d = -0.28",
    "CI [\u2212.10, .20]", "p. 10"])
def test_the_correct_form_of_the_same_values_is_not(text):
    assert provenance.apa_style(text, "old") == []
