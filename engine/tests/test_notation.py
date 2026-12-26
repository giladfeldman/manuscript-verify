import os, sys, zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import notation as N
from coherence import Findings

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def docx(path, paragraphs):
    """paragraphs: list of [(text, italic), ...] — one list of runs per paragraph."""
    from xml.sax.saxutils import escape
    body = ""
    for runs in paragraphs:
        body += "<w:p>"
        for text, italic in runs:
            rpr = "<w:rPr><w:i/></w:rPr>" if italic else ""
            body += f'<w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'
        body += "</w:p>"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml",
                   f'<?xml version="1.0"?><w:document xmlns:w="{W}"><w:body>{body}'
                   "</w:body></w:document>")
    return str(path)


def run_italics(tmp_path, paragraphs):
    F = Findings()
    N.check_italics(docx(tmp_path / "d.docx", paragraphs), F)
    return F


# ------------------------------------------------------------------------- italics
def test_an_upright_statistic_is_found(tmp_path):
    F = run_italics(tmp_path, [[("Note. ", True),
                                ("The effect held, p < .001, in every condition.", False)]])
    assert len(F.rows) == 1, [r["text"] for r in F.rows]
    assert F.rows[0]["replace"] is None, \
        "italic is not TEXT; a `replace` here would rewrite the sentence to fix its style"


def test_an_italic_finding_ships_the_formatting_change(tmp_path):
    F = run_italics(tmp_path, [[("Note. ", True),
                                ("The effect held, p < .001, in every condition.", False)]])
    r = F.rows[0]
    assert r["format"] == {"op": "italic", "span": "p"}, r.get("format")
    # THE SPAN IS THE SYMBOL, NOT THE ANCHOR. APA italicises `M`, not `= 4.32`, and the
    # anchor stays `p <` because a bare `p` is one character occurring everywhere.
    assert r["find"] == "p <", r["find"]
    assert r["source"] == "document" and ":para " in r["source_ref"], r


def test_the_correct_apa_form_is_silent(tmp_path):
    F = run_italics(tmp_path, [[("The correlation, ", False), ("r", True),
                                ("(48) = .30, was reliable.", False)]])
    assert F.rows == [], [r["text"] for r in F.rows]
    assert F.checked["NOT-ITALIC-01"] > 0, "a silent check must still show its candidates"


def test_a_paragraph_with_no_italic_run_is_declared_unchecked(tmp_path):
    F = run_italics(tmp_path, [[("The effect held, p < .001, everywhere.", False)]])
    assert F.rows == []
    assert F.notes and "NOT checked" in F.notes[0]


def test_a_word_containing_a_symbol_letter_is_not_a_symbol(tmp_path):
    F = run_italics(tmp_path, [[("Note. ", True),
                                ("Participants rated proportion=.30 items.", False)]])
    assert not any(r["what"].startswith("the statistical symbol") for r in F.rows), \
        [r["text"] for r in F.rows]


# -------------------------------------------------------------------- leading zeros
def test_a_leading_zero_on_a_bounded_statistic_is_found():
    F = Findings()
    N.check_leading_zero(["The effect was reliable, p = 0.032."], F)
    assert len(F.rows) == 1
    assert F.rows[0]["replace"] == "p = .032"


def test_a_correct_bounded_statistic_is_counted_but_not_flagged():
    """Candidates must count opportunities, not hits — otherwise a clean document reads as "extracted nothing"
    and cannot be told apart from an unchecked one."""
    F = Findings()
    N.check_leading_zero(["The effect was reliable, p = .032."], F)
    assert F.rows == []
    assert F.checked["NOT-ZERO-01"] == 1


def test_an_unbounded_statistic_keeps_its_leading_zero():
    """M, SD, t and F can exceed 1, so 0.98 is correct for them."""
    F = Findings()
    N.check_leading_zero(["The mean was M = 0.98 and t = 0.44."], F)
    assert F.rows == []


# ------------------------------------------------------------------------- spacing
def test_an_unspaced_operator_is_found():
    F = Findings()
    N.check_spacing(["The effect held, p<.001, throughout."], F)
    assert len(F.rows) == 1
    assert F.rows[0]["replace"] == "p < .001"


def test_a_spaced_operator_is_counted_but_not_flagged():
    F = Findings()
    N.check_spacing(["The effect held, p < .001, throughout."], F)
    assert F.rows == []
    assert F.checked["NOT-SPACE-01"] == 1


