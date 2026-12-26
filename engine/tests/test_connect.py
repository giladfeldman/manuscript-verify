"""The three connectors, against small stand-ins for the tools: what they pass on, and that a failing tool is never a clean result."""
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import connect                                                   # noqa: E402
import docxtext                                                  # noqa: E402

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
BODY = ["A title with Bell (2001) in it", "We follow Smith and Lee (2010) and (Ash, 2005).", "The effect was found, t(98) = 2.10, p = .200, d = 0.42.",
        "References", "Lee, K. (2011). Another title. Journal of Things, 1, 1-2.", "Smith, J., & Lee, K. (2010). Odd title. Journal of Things, 3, 1-9. https://doi.org/10.1234/abc"]


def docx(path, body=BODY, note=None):
    p = lambda t: f"<w:p><w:r><w:t xml:space='preserve'>{t.replace('&', '&amp;')}</w:t></w:r></w:p>"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {NS}><w:body>{''.join(map(p, body))}</w:body></w:document>")
        if note:
            z.writestr("word/footnotes.xml", f"<w:footnotes {NS}><w:footnote w:id='2'>{p(note)}</w:footnote></w:footnotes>")
    return str(path)


@pytest.fixture
def doc(tmp_path):
    return docxtext.Doc(docx(tmp_path / "m.docx"))


@pytest.fixture
def libs(monkeypatch):
    monkeypatch.setattr(connect, "library", lambda name: ("file:///x", "9.9"))
    monkeypatch.setattr(connect, "rscript", lambda: "Rscript")


CITED = {"style": "author-year", "citations": 2,
         "matches": [{"raw": "Smith and Lee (2010)", "status": "matched", "reference": BODY[5]}, {"raw": "Ash, 2005", "status": "no_match", "reference": None},
                     {"raw": "Bell (2001)", "status": "ambiguous", "reference": BODY[4]}],
         "references": [{"raw": BODY[4], "doi": None, "cited": False}, {"raw": BODY[5], "doi": "10.1234/abc", "cited": True}]}


def test_citelink_reports_both_directions_and_no_guess(doc, libs, monkeypatch):
    monkeypatch.setattr(connect, "call", lambda *a: CITED)
    found, scope, undecided = connect.citelink(doc)
    assert [(f["para"], f["find"]) for f in found] == [(1, "Ash, 2005"), (4, BODY[4])]
    assert all(f["check"] == "CITE-XREF-01" and f["replace"] is None for f in found)
    assert len(undecided) == 1 and "Bell (2001)" in undecided[0]
    assert "2 citations" in scope and "2 reference entries" in scope


ENTRY = "LeBel, E., O'Neil, K., & Smith-Jones, A. (2010). Odd title. Journal of Things, 3, 1-9."


@pytest.mark.parametrize("year,entry,names,listed,check", [
    ("2011", "2010", ["LeBel", None], 3, "CITE-YEAR-01"), ("2010a", "2010", ["LeBel", None], 3, None), ("in press", "2010", ["LeBel", None], 3, None),
    ("2010", None, ["LeBel", None], 3, None), (None, "2010", ["LeBel", None], 3, None),
    ("2010", "2010", ["LeBel", None], 3, None), ("2010", "2010", ["Lebel", None], 3, "CITE-XREF-01"), ("2010", "2010", ["LeBel\u2019s", None], 3, None),
    ("2010", "2010", ["LeBel", "O\u2019Neil", "Smith\u2013Jones"], 3, None), ("2010", "2010", ["LeBel", "O'Neill", "Smith-Jones"], 3, "CITE-XREF-01"),
    ("2010", "2010", ["LeBel", "O'Neil"], 3, "CITE-XREF-01"), ("2010", "2010", ["LeBel", "O'Neil"], 2, None)])
