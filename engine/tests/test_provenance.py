import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import provenance                                                        # noqa: E402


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


def test_a_quote_absent_from_a_file_with_no_row_locator_still_refuses(tmp_path):
    (tmp_path / "notes.txt").write_text("alpha for the BIF scale was 0.9401\n",
                                        encoding="utf-8")
    ok = provenance.unquoted([sourced(source_ref="notes.txt:section-9",
                                      source_quote="0.9401")], str(tmp_path))
    assert ok == [], ok
    bad = provenance.unquoted([sourced(source_ref="notes.txt:section-9",
                                       source_quote="0.2140")], str(tmp_path))
    assert bad and "is not in" in bad[0], bad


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