# --------------------------------------------------------------------- terminology
def test_two_names_for_one_platform_are_found():
    F = Findings()
    N.check_terms(["We recruited on MTurk.", "The MTuck sample was screened."], F)
    assert len(F.rows) == 1 and "MTuck" in F.rows[0]["text"]


def test_one_consistent_name_is_not_a_finding():
    F = Findings()
    N.check_terms(["We recruited on MTurk.", "The MTurk sample was screened."], F)
    assert F.rows == []


# ------------------------------------------- what NOT-SPACE-01 must not rewrite
def test_an_r_assignment_is_not_an_unspaced_comparison():
    F = Findings()
    N.check_spacing(["We set n<-100 in the simulation script."], F)
    assert F.rows == [], [(r["text"], r["replace"]) for r in F.rows]


def test_a_query_string_in_a_url_is_not_an_unspaced_operator():
    F = Findings()
    N.check_spacing(["Materials are at https://osf.io/download?id=42 for review."], F)
    assert F.rows == [], [(r["text"], r["replace"]) for r in F.rows]


def test_the_replacement_keeps_the_characters_the_author_typed():
    F = Findings()
    N.check_spacing(["The difference was d=\u22120.42 overall."], F)
    assert len(F.rows) == 1, [(r["text"], r["replace"]) for r in F.rows]
    assert "\u2212" in F.rows[0]["replace"], (
        f"the minus sign became {F.rows[0]['replace']!r}")


def test_a_genuinely_unspaced_operator_is_still_caught():
    F = Findings()
    N.check_spacing(["The effect held, t=2.10, throughout."], F)
    assert len(F.rows) == 1 and F.rows[0]["replace"] == "t = 2.10"


def test_the_dominant_form_is_the_one_the_manuscript_uses():
    """NOT-TERM-01 decided the "dominant form" by POSITION IN A HARDCODED LIST and then printed a count as though
    it had measured it."""
    paras = ["We describe the preregistration in full."] * 5 + [
        "The pre-registration is on OSF."]
    F = Findings()
    N.check_terms(paras, F)
    assert F.rows, "both forms occur; that is the finding"
    for r in F.rows:
        assert r["replace"] == "preregistration", (
            f"the manuscript's own majority form is 'preregistration' (5 vs 1); this "
            f"proposes {r['replace']!r}")
        assert "5 occurrence" in r["evidence"] and "1 of this one" in r["evidence"], (
            f"the evidence line has to state what was counted: {r['evidence']!r}")


def test_a_misspelling_loses_to_the_canonical_form_however_often_it_appears():
    paras = ["We recruited on MTuck."] * 5 + ["The MTurk sample was screened."]
    F = Findings()
    N.check_terms(paras, F)
    assert F.rows, "both forms occur"
    for r in F.rows:
        assert r["replace"] == "MTurk", r["replace"]


def test_every_variant_in_a_paragraph_is_addressed():
    F = Findings()
    N.check_terms(["The pre-registration was filed."] * 3
                  + ["We used preregistration, and preregistration again."]
                  + ["A later preregistration mention."], F)
    assert len(F.rows) == 3, [(r["para"], r["text"]) for r in F.rows]
    assert sorted(r["para"] for r in F.rows) == [3, 3, 4], (
        [(r["para"], r["text"]) for r in F.rows])


# ------------------------------------------------------------------- NOT-PEXACT-01
def _pex(paras):
    F = Findings("m.docx")
    N.check_exact_p(paras, F)
    return [r for r in F.rows if r["check"] == "NOT-PEXACT-01"], F


def test_an_inexact_p_is_corrected_from_the_statistic_beside_it():
    rows, _ = _pex(["We found F(1, 317) = 8.90, p < .01 in the omnibus test."])
    assert len(rows) == 1, rows
    assert rows[0]["replace"] == "p = .003", rows[0]
    assert rows[0]["layer"] == "1-notation"


def test_p_below_point_zero_zero_one_is_the_one_inequality_apa_keeps():
    rows, F = _pex(["We found F(1, 317) = 88.90, p < .001 here."])
    assert rows == [], rows
    assert F.checked["NOT-PEXACT-01"] == 1, "it was examined, not skipped"