def test_a_match_with_another_year_name_or_number_of_authors_is_a_finding(doc, libs, monkeypatch, year, entry, names, listed, check):
    m = {"raw": "Ash, 2005", "status": "matched", "reference": ENTRY, "year": year, "refYear": entry, "names": names, "listed": listed, "group": False}
    monkeypatch.setattr(connect, "call", lambda *a: {**CITED, "matches": [m], "references": [{"raw": ENTRY, "doi": None, "cited": True}]})
    assert [f["check"] for f in connect.citelink(doc)[0]] == ([check] if check else [])


@pytest.mark.parametrize("tool", ["citelink", "referencecheck"])
def test_a_reference_list_that_cannot_be_read_did_not_run_but_a_document_without_one_has_nothing_to_check(doc, libs, monkeypatch, tmp_path, tool):
    monkeypatch.setattr(connect, "call", lambda *a: {**CITED, "references": []})
    with pytest.raises(connect.NotRun):
        getattr(connect, tool)(doc)
    found, did, _ = getattr(connect, tool)(docxtext.Doc(docx(tmp_path / "s.docx", body=BODY[:3])))
    assert not found and ("nothing" in did)


def test_no_doi_at_all_is_said_and_every_entry_is_named(doc, libs, monkeypatch):
    monkeypatch.setattr(connect, "call", lambda *a: {**CITED, "references": [{**r, "doi": None} for r in CITED["references"]]})
    found, did, undecided = connect.referencecheck(doc)
    assert not found and "none with a DOI" in did and len(undecided) == 2


def test_offline_means_referencecheck_did_not_run(tmp_path, capsys):
    assert connect.main("referencecheck", ["--doc", docx(tmp_path / "m.docx"), "--json", str(tmp_path / "o.json"), "--offline"]) == 2
    assert "NOT RUN" in capsys.readouterr().out and not (tmp_path / "o.json").exists()


def test_a_footnote_is_read_before_the_body(tmp_path):
    d = docxtext.Doc(docx(tmp_path / "n.docx", note="We thank the authors (Bell, 2001)."))
    t = connect.reading_text(d)
    assert t.index("We thank") < t.index("A title") and t.endswith(BODY[5])


def row(**k):
    return {"raw_text": "t(98) = 2.10, p = .200", "status": "OK", **k}


@pytest.mark.parametrize("r,n,sev", [
    (row(), 0, None), (row(status="PASS"), 0, None), (row(status="SKIP"), 0, None), (row(status="NOTE"), 0, None),
    (row(status="ERROR"), 1, "must"), (row(status="WARN"), 1, "should"), (row(status="NEW-WORD"), 1, "should"),
    (row(status="OK", decision_error="TRUE"), 1, "must"), (row(status="NOTE", ci_check_status="INCONSISTENT"), 1, "should")])
def test_effectcheck_status_decides_what_is_a_finding(doc, libs, monkeypatch, r, n, sev):
    monkeypatch.setattr(connect, "call", lambda cmd, paras, *a: {"version": "9.9", "paras": [{"para": p["para"], "rows": [r]} for p in paras]})
    found, scope, undecided = connect.effectcheck(doc)
    assert [f["severity"] for f in found] == [sev] * n
    open_ = r["status"] in ("NOTE", "SKIP") and n == 0   # what it could not judge is neither a clean result nor lost
    assert len(undecided) == open_ and f"recomputed {0 if open_ else 1} results" in scope
    assert all(f["para"] == 2 and f["find"] == "t(98) = 2.10, p = .200" for f in found)


def test_effectcheck_that_skips_a_paragraph_did_not_run(doc, libs, monkeypatch):
    monkeypatch.setattr(connect, "call", lambda *a: {"version": "9.9", "paras": []})
    with pytest.raises(connect.NotRun):
        connect.effectcheck(doc)


@pytest.mark.parametrize("t", ["t(98) = 2.10", "F(1, 98) = 4.4", "p < .001", "p = .20", "d = −0.42", "r = .30", "χ2(1) = 5.23", "χ²(1, N = 90) = 5.2", "ηp² = .04", "η² = .04", "z = -1.96", "BF10 = 3.1", "g = 0.2"])
def test_every_printed_statistic_reaches_effectcheck(t):
    assert connect.STAT.search(f"We found support ({t}).")


