"""Tests for Stage 7b — what a table's CELLS say."""
import os, sys
from xml.sax.saxutils import escape

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import exhibits as E                                                 # noqa: E402
import provenance                                                    # noqa: E402
import tablecells as T                                               # noqa: E402

from test_redline import build_docx                                  # noqa: E402


def p(text):
    return f"<w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p>"


def tbl(rows):
    out = []
    for r in rows:
        out.append("<w:tr>" + "".join(f"<w:tc>{p(c)}</w:tc>" for c in r) + "</w:tr>")
    return "<w:tbl>" + "".join(out) + "</w:tbl>"


def run(tmp_path, body, name="d.docx", method_n=None):
    doc = build_docx(tmp_path / name, body)
    ex = E.read_exhibits(doc)
    F = T.Findings(os.path.basename(doc))
    mapped = []
    for tb in ex.tables:
        T.check_totals(tb, ex.paras, F, os.path.basename(doc))
        T.check_ranges(tb, ex.paras, F)
        T.check_headers(tb, ex.paras, F)
        T.check_gaps(tb, ex.paras, F)
        T.check_sample_n(tb, ex.paras, F, method_n, 3)
        mapped.append(tb)
    T.check_placeholder(mapped, ex.paras, F)
    return F, ex, doc


def checks(F):
    return sorted(r["check"] for r in F.rows)


# ------------------------------------------------------------------- addressing a cell
def test_every_cell_knows_which_paragraph_it_is_in(tmp_path):
    """WITHOUT AN ADDRESS A CELL FINDING CANNOT SHIP."""
    doc = build_docx(tmp_path / "d.docx",
                     p("Table 1. X") + tbl([["Variable", "M"], ["QAA", "14.53"]]))
    ex = E.read_exhibits(doc)
    grid = ex.tables[0]["cell_paras"]
    assert grid == [[[1], [2]], [[3], [4]]], grid
    assert ex.paras[4] == "14.53"


def test_the_cell_map_is_refused_rather_than_returned_shifted(tmp_path):
    """A SHIFTED map puts a correction in a neighbouring cell, which is worse than having none — so it is refused
    and named."""
    body = ("<w:tbl><w:tr><w:tc>" + p("A") + "</w:tc></w:tr>"
            "<w:sdt><w:sdtContent><w:tr><w:tc>" + p("B") + "</w:tc></w:tr>"
            "</w:sdtContent></w:sdt></w:tbl>")
    ex = E.read_exhibits(build_docx(tmp_path / "d.docx", body))
    assert ex.tables[0]["cell_paras"] is None


# ---------------------------------------------------------------------- TBL-TOTAL-01
def test_a_total_that_does_not_add_is_corrected(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Sample") + tbl(
        [["Group", "n"], ["A", "40"], ["B", "30"], ["Total", "80"]]))
    assert checks(F) == ["TBL-TOTAL-01"]
    r = F.rows[0]
    assert (r["find"], r["replace"]) == ("80", "70")
    assert r["severity"] == "must"


def test_a_total_that_adds_is_not_a_finding(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Sample") + tbl(
        [["Group", "n"], ["A", "40"], ["B", "30"], ["Total", "70"]]))
    assert F.rows == []


def test_a_correctly_rounded_total_is_not_a_finding(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Shares") + tbl(
        [["Group", "%"], ["A", "33.3"], ["B", "33.3"], ["C", "33.3"],
         ["Total", "100.0"]]))
    assert F.rows == []


def test_a_total_is_not_computed_over_row_labels(tmp_path):
    """`value()` refuses anything that is not a bare number, because a rule loose enough to read `50 (after
    exclusion)` as fifty also reads `Study 1` as one."""
    F, _, _ = run(tmp_path, p("Table 1. Sample") + tbl(
        [["Group", "n"], ["A", "50 (after exclusion)"], ["B", "30"], ["Total", "80"]]))
    assert "TBL-TOTAL-01" not in checks(F)


def test_a_corrected_total_keeps_the_documents_thousands_separator(tmp_path):
    """A CORRECTION MAY NOT RESTYLE THE AUTHOR'S NUMBERS."""
    F, _, _ = run(tmp_path, p("Table 1. Sample") + tbl(
        [["Group", "n"], ["A", "1,040"], ["B", "30"], ["Total", "1,080"]]))
    assert [r["replace"] for r in F.rows] == ["1,070"]


