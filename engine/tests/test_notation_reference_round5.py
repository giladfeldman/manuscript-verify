import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import notation as N                                                  # noqa: E402
from coherence import Findings                                        # noqa: E402

HDR = '"group","x","y","n","df","r","ci_lo","ci_hi","p"\n'
GOOD = HDR + '"control","QAA","QBB",158,156,0.1723,0.0148,0.3218,0.03374\n' \
             '"control_0","QAA","QBB",158,156,0.1723,0.0148,0.3218,0.03374\n'
SENTENCE = "A correlation, r(156) = .17, p < .05, 95% CI [.01, .32]."


def _ref(tmp_path, body=GOOD, name="ref-correlations.csv"):
    f = tmp_path / name
    f.write_text(body, encoding="utf-8")
    return N.load_reference([str(f)])


def _row(tmp_path, body=GOOD, sentence=SENTENCE):
    F = Findings()
    N.check_exact_p([sentence], F, ref=_ref(tmp_path, body))
    rows = [r for r in F.rows if r["check"] == "NOT-PEXACT-01"]
    return rows[0] if rows else None


# ----------------------------------------------------------------- A: provenance

def test_a_p_taken_from_the_analysis_is_sourced_to_the_analysis(tmp_path):
    r = _row(tmp_path)
    assert r["replace"] == "p = .034", r
    assert r["source"] == "analysis", (
        "a value read out of the reference CSV is still labelled as the document's: "
        f"source={r['source']!r}")
    assert "ref-correlations.csv" in str(r["source_ref"]), (
        f"the row does not cite the file the value came from: {r['source_ref']!r}")
    assert "0.03374" in str(r["source_quote"]), (
        "`A24` asks to *copy paste exactly the evidence from the analysis output*; the "
        f"row quotes {r['source_quote']!r} instead")


def test_the_derivation_does_not_claim_the_sentence_determined_it(tmp_path):
    r = _row(tmp_path)
    assert "printed in this same sentence" not in str(r["derivation"]), (
        "the derivation credits the printed sentence for a value that came from the "
        f"analysis output: {r['derivation']!r}")
    assert "ref-correlations.csv" in str(r["derivation"]) or \
           "ref-correlations.csv" in str(r["source_ref"]), r["derivation"]


def test_the_verify_line_tells_the_author_where_to_check(tmp_path):
    r = _row(tmp_path)
    assert "recomputed from the test statistic" not in str(r["verify"]), r["verify"]
    assert "analysis" in str(r["verify"]).lower(), r["verify"]


def test_a_p_recomputed_from_the_document_is_still_sourced_to_the_document(tmp_path):
    """THE CONTROL for A."""
    F = Findings()
    N.check_exact_p(["The test, t(58) = 3.12, p < .01."], F, ref=None)
    rows = [r for r in F.rows if r["check"] == "NOT-PEXACT-01"]
    assert len(rows) == 1 and rows[0]["replace"] == "p = .003", rows
    assert rows[0]["source"] == "document", rows[0]
    assert "printed in this same sentence" in str(rows[0]["derivation"]), rows[0]


# ----------------------------------------------------------------- B: impossible p

@pytest.mark.parametrize("bad", ["NaN", "nan", "inf", "-inf", "1.2", "-0.5"])
def test_an_impossible_p_in_the_reference_is_never_written(tmp_path, bad):
    """Sol #2."""
    body = HDR + '"control","QAA","QBB",158,156,0.1723,0.0148,0.3218,%s\n' % bad
    with pytest.raises(SystemExit) as exc:
        _row(tmp_path, body)
    msg = str(exc.value)
    assert "outside" in msg and "[0, 1]" in msg, msg
    assert bad in msg, f"the refusal does not name the offending value: {msg}"
    assert "ref-correlations.csv:2" in msg, f"the refusal does not name file:line: {msg}"


def test_a_p_of_exactly_zero_still_ships_as_the_inequality(tmp_path):
    """THE CONTROL for B."""
    body = HDR + '"control","QAA","QBB",158,156,0.1723,0.0148,0.3218,0\n'
    r = _row(tmp_path, body)
    assert r["replace"] == "p < .001", r


# ----------------------------------------------------------------- C: df spelling

def test_a_reference_writing_df_as_a_float_still_matches(tmp_path):
    r = _row(tmp_path, GOOD.replace(",156,", ",156.0,"))
    assert r["replace"] == "p = .034", (
        f"a reference row written `df=156.0` was not matched to `r(156)`: {r['replace']!r}")


def test_a_reference_with_a_genuinely_different_df_still_does_not_match(tmp_path):
    """THE CONTROL for C. Numeric comparison must not become loose comparison."""
    r = _row(tmp_path, GOOD.replace(",156,", ",157,"))
    assert r["replace"] is None, (
        f"a row at df=157 was matched to a statistic printed at df=156: {r['replace']!r}")


# ----------------------------------------------------------------- D: rounding