CLEAN, NO_EOC = {"retraction": {"verdict": "clean"}, "complete": True}, {"issues": [], "complete": True}


@pytest.mark.parametrize("ret,eoc,n,open_", [
    (CLEAN, NO_EOC, 0, 0),
    ({"retraction": {"verdict": "flagged", "retractionType": "retraction"}, "complete": True}, NO_EOC, 1, 0),
    ({"retraction": {"verdict": "disputed"}, "complete": True}, NO_EOC, 1, 0),
    (CLEAN, {"issues": [{"description": "x"}], "complete": True}, 1, 0),
    (CLEAN, {"issues": [], "complete": False, "sourcesUnavailable": ["y"]}, 0, 1),
    (CLEAN, {"failed": "network"}, 0, 1)])
def test_retractions_concerns_and_silence_are_kept_apart(doc, libs, monkeypatch, ret, eoc, n, open_):
    monkeypatch.setattr(connect, "call", lambda cmd, *a: CITED if cmd[2] == connect.CITE_CODE else [{"n": 1, "ret": ret, "eoc": eoc}])
    found, scope, undecided = connect.referencecheck(doc)
    assert len(found) == n and all(f["para"] == 5 for f in found)
    assert sum("no DOI" in u for u in undecided) == 1 and sum("could not check" in u for u in undecided) == open_
    assert "looked up 1 DOIs of 2" in scope


@pytest.mark.parametrize("ret", [{"retraction": {"verdict": "could_not_check"}, "complete": False}, {"retraction": {"verdict": "clean"}, "complete": False}, {"failed": "offline"}])
def test_no_answer_for_any_doi_is_not_a_clean_list(doc, libs, monkeypatch, ret):
    monkeypatch.setattr(connect, "call", lambda cmd, *a: CITED if cmd[2] == connect.CITE_CODE else [{"n": 1, "ret": ret, "eoc": NO_EOC}])
    with pytest.raises(connect.NotRun):
        connect.referencecheck(doc)


def test_a_concern_that_was_found_survives_when_no_retraction_source_answers(doc, libs, monkeypatch):
    ret = {"retraction": {"verdict": "could_not_check"}, "complete": False}
    monkeypatch.setattr(connect, "call", lambda cmd, *a: CITED if cmd[2] == connect.CITE_CODE else [{"n": 1, "ret": ret, "eoc": {"issues": [{"description": "notice"}], "complete": True}}])
    found, scope, undecided = connect.referencecheck(doc)
    assert [f["what"] for f in found] == ["referencecheck: expression of concern"]
    assert "no answer about a retraction for 1" in scope and any("could not check" in u for u in undecided)


@pytest.mark.parametrize("code,why", [("raise SystemExit(3)", "exit 3"), ("pass", "exit 0"), ("import sys; open(sys.argv[2], 'w').write('{')", "no readable"), ("import time; time.sleep(60)", "did not finish")])
def test_a_program_that_gives_nothing_usable_did_not_run(code, why):
    with pytest.raises(connect.NotRun, match=why):
        connect.call([sys.executable, ".py", code], {}, 5, "x")


def test_a_program_that_is_not_installed_did_not_run():
    with pytest.raises(connect.NotRun, match="was not found"):
        connect.call(["no-such-program-anywhere", ".py", ""], {}, 5, "x")


@pytest.mark.parametrize("program", ["cites_citelink", "refs_referencecheck"])
def test_a_missing_tool_exits_2_and_writes_no_result(tmp_path, program):
    cfg, out = tmp_path / "config.yaml", tmp_path / "o.json"
    cfg.write_text(f"citelink: {(tmp_path / 'none').as_posix()}\nreferencecheck: {(tmp_path / 'none').as_posix()}\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(TOOLS / f"{program}.py"), "--doc", docx(tmp_path / "m.docx"), "--json", str(out)], capture_output=True, text=True,
                       encoding="utf-8", env={**os.environ, "MV_CONFIG": str(cfg)}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 2 and "NOT RUN" in r.stdout and "not installed" in r.stdout and not out.exists()