# ---------------------------------------------------------------------- TBL-RANGE-01
def test_a_correlation_above_one_is_found_and_the_lost_point_restored(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Correlations") + tbl(
        [["Variables", "M", "SD", "1", "2", "3"],
         ["1. A", "6.11", ".81", "-", "", ""],
         ["2. B", "6.20", ".85", ".93", "-", ""],
         ["3. C", "5.30", ".99", ".42", "82", "-"]]))
    assert checks(F) == ["TBL-RANGE-01"]
    r = F.rows[0]
    assert (r["find"], r["replace"]) == ("82", ".82")
    assert r["source"] == "document"
    assert ".82" in r["derivation"]
    assert not provenance.problems(
        [dict(id="X", layer="1-tables", find=r["find"], replace=r["replace"],
              source=r["source"], source_ref=r["source_ref"],
              source_quote=r["source_quote"], derivation=r["derivation"])])


def test_a_matrix_of_ordinary_correlations_produces_nothing(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Correlations") + tbl(
        [["Variables", "M", "SD", "1", "2", "3"],
         ["1. A", "6.11", ".81", "-", "", ""],
         ["2. B", "6.20", ".85", ".93", "-", ""],
         ["3. C", "5.30", ".99", ".42", "-.71", "-"]]))
    assert F.rows == []


def test_the_M_and_SD_columns_beside_a_matrix_are_not_read_as_correlations(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Correlations") + tbl(
        [["Variables", "M", "SD", "1", "2"],
         ["1. A", "14.53", "7.53", "-", ""],
         ["2. B", "6.11", ".81", ".08", "-"]]))
    assert F.rows == []


def test_a_column_headed_with_an_integer_is_not_a_matrix_without_numbered_rows(tmp_path):
    """`Time 1 | Time 2` over unnumbered rows is a repeated-measures table, and its cells are means."""
    F, _, _ = run(tmp_path, p("Table 1. Means over time") + tbl(
        [["Group", "1", "2"], ["Control", "4.20", "5.10"], ["Treatment", "4.80", "6.30"]]))
    assert F.rows == []


def test_an_out_of_range_value_with_no_unique_repair_stays_a_comment(tmp_path):
    """A percentage printed `105` can be `10.5`, `1.05` or `.105` and all three are inside [0, 100]."""
    F, _, _ = run(tmp_path, p("Table 1. Shares") + tbl(
        [["Group", "%"], ["A", "10.5"], ["B", "22.7"], ["C", "105"]]))
    assert checks(F) == ["TBL-RANGE-01"]
    assert F.rows[0]["replace"] is None
    assert "does not determine the right value" in F.rows[0]["evidence"]


def test_more_than_one_placement_in_range_is_refused():
    assert T.decimal_point_repair("105", 0.0, 100.0, 3) is None
    assert T.decimal_point_repair("105", 0.0, 100.0, 1) is None


def test_a_placement_disagreeing_with_the_columns_precision_is_refused():
    """`82` in a correlation column has one in-range placement, `.82`."""
    assert T.decimal_point_repair("82", -1.0, 1.0, 2) == ".82"
    assert T.decimal_point_repair("82", -1.0, 1.0, 3) is None


def test_a_unique_repair_at_the_columns_precision_does_ship(tmp_path):
    """A p of `14` among `.03` and `.04` has exactly one in-range placement."""
    F, _, _ = run(tmp_path, p("Table 1. Tests") + tbl(
        [["Effect", "p"], ["A", ".03"], ["B", ".04"], ["C", "14"]]))
    assert [r["replace"] for r in F.rows] == [".14"]


def test_a_refusal_for_too_few_siblings_does_not_claim_a_repair_was_tried(tmp_path):
    """TWO DIFFERENT REFUSALS, SAID APART."""
    F, _, _ = run(tmp_path, p("Table 1. Tests") + tbl(
        [["Effect", "p"], ["A", ".03"], ["B", "-"], ["C", "14"]]))
    assert [r["replace"] for r in F.rows] == [None]
    assert "too few to establish the precision" in F.rows[0]["evidence"]


def test_a_negative_standard_deviation_is_found(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Descriptives") + tbl(
        [["Variable", "M", "SD"], ["A", "4.5", "1.02"], ["B", "5.1", "-0.8"]]))
    assert checks(F) == ["TBL-RANGE-01"]


