import os, re, sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import coherence as C


def run(paras, fn, *args):
    F = C.Findings()
    fn(paras, F, *args)
    return F


# ------------------------------------------------------------------ p-value recomputation
def test_a_reference_to_a_RANGE_of_tables_is_not_a_caption():
    assert C.caption_number("Table", "Table 26 - 32 shows a summary of our results") is None
    assert C.caption_number("Table", "Table 4-6 give the descriptives") is None


def test_a_real_caption_with_a_dash_separator_still_works():
    assert C.caption_number("Table", "Table 4 - Descriptive statistics") == 4


def test_pvalue_rounding_is_not_a_finding():
    F = run(["F(1, 325) = .86, p = .355", "r(156) = .07, p = .378"], C.check_pvalues, .05)
    assert [r for r in F.rows] == [], [r["evidence"] for r in F.rows]
    assert F.checked["COH-PVAL-01"] == 2, "both claims must actually be checked"


def test_pvalue_real_inconsistency_is_found():
    """r(317) = .17 with p < .001."""
    F = run(["soil quality (r(317) = .17, p < .001)"], C.check_pvalues, .05)
    assert len(F.rows) == 1
    assert "does not follow" in F.rows[0]["what"]


def test_pvalue_decision_inconsistency_is_must():
    F = run(["t(30) = 1.20, p = .011"], C.check_pvalues, .05)
    assert len(F.rows) == 1
    assert F.rows[0]["severity"] == "must"
    assert "other side of alpha" in F.rows[0]["what"]


# ------------------------------------------------------------------------- df vs N
def test_df2_equal_to_group_size_is_found():
    F = run(["F(1, 282) = .61, p = .435", "Note. N = 282."], C.check_df_vs_n)
    assert len(F.rows) == 1
    assert F.rows[0]["severity"] == "must"
    assert F.rows[0]["replace"] is None, "the correct df2 depends on a design this tool " \
                                         "cannot read off an F statistic"


def test_correct_df2_is_not_flagged():
    F = run(["F(1, 280) = .61, p = .435", "Note. N = 282."], C.check_df_vs_n)
    assert F.rows == []


# ------------------------------------------------------------------------ CI level
def test_eta_squared_at_95_is_a_defect():
    paras = ["Method", "the liking effect, η2 = .28, 95% CI [.20, .36]"]
    F = C.Findings(); C.check_ci_level(paras, F)
    assert len(F.rows) == 1 and F.rows[0]["severity"] == "must"


def test_eta_squared_at_90_is_clean():
    paras = ["Method", "the liking effect, η2 = .28, 90% CI [.22, .35]"]
    F = C.Findings(); C.check_ci_level(paras, F)
    assert F.rows == []


def test_target_article_value_is_flagged_not_asserted():
    paras = ["they observed η2 = .22, 95% CI [.024, .47]", "Method"]
    F = C.Findings(); C.check_ci_level(paras, F)
    assert len(F.rows) == 1 and F.rows[0]["severity"] == "flag"

    paras2 = ["Method", "(original: η2 = .22, 95% CI [.024, .47]; replication: η2 = .28, 90% CI [.22, .35])"]
    F2 = C.Findings(); C.check_ci_level(paras2, F2)
    assert F2.rows == [], "an explicitly attributed original value is not this paper's"


def test_replication_marker_beats_position():
    paras = ["Abstract", "(replication: η2 = .28, 95% CI [.20, .36])", "Method"]
    F = C.Findings(); C.check_ci_level(paras, F)
    assert len(F.rows) == 1 and F.rows[0]["severity"] == "must"


# ----------------------------------------------------------------------- hypotheses
def test_hypothesis_referenced_but_never_stated():
    F = C.Findings()
    C.check_hypotheses(["We found support for Hypothesis 6."], F)
    assert len(F.rows) == 1 and F.rows[0]["severity"] == "must"


def test_hypothesis_stated_in_a_table_is_not_flagged():
    """A paper states H1-H8 in its Table 1, one identifier per cell."""
    F = C.Findings()
    C.check_hypotheses(["H6", "The taste rating is higher for the taller plant.",
                        "We found support for Hypothesis 6."], F)
    assert F.rows == []


# ------------------------------------------------------------------- cross-references
def test_table_run_references_every_number():
    """'Tables 12 and 13' references BOTH."""
    F = C.Findings()
    C.check_xrefs(["Table 12", "Descriptives.", "Table 13", "Inferentials.",
                   "We present these in Tables 12 and 13."], F)
    assert F.rows == [], [r["what"] for r in F.rows]


def test_a_range_inside_a_longer_list_references_every_number_in_it():
    for sentence in ("See Tables 1 to 6 and 8 for details.",
                     "See Tables 1-6, and 8 for details.",
                     "See Tables 8, 1–6 for details."):
        paras = [f"Table {n}. x" for n in range(1, 9) if n != 7] + [sentence]
        F = C.Findings()
        C.check_xrefs(paras, F)
        assert not [r for r in F.rows if "never" in r["what"].lower()], \
            (sentence, [r["what"] for r in F.rows])
    # THE CONTROL: a table outside every range is still reported.
    paras = [f"Table {n}. x" for n in range(1, 10) if n != 7] + ["See Tables 1 to 6 and 8."]
    F = C.Findings()
    C.check_xrefs(paras, F)
    assert [r for r in F.rows if "9" in r["what"]], [r["what"] for r in F.rows]


def test_reference_without_a_caption_is_found():
    F = C.Findings()
    C.check_xrefs(["Table 1", "A caption.", "As shown in Table 9, ..."], F)
    assert any("no caption" in r["what"] for r in F.rows)


def test_numbering_gap_anchors_on_real_text():
    """A synthetic anchor can never be applied as a tracked change."""
    paras = ["Table 1", "a.", "Table 2", "b.", "Table 5", "c.",
             "See Tables 1, 2 and 5."]
    F = C.Findings(); C.check_xrefs(paras, F)
    gap = [r for r in F.rows if "skips" in r["what"]]
    assert [r["para"] for r in gap] == [4, 6], "the caption and the reference to it"
    assert gap[0]["find"] in paras, "the anchor must be text that occurs in the document"


# --------------------------------------------------------------------------- abstract
def test_leading_zero_variant_is_not_a_missing_value():
    paras = ["Abstract", "the effect was η2 = 0.28", "Introduction", "Method",
             "Results", "sunlight on leaf count, η2 = .28, 90% CI [.22, .35]"]
    F = C.Findings(); C.check_abstract(paras, F)
    assert F.rows == [], [r["evidence"] for r in F.rows]


def test_abstract_only_value_is_found():
    paras = ["Abstract", "the effect was η2 = 0.44", "Introduction", "Method",
             "Results", "sunlight on leaf count, η2 = .28"]
    F = C.Findings(); C.check_abstract(paras, F)
    assert len(F.rows) == 1


# ------------------------------------------- COH-ABSTRACT-01: what it compares, and where
def test_a_unicode_minus_in_the_abstract_matches_its_own_body_occurrence():
    """Values are extracted from NORMALISED text and were searched for in RAW text."""
    paras = ["Abstract", "The effect reversed, d = −0.28.",
             "Introduction", "In the body we report d = −0.28 as well."]
    F = run(paras, C.check_abstract)
    assert F.rows == [], [r["evidence"] for r in F.rows]


def test_the_body_may_print_more_decimals_than_the_abstract():
    """An Abstract legitimately rounds."""
    paras = ["Abstract", "The correlation was r = .35.",
             "Introduction", "In the full sample, r = .354, p = .002."]
    F = run(paras, C.check_abstract)
    assert F.rows == [], [r["evidence"] for r in F.rows]


def test_an_abstract_more_precise_than_the_body_is_a_flag_not_an_accusation():
    paras = ["Abstract", "The correlation was r = .354.",
             "Introduction", "In the full sample, r = .35, p = .002."]
    F = run(paras, C.check_abstract)
    assert len(F.rows) == 1, [r["evidence"] for r in F.rows]
    assert F.rows[0]["severity"] == "flag", F.rows[0]["severity"]
    assert "precision" in F.rows[0]["evidence"], F.rows[0]["evidence"]


def test_the_abstract_fallback_checks_the_abstract_and_not_its_own_heading():
    paras = ["Abstract", "The effect was d = 0.28 in the replication.",
             "Some prose that never carries a heading."]
    F = run(paras, C.check_abstract)
    assert F.checked["COH-ABSTRACT-01"] == 1, "the abstract's own statistic was not examined"
    assert len(F.rows) == 1, [r["evidence"] for r in F.rows]


def test_a_document_with_no_abstract_heading_says_so():
    """An inline "Abstract: We examined ..." is an ordinary journal layout."""
    F = run(["Abstract: We examined soil quality, d = 0.28.", "Introduction"],
            C.check_abstract)
    assert any("abstract" in n.lower() for n in F.notes), F.notes


