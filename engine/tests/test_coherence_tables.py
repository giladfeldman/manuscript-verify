import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import coherence as C


def table(rows, first_para=100, number=13, note=""):
    """One `exhibits`-shaped table whose cells are consecutive paragraphs."""
    paras, cell_paras, i = ["filler"] * first_para, [], first_para
    for row in rows:
        this = []
        for cell in row:
            paras.append(cell)
            this.append([i])
            i += 1
        cell_paras.append(this)
    return paras, dict(rows=rows, cell_paras=cell_paras, number=number, note=note,
                       caption=f"Table {number}", caption_para=first_para - 1,
                       first_para=first_para, kind="table", n_paras=i - first_para,
                       drawings=[])


HEAD = [" ", "F", "df", "p", "Mean difference", "Eta squared η2 [95%CI]"]


def run(paras, tables):
    F = C.Findings("doc.docx")
    C.check_ci_level(paras, F, None, tables)
    return [r for r in F.rows if r["check"] == "COH-CILEVEL-01"]


def test_the_column_header_and_every_cell_in_it_are_corrected_together():
    """"""
    paras, tb = table([HEAD,
                       ["Positivity", "1182", "1,317", "<.001", "3.62", ".79 [.75, .82]"],
                       ["Action id", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]"]])
    rows = run(paras, [tb])
    fixed = {r["find"]: r["replace"] for r in rows if r.get("replace")}
    assert fixed.get("Eta squared η2 [95%CI]") == "Eta squared η2 [90%CI]", fixed
    assert fixed.get(".79 [.75, .82]") == ".79 [.76, .81]", fixed
    assert fixed.get(".28 [.20, .36]") == ".28 [.22, .35]", fixed
    for r in rows:
        if r.get("replace"):
            assert r["source"] == "document" and r["source_quote"], r
            assert r["layer"] == "1-numbers-certain", r["layer"]


def test_every_correction_is_addressed_to_the_paragraph_that_prints_it():
    paras, tb = table([HEAD,
                       ["A", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]"],
                       ["B", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]"]])
    cells = [r for r in run(paras, [tb]) if r.get("replace") and r["find"].startswith(".28")]
    assert len(cells) == 2, cells
    assert sorted(r["para"] for r in cells) == [111, 117], [r["para"] for r in cells]
    for r in cells:
        assert paras[r["para"]] == r["find"], (r["para"], paras[r["para"]])


# --------------------------------------------------------------- and when it must NOT move
def test_a_row_whose_F_does_not_imply_its_effect_size_blocks_the_whole_column():
    """THE DETERMINACY PROOF, applied to a column rather than a sentence."""
    paras, tb = table([HEAD,
                       ["A", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]"],
                       ["B", "124.2", "1,317", "<.001", "9.13", ".55 [.40, .70]"]])
    rows = run(paras, [tb])
    assert [r for r in rows if r.get("replace")] == [], \
        [(r["find"], r["replace"]) for r in rows if r.get("replace")]
    header = [r for r in rows if r["find"] == "Eta squared η2 [95%CI]"]
    assert len(header) == 1 and header[0]["replace"] is None
    assert "row 2 is not recomputed" in header[0]["evidence"], header[0]["evidence"]
    assert "not the .55" in header[0]["evidence"], header[0]["evidence"]


def test_a_cell_already_right_at_90_is_not_shipped_as_a_change_that_changes_nothing():
    paras, tb = table([HEAD,
                       ["Taste rating (sweetness)", "7.62", "1,325", ".006", ".36",
                        ".02 [.00, .06]"]])
    rows = run(paras, [tb])
    assert [r for r in rows if r.get("replace") == r["find"]] == []
    header = [r for r in rows if r["find"] == "Eta squared η2 [95%CI]"]
    assert len(header) == 1 and header[0]["replace"] == "Eta squared η2 [90%CI]"
    assert "1 already correct" in header[0]["evidence"], header[0]["evidence"]


def test_a_table_whose_note_declares_its_own_adjustment_is_left_alone():
    paras, tb = table([HEAD,
                       ["A", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]"]],
                      note="Note. CI = 95% confidence intervals, Bonferroni-corrected.")
    assert run(paras, [tb]) == []


def test_a_column_already_at_90_produces_nothing():
    head = list(HEAD[:-1]) + ["Eta squared η2 [90%CI]"]
    paras, tb = table([head,
                       ["A", "124.2", "1,317", "<.001", "9.13", ".28 [.21, .34]"]])
    assert [r for r in run(paras, [tb]) if r.get("replace")] == []


def test_a_table_with_no_F_column_is_not_this_checks_business():
    head = [" ", "H", "df", "p", "Mean difference", "Eta squared η2 [95%CI]"]
    paras, tb = table([head, ["A", "12.4", "1,317", "<.001", "9.13", ".28 [.20, .36]"]])
    assert run(paras, [tb]) == []


def test_the_table_reader_and_this_checker_number_paragraphs_the_same_way():
    """`cell_paras` holds paragraph NUMBERS and this checker anchors corrections into its own `paras`."""
    import ast, inspect
    import exhibits
    tree = ast.parse(inspect.getsource(exhibits.read_exhibits))
    calls = {ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    assert "docxtext.Doc" in calls, sorted(calls)


def test_a_level_over_a_column_holding_no_interval_is_corrected_on_its_own():
    paras, tb = table([HEAD,
                       ["Leaf count", ".61", "1,280", ".435", "-.067", "-"],
                       ["Soil quality", ".51", "1,280", ".477", "-.07", "-"]])
    fixed = {r["find"]: r.get("replace") for r in run(paras, [tb])}
    assert fixed.get("Eta squared η2 [95%CI]") == "Eta squared η2 [90%CI]", fixed


def test_the_note_over_that_column_moves_with_the_header():
    paras, tb = table([HEAD,
                       ["Leaf count", ".61", "1,280", ".435", "-.067", "-"]],
                      note="Note. [one-way ANOVA], N = 282. CI = 95% confidence intervals.")
    paras[99] = "Table 21"
    paras.append("Note. [one-way ANOVA], N = 282. CI = 95% confidence intervals.")
    rows = run(paras, [tb])
    note = [r for r in rows if r["find"].startswith("CI = 95")]
    assert note, [r["find"] for r in rows]
    assert note[0]["replace"] == "CI = 90% confidence", note[0]


def test_a_column_with_one_unrecomputable_interval_still_blocks_the_header():
    paras, tb = table([HEAD,
                       ["A", "-", "-", ".435", "-.067", "-"],
                       ["B", "124.2", "1,3", "<.001", "9.13", ".28 [.20, .36]"]])
    fixed = {r["find"]: r.get("replace") for r in run(paras, [tb])}
    assert fixed.get("Eta squared η2 [95%CI]") is None, fixed


def test_a_cell_whose_interval_carries_a_star_blocks_the_header(tmp_path):
    paras, tb = table([HEAD,
                       ["A", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]*"],
                       ["B", "73.67", "1,317", "<.001", "8.02", ".19 [.12, .26]**"]])
    fixed = {r["find"]: r.get("replace") for r in run(paras, [tb])}
    assert fixed.get("Eta squared η2 [95%CI]") is None, fixed


def test_an_en_dash_range_blocks_the_header_too(tmp_path):
    """A journal that prints `[.20–.36]` is not a journal with no intervals."""
    paras, tb = table([HEAD,
                       ["A", "124.2", "1,317", "<.001", "9.13", ".28 [.20–.36]"]])
    fixed = {r["find"]: r.get("replace") for r in run(paras, [tb])}
    assert fixed.get("Eta squared η2 [95%CI]") is None, fixed


def test_a_dash_cell_is_still_an_empty_cell(tmp_path):
    paras, tb = table([HEAD, ["A", ".61", "1,280", ".435", "-.067", "-"]])
    fixed = {r["find"]: r.get("replace") for r in run(paras, [tb])}
    assert fixed.get("Eta squared η2 [95%CI]") == "Eta squared η2 [90%CI]", fixed


def test_a_note_over_a_table_with_another_interval_column_does_not_move(tmp_path):
    head = [" ", "F", "df", "p", "Mean difference [95% CI]", "Eta squared η2 [95%CI]"]
    paras, tb = table([head, ["A", ".61", "1,280", ".435", "0.45 [0.12, 0.78]", "-"]])
    paras[99] = "Table 21"
    paras.append("Note. CI = 95% confidence intervals.")
    rows = run(paras, [tb])
    note = [r for r in rows if r["find"].startswith("CI = 95")]
    assert note, [r["find"] for r in rows]
    assert note[0].get("replace") is None, note[0]
    assert "prints its own interval" in note[0]["evidence"], note[0]["evidence"]


def test_a_table_scoped_to_the_original_article_is_never_rewritten(tmp_path):
    paras, tb = table([HEAD,
                       ["A", "54.89", "1,33", "<.001", "9.13", ".63 [.38, .78]"]])
    paras[98] = "Original article results"
    paras[99] = "Table 21"
    C._SCOPE_CACHE.update(paras=None, scopes=None)
    assert run(paras, [tb]) == [], run(paras, [tb])


def test_a_data_row_that_says_it_is_adjusted_blocks_the_column():
    paras, tb = table([HEAD,
                       ["A", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]"],
                       ["B (Bonferroni-corrected)", "124.2", "1,317", "<.001", "9.13",
                        ".28 [.20, .36]"]])
    rows = run(paras, [tb])
    assert [r for r in rows if r.get("replace")] == [], \
        [(r["find"], r["replace"]) for r in rows if r.get("replace")]


def test_a_data_row_that_reports_the_original_study_blocks_the_column():
    paras, tb = table([HEAD,
                       ["Replication", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]"],
                       ["Original study", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]"]])
    assert [r for r in run(paras, [tb]) if r.get("replace")] == []


def test_a_condition_this_paper_calls_original_wording_is_still_corrected():
    paras, tb = table([HEAD,
                       ["Original wording condition", "124.2", "1,317", "<.001", "9.13",
                        ".28 [.20, .36]"],
                       ["Revised wording condition", "124.2", "1,317", "<.001", "9.13",
                        ".28 [.20, .36]"]])
    C._SCOPE_CACHE.update(paras=None, scopes=None)
    rows = run(paras, [tb])
    assert [r for r in rows if r.get("replace")], rows


def test_a_blocked_column_does_not_claim_rows_were_corrected_above():
    paras, tb = table([HEAD,
                       ["Replication", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]"],
                       ["Original study", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]"]])
    C._SCOPE_CACHE.update(paras=None, scopes=None)
    rows = run(paras, [tb])
    assert rows and not [r for r in rows if r.get("replace")], rows
    text = " ".join(str(v) for r in rows for v in r.values())
    assert "corrected individually above" not in text, text
    assert "no cell in this column was changed" in text.lower(), text


def test_the_same_table_without_the_row_label_is_still_corrected():
    paras, tb = table([HEAD,
                       ["A", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]"],
                       ["B", "124.2", "1,317", "<.001", "9.13", ".28 [.20, .36]"]])
    assert [r for r in run(paras, [tb]) if r.get("replace")], run(paras, [tb])


def test_an_f_squared_column_is_not_given_eta_squared_bounds():
    head = list(HEAD[:-1]) + ["f2 [95%CI]"]
    paras, tb = table([head, ["A", "10", "1,40", ".003", "1.0", ".20 [.04, .41]"]])
    assert [r for r in run(paras, [tb]) if r.get("replace")] == []


def test_an_f_squared_table_at_the_wrong_level_still_reaches_the_author():
    head = list(HEAD[:-1]) + ["f2 [95%CI]"]
    paras, tb = table([head, ["A", "10", "1,40", ".003", "1.0", ".20 [.04, .41]"]])
    rows = [r for r in run(paras, [tb]) if r["check"] == "COH-CILEVEL-01"]
    assert len(rows) == 1 and rows[0]["replace"] is None, rows
    assert "f-squared" in rows[0]["evidence"], rows[0]["evidence"]


def test_an_f_squared_sentence_is_flagged_and_not_rewritten():
    F = C.Findings("doc.docx")
    C.check_ci_level(["Results", "The effect was large, F(1, 40) = 10.00, f2 = .20, "
                                 "95% CI [.04, .41]."], F, None, [])
    rows = [r for r in F.rows if r["check"] == "COH-CILEVEL-01"]
    assert len(rows) == 1 and rows[0]["replace"] is None, rows
    assert "f-squared" in rows[0]["evidence"], rows[0]["evidence"]