def test_cronbachs_alpha_is_not_range_checked(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Reliabilities") + tbl(
        [["Scale", "alpha"], ["A", "-0.12"], ["B", "0.81"]]))
    assert F.rows == []


# --------------------------------------------------------------------- TBL-HEADER-01
def test_a_numeric_column_holding_only_prose_is_found(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Descriptives") + tbl(
        [["Variable", "M"], ["A", "not measured"], ["B", "unavailable"],
         ["C", "unclear"]]))
    assert checks(F) == ["TBL-HEADER-01"]


def test_one_prose_cell_under_a_numeric_header_is_not_a_finding(tmp_path):
    """A `Not reported` or two is a footnote in words, which every real table has."""
    F, _, _ = run(tmp_path, p("Table 1. Descriptives") + tbl(
        [["Variable", "M"], ["A", "4.51"], ["B", "5.02"],
         ["C", "see note b"], ["D", "unclear"]]))
    assert F.rows == []


def test_a_deliberate_blank_marker_is_not_read_as_prose(tmp_path):
    """A flood is a rule defect."""
    F, _, _ = run(tmp_path, p("Table 1. Descriptives") + tbl(
        [["Variable", "M", "SD"], ["A", "/", "/"], ["B", "/", "/"], ["C", "/", "/"]])
        + p("Note. / indicates the statistic was not computed."))
    assert F.rows == []


# ------------------------------------------------------------------------ TBL-GAP-01
def test_a_lone_hole_in_a_filled_column_is_found(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Descriptives") + tbl(
        [["Variable", "M", "SD"], ["A", "4.5", "1.0"], ["B", "5.1", ""],
         ["C", "6.2", "0.9"], ["D", "3.3", "1.1"]]))
    assert checks(F) == ["TBL-GAP-01"]


def test_two_holes_in_one_column_are_not_the_lone_hole_this_looks_for(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Descriptives") + tbl(
        [["Variable", "M", "SD"], ["A", "4.5", "1.0"], ["B", "5.1", ""],
         ["C", "6.2", ""], ["D", "3.3", "1.1"], ["E", "2.9", "0.7"]]))
    assert "TBL-GAP-01" not in checks(F)


def test_a_triangular_correlation_matrix_is_not_full_of_gaps(tmp_path):
    """THE COLUMN IS THE UNIT, NOT THE ROW."""
    F, _, _ = run(tmp_path, p("Table 1. Correlations") + tbl(
        [["Variables", "1", "2", "3", "4"],
         ["1. A", "-", "", "", ""],
         ["2. B", ".08", "-", "", ""],
         ["3. C", ".07", ".93", "-", ""],
         ["4. D", ".02", ".91", ".81", "-"]]))
    assert "TBL-GAP-01" not in checks(F)


# ------------------------------------------------------------------------- TBL-N-01
def test_a_table_N_contradicting_the_method_is_found(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Sample") + tbl(
        [["Group", "n"], ["A", "500"], ["B", "584"]])
        + p("Note. N = 1084 after exclusions."), method_n=1086)
    assert checks(F) == ["TBL-N-01"]
    assert F.rows[0]["replace"] is None


def test_a_table_N_matching_the_method_is_clean(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Sample") + tbl(
        [["Group", "n"], ["A", "500"], ["B", "586"]])
        + p("Note. N = 1086 after exclusions."), method_n=1086)
    assert F.rows == []


def test_a_method_stating_a_funnel_declines_rather_than_picking_one(tmp_path):
    """`1151 completed ... 1086 passed` is a funnel, not a contradiction."""
    paras = ["Method", "N = 1151 participants completed the study.",
             "N = 1086 of them passed the verification."]
    n, where = T.method_sample_n(paras, {"method": (1, 3)})
    assert (n, where) == (None, None)


def test_a_method_stating_one_N_is_used(tmp_path):
    paras = ["Method", "In total N = 1086 participants were analysed.",
             "Of these N = 1086 provided complete data."]
    n, _ = T.method_sample_n(paras, {"method": (1, 3)})
    assert n == 1086