def test_a_structured_abstract_is_not_ended_by_its_own_Method_label():
    paras = ["Abstract", "Background", "We studied soil quality.",
             "Method", "Participants completed a survey.",
             "Results", "The effect was d = 0.28.",
             "Keywords", "soil quality, morality",
             "Introduction", "Prose.", "Method", "The body's own method section."]
    F = run(paras, C.check_abstract)
    assert len(F.rows) == 1, [(r["para"], r["evidence"]) for r in F.rows]
    # An explanation of how the abstract was read, not something left unestablished.
    assert any("structured" in n.lower() for n in F.remarks), F.remarks


# ------------------------------------------------------- df vs N: wrong REPLACEMENTS
def test_a_note_stating_several_Ns_cannot_convict_and_says_so():
    F = run(["The main analysis, F(1, 100) = 4.20, p = .043.",
             "Note. N = 40 for exclusions; N = 100 for main analyses."], C.check_df_vs_n)
    assert len(F.rows) == 1
    assert F.rows[0]["severity"] == "flag", F.rows[0]["severity"]
    assert F.rows[0]["replace"] is None
    assert "ADJUDICATE" in F.rows[0]["evidence"], F.rows[0]["evidence"]


def test_the_first_note_in_scope_decides_and_a_farther_agreeing_one_never_overrules_it():
    """CONFIRMATION SHOPPING."""
    paras = ["The sensitivity analysis, F(1, 100) = 4.20, p = .043.", "Note. N = 60."] \
        + [f"filler {k}" for k in range(5)] + ["Note. N = 100."]
    F = run(paras, C.check_df_vs_n)
    assert F.rows == [], [(r["text"], r["evidence"]) for r in F.rows]
    assert any("could not adjudicate" in n for n in F.notes), F.notes


def test_an_F_whose_first_df_is_not_one_is_still_examined():
    """`F(2, 300)` with a stated N of 300 is exactly as impossible as `F(1, 300)`."""
    F = run(["The omnibus test, F(2, 300) = 3.10, p = .046.", "Note. N = 300."],
            C.check_df_vs_n)
    assert F.checked["COH-DF-01"] == 1
    assert len(F.rows) == 1 and F.rows[0]["severity"] == "must"
    assert F.rows[0]["replace"] is None


def test_an_F_transcribed_from_another_paper_is_not_convicted():
    F = run(["The original reported a large effect (F(1, 40) = 6.10, p = .02; "
             "Miller et al., 2006).", "Note. N = 40."], C.check_df_vs_n)
    assert len(F.rows) == 1
    assert F.rows[0]["severity"] == "flag", F.rows[0]["severity"]
    assert "another work" in F.rows[0]["evidence"], F.rows[0]["evidence"]


def test_a_later_unrelated_note_does_not_govern_an_earlier_F():
    paras = (["The main analysis, F(1, 100) = 3.91, p = .051.", "Note. N = 102."]
             + [f"filler {k}" for k in range(8)] + ["Note. N = 100."])
    F = run(paras, C.check_df_vs_n)
    assert F.rows == [], [(r["text"], r["replace"]) for r in F.rows]


def test_one_F_is_reported_once_however_many_notes_follow():
    """My C2."""
    F = run(["The effect was reliable, F(1, 282) = 4.51.",
             "Note. N = 282.", "Note. N = 282."], C.check_df_vs_n)
    assert len(F.rows) == 1, [r["text"] for r in F.rows]


# ------------------------------------------------- attribution: whose statistic is it
def test_citation_after_the_value_is_still_a_citation():
    F = run(["Method",
             "The original effect was large, η2 = .10, 95% CI [.01, .20] (Smith, 2020)."],
            C.check_ci_level)
    assert len(F.rows) == 1
    assert F.rows[0]["severity"] == "flag", F.rows[0]["severity"]
    assert F.rows[0]["replace"] is None, "never propose editing a transcribed value"


def test_plural_and_numbered_method_headings_are_recognised():
    for h in ("Method", "Methods", "2. Method", "2 Method", "Materials and Methods",
              "METHODS", "Method:"):
        assert C.method_para(["Title", h, "body"]) == 1, h
    for h in ("Methodology", "Method 5", "Our method was preregistered."):
        assert C.method_para(["Title", h, "body"]) == 0, h


def test_prior_work_before_a_plural_method_heading_is_not_asserted():
    F = run(["Introduction", "The original study reported η2 = .10, 95% CI [.01, .20].",
             "Methods", "We preregistered the design."], C.check_ci_level)
    assert len(F.rows) == 1 and F.rows[0]["severity"] == "flag"
    assert F.rows[0]["replace"] is None


# ----------------------------------------------------------------------- hypotheses
def test_hypothesis_stated_with_its_description_on_one_line():
    F = run(["H1: Participants will choose the default more often.",
             "Hypothesis 1 was supported."], C.check_hypotheses)
    assert F.rows == [], [r["what"] for r in F.rows]


def test_short_form_H1_counts_as_a_reference():
    """My D3."""
    F = run(["H1", "Participants will choose the default more often.",
             "H1 was supported."], C.check_hypotheses)
    assert F.rows == [], [r["what"] for r in F.rows]


def test_H1N1_and_H2O_are_not_hypothesis_references():
    F = run(["We measured H2O uptake after the H1N1 season.",
             "H1", "Participants will choose the default."], C.check_hypotheses)
    assert not any("referred to in the body" in r["what"] for r in F.rows), \
        [r["what"] for r in F.rows]


def test_hypothesis_candidate_count_includes_stated_ids():
    """Mine."""
    F = run(["H1", "Participants will choose the default more often."],
            C.check_hypotheses)
    assert F.checked["COH-HYP-01"] >= 1
    assert len(F.rows) == 1


def test_a_range_of_hypotheses_refers_to_every_number_in_it():
    """"Hypotheses 5-8 were supported" refers to FOUR hypotheses, not one."""
    F = run(["H5", "H6", "H7", "H8", "Hypotheses 5-8 were supported."],
            C.check_hypotheses)
    assert F.rows == [], [r["what"] for r in F.rows]

    F = run(["We found support for Hypotheses 5 to 8."], C.check_hypotheses)
    assert sorted(r["what"] for r in F.rows) == sorted(
        f"Hypothesis {n} is referred to in the body but is stated nowhere"
        for n in (5, 6, 7, 8)), [r["what"] for r in F.rows]


def test_every_hypothesis_finding_anchors_on_text_that_occurs():
    paras = ["We found support for Hypotheses 6, 7 and 8.",
             "Hypothesis 2. Participants will comply with the default."]
    F = run(paras, C.check_hypotheses)
    assert F.rows
    for r in F.rows:
        assert r["find"] in paras[r["para"]], (r["check"], r["find"], paras[r["para"]])
        assert r["at"] is not None, r["what"]
        assert paras[r["para"]][r["at"]:].startswith(r["find"]), r["what"]


def test_a_statement_is_not_a_reference_to_itself():
    """"Hypothesis 2."""
    F = run(["Hypothesis 2. Participants will comply with the default."],
            C.check_hypotheses)
    assert [r["what"] for r in F.rows] == [
        "Hypothesis 2 is stated but never tested or referred to again"]


# ------------------------------------------------------------------- cross-references
def test_apa_caption_without_punctuation_is_a_caption():
    """My E."""
    for cap in ("Table 1 Descriptive statistics",
                "Table 1 – Descriptive statistics",
                "Table 1. Descriptive statistics",
                "Table 1: Descriptive statistics",
                "Table 1"):
        F = run([cap, "As shown in Table 1, the effect held."], C.check_xrefs)
        assert F.rows == [], (cap, [r["what"] for r in F.rows])


def test_a_body_sentence_opening_with_table_n_is_not_a_caption():
    F = run(["Table 1", "A caption.", "Table 9 shows the means for each condition."],
            C.check_xrefs)
    assert any("no caption" in r["what"] for r in F.rows), [r["what"] for r in F.rows]


def test_non_breaking_hyphen_range_references_every_number():
    for dash in ("‑", "–", "-", "−", "—"):
        F = run(["Table 1", "Table 2", "Table 3",
                 f"Tables 1{dash}3 show the results."], C.check_xrefs)
        assert F.rows == [], (repr(dash), [r["what"] for r in F.rows])


def test_unicode_superscript_effect_sizes_are_checked():
    for es in ("η2p", "η²p", "ηp2", "ηp²", "η2", "η²", "eta2p", "R2", "R²", "f2"):
        F = run(["Method", f"The effect, {es} = .28, 95% CI [.19, .37]."],
                C.check_ci_level)
        assert F.checked["COH-CILEVEL-01"] >= 1, es
        assert len(F.rows) == 1 and F.rows[0]["severity"] == "must", es


def test_unicode_superscript_chi_square_is_checked():
    """`χ²(1) = 10.83` produced no COH-PVAL-01 candidate at all."""
    for chi in ("χ2", "χ²", "chi2"):
        F = run([f"The test, {chi}(1) = 10.83, p = .900."], C.check_pvalues, .05)
        assert F.checked["COH-PVAL-01"] == 1, chi
        assert len(F.rows) == 1, chi