def test_the_reference_match_rounds_half_up_like_the_rest_of_this_repository(tmp_path):
    """Python's `round()` is BANKER'S rounding: `round(0.125, 2)` is `0.12`."""
    body = HDR + '"control","QAA","QBB",158,156,0.125,0.01,0.24,0.049\n'
    r = _row(tmp_path, body, "A correlation, r(156) = .13, p < .05, 95% CI [.01, .24].")
    assert r["replace"] == "p = .049", (
        "0.125 rounds to .13 under APA and .12 under Python's banker's rounding; the "
        f"match used the second and lost the correction: {r['replace']!r}")


def test_a_row_that_rounds_elsewhere_is_still_not_matched(tmp_path):
    """THE CONTROL for D. HALF-UP must not match `0.124` to `.13`."""
    body = HDR + '"control","QAA","QBB",158,156,0.124,0.01,0.24,0.049\n'
    r = _row(tmp_path, body, "A correlation, r(156) = .13, p < .05, 95% CI [.01, .24].")
    assert r["replace"] is None, r


# ----------------------------------------------------------------- E: typographic minus

def test_a_unicode_minus_in_the_reference_is_read_as_a_minus(tmp_path):
    """U+2212 is what a spreadsheet, a LaTeX export and several R printers write."""
    body = HDR + '"control","QAA","QBB",158,156,−0.1723,-0.32,-0.01,0.03374\n'
    r = _row(tmp_path, body,
             "A correlation, r(156) = -.17, p < .05, 95% CI [-.32, -.01].")
    assert r["replace"] == "p = .034", (
        f"a row whose r is written with U+2212 was dropped: {r['replace']!r}")


def test_the_sign_is_still_load_bearing_after_the_minus_is_normalised(tmp_path):
    """A POSITIVE row must still refuse a NEGATIVE printed statistic."""
    body = HDR + '"control","QAA","QBB",158,156,0.1723,0.01,0.32,0.0231\n'
    r = _row(tmp_path, body,
             "A correlation, r(156) = -.17, p < .05, 95% CI [-.32, -.01].")
    assert r["replace"] is None, (
        "a POSITIVE reference row was matched to a NEGATIVE printed correlation — the "
        f"round-4 defect is back: {r['replace']!r}")


def test_the_citation_resolves_under_the_source_root_the_pipeline_passes(tmp_path):
    root = tmp_path / "project"
    (root / "Revision" / "02-findings").mkdir(parents=True)
    csv = root / "Revision" / "02-findings" / "ref-correlations.csv"
    csv.write_text(GOOD, encoding="utf-8")

    F = Findings()
    N.check_exact_p([SENTENCE], F,
                    ref=N.load_reference([str(csv)], source_root=str(root)))
    r = [x for x in F.rows if x["check"] == "NOT-PEXACT-01"][0]
    assert r["replace"] == "p = .034", r
    assert r["source_ref"] == "Revision/02-findings/ref-correlations.csv:2", r["source_ref"]

    import provenance
    assert provenance.unquoted([dict(r, tier=1)],
                               str(root)) == [], (
        "the citation does not resolve under the root the pipeline passes, so every "
        "correction it carries is refused")


def test_without_a_source_root_the_citation_is_absolute_and_resolves_inside_the_package(tmp_path):
    """THE CONTROL, and it corrected an assumption rather than confirming one."""
    inside = tmp_path / "pkg"
    inside.mkdir()
    csv = inside / "ref-correlations.csv"
    csv.write_text(GOOD, encoding="utf-8")
    F = Findings()
    N.check_exact_p([SENTENCE], F, ref=N.load_reference([str(csv)]))
    r = [x for x in F.rows if x["check"] == "NOT-PEXACT-01"][0]
    assert os.path.isabs(str(r["source_ref"]).rsplit(":", 1)[0]), r["source_ref"]

    import provenance
    assert provenance.unquoted([dict(r, tier=1)], str(inside)) == [], r["source_ref"]
    outside = provenance.unquoted([dict(r, tier=1)], str(tmp_path / "elsewhere"))
    assert len(outside) == 1 and "does not contain" in str(outside[0]), outside


@pytest.mark.parametrize("body", ["df;r;p\n156;-.17;.034\n", "deg;corr;pval\n1;2;3\n",
                                  "df,corr,p\n156,-.17,.034\n"])
def test_a_reference_whose_columns_are_not_recognised_is_refused(tmp_path, body):
    path = tmp_path / "ref.csv"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        N.load_reference([str(path)])
    assert "REFUSED" in str(e.value) and "no usable columns" in str(e.value)


def test_reference_rows_whose_p_is_not_a_number_are_counted(tmp_path):
    from coherence import Findings
    path = tmp_path / "ref.csv"
    path.write_text("df,r,p\n156,-.17,<.001\n157,-.18,.034\n", encoding="utf-8")
    F = Findings()
    assert list(N.load_reference([str(path)], None, F)) == [("r", "157")]
    assert "1 reference row" in F.notes[0], F.notes