# ----------------------------------------------------------------- TBL-PLACEHOLDER-01
def test_an_undefined_blank_marker_is_reported_once_for_the_document(tmp_path):
    F, _, _ = run(tmp_path,
                  p("Table 1. A") + tbl([["V", "M"], ["A", "/"], ["B", "/"]])
                  + p("Note. M indicates mean.")
                  + p("Table 2. B") + tbl([["V", "SD"], ["A", "/"], ["B", "/"]])
                  + p("Note. SD indicates standard deviation."))
    assert set(checks(F)) == {"TBL-PLACEHOLDER-01"}
    assert all("2 table(s)" in r["what"] for r in F.rows)
    assert len({r["choice"] for r in F.rows}) == 2, "one choice group per table's note"
    assert len(F.rows) == 6, [r["option"] for r in F.rows]
    assert all(r.get("replace") or r.get("block") for r in F.rows), F.rows
    # THE THREE MEANINGS, EACH AS ITS OWN CLAUSE APPENDED TO THAT TABLE'S OWN NOTE.
    first = [r for r in F.rows if "Table 1" in r["label"]]
    assert {m for m in ("not applicable", "not available", "zero")} ==         {m for m in ("not applicable", "not available", "zero")
         if any(m in r["option"] for r in first)}
    keep = [r for r in first if "not applicable" in r["option"]][0]
    assert keep["replace"].endswith("/ indicates not applicable.")
    assert keep["replace"].startswith(keep["find"].rstrip())


def test_a_table_with_no_note_at_all_gets_one_inserted(tmp_path):
    """`D52`'s three glosses need somewhere to live."""
    F, _, _ = run(tmp_path,
                  p("Table 1. A") + tbl([["V", "M"], ["A", "/"], ["B", "/"]])
                  + p("Some following prose that is not a note at all, right here."))
    assert F.rows, "a table with no note still needs the marker defined"
    assert all(r["block"]["op"] == "insert" for r in F.rows), F.rows
    assert all(r["block"]["content"][0]["text"].startswith("Note.") for r in F.rows)


def test_the_quote_for_an_added_note_does_not_end_inside_a_number(tmp_path):
    """The table's last cell is long, and its 120th character falls inside a number."""
    long = ("word " * 23) + "N = 12345 people"
    F, ex, _ = run(tmp_path, p("Table 1. A") + tbl([["V", "M", "Remark"], ["A", "/", "x"], ["B", "/", long]])
                   + p("Some following prose that is not a note at all, right here."))
    assert F.rows
    for r in F.rows:
        assert r["source_quote"] == r["find"] == r["block"]["after"]
        assert T.docxtext.quote_at(ex.paras[r["para"]], r["source_quote"]) == 0, r["source_quote"]


def test_a_blank_marker_defined_in_any_note_is_not_a_finding(tmp_path):
    F, _, _ = run(tmp_path,
                  p("Table 1. A") + tbl([["V", "M"], ["A", "/"], ["B", "/"]])
                  + p("Note. / indicates not applicable."))
    assert F.rows == []


# ------------------------------------------------------------------- coverage is real
def test_every_check_records_the_paragraphs_it_examined(tmp_path):
    """A CHECK WITH A NON-ZERO CANDIDATE COUNT THAT EXAMINED 2.7% OF THE DOCUMENT IS INVISIBLE TO `D14`."""
    F, ex, _ = run(tmp_path, p("Table 1. Descriptives") + tbl(
        [["Variable", "M", "SD"], ["A", "4.5", "1.0"], ["B", "5.1", "1.2"]]))
    seen = F.examined.union()
    assert seen, "no check recorded a paragraph, so coverage would read as zero"
    assert seen <= set(range(len(ex.paras)))
    assert F.examined.payload()["by_check"]


def test_a_candidate_whose_paragraph_is_unknown_is_counted_not_guessed():
    """Attributing it to paragraph 0 would credit coverage to a paragraph nothing read."""
    ex = T.examined.Examined()
    ex.saw("X-01", None)
    ex.saw("X-01", 4)
    assert ex.union() == {4}
    assert ex.unplaced == 1


@pytest.mark.parametrize("raw,want", [
    (".93 ***", 0.93), ("(40)", 40.0), ("1,024", 1024.0), ("-.35", -0.35),
    ("12%", 12.0), ("<.001", 0.001), ("4.51*", 4.51), ("−0.8", -0.8),
    ("Study 1", None), ("-", None), ("/", None), ("Not reported", None),
    ("50 (after exclusion)", None), ("", None),
])
def test_a_cell_is_parsed_as_the_value_a_reader_sees(raw, want):
    assert T.value(raw) == want