def test_a_tables_asterisk_probability_note_is_correct_apa_and_is_not_flagged():
    """APA 7 §7.14 permits `*p < .05. **p < .01.` under a table, and ONLY there."""
    rows, _ = _pex(["Note. N = 340. *p < .05. **p < .01."])
    assert rows == [], rows


def test_no_value_is_proposed_when_the_interval_straddles_a_threshold():
    """`P1` over `P3`."""
    rows, _ = _pex(["The effect was F(1, 40) = 4.08, p < .05."])
    assert len(rows) == 1
    assert rows[0]["replace"] is None, rows[0]
    assert "straddle" in rows[0]["evidence"], rows[0]["evidence"]


def test_no_value_is_proposed_when_the_rounding_interval_spans_two_printed_values():
    """`D17-never-invent-a-decimal`."""
    rows, _ = _pex(["The effect was r(160) = .19, p < .05."])
    assert len(rows) == 1 and rows[0]["replace"] is None, rows[0]
    assert "three decimals" in rows[0]["evidence"], rows[0]["evidence"]


def test_the_correction_is_three_decimals_not_the_inequalitys_own_precision():
    rows, _ = _pex(["The test gave F(1, 317) = 5.99, p < .05."])
    assert len(rows) == 1 and rows[0]["replace"], rows[0]
    import re as _re
    assert _re.fullmatch(r"p = \.\d{3}", rows[0]["replace"]), rows[0]["replace"]