def test_unicode_minus_in_a_test_statistic_is_checked():
    for minus in ("-", "−"):
        F = run([f"The contrast, t(38) = {minus}2.50, p = .900."], C.check_pvalues, .05)
        assert F.checked["COH-PVAL-01"] == 1, repr(minus)
        assert len(F.rows) == 1, repr(minus)


def test_anchors_are_cut_from_the_raw_text_not_the_normalised_text():
    raw = "The effect, η²p = .28, 95% CI [.19, .37]."
    F = run(["Method", raw], C.check_ci_level)
    assert len(F.rows) == 1
    assert F.rows[0]["find"] in raw, F.rows[0]["find"]
    assert "²" in F.rows[0]["find"]
    assert F.rows[0]["replace"] is None


def test_impossible_correlation_is_not_silently_skipped():
    F = run(["An impossible value, r(30) = 1.00, p = .500."], C.check_pvalues, .05)
    assert F.checked["COH-PVAL-01"] == 1
    assert len(F.rows) == 1


# --------------------------------------------------------------------- scope of a check
def test_table_note_scope_stops_at_the_previous_caption():
    """My G."""
    paras = ["Method", "Results",
             "Table 1", "Effect sizes", "η2p = .28, 90% CI [.19, .37]",
             "Note. CI = 90% confidence intervals.",
             "Table 2", "Group means", "M = 4.51 (SD = 1.02)",
             "Note. CI = 95% confidence intervals."]
    F = run(paras, C.check_ci_level)
    assert F.rows == [], [(r["para"], r["what"]) for r in F.rows]


def test_a_long_table_still_reaches_its_own_caption():
    paras = (["Method", "Results", "Table 13", "Inferential statistics"]
             + [f"cell {k}" for k in range(70)]
             + ["η2p = .28, 90% CI [.19, .37]",
                "Note. CI = 95% confidence intervals."])
    F = run(paras, C.check_ci_level)
    notes = [r for r in F.rows if "table note" in r["what"]]
    assert len(notes) == 1, [r["what"] for r in F.rows]
    assert notes[0]["severity"] == "must", notes[0]
    assert notes[0]["replace"] == "CI = 90% confidence", notes[0]["replace"]


def test_table_note_over_its_own_eta_table_is_still_found():
    paras = ["Method", "Results", "Table 1", "Effect sizes",
             "η2p = .28, 90% CI [.19, .37]",
             "Note. CI = 95% confidence intervals."]
    F = run(paras, C.check_ci_level)
    notes = [r for r in F.rows if "table note" in r["what"]]
    assert len(notes) == 1 and notes[0]["severity"] == "must"


def test_a_mixed_descriptives_and_effects_table_keeps_its_correct_95_note():
    """M, SD, a mean difference with its 95% CI, and a partial eta-squared column."""
    paras = ["Method", "Results", "Table 4", "Descriptives and effects",
             "Variable   M   SD   Mean difference   95% CI   η2p",
             "Positivity   4.32   1.21   0.51   [0.11, 0.91]   .28",
             "Note. CI = 95% confidence intervals."]
    F = run(paras, C.check_ci_level)
    assert [r for r in F.rows if "table note" in r["what"]] == [], \
        [(r["severity"], r["evidence"]) for r in F.rows]


def test_a_regression_table_keeps_its_correct_95_note():
    paras = ["Method", "Results", "Table 5", "Regression",
             "Predictor   b   SE   95% CI",
             "Malfunction   0.42   0.10   [0.22, 0.62]",
             "Model   R2   .18",
             "Note. CI = 95% confidence intervals."]
    F = run(paras, C.check_ci_level)
    assert [r for r in F.rows if "table note" in r["what"]] == [], \
        [(r["severity"], r["evidence"]) for r in F.rows]


def test_a_note_over_a_table_whose_only_estimate_is_an_eta_squared_is_adjudicable():
    paras = ["Method", "Results", "Table 6", "Effect sizes",
             "Effect   η2p", "Liking   .28",
             "Note. CI = 95% confidence intervals."]
    F = run(paras, C.check_ci_level)
    notes = [r for r in F.rows if "table note" in r["what"]]
    assert len(notes) == 1, [r["what"] for r in F.rows]
    assert notes[0]["severity"] == "flag", notes[0]["severity"]
    assert "ADJUDICATE" in notes[0]["evidence"], notes[0]["evidence"]


def test_a_note_declaring_its_own_adjustment_is_not_told_to_undo_it():
    paras = ["Method", "Results", "Table 7", "Effect sizes",
             "η2p = .28, 99% CI [.05, .51]",
             "Note. CI = 99% confidence intervals, Bonferroni-corrected."]
    F = run(paras, C.check_ci_level)
    assert [r for r in F.rows if "table note" in r["what"]] == [], \
        [(r["severity"], r["evidence"]) for r in F.rows]


def test_a_table_note_whose_table_is_already_correct_is_itself_corrected():
    paras = ["Method", "Results", "Table 1", "Effect sizes",
             "η2p = .28, 90% CI [.19, .37]",
             "Note. CI = 95% confidence intervals."]
    F = run(paras, C.check_ci_level)
    notes = [r for r in F.rows if "table note" in r["what"]]
    assert len(notes) == 1, [r["what"] for r in F.rows]
    assert notes[0]["replace"] == "CI = 90% confidence", notes[0]["replace"]
    assert notes[0]["layer"] == "1-numbers-certain", notes[0]["layer"]
    assert "Recompute" not in (notes[0]["verify"] or ""), notes[0]["verify"]


def test_a_table_note_is_corrected_alongside_the_intervals_it_governs():
    paras = ["Table 5",
             "Liking predicted positivity, F(1, 33) = 9.16, η2 = .22, 95% CI [.024, .47].",
             "Note. CI = 95% confidence interval."]
    F = run(paras, C.check_ci_level)
    notes = [r for r in F.rows if "table note" in r["what"]]
    values = [r for r in F.rows if "table note" not in r["what"]]
    assert len(notes) == 1 and len(values) == 1
    assert values[0]["replace"] == "η2 = .22, 90% CI [.05, .41]", values[0]["replace"]
    assert notes[0]["replace"] == "CI = 90% confidence", notes[0]["replace"]


def test_a_note_over_an_interval_nothing_moves_stays_a_comment_and_names_the_blocker():
    """THE HALF THAT MUST NOT SHIP."""
    paras = ["Table 5",
             "As in LeBel et al. (2019), F(1, 33) = 9.16, η2 = .22, 95% CI [.024, .47].",
             "Note. CI = 95% confidence interval."]
    F = run(paras, C.check_ci_level)
    notes = [r for r in F.rows if "table note" in r["what"]]
    assert len(notes) == 1, [r["what"] for r in F.rows]
    assert notes[0]["replace"] is None, notes[0]["replace"]
    assert "paragraph 1" in notes[0]["evidence"], notes[0]["evidence"]


def test_an_effect_size_whose_own_sentence_declares_the_adjustment_is_exempt():
    F = run(["With a Bonferroni correction, η2p = .28, 99% CI [.05, .51]."],
            C.check_ci_level)
    assert F.rows == [], [(r["severity"], r["evidence"]) for r in F.rows]
    assert F.checked["COH-CILEVEL-01"] == 1, "the value must still be counted as examined"


def test_abstract_scope_failure_is_recorded_not_guessed():
    """My J."""
    paras = ["Abstract"] + [f"Abstract sentence {i}, r = .1{i}." for i in range(1, 9)] \
            + ["The body reports nothing numeric."]
    F = run(paras, C.check_abstract)
    assert F.notes, "an unresolved abstract boundary must be recorded, not guessed"
    assert any("abstract" in n.lower() for n in F.notes), F.notes


def test_abstract_scope_is_found_from_a_numbered_introduction_heading():
    paras = ["Abstract", "the effect was η2 = 0.44", "1. Introduction",
             "Method", "Results", "η2 = .28"]
    F = run(paras, C.check_abstract)
    assert not F.notes, F.notes
    assert len(F.rows) == 1


def test_an_attribution_marker_survives_a_long_clause():
    prose = "which was measured using the same validated instrument across both samples "
    F = run(["Method", "original: " + prose * 2 +
             "the effect was eta2p = .06, 95% CI [.01, .12]."], C.check_ci_level)
    assert F.rows == [], [(r["severity"], r["text"]) for r in F.rows]


def test_a_marker_does_not_leak_into_the_next_sentence():
    F = run(["Method",
             "original: the target reported eta2 = .22, 95% CI [.02, .47]. "
             "Our own replication gave eta2 = .28, 95% CI [.20, .36]."],
            C.check_ci_level)
    assert len(F.rows) == 1, [(r["severity"], r["text"]) for r in F.rows]
    assert F.rows[0]["severity"] == "must"
    assert ".28" in F.rows[0]["text"]


