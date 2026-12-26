import os, sys
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import exhibits as E

from test_redline import build_docx


def p(text):
    return f"<w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p>"


def tbl(rows):
    out = []
    for r in rows:
        cells = "".join(f"<w:tc>{p(c)}</w:tc>" for c in r)
        out.append(f"<w:tr>{cells}</w:tr>")
    return "<w:tbl>" + "".join(out) + "</w:tbl>"


def run(tmp_path, body, name="d.docx"):
    doc = build_docx(tmp_path / name, body)
    F = E.Findings()
    ex = E.read_exhibits(doc)
    E.check_exhibits(ex, F)
    return F, ex, doc


# ------------------------------------------------------------- a caption with no table
def test_a_caption_with_no_table_under_it_is_found(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Descriptive statistics") + p("The means were high."))
    assert [r["check"] for r in F.rows] == ["EXHIBIT-BODY-01"]
    assert F.rows[0]["severity"] == "must"


def test_a_caption_with_a_table_under_it_is_clean(tmp_path):
    F, ex, _ = run(tmp_path, p("Table 1. Descriptive statistics")
                   + tbl([["Scale", "M"], ["QAA", "14.54"]]))
    assert F.rows == []
    assert ex.tables[0]["number"] == 1


def test_a_cross_reference_is_not_mistaken_for_a_caption(tmp_path):
    """"as shown in Table 1" must not demand a table under that sentence."""
    F, _, _ = run(tmp_path, p("The means were high, as shown in Table 1."))
    assert F.rows == []


def test_a_caption_printed_below_its_table_is_accepted(tmp_path):
    F, _, _ = run(tmp_path, tbl([["Scale", "M"], ["QAA", "14.54"]])
                  + p("Table 1. Descriptive statistics"))
    assert F.rows == []


# ------------------------------------------------------------------------ empty tables
def test_a_table_with_a_header_and_no_data_is_a_must(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Descriptives") + tbl([["Scale", "M", "SD"]]))
    assert [r["check"] for r in F.rows] == ["EXHIBIT-EMPTY-01"]
    assert F.rows[0]["severity"] == "must"


def test_a_table_whose_cells_are_all_blank_is_a_must(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Descriptives") + tbl([["", ""], ["", ""]]))
    assert [r["check"] for r in F.rows] == ["EXHIBIT-EMPTY-01"]


def test_a_one_row_layout_table_holding_a_figure_is_not_empty(tmp_path):
    """THE FALSE POSITIVE THE REAL SUPPLEMENTARY PRODUCED — 20 of them, all must."""
    body = (p("Below shows our computation process.")
            + "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Calculation of Es on R</w:t></w:r>"
              "<w:r><w:drawing/></w:r></w:p></w:tc></w:tr></w:tbl>")
    F, _, _ = run(tmp_path, body)
    assert F.rows == [], [r["what"] for r in F.rows]


def test_a_captioned_one_row_table_holding_a_figure_is_not_empty(tmp_path):
    """The `header_only` rule reads a single row of two or more columns as headings whose data did not survive."""
    body = (p("Table 1. The design")
            + "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Panel A</w:t></w:r></w:p></w:tc>"
              "<w:tc><w:p><w:r><w:drawing/></w:r></w:p></w:tc></w:tr></w:tbl>")
    F, _, _ = run(tmp_path, body)
    assert F.rows == [], [r["what"] for r in F.rows]


def test_a_captioned_single_cell_table_is_not_a_header_row(tmp_path):
    """One cell is not a row of column headings, whatever else it is."""
    F, _, _ = run(tmp_path, p("Table 1. The model") + tbl([["y = a + bx"]]))
    assert F.rows == [], [r["what"] for r in F.rows]


def test_a_table_holding_nothing_but_a_figure_is_not_empty(tmp_path):
    body = (p("Table 1. The design")
            + "<w:tbl><w:tr><w:tc><w:p><w:r><w:drawing/></w:r></w:p></w:tc></w:tr>"
              "<w:tr><w:tc><w:p/></w:tc></w:tr></w:tbl>")
    F, _, _ = run(tmp_path, body)
    assert F.rows == []


# ------------------------------------------------------------- two exhibits, one number
def test_two_tables_with_the_same_number_is_a_must(tmp_path):
    body = (p("Table 33") + p("Overview of the design") + tbl([["a"], ["1"]])
            + p("Table 33") + p("Comparison of findings") + tbl([["b"], ["2"]]))
    F, _, _ = run(tmp_path, body)
    assert [r["check"] for r in F.rows] == ["EXHIBIT-DUPNUM-01"] * 2
    assert F.rows[0]["severity"] == "must"
    assert F.rows[0]["label"] == "Table 33"


def test_a_duplicate_number_ships_both_repairs_and_asks_which(tmp_path):
    """`D52-offer-every-option`."""
    body = (p("Table 33") + p("Overview of the design") + tbl([["a"], ["1"]])
            + p("Table 33") + p("Comparison of findings") + tbl([["b"], ["2"]])
            + p("Table 40") + p("Something else entirely") + tbl([["c"], ["3"]]))
    F, _, _ = run(tmp_path, body)
    rows = [r for r in F.rows if r["check"] == "EXHIBIT-DUPNUM-01"]
    assert len({r["choice"] for r in rows}) == 1, "both repairs are one choice"
    assert all(r["choice"] for r in rows), rows
    ren = [r for r in rows if r.get("replace")]
    dele = [r for r in rows if r.get("block")]
    assert len(ren) == 1 and len(dele) == 1, rows
    # THE RENUMBER TAKES A NUMBER NO CAPTION USES. Renumbering onto an existing number
    # would trade one ambiguous cross-reference for another — and `num + 1` is 34, which
    # is free here only by accident.
    assert ren[0]["replace"] == "Table 41", ren[0]
    assert ren[0]["find"] == "Table 33"
    assert dele[0]["block"]["op"] == "delete"
    # EACH SAYS WHAT IT DOES. Two tracked changes with no labels is worse than one.
    assert all(r["option"] for r in rows), rows
    assert "renumber" in ren[0]["option"].lower() and "delete" in dele[0]["option"].lower()


def test_two_duplicate_groups_do_not_both_renumber_onto_the_SAME_free_number(tmp_path):
    body = (p("Table 33") + p("A") + tbl([["a"], ["1"]])
            + p("Table 33") + p("B") + tbl([["b"], ["2"]])
            + p("Table 34") + p("C") + tbl([["c"], ["3"]])
            + p("Table 34") + p("D") + tbl([["d"], ["4"]])
            + p("Table 40") + p("E") + tbl([["e"], ["5"]]))
    F, _, _ = run(tmp_path, body)
    ren = [r for r in F.rows
           if r["check"] == "EXHIBIT-DUPNUM-01" and r.get("replace")]
    assert len(ren) == 2, ren
    assert len({r["replace"] for r in ren}) == 2, (
        f"two duplicate groups were both renumbered to {ren[0]['replace']!r} — accepting "
        f"both creates the duplicate this check reports")
    assert sorted(r["replace"] for r in ren) == ["Table 41", "Table 42"], ren
    second = [r for r in ren if r["replace"] == "Table 42"][0]
    assert "41" in second["derivation"], second["derivation"]


def test_a_number_captioned_THREE_times_gets_a_repair_for_every_duplicate(tmp_path):
    body = (p("Table 33") + p("A") + tbl([["a"], ["1"]])
            + p("Table 33") + p("B") + tbl([["b"], ["2"]])
            + p("Table 33") + p("C") + tbl([["c"], ["3"]])
            + p("Table 40") + p("D") + tbl([["d"], ["4"]]))
    F, _, _ = run(tmp_path, body)
    rows = [r for r in F.rows if r["check"] == "EXHIBIT-DUPNUM-01"]
    ren = [r for r in rows if r.get("replace")]
    assert len(ren) == 2, (
        f"3 captions of one number and {len(ren)} renumbering(s): accepting them all still "
        f"leaves a duplicate")
    assert sorted(r["replace"] for r in ren) == ["Table 41", "Table 42"], ren
    assert len({r["para"] for r in rows}) == 2, "both repairs landed on one caption"
    assert len({r["choice"] for r in rows}) == 2, [r["choice"] for r in rows]
    for g in {r["choice"] for r in rows}:
        assert len([r for r in rows if r["choice"] == g]) == 2


def test_the_option_text_does_not_claim_a_number_is_the_first_free_one_when_it_is_not(
        tmp_path):
    body = (p("Table 33") + p("A") + tbl([["a"], ["1"]])
            + p("Table 33") + p("B") + tbl([["b"], ["2"]])
            + p("Table 34") + p("C") + tbl([["c"], ["3"]])
            + p("Table 34") + p("D") + tbl([["d"], ["4"]])
            + p("Table 40") + p("E") + tbl([["e"], ["5"]]))
    F, _, _ = run(tmp_path, body)
    second = [r for r in F.rows
              if r["check"] == "EXHIBIT-DUPNUM-01" and r.get("replace") == "Table 42"]
    assert second, [r.get("replace") for r in F.rows]
    assert "first number no caption uses" not in second[0]["option"], second[0]["option"]


def test_duplicate_figure_numbers_are_caught_too(tmp_path):
    F, _, _ = run(tmp_path, p("Figure 59") + p("A plot") + p("Figure 59") + p("Another"))
    assert [r["label"] for r in F.rows] == ["Figure 59"] * 2


def test_distinct_numbers_are_clean(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1") + tbl([["a"], ["1"]])
                  + p("Table 2") + tbl([["b"], ["2"]]))
    assert F.rows == []
    assert F.checked["EXHIBIT-DUPNUM-01"] == 2


def test_one_caption_is_claimed_by_one_table_only(tmp_path):
    body = p("Table 1. Descriptives") + tbl([["a"]]) + tbl([["b"]])
    _, ex, _ = run(tmp_path, body)
    assert [t["number"] for t in ex.tables] == [1, None]


def test_a_note_defining_a_column_the_table_does_not_have_is_flagged(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Descriptives")
                  + tbl([["Scale", "M", "SD"], ["QAA", "14.54", "7.74"]])
                  + p("Note. M = mean, SD = standard deviation, "
                      "CI = confidence interval."))
    assert [r["check"] for r in F.rows] == ["EXHIBIT-NOTE-01"]
    assert "CI" in F.rows[0]["evidence"]


def test_a_note_that_matches_its_table_is_clean(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Descriptives")
                  + tbl([["Scale", "M", "SD"], ["QAA", "14.54", "7.74"]])
                  + p("Note. M = mean, SD = standard deviation."))
    assert F.rows == []


def test_a_value_statement_in_a_note_is_not_a_column_definition(tmp_path):
    """"Note."""
    F, _, _ = run(tmp_path, p("Table 1. Descriptives")
                  + tbl([["Scale", "M"], ["QAA", "14.54"]])
                  + p("Note. N = 1086. Values are raw scores."))
    assert F.rows == []


def test_a_significance_footnote_is_not_a_column_definition(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Correlations")
                  + tbl([["Scale", "r"], ["QAA", ".17*"]])
                  + p("Note. *p < .05. **p < .01."))
    assert F.rows == []


def test_a_definition_spelled_out_in_the_header_is_accepted(tmp_path):
    """A note saying `M = mean` over a column headed "Mean" defines nothing missing."""
    F, _, _ = run(tmp_path, p("Table 1. Descriptives")
                  + tbl([["Scale", "Mean"], ["QAA", "14.54"]])
                  + p("Note. M = mean."))
    assert F.rows == []


# ---------------------------------------------------------- stage 2d: declared mapping
def test_an_unmapped_source_table_is_a_hard_failure(tmp_path):
    src = build_docx(tmp_path / "src.docx", p("Table 1. A") + tbl([["a"], ["1"]])
                     + p("Table 2. B") + tbl([["b"], ["2"]]))
    new = build_docx(tmp_path / "new.docx", p("Table 1. A") + tbl([["a"], ["1"]]))
    F = E.Findings()
    E.check_inventory(E.read_exhibits(src), E.read_exhibits(new),
                      {"tables": [{"source": "Table 1", "rebuild": "Table 1"}]}, F)
    assert [r["label"] for r in F.rows] == ["Table 2"]
    assert F.rows[0]["severity"] == "must"
    assert "not declared" in F.rows[0]["what"]


def test_a_mapped_table_absent_from_the_rebuild_is_a_must(tmp_path):
    src = build_docx(tmp_path / "src.docx", p("Table 1. A") + tbl([["a"], ["1"]]))
    new = build_docx(tmp_path / "new.docx", p("Nothing here."))
    F = E.Findings()
    E.check_inventory(E.read_exhibits(src), E.read_exhibits(new),
                      {"tables": [{"source": "Table 1", "rebuild": "Table 4"}]}, F)
    assert len(F.rows) == 1 and F.rows[0]["severity"] == "must"
    assert "Table 4" in F.rows[0]["evidence"]


def test_a_dropped_table_with_no_reason_is_a_must(tmp_path):
    src = build_docx(tmp_path / "src.docx", p("Table 1. A") + tbl([["a"], ["1"]]))
    new = build_docx(tmp_path / "new.docx", p("Nothing here."))
    F = E.Findings()
    E.check_inventory(E.read_exhibits(src), E.read_exhibits(new),
                      {"tables": [{"source": "Table 1", "rebuild": "dropped"}]}, F)
    assert len(F.rows) == 1
    assert "reason" in F.rows[0]["what"]


def test_a_dropped_table_with_a_reason_is_clean(tmp_path):
    src = build_docx(tmp_path / "src.docx", p("Table 1. A") + tbl([["a"], ["1"]]))
    new = build_docx(tmp_path / "new.docx", p("Nothing here."))
    F = E.Findings()
    E.check_inventory(E.read_exhibits(src), E.read_exhibits(new),
                      {"tables": [{"source": "Table 1", "rebuild": "dropped",
                                   "reason": "merged into Table 3 of the rebuild"}]}, F)
    assert F.rows == []
    assert F.checked["INVENTORY-MAP-01"] == 1


def test_no_inventory_at_all_is_recorded_as_unchecked(tmp_path):
    src = build_docx(tmp_path / "src.docx", p("Table 1. A") + tbl([["a"], ["1"]]))
    F = E.Findings()
    E.check_inventory(E.read_exhibits(src), E.read_exhibits(src), None, F)
    assert F.rows == []
    assert any("no inventory" in n.lower() for n in F.notes)


# -------------------------------------------------------------------------- accounting
def test_candidates_count_tables_not_findings(tmp_path):
    """A clean document must report "3 tables examined", never "extracted nothing"."""
    body = "".join(p(f"Table {n}. T") + tbl([["a"], ["1"]]) for n in (1, 2, 3))
    F, ex, _ = run(tmp_path, body)
    assert len(ex.tables) == 3
    assert F.checked["EXHIBIT-BODY-01"] == 3
    assert F.checked["EXHIBIT-EMPTY-01"] == 3


# ------------------------------------------------- a FIGURE caption with no figure
def drawing():
    """A paragraph holding an inline image, as Word writes one."""
    return ('<w:p><w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org'
            '/drawingml/2006/wordprocessingDrawing"/></w:drawing></w:r></w:p>')


def test_a_figure_caption_with_no_figure_under_it_is_found(tmp_path):
    """THE FOUNDING DEFECT CLASS, GUARDED FOR TABLES ONLY."""
    F, _, _ = run(tmp_path, drawing() + p("Figure 1. Mean liking by condition.")
                  + p("Figure 2. Mean warmth by condition.")
                  + p("Both effects were reliable."))
    body = [r for r in F.rows if r["check"] == "EXHIBIT-BODY-01"]
    assert len(body) == 1, [(r["check"], r["text"]) for r in F.rows]
    assert "Figure 2" in body[0]["text"], body[0]["text"]


def test_a_figure_caption_with_a_figure_above_it_is_clean(tmp_path):
    F, _, _ = run(tmp_path, drawing() + p("Figure 1. Mean liking by condition."))
    assert [r for r in F.rows if r["check"] == "EXHIBIT-BODY-01"] == [], (
        [(r["check"], r["text"]) for r in F.rows])


def test_a_document_with_no_images_at_all_declares_it_rather_than_flooding(tmp_path):
    """A .docx exported without its images — a conversion, a plain-text pipeline — has no `w:drawing` anywhere."""
    F, _, _ = run(tmp_path, p("Figure 1. Mean liking by condition.")
                  + p("Figure 2. Mean warmth by condition."))
    assert [r for r in F.rows if r["check"] == "EXHIBIT-BODY-01"] == [], (
        [(r["check"], r["text"]) for r in F.rows])
    assert any("no figure" in n.lower() or "no image" in n.lower() for n in F.notes), \
        F.notes


def test_a_one_row_table_carrying_data_is_not_empty(tmp_path):
    """A CAPTIONED SINGLE ROW OF *VALUES* IS A TABLE, NOT A HEADING."""
    F, _, _ = run(tmp_path, p("Table 1. Original and replication effect sizes")
                  + tbl([["r = .35", "r = .28"]]))
    assert [r["check"] for r in F.rows] == [], [r["what"] for r in F.rows]


def test_a_table_inside_a_content_control_is_seen(tmp_path):
    inner = tbl([["Scale", "M"], ["QAA", "14.54"]])
    body = p("Table 1. Descriptive statistics") + \
        f"<w:sdt><w:sdtPr/><w:sdtContent>{inner}</w:sdtContent></w:sdt>"
    F, ex, _ = run(tmp_path, body)
    assert len(ex.tables) == 1, "the table inside the content control was not seen"
    assert F.rows == [], [r["what"] for r in F.rows]


def test_a_header_row_with_numbered_studies_is_still_header_only(tmp_path):
    r"""`has_values = any(re.search(r"\d", c))` treats ANY digit as data, and a heading row routinely carries
    digits: "Study 1 | Study 2 | Study 3", "Time 1 | Time 2", "Wave 2 (2024)"."""
    F, _, _ = run(tmp_path, p("Table 1. Descriptives")
                  + tbl([["Study 1", "Study 2", "Study 3"]]))
    assert [r["check"] for r in F.rows] == ["EXHIBIT-EMPTY-01"], [r["what"] for r in F.rows]


def test_an_apa_correlation_matrix_heading_row_is_still_header_only(tmp_path):
    F, _, _ = run(tmp_path, p("Table 7. Descriptive statistics and correlations")
                  + tbl([["Variables", "M", "SD", "1", "2", "3"]]))
    assert [r["check"] for r in F.rows] == ["EXHIBIT-EMPTY-01"], [r["what"] for r in F.rows]


def test_a_frequency_table_heading_row_is_still_header_only(tmp_path):
    F, _, _ = run(tmp_path, p("Table 2. Participants by condition")
                  + tbl([["Condition", "n", "%"]]))
    assert [r["check"] for r in F.rows] == ["EXHIBIT-EMPTY-01"], [r["what"] for r in F.rows]


def test_a_one_row_table_of_labelled_integers_is_not_called_empty(tmp_path):
    """THE OTHER DIRECTION, and it is an accusation rather than a miss."""
    F, _, _ = run(tmp_path, p("Table 1. Original and replication samples")
                  + tbl([["N = 204", "N = 198"]]))
    assert [r["check"] for r in F.rows] == [], [r["what"] for r in F.rows]
    F, _, _ = run(tmp_path, p("Table 2. Integer-valued statistics")
                  + tbl([["d = 1", "t = 2"]]), name="d2.docx")
    assert [r["check"] for r in F.rows] == [], [r["what"] for r in F.rows]


def test_a_one_row_table_of_parenthesised_counts_is_not_called_empty(tmp_path):
    F, _, _ = run(tmp_path, p("Table 1. Cell counts") + tbl([["(40)", "(52)"]]))
    assert [r["check"] for r in F.rows] == [], [r["what"] for r in F.rows]


def test_a_one_row_table_of_bare_numbers_is_data_by_design(tmp_path):
    """THE AMBIGUOUS CASE, DECIDED ON THE RECORD."""
    F, _, _ = run(tmp_path, p("Table 1. Responses by year") + tbl([["2018", "2019"]]))
    assert [r["check"] for r in F.rows] == [], [r["what"] for r in F.rows]


def test_a_note_defining_a_column_the_table_lacks_has_that_definition_deleted(tmp_path):
    body = (p("Table 4") + tbl([["Study", "N"], ["1", "40"]])
            + p("Note. N = sample size. CIL = lower bounds for CIs. "
                "CIH = higher bounds of CIs."))
    F, ex, _ = run(tmp_path, body)
    got = [r for r in F.rows if r["check"] == "EXHIBIT-NOTE-01"]
    assert len(got) == 1, [r["what"] for r in got]
    r = got[0]
    assert ex.paras[r["para"]].startswith("Note."), (r["para"], ex.paras[r["para"]])
    assert r["at"] is not None and ex.paras[r["para"]][r["at"]:].startswith(r["find"])
    # BOTH DEFINITIONS GO, EACH TO THE END OF ITS SENTENCE, AND NOTHING ELSE DOES.
    assert "CIL" in r["find"] and "CIH" in r["find"], r["find"]
    assert "N = sample size" not in r["find"], r["find"]
    assert r["replace"] == "", r["replace"]


# ----------------------------------------------- one paragraph numbering, one image a slot
def textbox(*texts):
    return ("<w:p><w:r><w:drawing><w:txbxContent>" + "".join(p(t) for t in texts)
            + "</w:txbxContent></w:drawing></w:r></w:p>")


def test_a_table_after_a_text_box_has_the_index_every_other_tool_uses(tmp_path):
    body = (p("Table 1. Descriptives") + textbox("In a box", "and more")
            + tbl([["Scale", "M"], ["QAA", "14.54"]]) + p("Note. N = 5."))
    _, ex, _ = run(tmp_path, body)
    tb = ex.tables[0]
    assert ex.paras[tb["first_para"]] == "Scale", (tb["first_para"], ex.paras)
    assert [ex.paras[c[0]] for row in tb["cell_paras"] for c in row] == [
        "Scale", "M", "QAA", "14.54"]
    assert ex.paras[tb["note_para"]] == "Note. N = 5."


def body_findings(F):
    return [r["label"] for r in F.rows if r["check"] == "EXHIBIT-BODY-01"]


def test_two_images_in_one_paragraph_carry_two_captions(tmp_path):
    two = drawing().replace("</w:p>", "") + drawing().replace("<w:p>", "")
    caps = p("Figure 1. A.") + p("Figure 2. B.")
    assert body_findings(run(tmp_path, two + caps)[0]) == []
    assert body_findings(run(tmp_path, drawing() + caps)[0]) == ["Figure 2"]
    assert body_findings(run(tmp_path, two + caps + p("Figure 3. C."))[0]) == ["Figure 3"]


def test_a_caption_shaped_header_is_not_a_caption(tmp_path):
    body = p("Table 1. A") + tbl([["Scale", "M"], ["QAA", "14.54"]])
    doc = build_docx(tmp_path / "h.docx", body, headers=[p("Table 1. A")])
    F, ex = E.Findings(), E.read_exhibits(doc)
    E.check_exhibits(ex, F)
    assert F.rows == [], [r["what"] for r in F.rows]


def test_a_table_this_reader_cannot_open_is_a_limit_and_not_a_missing_table(tmp_path):
    grid = tbl([["Scale", "M"], ["QAA", "14.54"]])
    boxed = "<w:p><w:r><w:drawing><w:txbxContent>" + p("x") + grid + \
            "</w:txbxContent></w:drawing></w:r></w:p>"
    nested = f"<w:tbl><w:tr><w:tc>{p('Table 1. A')}{grid}</w:tc></w:tr></w:tbl>"
    for body in (p("Table 1. A") + boxed, p("Table 1. A") + drawing(), nested):
        F, _, _ = run(tmp_path, body)
        assert body_findings(F) == []
        assert any("could not check 1 table caption" in n for n in F.notes), F.notes


def test_a_duplicate_takes_a_number_above_all_in_use_and_says_so(tmp_path):
    body = "".join(p(f"Table {n}") + p(t) + tbl([["a", "b"], ["1", "2"]])
                   for n, t in ((1, "A"), (1, "B"), (3, "C"))) + p("See Table 4.")
    F, ex, _ = run(tmp_path, body)
    ren = [r for r in F.rows if r.get("replace")]
    assert [r["replace"] for r in ren] == ["Table 5"], "the text already refers to Table 4"
    assert "first number" not in ren[0]["option"]
    cut = [r for r in F.rows if r.get("block")][0]
    where = E.docxtext.resolve(ex.paras, cut["block"]["anchor"], cut["block"]["occurrence"])
    assert where[0] == cut["para"], "the deletion must strike the duplicate, not the first"


def test_lettered_exhibits_are_read(tmp_path):
    grid = tbl([["Scale", "M"], ["QAA", "14.54"]])
    F, ex, _ = run(tmp_path, p("Table S1. A") + grid + p("Table 2. B") + grid
                   + p("Table S2. C") + p("End of text."))
    assert ex.numbers() == [2, "S1", "S2"]
    assert body_findings(F) == ["Table S2"]


def test_a_source_caption_that_lost_its_table_must_still_be_declared(tmp_path):
    src = build_docx(tmp_path / "s.docx", p("Table 1. A") + "".join(p(f"x{k}") for k in range(5))
                     + tbl([["a", "b"], ["1", "2"]]))
    new = build_docx(tmp_path / "n.docx", p("Nothing."))
    F = E.Findings()
    E.check_inventory(E.read_exhibits(src), E.read_exhibits(new), {"tables": []}, F)
    assert [r["label"] for r in F.rows] == ["Table 1"]
    assert any("1 table(s) in the source" in n for n in F.notes), F.notes
    F = E.Findings()
    E.check_inventory(E.read_exhibits(src), E.read_exhibits(new),
                      {"tables": [{"source": "Table 1", "rebuild": "dropped", "reason": "cut"}]}, F)
    assert F.rows == []


# ------------------------------------------------------------------ a label inside a cell
def test_a_bare_label_inside_a_cell_is_no_caption(tmp_path):
    cell = f"<w:tc>{p('Spinner A')}{p('Table 1:')}{p('red')}</w:tc>"
    design = f"<w:tbl><w:tr>{cell}{cell}</w:tr><w:tr>{cell}{cell}</w:tr></w:tbl>"
    F, ex, _ = run(tmp_path, p("Table 1. Design") + design)
    assert F.rows == [] and len(ex.captions) == 1


def test_a_caption_in_the_first_row_of_its_own_table_still_counts(tmp_path):
    _, ex, _ = run(tmp_path, tbl([["Table 1"], ["Scale"], ["14.54"]]))
    assert [c["number"] for c in ex.captions] == [1]