def test_the_driver_runs_every_check_this_stage_declares(tmp_path):
    """A GUARD ON A FUNCTION PROVES THE FUNCTION IS RIGHT; ONLY A GUARD ON THE DRIVER PROVES IT RUNS."""
    import json
    import subprocess
    doc = tmp_path / "m.docx"
    docx(doc, [[("The omnibus test gave F(1, 317) = 8.90, p < .01 overall.", False),
                ("p", True)],
               [("We also report r(160) = .19, p = .014 for the correlation.", False),
                ("r", True)]])
    out = tmp_path / "n.json"
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools",
                        "notation.py")
    r = subprocess.run([sys.executable, tool, "--doc", str(doc), "--json", str(out)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode in (0, 1), r.stdout + r.stderr
    got = json.loads(out.read_text(encoding="utf-8"))
    assert "NOT-PEXACT-01" in got["checks"], got["checks"]
    assert got["candidates"].get("NOT-PEXACT-01"), (
        "NOT-PEXACT-01 is declared and examined nothing — the driver does not call it")


def test_an_already_exact_p_is_counted_as_a_candidate_and_not_flagged():
    rows, F = _pex(["We measured everything twice, F(1, 317) = 4.51, p = .034."])
    assert rows == [], rows
    assert F.checked["NOT-PEXACT-01"] == 1, (
        "an exact p is an opportunity this check examined, not a paragraph it never saw")


def test_an_inexact_p_the_sentence_credits_to_another_work_is_not_rewritten():
    """`D18` through `D65`, and a p value is a VALUE."""
    paras = ["Supplementary",
             "Original article results",
             "A one-way ANOVA revealed a higher number of dark-edged "
             "leaves for the taller plant, F(1, 33) = 4.85, p < .05."]
    got, F = _pex(paras)
    assert got == [], [r["text"] for r in got]
    assert F.checked["NOT-PEXACT-01"] >= 1, "it was not even examined"


def test_this_papers_own_inexact_p_is_still_corrected():
    paras = ["A Title", "Method", "We ran a one-way ANOVA on each dependent variable.",
             "Results",
             "Participants gave higher ratings to the taller plant, "
             "F(1, 317) = 124.19, p < .05."]
    got, _F = _pex(paras)
    assert len(got) == 1, [r["text"] for r in got]
    assert got[0]["replace"].startswith("p ")


CORRELATIONS = ('"group","x","y","n","df","r","ci_lo","ci_hi","p"\n'
                '"control","QAA","QBB",158,156,0.1723,0.0148,0.3218,0.03374\n'
                '"control_0","QAA","QBB",158,156,0.1723,0.0148,0.3218,0.03374\n')


def _ref(tmp_path, body=CORRELATIONS, name="ref-correlations.csv"):
    f = tmp_path / name
    f.write_text(body, encoding="utf-8")
    return N.load_reference([str(f)])


def test_without_a_reference_the_finding_still_hands_the_work_back(tmp_path):
    rows, _ = _pex(["A correlation, r(156) = .17, p < .05, 95% CI [.01, .32]."])
    assert len(rows) == 1, rows
    assert rows[0]["replace"] is None, rows[0]
    assert "--reference" in rows[0]["verify"] + rows[0]["evidence"], rows[0]


def test_the_exact_p_comes_from_the_analysis_output_when_it_is_supplied(tmp_path):
    F = Findings("m.docx")
    N.check_exact_p(["A correlation, r(156) = .17, p < .05, 95% CI [.01, .32]."], F,
                    ref=_ref(tmp_path))
    rows = [r for r in F.rows if r["check"] == "NOT-PEXACT-01"]
    assert len(rows) == 1, rows
    assert rows[0]["replace"] == "p = .034", rows[0]


def test_rows_that_disagree_are_two_analyses_and_nothing_is_written(tmp_path):
    body = CORRELATIONS.replace('"control_0","QAA","QBB",158,156,0.1723,0.0148,0.3218,0.03374',
                                '"other","QAA","QBB",158,156,0.1723,0.0148,0.3218,0.0412')
    F = Findings("m.docx")
    N.check_exact_p(["A correlation, r(156) = .17, p < .05, 95% CI [.01, .32]."], F,
                    ref=_ref(tmp_path, body))
    rows = [r for r in F.rows if r["check"] == "NOT-PEXACT-01"]
    assert len(rows) == 1 and rows[0]["replace"] is None, rows
    assert "disagree at three decimals" in rows[0]["evidence"], rows[0]


def test_a_reference_holding_no_matching_analysis_says_so(tmp_path):
    """`P5`."""
    F = Findings("m.docx")
    N.check_exact_p(["A correlation, r(156) = .23, p < .05, 95% CI [.08, .38]."], F,
                    ref=_ref(tmp_path))
    rows = [r for r in F.rows if r["check"] == "NOT-PEXACT-01"]
    assert len(rows) == 1 and rows[0]["replace"] is None, rows
    assert "holds no analysis printing this statistic" in rows[0]["evidence"], rows[0]


def test_a_reference_file_that_is_not_there_is_refused(tmp_path):
    import pytest
    with pytest.raises(SystemExit) as e:
        N.load_reference([str(tmp_path / "absent.csv")])
    assert "REFUSED" in str(e.value), e.value


def test_a_negative_correlation_does_not_take_a_positive_rows_p(tmp_path):
    pos = ('"group","x","y","n","df","r","ci_lo","ci_hi","p"\n'
           '"control","QAA","QBB",158,156,0.1723,0.0148,0.3218,0.0231\n')
    F = Findings("m.docx")
    N.check_exact_p(["A correlation, r(156) = -.17, p < .05, 95% CI [-.32, -.01]."], F,
                    ref=_ref(tmp_path, pos))
    rows = [r for r in F.rows if r["check"] == "NOT-PEXACT-01"]
    assert len(rows) == 1 and rows[0]["replace"] is None, (
        f"a negative correlation took its p from a positive row: {rows}")
    F = Findings("m.docx")
    N.check_exact_p(["A correlation, r(156) = .17, p < .05, 95% CI [.01, .32]."], F,
                    ref=_ref(tmp_path, pos, "pos.csv"))
    assert [r for r in F.rows][0]["replace"] == "p = .023"
    neg = ('"group","x","y","n","df","r","ci_lo","ci_hi","p"\n'
           '"control","QAA","QBB",158,156,-0.1723,-0.3218,-0.0148,0.0231\n')
    F = Findings("m.docx")
    N.check_exact_p(["A correlation, r(156) = -.17, p < .05, 95% CI [-.32, -.01]."], F,
                    ref=_ref(tmp_path, neg, "neg.csv"))
    assert [r for r in F.rows][0]["replace"] == "p = .023"


def test_an_upright_symbol_split_from_its_operator_is_still_found(tmp_path):
    F = run_italics(tmp_path, [[("The mean was ", False), ("M", False),
                                (" = 5.32, SD = .81.", False), (" Note.", True)]])
    spans = sorted((r["format"] or {}).get("span") for r in F.rows)
    assert "M" in spans, spans


def test_the_split_form_is_silent_when_the_symbol_is_italic(tmp_path):
    F = run_italics(tmp_path, [[("The mean was ", False), ("M", True),
                                (" = 5.32.", False), (" Note.", True)]])
    assert F.rows == [], [r["text"] for r in F.rows]
    assert F.checked["NOT-ITALIC-01"] > 0, "a silent check must still show its candidates"


def test_a_paragraph_with_no_italic_run_is_checked_when_the_document_has_one(tmp_path):
    F = run_italics(tmp_path, [[("Note.", True)],
                                [("The effect held, p < .001, everywhere.", False)]])
    assert len(F.rows) == 1, [r["text"] for r in F.rows]
    assert F.rows[0]["para"] == 1


def test_a_document_that_italicises_nothing_at_all_is_declared_unchecked(tmp_path):
    """Italic inherited from a paragraph style is invisible here, so a document expressing it no other way cannot
    be told apart from one that sets everything upright — and saying "0 findings" about it would be a false
    all-clear."""
    F = run_italics(tmp_path, [[("The effect held, p < .001, everywhere.", False)],
                               [("Another sentence, M = 3.2, here.", False)]])
    assert F.rows == []
    assert F.notes and "NOT checked" in F.notes[0]


def test_a_document_declared_unchecked_credits_no_paragraph_as_examined(tmp_path):
    F = run_italics(tmp_path, [[("The effect held, p < .001, everywhere.", False)],
                               [("Another sentence, M = 3.2, here.", False)]])
    assert F.notes and "NOT checked" in F.notes[0]
    assert F.checked["NOT-ITALIC-01"] > 0, "the candidates must still be counted"
    assert not F.examined.extracted_by_check.get("NOT-ITALIC-01"), \
        F.examined.extracted_by_check
    assert not F.examined.by_check.get("NOT-ITALIC-01"), F.examined.by_check
    assert F.examined.unplaced == 0, F.examined.unplaced


def test_the_evidence_says_which_of_the_two_gates_licensed_the_finding(tmp_path):
    """A STRONGER GATE WAS TRIED AND REJECTED BY MEASUREMENT."""
    strong = run_italics(tmp_path, [[("The correlation, ", False), ("r", True),
                                     ("(48) = .30, and p < .01.", False)]])
    assert strong.rows and "other statistical symbol(s)" in strong.rows[0]["evidence"], \
        strong.rows[0]["evidence"] if strong.rows else "no finding at all"
    weak = run_italics(tmp_path, [[("Note.", True)],
                                  [("The effect held, p < .001.", False)]])
    assert weak.rows and "italicises NO" in weak.rows[0]["evidence"], \
        weak.rows[0]["evidence"] if weak.rows else "no finding at all"


def styled_docx(path, paragraphs, italic_style="StatSym"):
    from xml.sax.saxutils import escape
    body = ""
    for runs in paragraphs:
        body += "<w:p>"
        for text, kind in runs:
            if kind == "style":
                rpr = f'<w:rPr><w:rStyle w:val="{italic_style}"/></w:rPr>'
            elif kind is True:
                rpr = "<w:rPr><w:i/></w:rPr>"
            else:
                rpr = ""
            body += f'<w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'
        body += "</w:p>"
    styles = (f'<?xml version="1.0"?><w:styles xmlns:w="{W}">'
              f'<w:style w:type="character" w:styleId="{italic_style}">'
              f'<w:name w:val="{italic_style}"/><w:rPr><w:i/></w:rPr></w:style>'
              "</w:styles>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml",
                   f'<?xml version="1.0"?><w:document xmlns:w="{W}"><w:body>{body}'
                   "</w:body></w:document>")
        z.writestr("word/styles.xml", styles)
    return str(path)


def test_italic_supplied_by_a_character_style_is_italic(tmp_path):
    F = Findings()
    N.check_italics(styled_docx(tmp_path / "s.docx", [
        [("Results", True)],
        [("The effect held, ", False), ("p", "style"), (" = .03, ", False),
         ("M", "style"), (" = 5.32.", False)]]), F)
    assert F.rows == [], [r["text"] for r in F.rows]


def test_an_upright_statistic_is_still_found_when_styles_exist(tmp_path):
    F = Findings()
    N.check_italics(styled_docx(tmp_path / "s2.docx", [
        [("Results", True)],
        [("The effect held, ", False), ("p", "style"), (" = .03, ", False),
         ("M = 5.32.", False)]]), F)
    assert len(F.rows) == 1, [r["text"] for r in F.rows]


def test_the_multiple_correlation_R_is_a_statistic_APA_italicises(tmp_path):
    F = run_italics(tmp_path, [[("Note. ", True),
                                ("The model fit well, R = .40, across conditions.", False)]])
    assert len(F.rows) == 1, [r["text"] for r in F.rows]


def test_a_lowercase_m_statistic_is_a_symbol_APA_italicises(tmp_path):
    F = run_italics(tmp_path, [[("Note. ", True),
                                ("The liking effect was substantial, m = 4.32.", False)]])
    assert len(F.rows) == 1, [r["text"] for r in F.rows]


def test_a_length_in_metres_is_not_a_statistic(tmp_path):
    """THE CONTROL: `m` with no operator after it is a unit, not a symbol."""
    F = run_italics(tmp_path, [[("Note. ", True),
                                ("Participants stood 2 m from the screen.", False)]])
    assert F.rows == [], [r["text"] for r in F.rows]


def test_a_unit_conversion_is_not_a_statistic(tmp_path):
    F = run_italics(tmp_path, [[("Note. ", True),
                                ("The display was 1 m = 100 cm from the chin rest.", False)]])
    assert F.rows == [], [r["text"] for r in F.rows]


def test_a_symbol_before_less_or_equal_is_a_statistic(tmp_path):
    F = run_italics(tmp_path, [[("Note. ", True),
                                ("All contrasts held, p ≤ .05, in both samples.", False)]])
    assert len(F.rows) == 1, [r["text"] for r in F.rows]


def test_the_language_R_is_not_a_statistic(tmp_path):
    F = run_italics(tmp_path, [[("Note. ", True),
                                ("Analyses used R (R Core Team, 2024).", False)]])
    assert F.rows == [], [r["text"] for r in F.rows]


def test_the_r_language_is_not_a_statistic_even_beside_an_operator(tmp_path):
    F = run_italics(tmp_path, [[("Note. ", True),
                                ("Software: R = version 4.3.1, all analyses.", False)]])
    assert F.rows == [], [r["text"] for r in F.rows]


def test_the_multiple_correlation_is_still_found_beside_its_number(tmp_path):
    F = run_italics(tmp_path, [[("Note. ", True),
                                ("The model fit well, R = .40, across conditions.", False)]])
    assert len(F.rows) == 1, [r["text"] for r in F.rows]


def test_an_italic_turned_off_with_val_off_is_not_italic():
    """Three readers here tested `w:val` against `("0", "false")` only, and `ST_OnOff` also admits `off`."""
    from lxml import etree as ET
    def italic(val):
        rpr = ET.fromstring(f'<w:rPr xmlns:w="{W}"><w:i w:val="{val}"/></w:rPr>')
        return N._italic(rpr, {}, None)
    assert [italic(v) for v in ("off", "none", "0", "false")] == [False] * 4
    assert [italic(v) for v in ("on", "true", "1")] == [True] * 3


def test_the_document_default_is_the_floor_a_run_inherits(tmp_path):
    """`_italic_styles` read named styles and not `w:docDefaults`, so a document whose DEFAULT run properties set
    italic looked entirely upright."""
    from xml.sax.saxutils import escape
    path = tmp_path / "dd.docx"
    body = ('<w:p><w:r><w:rPr><w:i/></w:rPr><w:t>Results</w:t></w:r></w:p>'
            f'<w:p><w:r><w:t xml:space="preserve">'
            f'{escape("The effect held, p = .03, throughout.")}</w:t></w:r></w:p>')
    styles = (f'<?xml version="1.0"?><w:styles xmlns:w="{W}"><w:docDefaults>'
              "<w:rPrDefault><w:rPr><w:i/></w:rPr></w:rPrDefault>"
              "</w:docDefaults></w:styles>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml",
                   f'<?xml version="1.0"?><w:document xmlns:w="{W}"><w:body>{body}'
                   "</w:body></w:document>")
        z.writestr("word/styles.xml", styles)
    F = Findings()
    N.check_italics(str(path), F)
    assert F.rows == [], [r["text"] for r in F.rows]


# ---------------------------------------------------------- replacements that were wrong
def only(fn, text):
    F = Findings()
    fn([text], F)
    return [(r["find"], r["replace"]) for r in F.rows]


def test_only_the_values_own_zero_is_dropped():
    assert only(N.check_leading_zero, "r(0.28) = 0.28") == [("r(0.28) = 0.28", "r(0.28) = .28")]
    assert only(N.check_leading_zero, "r = -0.28") == [("r = -0.28", "r = -.28")]
    assert only(N.check_leading_zero, "r = \u22120.28") == [("r = \u22120.28", "r = \u2212.28")]
    assert only(N.check_leading_zero, "p \u2264 0.05") == [("p \u2264 0.05", "p \u2264 .05")]
    assert only(N.check_leading_zero, "r = -.28 and d = -0.28") == []


def test_no_check_rewrites_an_address():
    for link in ("example.com/search?id=42", "https://x.org/a?p=0.05", "10.1037/abc?r=0.21",
                 "file?p=0.05"):
        for fn in (N.check_spacing, N.check_leading_zero, N.check_exact_p):
            assert only(fn, f"see {link}") == [], (fn.__name__, link)
    F = Findings()
    N.check_terms(["We used MTurk (www.mturk.com)."], F)
    assert F.rows == []


def test_greek_symbols_and_new_operators_are_spaced():
    assert only(N.check_spacing, "\u03b2=.53") == [("\u03b2=.53", "\u03b2 = .53")]
    assert only(N.check_spacing, "\u03b7\u00b2p=.28") == [("\u03b7\u00b2p=.28", "\u03b7\u00b2p = .28")]
    assert only(N.check_spacing, "p\u2264.05") == [("p\u2264.05", "p \u2264 .05")]
    assert only(N.check_spacing, "t(38)=2.50") == [(")=2.50", ") = 2.50")]
    assert only(N.check_spacing, "\u03b2 = .53; if (x==3)") == []


def test_a_p_of_zero_is_inexact():
    assert only(N.check_exact_p, "It held, p = .000.") == [("p = .000", "p < .001")]
    # Two decimals do not place it below .001, and a statistic that disagrees decides.
    assert only(N.check_exact_p, "It held, p = .00.") == [("p = .00", None)]
    assert only(N.check_exact_p, "t(38) = 4.000, p = .000.") == [("p = .000", "p < .001")]
    assert only(N.check_exact_p, "t(38) = 2.50, p = .000.") == [("p = .000", "p = .017")]


def test_every_inequality_sign_is_an_inexact_p():
    for op in ("<=", "\u2264", ">=", "\u2265"):
        assert [f for f, _ in only(N.check_exact_p, f"It held, p {op} .05.")] == [f"p {op} .05"]
    assert only(N.check_exact_p, "It held, p = .031, and p < .001.") == []


def test_amazon_turk_is_reported_and_not_rewritten():
    F = Findings()
    N.check_terms(["We used Amazon Turk (MTurk)."], F)
    assert [(r["find"], r["replace"]) for r in F.rows] == [("Amazon Turk", None)]


def test_a_cited_title_keeps_its_spelling():
    body = ["Title", "We did a pre-registration. The pre-registration is public.", "References",
            "Nosek, B. (2018). The preregistration revolution."]
    F = Findings()
    N.check_terms(body, F)
    assert F.rows == []
    F = Findings()
    N.check_terms(body[:2] + ["Our preregistration was late."] + body[2:], F)
    assert [r["para"] for r in F.rows] == [2]


def _emit(tmp_path, monkeypatch, paragraphs):
    import yaml
    out = tmp_path / "e.yaml"
    monkeypatch.setattr(sys, "argv", ["notation.py", "--doc",
                                      docx(tmp_path / "d.docx", paragraphs),
                                      "--only", "NOT-ITALIC-01", "--emit-edits", str(out)])
    N.main()
    return yaml.safe_load(out.read_text(encoding="utf-8"))


def test_a_no_break_space_does_not_move_the_italic_somewhere_else(tmp_path, monkeypatch):
    edits = _emit(tmp_path, monkeypatch, [[("Title text", True)],
                                          [("The effect held, p\u00a0< .001.", False)]])
    assert len(edits) == 1
    assert edits[0]["find"] == "p\u00a0<" and edits[0]["format"] == {"op": "italic", "span": "p"}


def test_a_relocated_finding_carries_no_format(tmp_path, monkeypatch):
    real = N.check_italics

    def lost(path, F):
        real(path, F)
        for r in F.rows:
            r["find"] = "not in the document"
    monkeypatch.setattr(N, "check_italics", lost)
    edits = _emit(tmp_path, monkeypatch, [[("Title text", True)], [("It held, p < .001.", False)]])
    assert len(edits) == 1 and not edits[0].get("format"), edits