def test_welch_corrected_fractional_df_is_checked():
    """`P_PATTERNS` demanded integer df, so Welch tests were invisible."""
    for s in ("F(1, 42.31) = 15.20, p = .800", "t(38.4) = 6.50, p = .800"):
        F = run([f"The test, {s}."], C.check_pvalues, .05)
        assert F.checked["COH-PVAL-01"] == 1, s
        assert len(F.rows) == 1, s


def test_a_companion_document_resolves_a_reference_it_does_not_caption():
    F = run(["Figure 1", "A caption."], C.check_xrefs,
            ["As shown in Figure 1 of the supplement, the effect held."])
    assert F.rows == [], [r["what"] for r in F.rows]


def test_a_companion_reference_stays_home_when_it_captions_that_number_itself():
    F = run(["Table 6", "The main manuscript's sixth table."], C.check_xrefs,
            ["Table 6", "The supplement's own sixth table.",
             "Results are summarized in Table 5 and 6."])
    assert any("never referred to" in r["what"] for r in F.rows), \
        [r["what"] for r in F.rows]


def test_a_systemic_unreferenced_class_is_one_finding():
    """A materials supplement lays 92 figures out in order and is pointed at collectively."""
    paras = [x for n in range(1, 9) for x in (f"Figure {n}", f"caption body {n}")]
    F = run(paras, C.check_xrefs)
    unref = [r for r in F.rows if "never referred to" in r["what"]]
    assert len(unref) == 1, [r["what"] for r in unref]
    assert "8 captioned figures" in unref[0]["what"], unref[0]["what"]
    assert unref[0]["find"] in paras, "the anchor must be text that occurs in the document"


def test_a_small_number_of_unreferenced_exhibits_is_still_itemised():
    paras = ["Table 1", "a.", "Table 2", "b.", "See Table 1."]
    F = run(paras, C.check_xrefs)
    unref = [r for r in F.rows if "never referred to" in r["what"]]
    assert len(unref) == 1 and "Table 2" in unref[0]["what"], [r["what"] for r in unref]


def test_fractional_df_is_not_compared_against_N():
    F = run(["The main analysis, F(1, 100.4) = 4.20, p = .043.", "Note. N = 102."],
            C.check_df_vs_n)
    assert F.rows == [], [r["text"] for r in F.rows]


def test_a_beta_coefficient_is_not_an_eta_squared():
    """`BOUNDED_ES` matched the "eta" inside "b-eta"."""
    F = C.Findings()
    C.check_ci_level(["Method", "the coefficient, beta = .30, 95% CI [.10, .50]"], F)
    assert F.rows == [], [(r["find"], r["replace"]) for r in F.rows]


def test_the_word_details_does_not_make_a_table_note_an_eta_note():
    F = C.Findings()
    C.check_ci_level(["Method", "See Table 2 for details.",
                      "Note. CI = 95% confidence intervals. Values are means."], F)
    assert F.rows == [], [(r["find"], r["replace"]) for r in F.rows]


def test_a_real_eta_squared_is_still_caught_after_the_boundary_guard():
    F = C.Findings()
    C.check_ci_level(["Method", "the liking effect, eta2 = .28, 95% CI [.20, .36]"], F)
    assert len(F.rows) == 1 and F.rows[0]["severity"] == "must"


def test_an_adjusted_ci_level_is_read_whole_not_by_its_last_two_digits():
    F = C.Findings()
    C.check_ci_level(["Method",
                      "With the Sidak correction, r(317) = .17, 99.17% CI [.02, .31]"], F)
    assert F.rows == [], [(r["find"], r["what"]) for r in F.rows]


def test_a_correlation_at_a_plain_wrong_level_is_still_caught():
    F = C.Findings()
    C.check_ci_level(["Method", "the association, r(317) = .17, 90% CI [.02, .31]"], F)
    assert len(F.rows) == 1, [(r["find"], r["what"]) for r in F.rows]
    assert "90%" in F.rows[0]["what"], F.rows[0]["what"]


def test_an_ordinary_integer_in_the_body_does_not_excuse_a_missing_abstract_value():
    F = run(["Abstract", "The effect was d = 0.55.",
             "Introduction", "In Study 1 we measured everything twice."],
            C.check_abstract)
    assert len(F.rows) == 1, [r["evidence"] for r in F.rows]
    assert F.rows[0]["severity"] == "must", (
        "a value that appears nowhere was excused by the '1' of 'Study 1': "
        + F.rows[0]["evidence"])


def test_the_rounding_match_still_works_between_real_decimals():
    F = run(["Abstract", "The correlation was r = .35.",
             "Introduction", "In the full sample, r = .354, p = .002."], C.check_abstract)
    assert F.rows == [], [r["evidence"] for r in F.rows]


def test_a_month_pair_is_not_a_citation():
    """`CITATION` was widened to see `(F(1, 40) = 6.10; Miller et al., 2006)` — a citation inside a parenthesis,
    with no parenthesis of its own."""
    s = "Data were collected between January and March 2024, F(1, 282) = 4.51, p = .03."
    assert not C.CITATION.search(s), C.CITATION.search(s).group(0)
    F = run([s, "Note. N = 282."], C.check_df_vs_n)
    assert len(F.rows) == 1 and F.rows[0]["severity"] == "must", (
        [(r["severity"], r["evidence"]) for r in F.rows])


def test_the_citation_shapes_that_must_still_be_seen():
    for s in ("The original reported it (F(1, 40) = 6.10; Miller et al., 2006).",
              "As Miller et al. (2006) showed, the effect is large.",
              "Consistent with Cohen and Cohen (1983), the estimate is stable.",
              "The means in Table 4 (Miller et al., 2006) differ."):
        assert C.CITATION.search(s), s


def test_a_prose_sample_size_does_not_shadow_the_table_note():
    """FIRST NOTE FORWARD, YES — BUT A TABLE NOTE IS WHAT GOVERNS A TABLE."""
    paras = ["The main analysis, F(1, 282) = 4.51, p = .03.", "filler",
             "The norming sample (N = 350) is described elsewhere.", "filler",
             "Note. N = 282."]
    F = run(paras, C.check_df_vs_n)
    assert len(F.rows) == 1, (
        [(r["severity"], r["evidence"]) for r in F.rows], F.notes)
    assert F.rows[0]["severity"] == "must", F.rows[0]["evidence"]
    assert "paragraph 4" in F.rows[0]["evidence"], F.rows[0]["evidence"]


def test_an_F_cleared_by_a_prose_N_is_counted_rather_than_silent():
    F = run(["The main analysis, F(1, 282) = 4.51.", "We recruited N = 350 students."],
            C.check_df_vs_n)
    assert F.rows == []
    assert any("prose" in n.lower() for n in F.notes), F.notes


def test_a_mixed_list_and_range_of_hypotheses_expands():
    F = run(["H1", "H3", "H4", "H5", "Hypotheses 1, 3-5 were supported."],
            C.check_hypotheses)
    assert F.rows == [], [r["what"] for r in F.rows]


def test_a_structured_abstract_with_no_introduction_heading_says_so():
    paras = ["Abstract", "Background", "We studied soil quality.",
             "Method", "Participants completed a survey.",
             "Results", "The effect was d = 0.28.",
             "Method", "The body's own method section."]
    F = run(paras, C.check_abstract)
    assert any("structured" in n.lower() for n in F.notes), F.notes


# ------------------------------------------------- reviewer findings, round five
def test_a_farther_tables_note_never_outranks_the_nearer_one():
    paras = (["Method", "Participants completed the task.",
              "The first analysis showed F(1, 340) = 6.10, p = .02."]
             + ["filler"] * 4
             + ["aN = 342. bN = 350. Standard errors in parentheses."]
             + ["filler"] * 14
             + ["Note. N = 340. A DIFFERENT table, further down the document."])
    F = run(paras, C.check_df_vs_n)
    assert F.rows == [], (
        "the F was convicted on a farther table's note while its own note, five "
        "paragraphs away, states N = 342 and clears it: "
        + "; ".join(r["evidence"] for r in F.rows))


def test_a_sentence_that_merely_starts_with_the_word_notes_is_prose():
    paras = ["Method", "Participants completed the task.",
             "The analysis showed F(1, 40) = 6.10, p = .02.",
             "Notes on the methodology show N = 40 for the pilot sample."]
    F = run(paras, C.check_df_vs_n)
    assert F.rows and all("PROSE" in r["evidence"] for r in F.rows), (
        "a sentence beginning 'Notes on ...' was treated as a table note: "
        + "; ".join(r["evidence"] for r in F.rows))


def test_an_apa_specific_or_probability_note_is_a_table_note():
    assert C.NOTE_SHAPED.match("Note. N = 340.")
    assert C.NOTE_SHAPED.match("Note: N = 340.")
    assert C.NOTE_SHAPED.match("Notes. N = 340.")
    assert C.NOTE_SHAPED.match("Note— N = 143.")
    assert C.NOTE_SHAPED.match("aN = 342. bN = 350.")
    assert C.NOTE_SHAPED.match("*p < .05. N = 340.")
    assert not C.NOTE_SHAPED.match("Notes on the methodology show N = 40.")
    assert not C.NOTE_SHAPED.match("The norming sample (N = 350) is described elsewhere.")


def test_the_two_df_run_notes_never_count_the_same_statistic_twice():
    paras = ["Method", "Participants completed the task.",
             "The first analysis showed F(1, 400) = 6.10, p = .02.",
             "The norming sample (N = 350) is described elsewhere."]
    F = run(paras, C.check_df_vs_n)
    examined = F.checked["COH-DF-01"]
    accounted = sum(int(n) for note in F.notes
                    for n in re.findall(r"(?:decided|adjudicate) (\d+) of", note))
    assert accounted <= examined, (
        f"the run notes account for {accounted} statistics out of {examined} examined: "
        + " | ".join(F.notes))


def test_two_coordinated_proper_nouns_with_a_year_are_not_a_citation():
    assert not C.CITATION.search(
        "Participants were recruited in the United States and Canada, 2019 through 2020.")
    assert not C.CITATION.search("recruited via MTurk and Prolific, 2021 data collection")
    assert not C.CITATION.search("Data were collected between January and March 2024.")
    assert C.CITATION.search("as reported by Miller et al., 2006")
    assert C.CITATION.search("(F(1,40) = 6.1; Miller et al., 2006)")
    assert C.CITATION.search("Gray and Wegner (2009) argued the opposite")
    assert C.CITATION.search("shown elsewhere (Vallacher and Wegner, 1989)")


def test_an_abstract_value_the_body_prints_as_an_integer_is_not_a_must():
    paras = ["Abstract", "We found d = 4.0 overall.", "Introduction",
             "The effect was d = 4 in the full sample."]
    F = run(paras, C.check_abstract)
    assert F.rows, "the difference in printed precision must still be reported"
    assert all(r["severity"] != "must" for r in F.rows), (
        "the body prints the value; this is a precision mismatch, not a missing result: "
        + "; ".join(f"[{r['severity']}] {r['evidence']}" for r in F.rows))
    ev = " ".join(r["evidence"] for r in F.rows)
    assert "rounding to it" not in ev, (
        "the evidence promises a rounding comparison the code no longer makes: " + ev)


def test_an_abstract_value_absent_from_the_body_is_still_a_must():
    paras = ["Abstract", "We found d = 0.50 overall.", "Introduction",
             "No effect sizes are reported here."]
    F = run(paras, C.check_abstract)
    assert [r["severity"] for r in F.rows] == ["must"], [
        (r["severity"], r["evidence"]) for r in F.rows]


def test_a_lettered_range_endpoint_is_not_expanded():
    F = run(["H3", "H5a", "Hypotheses 3-5a were supported."], C.check_hypotheses)
    assert F.rows == [], [r["what"] for r in F.rows]
    F = run(["H1", "H3", "H4", "H5", "Hypotheses 1, 3-5 were supported."],
            C.check_hypotheses)
    assert F.rows == [], [r["what"] for r in F.rows]


def test_the_abstract_boundary_patterns_cannot_drift_apart():
    """ABSTRACT_END, ABSTRACT_HARD_END and ABSTRACT_LABEL are one partition written three times."""
    for word in ("introduction", "keywords", "key words", "background", "method",
                 "methods", "materials and methods"):
        assert C.ABSTRACT_END.match(word), word
        assert bool(C.ABSTRACT_HARD_END.match(word)) != bool(C.ABSTRACT_LABEL.match(word)), (
            f"{word!r} is in neither half of the partition, or in both")
    for word in ("results", "discussion", "references"):
        assert not C.ABSTRACT_END.match(word), word


def causal(paras):
    F = C.Findings("m.docx")
    C.check_causal(paras, F, True)
    return F


def test_the_results_in_a_table_is_not_a_causal_claim():
    assert causal(["We summarized the results in Table 24.",
                   "The summarized results in Table 25 show the same pattern."]).rows == []


def test_the_verb_phrase_results_in_is_still_caught():
    assert causal(["More sun results in greater soil quality."]).rows


def test_a_cited_authors_name_inside_a_reference_is_not_a_causal_claim():
    F = causal(["More sun results in greater soil quality."])
    assert F.rows[0]["severity"] == "flag", F.rows[0]


def test_a_causal_verb_in_a_cited_paper_title_is_not_the_authors_claim():
    """Trends in cognitive sciences"."""
    F = causal(["More sun results in greater soil quality.",
                "References",
                "Loughnan, S. (2010). Objectification leads to depersonalization.",
                "Waytz, A. (2010). Causes and consequences of mind perception."])
    assert len(F.rows) == 1, [r["para"] for r in F.rows]
    assert F.rows[0]["para"] == 0, F.rows[0]
    assert any("reference" in n.lower() for n in F.remarks), F.remarks
    assert not any("stopped at" in n for n in F.notes), "leaving out titles is no gap"


def test_the_ci_level_finding_now_carries_the_recomputed_interval():
    """."""
    F = run(["participants reported a greater height for the taller plant "
             "(M = 5.32, SD = .81) than the shorter plant (M = 3.22, SD = .87), "
             "F(1, 33) = 9.16, p < .01, \u03b72 = .22, 95%CI = [.024, .47]."],
            C.check_ci_level)
    rows = [r for r in F.rows if r["check"] == "COH-CILEVEL-01"]
    assert len(rows) == 1, [r["evidence"] for r in rows]
    r = rows[0]
    assert r["replace"] == "\u03b72 = .22, 90%CI = [.05, .41]", r["replace"]
    assert r["source"] == "document" and r["source_quote"] == "F(1, 33) = 9.16"
    assert r["source_ref"].endswith(":para 0"), r["source_ref"]
    assert r["layer"] == "1-numbers-certain"


def test_the_level_and_both_bounds_move_together_or_not_at_all():
    """RELABELLING IS NOT RECOMPUTING, and half-recomputing is worse than either."""
    F = run(["F(1, 59) = 12.56, p < .01, \u03b72 = .18, 95% CI [ .034 , .36 ]"],
            C.check_ci_level)
    rep = [r for r in F.rows if r["check"] == "COH-CILEVEL-01"][0]["replace"]
    assert "90%" in rep and "95%" not in rep, rep
    assert ".05" in rep and ".034" not in rep, rep
    assert ".32" in rep and ".36" not in rep, rep


def test_an_F_that_does_not_imply_the_printed_effect_size_proposes_nothing():
    """THE DETERMINACY PROOF."""
    F = run(["F(1,33) = 54.89,p < .001, \u03b72 = .63, 95%CI = [.38, .78]."],
            C.check_ci_level)
    rows = [r for r in F.rows if r["check"] == "COH-CILEVEL-01"]
    assert len(rows) == 1 and rows[0]["replace"] is None
    assert "0.6245" in rows[0]["evidence"], rows[0]["evidence"]


def test_a_value_repeated_without_its_F_is_corrected_from_the_paragraph_that_has_one():
    """A supplementary states a result once with its F and repeats it in a summary."""
    F = run(["F(1, 59) = 12.56, p < .01, \u03b72 = .18, 95% CI [.034, .36]",
             "Summary of effects.",
             "For intention, \u03b72 = .18, 95% CI [.034, .36] was observed."],
            C.check_ci_level)
    rows = [r for r in F.rows if r["check"] == "COH-CILEVEL-01" and r["para"] == 2]
    assert len(rows) == 1 and rows[0]["replace"] is not None, rows
    assert rows[0]["source_ref"].endswith(":para 0"), rows[0]["source_ref"]


def test_a_sentence_that_cites_another_work_is_never_rewritten():
    F = run(["Miller et al. (2006) found F(1, 33) = 9.16, \u03b72 = .22, 95%CI = [.024, .47]."],
            C.check_ci_level)
    rows = [r for r in F.rows if r["check"] == "COH-CILEVEL-01"]
    assert len(rows) == 1 and rows[0]["replace"] is None
    assert rows[0]["severity"] == "flag"
    assert "[.05, .41]" in rows[0]["evidence"], rows[0]["evidence"]


def test_a_comment_only_ci_finding_says_why_it_could_not_be_computed():
    """"No correction" must never read like "no problem"."""
    F = run(["The liking effect was substantial, \u03b72 = .22, 95%CI = [.024, .47]."],
            C.check_ci_level)
    rows = [r for r in F.rows if r["check"] == "COH-CILEVEL-01"]
    assert len(rows) == 1 and rows[0]["replace"] is None
    assert "no F statistic accompanies this effect size" in rows[0]["evidence"]


def test_a_correct_ninety_percent_interval_is_left_alone():
    F = run(["F(1, 33) = 9.16, p < .01, \u03b72 = .22, 90%CI = [.05, .41]."],
            C.check_ci_level)
    assert [r for r in F.rows if r["check"] == "COH-CILEVEL-01"] == []
    assert F.checked["COH-CILEVEL-01"] == 1, "it must still count as examined"


def test_a_recomputed_interval_can_actually_pass_the_provenance_gate():
    """REGRESSION (Fable 5, finding 7)."""
    import sys, os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
    import provenance
    F = run(["A one-way ANOVA showed an effect, F(1, 33) = 9.16, p < .01, "
             "\u03b72 = .22, 95%CI = [.024, .47]."], C.check_ci_level)
    rows = [r for r in F.rows if r["replace"] is not None]
    assert rows, "the correction did not survive at all"
    edits = [provenance.carry({"id": "E1", "tier": 1, "find": r["find"],
                               "replace": r["replace"]}, r) for r in rows]
    assert provenance.problems(edits) == [], provenance.problems(edits)
    assert "noncentral F" in edits[0]["derivation"]
    assert "[.05, .41]" in edits[0]["derivation"], "the derivation must NAME the values"


def test_every_F_in_the_sentence_must_agree_before_an_interval_is_rewritten():
    F = run(["The interaction, F(1, 33) = 54.89, and the main effect, F(3, 100) = 55.30, "
             "\u03b72p = .62, 95% CI [.44, .72], were both examined."], C.check_ci_level)
    rows = [r for r in F.rows if r["check"] == "COH-CILEVEL-01"]
    assert len(rows) == 2, rows
    assert len({r["choice"] for r in rows}) == 1, rows
    assert len({r["replace"] for r in rows}) == 2, [r["replace"] for r in rows]
    assert {r["source_quote"] for r in rows} == {"F(1, 33) = 54.89", "F(3, 100) = 55.30"}, \
        [r["source_quote"] for r in rows]
    assert all("F(1, 33) = 54.89" in r["evidence"] or "F(3, 100) = 55.30" in r["evidence"]
               for r in rows), [r["evidence"] for r in rows]


def test_a_correlation_the_sentence_credits_to_another_work_is_not_convicted():
    F = run(["In the original study, Smith and Jones (2020) reported "
             "r(317) = .45, 99% CI [.35, .55]."], C.check_ci_level)
    rows = [r for r in F.rows if r["check"] == "COH-CILEVEL-01"]
    assert len(rows) == 1, rows
    assert rows[0]["severity"] == "flag" and rows[0]["replace"] is None
    assert "cites another work" in rows[0]["what"]


def test_the_replacement_keeps_the_authors_typography():
    """REGRESSION (Fable 5, finding 8)."""
    raw = "A result: F(1, 33) = 9.16, \u03b72 = .22, 95\u00a0% CI [.024, .47]."
    F = run([raw], C.check_ci_level)
    rep = [r for r in F.rows if r["replace"] is not None][0]["replace"]
    assert "\u00a0" in rep, f"the no-break space was normalised away: {rep!r}"


def test_a_p_below_point_zero_zero_one_ships_apa_7s_one_inequality():
    assert C._true_threshold("=", 1.4106e-05, 2.1058e-05, ".01") == "p < .001"
    for op, lo, hi, printed in (("<", 0.0017035, 0.0031195, ".001"),
                                ("=", 0.023783, 0.037663, ".05"),
                                ("=", 0.16769, 0.18705, ".02"),
                                ("<", 0.05195, 0.05224, ".05")):
        assert C._true_threshold(op, lo, hi, printed) is None, (op, printed)


def test_the_corrected_threshold_actually_reaches_the_finding():
    F = run(["Positivity differed by condition, F(1, 317) = 124.20, p = .01."],
            C.check_pvalues, .05)
    rows = [r for r in F.rows if r["check"] == "COH-PVAL-01"]
    assert len(rows) == 1, [r["evidence"] for r in rows]
    assert rows[0]["replace"] == "p < .001", rows[0]["replace"]
    assert rows[0]["source"] == "document" and rows[0]["source_quote"], rows[0]


def test_the_one_inequality_is_never_proposed_where_it_is_already_printed():
    assert C._true_threshold("<", 1e-06, 2e-06, ".001") is None
    assert C._true_threshold(">", 1e-06, 2e-06, ".001") == "p < .001"


def test_an_uncited_exhibit_ships_both_repairs_and_asks_which():
    """`D52-offer-every-option`."""
    body = ("We ran the omnibus test on every dependent measure and found the pattern "
            "the introduction predicted, which is summarised below in full detail.")
    paras = [body, "Table 4", "Descriptives by condition", "Some later prose entirely."]
    F = C.Findings(); C.check_xrefs(paras, F)
    got = [r for r in F.rows if "never referred to" in r["what"]]
    assert len(got) == 2, [r.get("option") for r in got]
    assert len({r["choice"] for r in got}) == 1, got
    keep = [r for r in got if r.get("replace")]
    cut = [r for r in got if r.get("block")]
    assert len(keep) == 1 and len(cut) == 1, got
    assert "(see Table 4)" in keep[0]["replace"], keep[0]["replace"]
    assert cut[0]["block"]["op"] == "delete"
    assert all(r["option"] for r in got)
    assert keep[0]["para"] == 0 and keep[0]["find"] in paras[0], keep[0]
    assert cut[0]["para"] == 1 and cut[0]["find"] in paras[1], cut[0]
    assert keep[0]["source_ref"].endswith("para 0"), keep[0]["source_ref"]


def test_an_uncited_exhibit_with_nowhere_to_put_a_reference_ships_only_the_removal():
    """A choice of one is not a choice."""
    paras = ["Table 1", "a.", "Table 2", "b.", "See Table 1."]
    F = C.Findings(); C.check_xrefs(paras, F)
    got = [r for r in F.rows if "never referred to" in r["what"]]
    assert len(got) == 1 and got[0].get("block"), got
    assert got[0].get("choice") is None, "a lone repair is not a choice group"
    assert "Only the removal is offered" in got[0]["verify"], got[0]["verify"]


def test_a_numbering_gap_is_renumbered_and_every_cross_reference_moves_with_it():
    """`D52`."""
    paras = ["Table 1", "a.", "Table 2", "b.", "Table 5", "c.",
             "See Tables 1, 2 and 5."]
    F = C.Findings(); C.check_xrefs(paras, F)
    gap = [r for r in F.rows if "skips" in r["what"]]
    assert [(r["para"], r["find"], r["replace"]) for r in gap] == [
        (4, "Table 5", "Table 3"),
        (6, "Tables 1, 2 and 5", "Tables 1, 2 and 3")], "the reference moves with the caption"
    assert not any(r["all"] for r in gap), "a substring edit reaches Table 50 too"
    assert "2 missing number" in gap[0]["evidence"] or "moves down 2" in gap[0]["evidence"]


def test_a_systemic_unreferenced_class_gets_the_collective_sentence_written():
    paras = [x for n in range(1, 9) for x in (f"Figure {n}", f"caption body {n}")]
    F = C.Findings(); C.check_xrefs(paras, F)
    unref = [r for r in F.rows if "never referred to" in r["what"]]
    assert len(unref) == 1, [r["what"] for r in unref]
    spec = unref[0]["block"]
    assert spec["op"] == "insert", unref[0]
    text = spec["content"][0]["text"]
    assert "Figures 1 to 8" in text and "collectively" in text, text
    # AND THE UNWRITABLE HALF IS NAMED rather than silently not offered.
    assert "not offered as a second tracked change" in unref[0]["verify"]


def test_an_F_too_coarse_to_determine_the_bounds_ships_no_interval_at_all():
    F = run(["The effect was F(1, 8) = 5, \u03b72p = .38, 95% CI [.0000, .6500] overall."],
            C.check_ci_level)
    rows = [r for r in F.rows if r["check"] == "COH-CILEVEL-01"]
    assert len(rows) == 1, [r.get("option") for r in rows]
    assert rows[0]["replace"] is None, rows[0]
    assert rows[0].get("choice") is None, "one F is not a choice"
    assert "does not determine" in rows[0]["evidence"], rows[0]["evidence"]


@pytest.mark.parametrize("text, stated", [
    ("We predicted that people who drink coffee solve more puzzles than people who drink water (H1).", True),
    ("First, we hypothesized that regret is higher for action than for inaction (Hypothesis 1).", True),
    ("Therefore, we expected higher ratings in the default condition (H1), and lower ones elsewhere.", True),
    ("As predicted, we found higher ratings in the default condition (H1).", False),       # a result
    ("The ratings were higher in the default condition (H1).", False),
    ("We found support for what we expected (H1).", False),
])
def test_a_hypothesis_stated_in_a_sentence_is_stated(text, stated):
    F = run([text, "H1 was supported."], C.check_hypotheses)
    assert (not any("stated nowhere" in r["what"] for r in F.rows)) == stated


@pytest.mark.parametrize("head, said, stated", [("Hypothesis", "People choose the target more often when it has a lure.", True), ("Study", "People choose the target more often when it has a lure.", False), ("Hypothesis", "supported", False)])
def test_a_table_of_numbered_hypotheses_states_them(head, said, stated):
    paras = [head, "Description", "1", said, "Bank [H1]"]
    F = C.Findings()
    C.check_hypotheses(paras, F, None, [{"rows": [[head, "Description"], ["1", said]], "cell_paras": [[[0], [1]], [[2], [3]]]}])
    assert (not any("stated nowhere" in r["what"] for r in F.rows)) == stated


# ------------------------------------------------- p values: every number read whole
def sev(F):
    return [r["severity"] for r in F.rows]


@pytest.mark.parametrize("text", [
    "t(38) = 4.00, p = 2.9e-4", "t(38) = 4.00, p = 2.8 \u00d7 10\u207b\u2074",
    "t(38) = 4.00, p = 2.8 x 10^-4", "\u03c7\u00b2(1, N = 200) = 10.83, p = .001",
    "\u03c72(1, n = 1,200) = 10.83, p < .01", "chi-square(1) = 10.83, p = .001",
    "t(38) = 2.50, p <= .05", "t(38) = 2.50, p \u2264 .05", "t(38) = 1.20, p \u2265 .05",
    "t[38] = 2.50, p = .017", "F(1, 38) = 6.19, \u03b72p = .14, p = .017",
    "F(1, 1,024) = 1,234.5, p < .001", "F(1, 38) < 1, p = .45",
    "t(38) = 2.50, p = .017\u00b2", "t(38) = 2.50, p-value = .017"])
def test_a_correct_p_in_any_apa_form_is_checked_and_silent(text):
    F = run([text], C.check_pvalues, .05)
    assert F.checked["COH-PVAL-01"] == 1 and F.rows == [] and F.notes == [], (
        [r["evidence"] for r in F.rows], F.notes)


@pytest.mark.parametrize("text", [
    "t(38) = 1.00, p = 2.9e-4", "\u03c7\u00b2(1, N = 200) = 10.83, p = .20",
    "t(38) = 1.00, p <= .05", "t(38) = 2.50, p \u2265 .05", "t[38] = 2.50, p = .217",
    "F(1, 38) = 6.19, \u03b72p = .14, p = .117", "F(1, 38) < 1, p = .02"])
def test_a_wrong_p_in_the_same_forms_is_a_must(text):
    assert sev(run([text], C.check_pvalues, .05)) == ["must"]


@pytest.mark.parametrize("text", [
    "t(38) = 2.50, p = 0,017", "t(38) = 2,500, p = .017", "z = 2.50, p = .012",
    "r = .35, p = .01", "F(1, 38) = 4.5 (MSE = 3.2), p = .04", "U = 310, p = .02",
    "ts(38) > 2.5, ps < .02"])
def test_a_statistic_that_cannot_be_read_is_counted_and_never_convicted(text):
    F = run([text], C.check_pvalues, .05)
    assert F.rows == [], [r["evidence"] for r in F.rows]
    assert len(F.notes) == 1 and "did not check 1 p value" in F.notes[0], F.notes


def test_a_p_that_belongs_to_no_statistic_is_not_a_limit():
    assert run(["Results with p < .05 are called significant."], C.check_pvalues, .05).notes == []


def test_the_corrected_threshold_replaces_the_p_and_keeps_the_statistic():
    para = "Positivity differed, F(1, 317) = 124.20, p = .01."
    r = run([para], C.check_pvalues, .05).rows[0]
    assert para[r["at"]:].startswith(r["find"])
    after = para[:r["at"]] + r["replace"] + para[r["at"] + len(r["find"]):]
    assert after == "Positivity differed, F(1, 317) = 124.20, p < .001."


def test_only_a_claim_about_alpha_can_make_a_decision_error():
    assert sev(run(["t(38) = 3.00, p > .01"], C.check_pvalues, .05)) == ["should"]
    assert sev(run(["t(38) = 3.00, p > .05"], C.check_pvalues, .05)) == ["must"]
    # Between two declared levels, which one this test used is not known.
    assert sev(run(["t(38) = 2.50, p = .005"], C.check_pvalues, (.01, .05))) == ["should"]


def test_half_the_two_tailed_p_is_reported_but_not_as_a_wrong_conclusion():
    F = run(["t(38) = 1.80, p = .040"], C.check_pvalues, .05)
    assert sev(F) == ["should"] and "ONE-TAILED" in F.rows[0]["evidence"]
    assert sev(run(["In a two-tailed test, t(38) = 1.80, p = .040"],
                   C.check_pvalues, .05)) == ["must"]
    F = run(["In a 1-tailed test, t(38) = 1.80, p = .040"], C.check_pvalues, .05)
    assert F.rows == [] and "SKIPPED" in F.notes[0]


@pytest.mark.parametrize("text, want", [
    ("We set alpha at .01.", (.01,)), ("Cronbach's \u03b1 = .08", (.05,)),
    ("The scale was reliable, \u03b1 = .85.", (.05,)),
    ("\u03b1 = .05 for tests and \u03b1 = .01 for the rest", (.01, .05)),
    ("Some propose \u03b1 = .005 (Smith et al., 2018).", (.05,)),
    ("The Bonferroni corrected alpha = .01.", (.05,))])
def test_the_papers_own_alpha_is_read(text, want):
    assert C.stated_alphas([text]) == want


# ------------------------------------------------------------ interval levels as numbers
def test_a_level_is_compared_as_a_number():
    for level in ("90", "90.0", "90.00"):
        assert run(["Method", f"eta2 = .28, {level}% CI [.20, .36]"], C.check_ci_level).rows == []
    assert run(["Method", "r(100) = .28, 95.0% CI [.09, .45]"], C.check_ci_level).rows == []
    assert sev(run(["Method", "eta2 = .28, 95.0% CI [.20, .36]"], C.check_ci_level)) == ["must"]


def test_the_ninety_percent_rule_is_not_applied_at_another_alpha():
    F = run(["Method", "We used \u03b1 = .01.", "eta2 = .28, 98% CI [.20, .36]"], C.check_ci_level)
    assert F.rows == [] and "alpha = .01" in F.notes[0], F.notes
    F = run(["Method", "We used \u03b1 = .05.", "eta2 = .28, 98% CI [.20, .36]"], C.check_ci_level)
    assert sev(F) == ["must"]


def test_an_interval_in_a_form_the_check_does_not_read_is_counted():
    F = run(["Method", "eta2 = .28 [.20, .36] and eta2 = .30, 95% confidence interval [.2, .4]"],
            C.check_ci_level)
    assert F.rows == [] and "did not check 2 interval" in F.notes[0], F.notes


def test_a_partial_correlation_gets_its_own_interval_from_its_df():
    """With k covariates df = n - 2 - k and the standard error is 1 / sqrt(n - k - 3)."""
    import math
    n, k, r = 100, 3, .3
    lo, hi = C.effectsize_ci.r_ci(r, (n - 2 - k) + 2)
    se = 1 / math.sqrt(n - k - 3)
    assert lo == pytest.approx(math.tanh(math.atanh(r) - 1.959964 * se), abs=1e-6)
    assert hi == pytest.approx(math.tanh(math.atanh(r) + 1.959964 * se), abs=1e-6)


def test_no_fisher_interval_is_written_for_a_rank_correlation():
    text = "r(998) = .3000, 90% CI [.25, .35]"
    assert run(["Method", text], C.check_ci_level).rows[0]["replace"]
    assert run(["Method", "Spearman " + text], C.check_ci_level).rows[0]["replace"] is None


# ---------------------------------------------------------------- df against N
def test_a_paragraph_opening_with_N_in_a_sentence_is_not_a_table_note():
    F = run(["F(1, 240) = 4.5", "N = 240 participants were recruited for a different study."],
            C.check_df_vs_n)
    assert sev(F) == ["flag"] and "PROSE" in F.rows[0]["evidence"]
    assert sev(run(["F(1, 240) = 4.5", "N = 240."], C.check_df_vs_n)) == ["must"]


@pytest.mark.parametrize("f, n", [("F(1, 1024)", "1,024"), ("F(1, 1,024)", "1,024"),
                                  ("F(1, 240.0)", "240"), ("F[1, 240]", "240")])
def test_grouped_and_decimal_whole_numbers_are_compared(f, n):
    assert sev(run([f"{f} = 4.5", f"Note. N = {n}."], C.check_df_vs_n)) == ["must"]


def test_a_design_without_the_bound_gets_a_flag():
    base = ["F(1, 240) = 4.5", "Note. N = 240."]
    F = run(["We fitted a multilevel model."] + base, C.check_df_vs_n)
    assert sev(F) == ["flag"] and "not bounded by N" in F.rows[0]["evidence"]


def test_another_stated_sample_that_fits_the_F_makes_it_a_flag():
    F = run(["Study 1 (N = 242) was larger.", "F(1, 240) = 4.5", "Note. N = 240."],
            C.check_df_vs_n)
    assert sev(F) == ["flag"] and "N = 242" in F.rows[0]["evidence"]


def test_a_df_above_the_independent_groups_bound():
    assert sev(run(["F(3, 238) = 4.5", "Note. N = 240."], C.check_df_vs_n)) == ["flag"]
    assert run(["F(3, 236) = 4.5", "Note. N = 240."], C.check_df_vs_n).rows == []
    # A paired contrast on 240 people prints exactly this, so it is counted, not flagged.
    F = run(["F(1, 239) = 4.5", "Note. N = 240."], C.check_df_vs_n)
    assert F.rows == [] and "within-participants" in F.notes[0], F.notes


# ------------------------------------------------------------------- hypotheses
def test_a_receptor_is_not_a_hypothesis():
    F = run(["The H1 receptor and H2 blockers were given.", "H1, H2 and H3 receptors differ."],
            C.check_hypotheses)
    assert F.rows == [], [r["what"] for r in F.rows]
    assert any("could not tell" in n for n in F.notes), F.notes


def test_a_bare_label_is_convicted_only_where_it_names_a_hypothesis():
    for text in ("The data supported H6.", "Higher ratings (H6) were found."):
        assert sev(run([text], C.check_hypotheses)) == ["must"], text
    assert "must" in sev(run(["H1: People comply.", "H1 and H6 were tested."], C.check_hypotheses))
    F = run(["H6 was entered first."], C.check_hypotheses)
    assert F.rows == [] and "could not tell" in F.notes[0]


def test_hypothesis_lists_stop_at_the_next_clause_and_ranges_are_capped():
    F = run(["Hypothesis 1. People comply.", "For Hypothesis 1, 20 participants were added."],
            C.check_hypotheses)
    assert F.rows == [], [r["what"] for r in F.rows]
    F = run(["Hypotheses 1-20000 were supported."], C.check_hypotheses)
    assert len(F.rows) == 0 and any("did not expand" in n for n in F.notes)


# ------------------------------------------------------------------ cross-references
def musts(paras, context=None, parts=None):
    F = C.Findings()
    C.check_xrefs(paras, F, context, parts)
    return [r["what"].split(" is ")[0] for r in F.rows if r["severity"] == "must"], F


@pytest.mark.parametrize("text", ["Table 1, 2020 participants took part.",
                                  "As Table 1, 15 participants left.",
                                  "In Table 1, 15% agreed.", "In Table 1, 1,024 people agreed.",
                                  "See Table 1 and 15 participants.", "See Table 1.2."])
def test_a_number_after_a_reference_is_not_always_an_exhibit(text):
    assert musts(["Table 1. A", text])[0] == [], text


@pytest.mark.parametrize("text, want", [
    ("See Tables 1, 2, 9.", ["Table 2", "Table 9"]), ("Tables 1 and 9 show it.", ["Table 9"]),
    ("(Table 1, 9)", ["Table 9"]), ("Tables 1-3 show it.", ["Table 2", "Table 3"])])
def test_a_real_list_still_convicts(text, want):
    got, F = musts(["Table 1. A", text])
    assert got == want
    assert all(r["find"] in text for r in F.rows if r["severity"] == "must")


def test_a_wide_range_is_not_expanded():
    got, F = musts(["Table 1. A", "See Tables 1-20000."])
    assert got == [] and any("did not expand" in n for n in F.notes)


def test_lettered_exhibits_are_seen():
    assert musts(["Table S1. A", "See Table S1 and Table S9."])[0] == ["Table S9"]
    got, F = musts(["Table 1. A", "See Table 1 and Table S2."])
    assert got == [] and any("Table S2" in n for n in F.notes), "the supplement was not supplied"
    got, F = musts(["Table 1. A", "See Table 1 and Table S2."], ["Table S1. X", "Table S2. Y"])
    assert got == [] and not F.notes
    F = musts(["Table S1. A", "Table S2. B", "See Table S1."])[1]
    assert any("Table S2 has a caption but is never" in r["what"] for r in F.rows)
    F = musts(["Figure S1. A", "Figure S2. B", "Figure S3. C", "See Figures S1-3."])[1]
    assert F.rows == []


def test_a_supplements_exhibit_is_not_this_papers():
    for text in ("See Supplementary Table 7.", "See Table 7 in the supplement."):
        got, F = musts(["Table 1. A", "See Table 1.", text])
        assert got == [] and F.notes, text
    assert musts(["Table 1. A", "See Tables 1, 3 and 4 of the original article."])[0] == []


def test_a_running_header_is_not_a_caption():
    paras = ["Table 1. A", "See Table 1.", "Table 7"]
    parts = ["word/document.xml"] * 2 + ["word/header1.xml"]
    assert musts(paras, None, parts)[1].rows == []


def test_renumbering_changes_only_the_numbers_that_name_the_exhibit():
    paras = ["Table 1. A", "Table 3. B", "Table 4. C", "See Tables 1, 3 and 4, and Table 3.",
             "Unlike Table 3 of the original article, Table 30 is not ours."]
    F = musts(paras)[1]
    gap = [r for r in F.rows if "skips" in r["what"]]
    assert not any(r["all"] for r in gap)
    assert any("left 1 reference" in n for n in F.notes), F.notes
    out = list(paras)
    for r in sorted(gap, key=lambda r: -r["at"]):
        t = out[r["para"]]
        assert t[r["at"]:].startswith(r["find"])
        out[r["para"]] = t[:r["at"]] + r["replace"] + t[r["at"] + len(r["find"]):]
    assert out == ["Table 1. A", "Table 2. B", "Table 3. C", "See Tables 1, 2 and 3, and Table 2.",
                   paras[4]]


def test_a_gap_beside_a_repeated_number_is_not_closed():
    F = musts(["Table 1. A", "Table 1. B", "Table 3. C", "See Tables 1 and 3."])[1]
    gap = [r for r in F.rows if "skips" in r["what"]]
    assert len(gap) == 1 and gap[0]["replace"] is None and "more than once" in gap[0]["evidence"]


def test_deleting_an_uncited_caption_names_the_right_match():
    paras = ["Table 12. X", "Table 1", "y", "See Table 12."]
    cut = [r for r in musts(paras)[1].rows if r["block"]]
    assert [r["text"] for r in cut] == ["Table 1"]
    at = C.docxtext.resolve(paras, cut[0]["block"]["anchor"], cut[0]["block"]["occurrence"])
    assert at == (1, 0), "`Table 1` also stands inside `Table 12`"


# ------------------------------------------------------------------------ abstract
def test_an_abstract_value_is_cleared_only_by_the_same_statistic():
    def got(body, abstract="We found r = .35."):
        return sev(run(["Abstract", abstract, "Introduction"] + body, C.check_abstract))
    assert got(["The test gave p = .35."]) == ["flag"]
    assert got(["Nothing here.", "References", "Smith, J. (2001). Title .35."]) == ["must"]
    for body in ("r(38) = .35", "a correlation of .35", ".35", "rs = .35"):
        assert got([body]) == [], body
    assert got(["d = 0.80"], "The effect was d = 0.80.") == []
    assert got(["\u03b72p = .14"], "The effect was \u03b72 = .14.") == []
    assert got(["F(1, 38) = 1,234.5"], "We found F(1, 38.0) = 1,234.5.") == []


def test_the_abstract_numbers_that_are_not_compared_are_counted():
    F = run(["Abstract", "We found r = .35, p = .02, N = 80.", "Introduction", "r = .35"],
            C.check_abstract)
    assert F.rows == [] and "2 other number" in F.notes[0], F.notes


def test_every_change_this_checker_writes_passes_the_provenance_gate(tmp_path, monkeypatch):
    import yaml
    from test_exhibits import build_docx, p, tbl
    body = (p("Table 1. A") + p("Table 3. B") + p("See Tables 1 and 3 for the scale means of "
            "every group in the study.") + p("It differed, F(1, 317) = 124.20, p = .01.")
            + "".join(p(f"Figure {n}") + p(f"caption body {n}") for n in range(1, 9))
            + p("Table 4. C") + p("Method") + p("Then F(1, 317) = 124.20, eta2p = .28, "
                                                "95% CI [.20, .36]."))
    out = tmp_path / "e.yaml"
    monkeypatch.setattr(sys, "argv", ["coherence.py", "--doc", str(build_docx(
        tmp_path / "d.docx", body)), "--emit-edits", str(out)])
    C.main()
    edits = yaml.safe_load(out.read_text(encoding="utf-8"))
    changed = [e for e in edits if e.get("replace") is not None or e.get("block")]
    assert {e["id"][:-4] for e in changed} == {"COH-PVAL-01", "COH-XREF-01", "COH-CILEVEL-01"}
    assert C.provenance.problems(edits) == []
