"""MV_ITEM_LIST=<path> tests another copy."""
import importlib.util
import json
import os
import sys
import zipfile

import pytest
import yaml

HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin")
sys.path.insert(0, HERE)
import open_read as R   # noqa: E402

spec = importlib.util.spec_from_file_location("item_list", os.environ.get("MV_ITEM_LIST") or os.path.join(HERE, "item_list.py"))
I = importlib.util.module_from_spec(spec)
sys.modules["item_list"] = I
spec.loader.exec_module(I)
NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def par(t):
    return t if t.startswith("<w:p>") else f'<w:p><w:r><w:t xml:space="preserve">{t}</w:t></w:r></w:p>'


def table(*rows):
    return "<w:tbl>" + "".join("<w:tr>" + "".join(f"<w:tc>{par(c)}</w:tc>" for c in r) + "</w:tr>" for r in rows) + "</w:tbl>"


def docx(path, *body):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml", f"<w:document {NS}><w:body>" + "".join(b if b.startswith("<w:tbl>") else par(b) for b in body) + "</w:body></w:document>")
    return str(path)


def change(before, old, new, after):
    return (f'<w:p><w:r><w:t xml:space="preserve">{before}</w:t></w:r><w:del w:id="1"><w:r><w:delText xml:space="preserve">{old}</w:delText></w:r></w:del>'
            f'<w:ins w:id="2"><w:r><w:t xml:space="preserve">{new}</w:t></w:r></w:ins><w:r><w:t xml:space="preserve">{after}</w:t></w:r></w:p>')


# F(1, 210) = 98.31 -> .32, 95% [.22, .41], 90% [.24, .40]; F(1, 210) = 52.47 -> .20, 95% [.11, .29], 90% [.13, .28]
HEAD = ["", "F", "df", "\u03b72 [95%CI]"]
ROWS = [["QAA", "98.3", "1,210", ".32 [.22, .41]"], ["Mind", "52.47", "1,210", ".20 [.11, .29]"]]


OUTPUT = ["QAA 1 210 98.31 .32\nMind 1 210 52.47 .20\nN = 212"]


def judged(tmp_path, *body, output=OUTPUT, target=()):
    d = {"main": I.Doc(docx(tmp_path / "m.docx", *body))}
    out = I.judge_intervals(d, I.ours(output, target))
    return d["main"], out, [(e["find"], e["replace"]) for r in out if r["kind"] == "certain" for e in I.interval_edits(r, d["main"], "m.docx")]


def test_a_table_moves_to_90_whole(tmp_path):
    _, out, e = judged(tmp_path, "Table 1", table(HEAD, *ROWS), "Note. CI = 95% confidence intervals.")
    assert [r["kind"] for r in out] == ["certain"]
    assert e == [("[.22, .41]"[1:], ".24, .40]"), (".11, .29]", ".13, .28]"), ("95% confidence intervals", "90% confidence intervals"), ("95%CI", "90%CI")] or \
        set(e) == {(".22, .41]", ".24, .40]"), (".11, .29]", ".13, .28]"), ("95% confidence intervals", "90% confidence intervals"), ("95%CI", "90%CI")}


@pytest.mark.parametrize("bad", [["Mind", "52.47", "1,210", ".20 [.10, .30]"], ["Mind", "52.47", "1,210", ".45 [.11, .29]"], ["Mind", "", "", ".20 [.11, .29]"]])
def test_one_doubtful_row_stops_the_whole_column(tmp_path, bad):   # a 90% header over 95% bounds would be a new error
    _, out, e = judged(tmp_path, "Table 1", table(HEAD, ROWS[0], bad))
    assert [r["kind"] for r in out] == ["comment"] and not e


def test_a_note_shared_with_other_intervals_does_not_move(tmp_path):
    rows = [["", "F", "df", "\u03b72 [CI]", "d [CI]"], ["QAA", "98.3", "1,210", ".32 [.22, .41]", "1.2 [1.0, 1.5]"]]
    _, out, e = judged(tmp_path, "Table 1", table(*rows), "Note. CI = 95% confidence intervals.")
    assert [r["kind"] for r in out] == ["comment"] and not e


def test_the_abstract_takes_its_bounds_from_the_table(tmp_path):
    _, out, e = judged(tmp_path, "We found support (original: \u03b72 = .18, 90% CI [.031, .39]; replication: \u03b72 = 0.32, 90% CI [.22, .41]).", "Table 1", table(HEAD, *ROWS))
    assert ("90% CI [.22, .41]", "90% CI [.24, .40]") in e
    assert not any(".024" in a for a, _ in e)


def test_prose_with_its_own_f(tmp_path):
    _, _, e = judged(tmp_path, "An effect, F(1, 210) = 52.47, p &lt; .001, \u03b72p = .20, 95% CI [.11, .29].")
    assert e == [("95% CI [.11, .29]", "90% CI [.13, .28]")]


def test_one_paragraph_keeps_one_level(tmp_path):
    _, _, e = judged(tmp_path, "F(1, 210) = 52.47, \u03b72 = .20, 95% CI [.11, .29], and F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.10, .50].")
    assert e == []


def test_a_correlation_is_left_alone(tmp_path):
    _, out, _ = judged(tmp_path, "r(210) = .30, 95% CI [.20, .40].", "beta = .30, 95% CI [.20, .40]")
    assert out == []


def test_wrong_label_only(tmp_path):
    _, _, e = judged(tmp_path, "F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.24, .40].")
    assert e == [("95% CI [.24, .40]", "90% CI [.24, .40]")]


def test_values_and_lookup():
    assert I.values("p = .05, M = 3.40 (12.5%), https://doi.org/10.1037/1.23 and R 4.1.2, 1,234.5") == [".05", "3.40", "12.5", "1234.5"]
    p = I.Pile(["0.125 and 3.396 and 1e-04"])
    assert p.has("12.5") and p.has("3.40") and p.has(".13") and not p.has("3.41") and not p.has(".20")


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MV_READS_ROOT", str(tmp_path / "reads"))
    monkeypatch.setattr(I, "run_checkers", lambda out, pk, files, fetch: [])
    m = docx(tmp_path / "main.docx", "We recruited 100 people.", "The mean was 5.27 and the odds were 1.19.", "F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41].")
    (tmp_path / "out.txt").write_text("N = 100\nmean 5.268 df 210 F 98.31 es .32 lo .2214 hi .4101\nodds ratio 1.31\n", encoding="utf-8")

    class W:
        out, tmp = str(tmp_path / "run" / "reads"), tmp_path

        def go(self, tool, *argv):
            rc = tool.main([argv[0], "--out", self.out, *map(str, argv[1:])])
            return rc, capsys.readouterr().out

        def start(self, *findings, kinds=("plain", "plain"), statuses=("ok", "ok"), target=False):
            t = ["--no-target", "none"]
            if target:
                (tmp_path / "orig.txt").write_text("the original " * 30, encoding="utf-8")
                t = ["--target", tmp_path / "orig.txt"]
            assert self.go(R, "prepare", "--main", m, "--analysis", tmp_path / "out.txt", *t)[0] == 0
            p = os.path.join(self.out, "state.json")
            s = json.load(open(p))
            s["reads"] = [{"name": f"r{n + 1}", "pid": 0, "model": "opus", "kind": k} for n, k in enumerate(kinds)]
            s.update(wanted=len(kinds), wanted_plain=2)
            json.dump(s, open(p, "w"))
            opens = [e for f in s["files"] for e in ({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f["text"], "name": "Read", "input": {"file_path": f["text"]}}]}},
                                                     {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f["text"], "content": "x"}]}})] + [{"type": "result", "result": "done"}]
            for n, st in enumerate(statuses, 1):   # the first read has every finding, the others found nothing
                d = os.path.join(s["root"], f"r{n}")
                os.makedirs(os.path.join(d, "work"))
                R.dump({"findings": [{"class": "number", "severity": "must", "doc": "main", "evidence": "out.txt", "confidence": "high", **f} for f in findings] if n == 1 else [],
                        "coverage": {"examined": ["main.docx"]}}, os.path.join(d, "work", "FINDINGS.yaml"))
                with open(os.path.join(d, "stream.jsonl"), "w", encoding="utf-8") as fh:
                    fh.write("".join(json.dumps(e) + "\n" for e in opens))
                json.dump({"rc": 0 if st == "ok" else 2, "seconds": 1}, open(os.path.join(d, "done.json"), "w"))
            self.go(R, "collect")
            assert self.go(I, "make")[0] == 0
            return yaml.safe_load(open(os.path.join(self.out, "items.yaml"), encoding="utf-8"))

        def build(self, dec, items=None, *extra):
            if items is not None:
                R.dump(items, os.path.join(self.out, "items-decisions.yaml"))
            p = tmp_path / "d.yaml"
            dec = {"decided_by": "opus", **dec}
            R.dump(dec, str(p))
            a = type("A", (), {"out": self.out, "decisions": str(p)})
            pool, _, D, errs = R.plan(a)
            for kind, need in (("second", "needs_second"), ("covered", "needs_cover"), ("wording", "needs_words")):
                json.dump({i: {"verdict": "AGREE", "reason": "", "model": "sonnet", "digest": R.digest(i, w, R.group(i, D, pool))} for i, w in D.get(need, {}).items()}, open(os.path.join(self.out, kind + ".json"), "w"))
            return self.go(R, "build", "--decisions", p, *extra)

        def final(self):
            return yaml.safe_load(open(os.path.join(self.out, "FINDINGS-FINAL.yaml"), encoding="utf-8"))
    return W()


ODDS = {"where": "para 1", "quote": "the odds were 1.19", "claim": "the output gives 1.31", "fix": "1.19 -> 1.31"}
DONE = {"numbers": [{"items": ["N-main-p1"], "finding": "R1-001"}]}


def test_an_undecided_number_stops_the_build(run):
    it = run.start(ODDS)
    assert [x["open"] for x in it["numbers"] if x["open"]] == [["1.19 (para 1)"]]
    rc, out = run.build({"confirmed": ["R1-001"]})
    assert rc == 1 and "nobody decided on 1.19" in out
    rc, out = run.build({"confirmed": ["R1-001"]}, DONE)
    assert rc == 0, out


def test_no_item_list_no_build(run):
    run.start(ODDS)
    os.remove(os.path.join(run.out, "items.yaml"))
    rc, out = run.build({"confirmed": ["R1-001"]})
    assert rc == 1 and "item_list.py make" in out


@pytest.mark.parametrize("entry, says", [
    ({"source_file": "01-manuscript/main.txt", "quote": "the odds were 1.19"}, "never the manuscript"),   # it would prove itself
    ({"source_file": "02-analysis/out.txt", "quote": "odds ratio 1.31"}, "does not hold 1.19"),
    ({"source_file": "02-analysis/out.txt", "quote": "odds ratio 1.19"}, "not on one line"),
    ({"finding": "R1-002"}, "does not mention 1.19"),
    ({"finding": "R9-001"}, "there is no finding"),
    ({"values": ["1.19"]}, "exactly one of"),
])
def test_an_answer_has_to_hold(run, entry, says):
    run.start(ODDS, {"where": "para 1", "quote": "The mean was 5.27", "claim": "unrelated", "fix": "5.27 -> 5.268"})
    rc, out = run.build({"confirmed": ["R1-001", "R1-002"]}, {"numbers": [{"items": ["N-main-p1"], **entry}]})
    assert rc == 1 and says in out, out


def test_blocked_is_legal_and_the_report_says_so(run):
    run.start(ODDS)
    rc, out = run.build({"confirmed": ["R1-001"]}, {"numbers": [{"items": ["N-main-p1"], "blocked": "no output for it"}]})
    assert rc == 0 and "at most PARTIAL" in out
    assert "NOT CHECKED 1" in open(os.path.join(run.out, "COVERAGE.md"), encoding="utf-8").read()


def test_the_interval_rule_ships_by_itself_and_cannot_be_set_aside(run):
    run.start(ODDS)
    rc, out = run.build({"confirmed": ["R1-001"]}, {**DONE, "intervals": {"E-main-2": {"reject": "95% is conventional"}}})
    assert rc == 1 and "not set aside" in out
    rc, out = run.build({"confirmed": ["R1-001"]}, DONE)
    f = next(x for x in run.final()["findings"] if x["from"] == ["interval rule"])
    assert rc == 0 and f["ship"] == "tracked" and f["actions"][0]["code_edit"]["replace"] == "90% CI [.24, .40]"


def test_a_read_that_wants_95_for_eta_is_refused(run):
    for fix in ("\u03b72 = .32, 90% CI -> \u03b72 = .32, 95% CI", "'90% CI' -> '95% CI' at every occurrence"):
        run.start(ODDS, {"where": "para 2", "quote": "95% CI [.22, .41]", "claim": "label", "fix": fix})
        rc, out = run.build({"confirmed": ["R1-001", "R1-002"]}, DONE)
        assert rc == 1 and "turns 90% into 95%" in out
        R.main(["clean", "--out", run.out])
        import shutil
        shutil.rmtree(run.out)


def test_a_finding_about_the_same_intervals_is_linked(run):
    run.start(ODDS, {"where": "para 2", "quote": "\u03b72 = .32, 95% CI [.22, .41]", "claim": "eta-squared takes a 90% interval", "fix": "\u03b72 95% CI [.22, .41] -> 90% CI [.24, .40]"})
    dec = {"confirmed": ["R1-001", "R1-002"]}
    rc, out = run.build(dec, DONE)
    assert rc == 1 and "about the same intervals" in out
    rc, out = run.build(dec, {**DONE, "intervals": {"E-main-2": {"finding": "R1-002"}}})
    assert rc == 0, out
    f = next(x for x in run.final()["findings"] if "R1-002" in x["from"])
    assert rc == 0 and [bool(a.get("code_edit")) for a in f["actions"]] == [False, True]
    rc, out = run.build({"confirmed": ["R1-001"], "unsettled": [{"id": "R1-002", "why": "authors choose"}]}, {**DONE, "intervals": {"E-main-2": {"finding": "R1-002"}}})
    assert rc == 1 and "this is settled" in out


def test_a_new_number_needs_a_source(run):
    run.start({**ODDS, "fix": "1.19 -> 1.42"})
    rc, out = run.build({"confirmed": ["R1-001"]}, DONE)
    assert rc == 1 and "1.42 in its correction is in no source" in out
    os.makedirs(os.path.join(run.out, "..", "computed"), exist_ok=True)
    open(os.path.join(run.out, "..", "computed", "odds.txt"), "w").write("odds 1.4213\n")
    assert run.build({"confirmed": ["R1-001"]}, DONE)[0] == 0


def checks(run, *rows):
    p = os.path.join(run.out, "items.yaml")
    it = yaml.safe_load(open(p, encoding="utf-8"))
    it["checks"] = [{"id": f"C-main-not{n:03d}", "doc": "main", "check": "NOT-SPACE-01", "severity": "should", "para": 1, "find": "mean was", "replace": "mean is", "what": "w", "why": "y", "evidence": "e",
                     "edit": {"find": "mean was", "replace": "mean is", "occurrence": 1, "layer": "1-notation"}, **r} for n, r in enumerate(rows, 1)]
    R.dump(it, p)


def test_checker_proposals_are_decided_by_rule_with_exceptions(run):
    run.start(ODDS)
    checks(run, {}, {}, {"check": "COH-XREF-01", "id": "C-main-coh001", "edit": None, "replace": None})
    rc, out = run.build({"confirmed": ["R1-001"]}, DONE)
    assert rc == 1 and out.count("nobody decided: accept") == 3
    rc, out = run.build({"confirmed": ["R1-001"]}, {**DONE, "checks": {"NOT-SPACE-01": "accept", "COH-XREF-01": "accept"}})
    assert rc == 1 and "cannot be accepted" in out
    rc, out = run.build({"confirmed": ["R1-001"]}, {**DONE, "checks": {"NOT-SPACE-01": "accept", "C-main-not002": {"reject": "a quotation"}, "COH-XREF-01": {"reject": "the table is in the supplement"}}})
    assert rc == 0, out
    assert "Changed by code: 1; handled by a finding: 0; shipped as a comment: 0; rejected with a reason: 2" in run.final()["coverage"]["block"]


def test_a_checker_that_did_not_run_is_an_item(run, monkeypatch):
    monkeypatch.setattr(I, "run_checkers", lambda *a: [{"doc": "main", "name": "main", "checker": "notation", "ran": False, "stem": "", "why": "SyntaxError"}])
    run.start(ODDS)
    assert "X-main-notation" in run.build({"confirmed": ["R1-001"]}, DONE)[1]
    rc, out = run.build({"confirmed": ["R1-001"]}, {**DONE, "not_run": {"X-main-notation": {"blocked": "broken"}}})
    assert rc == 0 and "at most PARTIAL" in out and "NOT RUN: main-notation" in run.final()["coverage"]["block"]


def deliver(run, *body):
    """edits + a hand-made copy -> what `delivered` says about it."""
    run.start(ODDS)
    assert run.build({"confirmed": ["R1-001"]}, DONE)[0] == 0
    c = docx(run.tmp / "main-AI.docx", *body)
    return I.check_copies(run.out, {c: {}})


GOOD = ["We recruited 100 people.", change("The mean was 5.27 and the odds were ", "1.19", "1.31", "."), change("F(1, 210) = 98.31, \u03b72 = .32, ", "95% CI [.22, .41]", "90% CI [.24, .40]", ".")]


def test_a_good_copy_passes(run):
    assert deliver(run, *GOOD) == []


@pytest.mark.parametrize("last, says", [
    (change("F(1, 210) = 98.31, \u03b72 = .32, ", "95%", "90%", " CI [.22, .41]."), "not the 90% interval"),   # relabelled, not recomputed
    ("F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41].", "does not read"),                                   # came as a comment only
    (change("F(1, 210) = 98.31, \u03b72 = .32, 95% CI [", ".22", ".24", ", .41]."), "labelled 95%"),
])
def test_a_wrong_copy_is_refused(run, last, says):
    errs = deliver(run, *GOOD[:2], last)
    assert any(says in e for e in errs), errs


def test_edits_are_written_once_and_clashes_are_named(run):
    run.start(ODDS)
    assert run.build({"confirmed": ["R1-001"]}, DONE)[0] == 0
    p = str(run.tmp / "edits.yaml")
    R.dump([{"id": "F-001-a-m2", "find": "95% CI [.22, .41]", "replace": "x"}], p)
    for _ in range(2):
        rc, out = run.go(I, "edits", "--doc", "main", "--into", p)
        assert rc == 0 and "touch the same words" in out
    e = yaml.safe_load(open(p, encoding="utf-8"))
    assert len(e) == 2 and e[1]["occurrence"] == 1 and "code_edit" not in e[1]


def test_a_paper_without_its_original_has_to_say_so(run):
    rc, out = run.go(R, "prepare", "--main", run.tmp / "main.docx")
    assert rc == 1 and "--no-target" in out


def seats(run, monkeypatch, *argv):
    seen = []
    monkeypatch.setattr(R, "launch", lambda root, name, names, model, brief, computed=None: seen.append((name, model, os.path.basename(brief))) or {"name": name, "pid": 0, "started": 0, "model": model, "effort": "high"})
    rc, out = run.go(R, "start", *argv)
    return rc, seen


def test_the_original_gets_its_own_read(run, monkeypatch):
    (run.tmp / "orig.txt").write_text("original " * 50, encoding="utf-8")
    run.go(R, "prepare", "--main", run.tmp / "main.docx", "--target", run.tmp / "orig.txt")
    rc, seen = seats(run, monkeypatch, "--n", "3")
    assert seen == [("r1", "opus", "brief.md"), ("r2", "sonnet", "brief.md"), ("r3", "opus", "brief.md"), ("r4", "opus", "brief-original.md")]
    s = R.state(run.out)
    assert s["wanted"] == 4 and s["wanted_plain"] == 3
    b = open(os.path.join(s["root"], "brief-original.md"), encoding="utf-8").read()
    assert "every single thing the submission says about the article it replicates" in " ".join(b.split()) and "{{" not in b and R.SHARED in b
    # a refused original read is replaced by an original read, not by a plain one
    R.dump({"reads": [{"read": f"r{n}", "asked": "opus", "kind": "original" if n == 4 else "plain", "status": "refused: x" if n == 4 else "ok"} for n in range(1, 5)]}, os.path.join(run.out, "reads.yaml"))
    assert seats(run, monkeypatch, "--add", "--n", "1")[1] == [("r5", "opus", "brief-original.md")]


def test_a_read_count_is_kept_as_asked(run, monkeypatch):
    (run.tmp / "orig.txt").write_text("original " * 50, encoding="utf-8")
    run.go(R, "prepare", "--main", run.tmp / "main.docx", "--target", run.tmp / "orig.txt")
    assert len(seats(run, monkeypatch, "--n", "1")[1]) == 1


def test_plain_reads_do_not_stand_in_for_the_original(run):
    run.start(ODDS, kinds=("plain", "plain", "original", "plain"), statuses=("ok", "ok", "refused: died", "ok"), target=True)
    p = os.path.join(run.out, "reads.yaml")
    d = R.load(p)
    d["wanted"] = 3
    R.dump(d, p)
    rc, out = run.build({"confirmed": ["R1-001"]}, DONE)
    assert rc == 1 and "refused" in out


@pytest.mark.parametrize("content, want", [([{"type": "image"}], "3 of its 12 pages opened as images"), ([{"type": "text", "text": "x"}], None), ("x", None)])
def test_opened_as_pages_is_read_from_the_log(tmp_path, content, want):
    p = tmp_path / "s.jsonl"
    ev = [{"message": {"content": [{"type": "tool_use", "id": "a", "name": "Read", "input": {"file_path": "C:\\w\\04-target-article\\O.pdf", "pages": "2-4"}}]}},
          {"message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": content}]}}]
    p.write_text("\n".join(map(json.dumps, ev)), encoding="utf-8")
    assert R.pages_seen(str(p), [{"role": "target", "pdf": "04-target-article/O.pdf", "pages": 12}]) == want


# ---------------------------------------------------------------- overlaps between code's changes
def test_leading_zeros_go_with_the_interval(tmp_path):
    _, _, e = judged(tmp_path, "F(1, 210) = 98.31, \u03b72 = 0.32, 95% CI [0.22, 0.41].")
    assert e == [("95% CI [0.22, 0.41]", "90% CI [.24, .40]")]
    _, _, e = judged(tmp_path, "F(1, 210) = 98.31, \u03b72 = 0.32, 95% CI [0.24, 0.40].")
    assert e == [("95% CI [0.24, 0.40]", "90% CI [.24, .40]")]


def test_italics_on_words_a_session_rewrites_are_folded(run):
    run.start(ODDS)
    checks(run, {"check": "NOT-ITALIC-01", "find": "mean", "replace": None, "edit": {"find": "mean", "format": "italic", "occurrence": 1, "layer": "1-notation"}})
    rc, out = run.build({"confirmed": ["R1-001"]}, {**DONE, "checks": {"NOT-ITALIC-01": "accept"}})
    assert rc == 0, out
    p = str(run.tmp / "e.yaml")
    R.dump([{"id": "F-001-a-m1", "find": "The mean was", "replace": "The average was", "occurrence": 1}], p)
    rc, out = run.go(I, "edits", "--doc", "main", "--into", p)
    assert rc == 0 and "left out there" in out
    assert not any(e.get("format") for e in yaml.safe_load(open(p, encoding="utf-8")))
    assert list(json.load(open(os.path.join(run.out, "folded-main.json"))).values()) == ["F-001-a-m1"]


# ---------------------------------------------------------------- found in review, each reproduced first
@pytest.mark.parametrize("body", [
    ("Table 1", table(HEAD, ROWS[0], ["Mind", "52.47", "1,210", ".20 [.11\u2013.29]"])),
    ("Table 1", table(["", "F", "df", "\u03b72 [CI]", "d", "CI"], ["a", "98.3", "1,210", ".32 [.22, .41]", "1.25", "[1.0, 1.5]"]), "Note. CI = 95% confidence intervals."),
    ("Table 1", table(["", "F", "df", "\u03b72 [CI]", "d", "LL", "UL"], ["a", "98.3", "1,210", ".32 [.22, .41]", "1.25", "1.0", "1.5"]), "Note. CI = 95% confidence intervals."),
    ("Table 1. Results reported in the original article", table(HEAD, *ROWS)),
    ("Table 1", table(["Original study", "", "", ""], HEAD, *ROWS)),
    ("Smith et al. (2010) reported F(1, 210) = 52.47, p &lt; .001; \u03b72p = .20, 95% CI [.11, .29].",),
    ("The original study, which this replication follows, reported F(1, 210) = 52.47, \u03b72p = .20, 95% CI [.11, .29].",),
    ("Smith and Jones reported F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41] (Smith &amp; Jones, 2006).",),
    ("Smith (2010) tested this. They found F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41].",),
])
def test_another_work_or_another_statistic_is_never_rewritten(tmp_path, body):
    _, out, e = judged(tmp_path, *body)
    assert [r["kind"] for r in out] == ["comment"] and not e


@pytest.mark.parametrize("body", ["Unlike Smith (2010), we found F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41].",
                                  "Smith (2010) tested this. In our replication, F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41]."])
def test_our_own_result_beside_a_citation_still_moves(tmp_path, body):
    assert judged(tmp_path, body)[2] == [("95% CI [.22, .41]", "90% CI [.24, .40]")]


def test_link_states():   # links.py answers [status, address, network error, did a second request fail too]
    f = I.link_state
    assert (f([200, "u", False, True]), f([404, "u", False, True]), f([403, "u", False, None])) == ("working", "dead", "closed to programs, so not confirmed")
    assert {f([404, "u", False, False]), f([404, "u", False, None]), f([None, "", True, True]), f([503, "u", False, None]), f("UNVERIFIED")} == {"NOT FETCHED"}


def test_percent_form_only_where_percentages_are_printed(run):
    p = I.Pile(["0.0527"])
    assert p.has("5.27") and not p.has("5.27", False)


def test_a_finding_that_only_quotes_a_number_does_not_cover_it(run):
    run.start({**ODDS, "quote": "The mean was 5.27 and the odds were 1.19", "claim": "the sentence is unclear", "fix": "say which odds"})
    rc, out = run.build({"confirmed": ["R1-001"]}, DONE)
    assert rc == 1 and "does not mention 1.19" in out


def test_an_open_question_is_not_called_a_correction(run):
    run.start(ODDS)
    rc, out = run.build({"confirmed": [], "unsettled": [{"id": "R1-001", "why": "two outputs"}]}, DONE)
    assert rc == 0, out
    assert "named in a correction 0, put to the authors as an open question 1" in run.final()["coverage"]["block"]


def test_a_figure_needs_a_finding_about_that_figure(run):
    run.start(ODDS)
    p = os.path.join(run.out, "items.yaml")
    it = yaml.safe_load(open(p, encoding="utf-8"))
    it["figures"] = [{"id": "G-main-9", "doc": "main", "para": 9, "file": "x", "caption": "Figure 2. Means"}]
    R.dump(it, p)
    rc, out = run.build({"confirmed": ["R1-001"]}, {**DONE, "figures": {"G-main-9": {"finding": "R1-001"}}})
    assert rc == 1 and "does not speak of this figure" in out
    rc, out = run.build({"confirmed": ["R1-001"]}, {**DONE, "figures": {"G-main-9": {"looked": "bars against out.txt"}}})
    assert rc == 0 and "its word, not checked by code" in run.final()["coverage"]["block"]


@pytest.mark.parametrize("bounds, ok", [("[.03, .39]", True), ("[.04, .39]", False)])
def test_quoting_the_originals_interval_right_is_allowed(run, bounds, ok):
    (run.tmp / "orig.txt").write_text("the original " * 30, encoding="utf-8")
    run.start(ODDS, {"where": "para 2", "quote": "95% CI [.22, .41]", "claim": "misquoted original", "fix": f"\u03b72, 90% CI {bounds} -> \u03b72, 95% CI {bounds}"}, target=True)
    t = os.path.join(R.state(run.out)["root"], "package", "04-target-article", "orig.txt")
    os.makedirs(os.path.dirname(t), exist_ok=True)
    open(t, "a").write(" F(1, 210) eta 95% CI [.03, .39]")
    rc, out = run.build({"confirmed": ["R1-001", "R1-002"]}, DONE)
    assert ("turns 90% into 95%" not in out) == ok


def test_a_file_that_is_no_copy_is_refused(run):   # it used to be skipped in silence
    errs = deliver(run, "Something else.", "Entirely.", "Different text here.")
    assert any("not a copy of any document" in e for e in errs)


def test_the_authors_own_open_changes_do_not_hide_a_copy(run):
    run.start(ODDS)
    assert run.build({"confirmed": ["R1-001"]}, DONE)[0] == 0
    pk, files = I.documents(run.out)
    mine = change("We recruited ", "90", "100", " people.")
    docx(os.path.join(pk, files[0]["docx"]), mine, "The mean was 5.27 and the odds were 1.19.", "F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41].")
    bad = docx(run.tmp / "c-AI.docx", mine, GOOD[1], change("F(1, 210) = 98.31, \u03b72 = .32, ", "95%", "90%", " CI [.22, .41]."))
    errs = I.check_copies(run.out, {bad: {}})
    assert any("not the 90% interval" in e for e in errs) and not any("not a copy" in e for e in errs)


def test_correcting_only_the_effect_size_is_allowed(tmp_path, run):
    errs = deliver(run, *GOOD[:2], change("F(1, 210) = 98.31, \u03b72 = ", ".32", ".33", ", 95% CI [.22, .41]."))
    assert not any("labelled 95%" in e for e in errs)


def test_a_second_supplementary_is_an_item(run):
    a, b = docx(run.tmp / "s1.docx", "One."), docx(run.tmp / "s2.docx", "Odds 9.99.")
    assert run.go(R, "prepare", "--main", run.tmp / "main.docx", "--supp", a, b, "--no-target", "none")[0] == 0
    assert run.go(I, "make")[0] == 0
    it = yaml.safe_load(open(os.path.join(run.out, "items.yaml"), encoding="utf-8"))
    assert [x["id"][:16] for x in it["not_run"]] == ["X-supplementary-"]


def test_a_note_that_mentions_the_original_in_passing_does_not_stop_the_change(tmp_path):
    _, _, e = judged(tmp_path, "Table 1", table(HEAD, *ROWS), "Note. The hypotheses of this replication are those of the original study.")
    assert len(e) == 3


def test_a_sheet_answers_its_pictures_except_those_answered_alone(run):   # a supplement can have dozens of small plots
    pytest.importorskip("PIL")
    from PIL import Image
    run.start(ODDS)
    os.makedirs(os.path.join(run.out, "figures"), exist_ok=True)
    figs = []
    for n in range(8):
        f = os.path.join(run.out, "figures", f"{n}.png")
        Image.new("RGB", (300, 200), "blue").save(f)
        figs.append({"id": f"G-main-{n}", "doc": "main", "para": n, "file": f, "caption": f"Figure {n}. Plot"})
    I.sheets(run.out, figs)
    assert [f["sheet"] for f in figs] == ["sheet-1"] * 6 + ["sheet-2"] * 2 and os.path.isfile(os.path.join(run.out, "figures", "sheet-2.png"))
    p = os.path.join(run.out, "items.yaml")
    it = yaml.safe_load(open(p, encoding="utf-8"))
    it["figures"] = figs
    R.dump(it, p)
    rc, out = run.build({"confirmed": ["R1-001"]}, {**DONE, "figures": {"sheet-1": {"looked": "bars against Table 1"}, "G-main-3": {"blocked": "unreadable"}}})
    assert rc == 1 and "G-main-6: nobody" in out and "G-main-2: nobody" not in out
    rc, out = run.build({"confirmed": ["R1-001"]}, {**DONE, "figures": {"sheet-1": {"looked": "bars against Table 1"}, "G-main-3": {"blocked": "unreadable"}, "G-main-6, G-main-7": {"looked": "line against Table 2"}}})
    assert rc == 0 and "opened and compared 7" in run.final()["coverage"]["block"]


PLAIN = "The effect was F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41]."


@pytest.mark.parametrize("output, target, moves", [(OUTPUT, [], True), ([], [], False), (["F 98.31\ndf 210"], [], False), (OUTPUT, ["they found F(1, 210) = 98.31, p < .01"], False)])
def test_only_a_proven_own_result_moves(tmp_path, output, target, moves):
    assert bool(judged(tmp_path, PLAIN, output=output, target=target)[2]) == moves


@pytest.mark.parametrize("cell", [".20 [.11\u2014.29]", ".20 [.11, .29*]", ".20 (LL .11)", ".20"])
def test_any_cell_with_a_digit_left_over_stops_the_column(tmp_path, cell):
    assert judged(tmp_path, "Table 1", table(HEAD, ROWS[0], ["Mind", "52.47", "1,210", cell]))[2] == []


def test_whole_number_intervals_under_the_same_note(tmp_path):
    t = table(["", "F", "df", "\u03b72 [CI]", "RT"], ["a", "98.3", "1,210", ".32 [.22, .41]", "512 [480, 544]"])
    assert judged(tmp_path, "Table 1", t, "Note. CI = 95% confidence intervals.")[2] == []


def test_a_ci_level_is_not_a_percentage(run):
    m = docx(run.tmp / "main.docx", "The mean was 5.27, 95% CI [5.11, 5.43].")
    (run.tmp / "out.txt").write_text("p 0.0527 0.0511 0.0543\n", encoding="utf-8")
    assert run.go(R, "prepare", "--main", m, "--analysis", run.tmp / "out.txt", "--no-target", "none")[0] == 0
    assert run.go(I, "make")[0] == 0
    assert len(yaml.safe_load(open(os.path.join(run.out, "items.yaml"), encoding="utf-8"))["numbers"][0]["open"]) == 3


def test_a_finding_in_the_other_document_does_not_cover_a_number(run):
    run.start({**ODDS, "doc": "supplementary"})
    rc, out = run.build({"confirmed": ["R1-001"]}, DONE)
    assert rc == 1 and "about the other document" in out


def test_an_original_90_interval_owes_nothing(tmp_path):
    assert judged(tmp_path, "Smith (2010) reported F(1, 59) = 9.43, \u03b72 = .14, 90% CI [.02, .28].")[1] == []


def test_the_word_their_does_not_hide_a_wrong_change(run):   # `credited` may stop code from writing, never from checking
    errs = deliver(run, *GOOD[:2], change("Participants rated their mood, F(1, 210) = 98.31, \u03b72 = .32, ", "95% CI [.22, .41]", "95% CI [.10, .50]", "."))
    assert any("labelled 95%" in e for e in errs)


def test_a_reply_letter_copy_is_recognised(run):
    rep = docx(run.tmp / "reply.docx", "We thank the reviewers.", "We changed Table 2.", "Sincerely, the authors.")
    assert run.go(R, "prepare", "--main", run.tmp / "main.docx", "--reply", rep, "--no-target", "none")[0] == 0
    R.dump({"findings": []}, os.path.join(run.out, "FINDINGS-FINAL.yaml"))
    c = docx(run.tmp / "reply-AI.docx", "We thank the reviewers.", change("We changed Table ", "2", "3", "."), "Sincerely, the authors.")
    assert I.check_copies(run.out, {c: {}}) == []


# ---------------------------------------------------------------- the connected tools
FAKE = """import argparse, json, sys
ap = argparse.ArgumentParser(); ap.add_argument("--doc"); ap.add_argument("--json"); ap.add_argument("--emit-edits"); ap.add_argument("--companion", action="append")
ap.add_argument("--resolve", action="store_true"); ap.add_argument("--offline", action="store_true")
a = ap.parse_args()
if a.offline: print("NOT RUN: offline"); sys.exit(2)
json.dump({"tool": "NAME", "did": "looked at 3 things", "findings": [], "undecided": ["one"]} if "NAME" else {"findings": []}, open(a.json, "w"))
"""


@pytest.mark.parametrize("skip,fetch,ran,missing", [([], True, 3, 0), (["citelink"], True, 2, 0), ([], False, 2, 1)])
def test_connected_tools_run_unless_switched_off_and_never_disappear(tmp_path, monkeypatch, skip, fetch, ran, missing):
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in I.CHECKERS:
        (tools / f"{name}.py").write_text(FAKE.replace("NAME", ""), encoding="utf-8")
    for tool, name in I.CONNECTED.items():
        (tools / f"{name}.py").write_text(FAKE.replace("NAME", tool), encoding="utf-8")
    monkeypatch.setattr(I.R, "ENGINE", str(tools))
    real = I.R.config.get
    monkeypatch.setattr(I.R.config, "get", lambda k: skip if k == "skip" else real(k))
    files = [{"role": "main", "name": "m", "docx": "m.docx"}]
    docx(tmp_path / "m.docx", "Text")
    got = [c for c in I.run_checkers(str(tmp_path / "out"), str(tmp_path), files, fetch) if c["checker"] in I.CONNECTED.values()]
    assert (sum(c["ran"] for c in got), sum(not c["ran"] for c in got)) == (ran, missing)
    assert all("NOT RUN" in c["why"] for c in got if not c["ran"])


# ---------------------------------------------------------------- the delivered copy, looked at as a file
@pytest.mark.parametrize("es, bounds, ok", [(".33", ".22, .41", False), (".32", ".22, .41", True)])
def test_an_effect_size_that_does_not_follow_from_its_f_is_refused(run, es, bounds, ok):
    errs = deliver(run, *GOOD[:2], change("F(1, 210) = 98.31, \u03b72 = ", ".32", es, f", 95% CI [{bounds}]."))
    assert (not any("effect size" in e for e in errs)) == ok


@pytest.mark.parametrize("new, ok", [("\u03b72 = .25, 90% CI [.11, .38]", False), ("\u03b72 = .32, 90% CI [.24, .40]", True)])
def test_a_90_interval_without_an_f_needs_a_source(run, new, ok):
    os.makedirs(os.path.join(run.out, "..", "computed"))
    open(os.path.join(run.out, "..", "computed", "eta.txt"), "w").write("es .32 90% CI .24 .40")
    errs = deliver(run, *GOOD[:2], change("", "F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41]", new, "."))
    assert (not any("no F beside it" in e for e in errs)) == ok, errs


@pytest.mark.parametrize("first, ok", [("We recruited 200 people.", False), (GOOD[0], True), (change("We recruited ", "100", "200", " people."), True)])
def test_a_change_nobody_tracked_is_refused(run, first, ok):
    errs = deliver(run, first, *GOOD[1:])   # in so short a document one changed paragraph can also make it "not a copy"
    assert (not any("not tracked" in e or "not a copy" in e for e in errs)) == ok, errs


def test_a_paragraph_added_without_tracking_is_refused(run):
    assert any("not tracked" in e for e in deliver(run, *GOOD, "A new claim."))


@pytest.mark.parametrize("italic", [True, False])
def test_italics_left_to_your_edit_are_looked_for(run, italic):
    run.start(ODDS)
    pk, files = I.documents(run.out)
    checks(run, {"check": "NOT-ITALIC-01", "find": "F(1, 210) =", "para": 2, "replace": None, "edit": {"find": "F(1, 210) =", "format": {"op": "italic", "span": "F"}, "occurrence": 1, "layer": "1-notation"}})
    rc, out = run.build({"confirmed": ["R1-001"]}, {**DONE, "checks": {"NOT-ITALIC-01": "accept"}})
    assert rc == 0, out
    i = "<w:rPr><w:i/></w:rPr>" if italic else ""
    last = ('<w:p><w:del w:id="1"><w:r><w:delText xml:space="preserve">F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41].</w:delText></w:r></w:del>'
            f'<w:ins w:id="2"><w:r>{i}<w:t xml:space="preserve">F</w:t></w:r><w:r><w:t xml:space="preserve">(1, 210) = 98.31, \u03b72 = .32, 90% CI [.24, .40].</w:t></w:r></w:ins></w:p>')
    errs = I.check_copies(run.out, {docx(run.tmp / "m-AI.docx", *GOOD[:2], last): {}})
    assert (not any("italic" in e for e in errs)) == italic, errs


@pytest.mark.parametrize("find, kept", [("R\u00b2 = .30, 95% CI [.20, .40]", True), ("\u03b72 = .32, 95% CI [.22, .41]", False), ("95% CI", False)])
def test_another_statistic_beside_an_eta_interval_keeps_its_finding(run, monkeypatch, tmp_path, find, kept):
    stem = str(tmp_path / "c")
    json.dump({"findings": [{"check": "COH-CILEVEL-01", "severity": "must", "para": 2, "find": find, "what": "w", "why": "y", "evidence": "e"}]}, open(stem + ".json", "w"))
    monkeypatch.setattr(I, "run_checkers", lambda *a: [{"doc": "main", "name": "main.docx", "checker": "coherence", "ran": True, "stem": stem, "why": None}])
    assert bool(run.start(ODDS)["checks"]) == kept


C = 'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:o="urn:schemas-microsoft-com:office:office"'
CHART = f'<w:p><w:r><w:drawing {C}><a:graphic><a:graphicData><c:chart r:id="r1"/></a:graphicData></a:graphic></w:drawing></w:r></w:p>'
VML = f'<w:p><w:r><w:pict {C}><v:shape><v:imagedata r:id="r2"/></v:shape></w:pict></w:r></w:p>'
FORMULA = f'<w:p><w:r><w:object {C}><v:shape><v:imagedata r:id="r2"/></v:shape><o:OLEObject ProgID="Equation.DSMT4"/></w:object></w:r></w:p>'


@pytest.mark.parametrize("body, figures, unseen", [(CHART, 0, 1), (VML, 1, 0), (FORMULA, 0, 0)])
def test_charts_and_old_pictures_are_not_silently_missing(run, body, figures, unseen):
    p = docx(run.tmp / "f.docx", "Text.", body, "Figure 1. Means.")
    with zipfile.ZipFile(p, "a") as z:
        z.writestr("word/media/i.png", b"x")
        z.writestr("word/_rels/document.xml.rels", '<Relationships><Relationship Id="r1" Target="charts/chart1.xml"/><Relationship Id="r2" Target="media/i.png"/></Relationships>')
    assert run.go(R, "prepare", "--main", p, "--no-target", "none")[0] == 0
    assert run.go(I, "make")[0] == 0
    it = yaml.safe_load(open(os.path.join(run.out, "items.yaml"), encoding="utf-8"))
    assert (len(it["figures"]), len(it["not_run"])) == (figures, unseen), it["not_run"]


# ---------------------------------------------------------------- audit of version 1.0.0
def put(run, **what):
    """items.yaml as the programs would have left it."""
    p = os.path.join(run.out, "items.yaml")
    it = yaml.safe_load(open(p, encoding="utf-8"))
    it.update(what)
    R.dump(it, p)


LIMIT = {"id": "L-main-coherence-1", "doc": "main", "by": "coherence", "why": "3 tables could not be read"}


@pytest.mark.parametrize("answer,ok,says", [
    (None, False, "nobody decided"), ({"looked": True}, False, "needs words"), ({"blocked": "-"}, False, "needs words"),
    ({"looked": "compared the three tables with out.txt by hand"}, True, "says it looked itself"), ({"blocked": "the tables are pictures"}, True, "NOT CHECKED: main-coherence-1"), ({"finding": "R1-001"}, True, "A finding deals with it")])
def test_what_a_program_could_not_settle_is_answered_for(run, answer, ok, says):
    run.start(ODDS)
    put(run, limits=[LIMIT])
    rc, out = run.build({"confirmed": ["R1-001"]}, {**DONE, **({"limits": {LIMIT["id"]: answer}} if answer else {})})
    assert (rc == 0) == ok, out
    assert says in (run.final()["coverage"]["block"] if ok else out)
    if ok:
        assert ("at most PARTIAL" in out) == ("blocked" in answer)


ROW = {"check": "COH-N-01", "severity": "must", "para": 1, "find": "x", "what": "w", "why": "y", "evidence": "e"}
WHOLE = {"findings": [], "candidates": {}, "limits": []}


@pytest.mark.parametrize("result,ok", [(WHOLE, True), ({**WHOLE, "findings": [ROW]}, True), ('{"findings": [', False), ({"findings": []}, False), ({**WHOLE, "findings": None}, False),
                                       ({**WHOLE, "findings": [{"check": "COH-N-01"}]}, False), ([], False), (None, False)])
def test_half_a_result_is_no_result(tmp_path, result, ok):
    p = tmp_path / "c.json"
    if result is not None:
        p.write_text(result if isinstance(result, str) else json.dumps(result), encoding="utf-8")
    d, why = I.readable(str(p), "coherence")
    assert (d is not None) == ok and bool(why) != ok


@pytest.mark.parametrize("code,ran", [("0", True), ("1", False), ("3", False)])
def test_a_checker_that_ends_in_an_error_did_not_run(tmp_path, monkeypatch, code, ran):
    tools = tmp_path / "tools"
    tools.mkdir()
    prog = FAKE.replace('{"findings": []}', '{"findings": [], "candidates": {}, "limits": [], "links": []}').replace("NAME", "") + f"\nsys.exit({code})\n"
    for name in I.CHECKERS:
        (tools / f"{name}.py").write_text(prog, encoding="utf-8")
    monkeypatch.setattr(I.R, "ENGINE", str(tools))
    real = I.R.config.get
    monkeypatch.setattr(I.R.config, "get", lambda k: list(I.CONNECTED) if k == "skip" else real(k))
    docx(tmp_path / "m.docx", "Text")
    got = I.run_checkers(str(tmp_path / "out"), str(tmp_path), [{"role": "main", "name": "m", "docx": "m.docx"}], True)
    assert {c["checker"] for c in got} == set(I.CHECKERS) and "tablecells" in I.CHECKERS
    assert all(c["ran"] == ran for c in got), got


def test_a_checker_that_hangs_is_stopped_with_what_it_started(tmp_path, monkeypatch):
    tools = tmp_path / "tools"
    tools.mkdir()
    child = f"import subprocess, sys, time\np = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(90)'], creationflags={R.NOWIN})\nopen(r'{tmp_path / 'pid'}', 'w').write(str(p.pid))\ntime.sleep(90)\n"
    (tools / "links.py").write_text(child, encoding="utf-8")
    monkeypatch.setattr(I.R, "ENGINE", str(tools))
    monkeypatch.setattr(I, "CHECKERS", ("links",))
    real = I.R.config.get
    monkeypatch.setattr(I.R.config, "get", lambda k: list(I.CONNECTED) if k == "skip" else real(k))
    docx(tmp_path / "m.docx", "Text")
    got = I.run_checkers(str(tmp_path / "out"), str(tmp_path), [{"role": "main", "name": "m", "docx": "m.docx"}], True, seconds=4)
    assert not got[0]["ran"] and "within 4 seconds" in got[0]["why"]
    pid = int((tmp_path / "pid").read_text())
    for _ in range(20):
        if not R.alive(pid):
            return
        __import__("time").sleep(.25)
    R.end(pid)
    pytest.fail("the program it started still runs")


# ---- a corrected number needs a source
@pytest.mark.parametrize("fix,quote,want", [
    ("1.19 -> 1.31", "odds 1.19", ([], [], [])), ("1.19 -> 1.42", "odds 1.19", (["1.42"], [], [])), ("change it to 1.42", "odds 1.19", (["1.42"], [], [])),
    (".31 -> .44", "r = .31", ([], ["0.44"], [])), ("1.19 -> 5.27", "odds 1.19", ([], [], ["5.27"])), ("'100' -> '90'", "100 people", (["90"], [], [])), ("'100' -> '212'", "100 people", ([], [], [])),
    ("p = 1.2e-7", "p", (["1.2e-7"], [], [])), ("p = 3.4e-05", "p", ([], [], [])), ("95% CI -> 90% CI", "95% CI", ([], [], [])), ("12.5%", "x", ([], [], [])), ("12.5", "x", (["12.5"], [], [])),
    ("https://doi.org/10.1037/1.23", "x", ([], [], []))])
def test_a_number_a_correction_brings_in_is_looked_up(fix, quote, want):
    proof, every = I.Pile(["1.31 -0.44 3.4e-05 .125"]), I.Pile(["1.31 -0.44 3.4e-05 .125", "mean 5.27, N = 212"])
    got = I.unproven(fix, quote, proof, every)
    assert tuple([x.replace("0.44", ".44") for x in g] for g in got) == tuple([x.replace("0.44", ".44") for x in g] for g in want)


def test_a_source_line_with_the_other_sign_needs_a_word(tmp_path):
    (tmp_path / "reads").mkdir()
    out, texts = str(tmp_path / "reads"), {"02-analysis/out.txt": "diff -0.44\n"}
    errs = []
    assert not I.source_line(out, texts, "N-1", "out.txt", "diff -0.44", ["0.44"], errs) and "other sign" in errs[0]
    assert I.source_line(out, texts, "N-1", "out.txt", "diff -0.44", ["0.44"], [], "the groups are subtracted the other way round")
    assert I.source_line(out, texts, "N-1", "out.txt", "diff -0.44", ["-0.44"], [])


@pytest.mark.parametrize("how", [{"not_applicable": True}, {"blocked": "x"}, {"not_applicable": 5}])
def test_setting_a_number_aside_needs_the_reason_in_words(run, how):
    run.start(ODDS)
    rc, out = run.build({"confirmed": ["R1-001"]}, {"numbers": [{"items": ["N-main-p1"], **how}]})
    assert rc == 1 and "needs the reason in words" in out


@pytest.mark.parametrize("how", ["reject", "comment"])
def test_setting_a_proposal_aside_needs_the_reason_in_words(run, how):
    run.start(ODDS)
    checks(run, {})
    rc, out = run.build({"confirmed": ["R1-001"]}, {**DONE, "checks": {"NOT-SPACE-01": {how: True}}})
    assert rc == 1 and f"{how} needs" in out


# ---- the eta-squared interval
@pytest.mark.parametrize("t,want", [("95% CI", "95"), ("\u03b72 [95% CI]", "95"), ("95% CI for r, 90% CI for \u03b72", "90"), ("r [95% CI], \u03b72 [90% CI]", "90"), ("\u03b72 [95%]", "95"), ("\u03b72 (90% power)", None), ("CI = 95%", "95")])
def test_the_level_is_the_one_given_for_eta(t, want):
    got = I.level_of(t)
    assert (got and got[0]) == want and (got is None or t[got[1]:got[1] + 2] == want)


def test_a_power_statement_in_the_note_is_no_level(tmp_path):
    _, _, e = judged(tmp_path, "Table 1", table(HEAD, *ROWS), "Note. The study had 95% power. CI = 95% confidence intervals.")
    assert ("95% confidence intervals", "90% confidence intervals") in e and not any("power" in a or a == "95%" for a, _ in e)


@pytest.mark.parametrize("who", ["Previous work found", "The published study found", "A prior study reported", "An earlier study found", "The meta-analysis found", "The target article found", "The literature gives, following Ash (2001),"])
def test_a_value_credited_to_other_work_never_moves(tmp_path, who):
    assert judged(tmp_path, f"{who} F(1, 210) = 52.47, \u03b72p = .20, 95% CI [.11, .29].")[2] == []


@pytest.mark.parametrize("name", ["\u03b7G2", "generalized \u03b72", "\u03b72G"])
def test_generalized_eta_squared_is_not_recomputed(tmp_path, name):
    assert judged(tmp_path, f"F(1, 210) = 52.47, {name} = .20, 95% CI [.11, .29].")[2] == []


@pytest.mark.parametrize("line,own", [("Mind 1 210 52.47 .20", True), ("F(1, 210) = 52.47", True), ("F value 52.47 on 1 and 210 DF", True), ("mean 52.47 n 210 1", False), ("52.47 211 1", False), ("Mind 1 210 52.9", False)])
def test_an_f_is_ours_only_when_the_output_prints_it_as_one(line, own):
    assert I.ours([line], [])(("1", "210", "52.47")) == own


def test_an_f_of_zero_or_one_digit_proves_nothing():
    assert not I.ours(["x 1 210 0.0"], [])(("1", "210", "0.0")) and not I.ours(["x 1 210 5"], [])(("1", "210", "5"))


def test_the_original_may_print_the_same_f_shorter():
    assert I.ours(["F(1, 210) = 52.47"], [])(("1", "210", "52.47")), "without the original article it is our own"
    assert not I.ours(["F(1, 210) = 52.47"], ["F(1, 210) = 52.5"])(("1", "210", "52.47"))


@pytest.mark.parametrize("t,n", [("\u03b72 = .20 [.11, .29]", 1), ("\u03b72 = .20, 95% CI .11 to .29", 1), ("\u03b72 = .20, 95% CI [.11, .29]", 0), ("\u03b72 = .20, p = .03", 0)])
def test_an_interval_code_cannot_read_is_listed(tmp_path, t, n):
    assert len(I.unread_intervals(I.Doc(docx(tmp_path / "m.docx", t)))) == n


# ---- what was looked at
@pytest.mark.parametrize("ext,printed", [(".log", True), (".out", True), (".lst", True), (".txt", True), (".Rmd", False), (".csv", False), (".R", False)])
def test_printed_output_is_searched_and_code_is_named(run, ext, printed):
    p = run.tmp / f"analysis{ext}"
    p.write_text("mean 5.27 odds 1.19 F 98.31 .32 .22 .41\n", encoding="utf-8")
    assert run.go(R, "prepare", "--main", run.tmp / "main.docx", "--analysis", p, "--no-target", "none")[0] == 0
    assert run.go(I, "make")[0] == 0
    it = yaml.safe_load(open(os.path.join(run.out, "items.yaml"), encoding="utf-8"))
    assert it["output"] == printed and it["not_looked_in"] == ([] if printed else [f"analysis{ext}"])
    assert sum(len(x["open"]) for x in it["numbers"]) == (0 if printed else 6)


@pytest.mark.parametrize("src,printed,ok", [("12.5% of them", ".125", True), ("12.5 of them", ".125", False), (".125", "12.5", True), ("0.0000012", "1.2e-6", True), ("1.2e-6", ".00", True)])
def test_a_percentage_is_found_in_both_forms(src, printed, ok):
    assert I.Pile([src]).has(printed) == ok


def test_a_note_is_in_the_numbering_of_the_item_list(tmp_path):
    p = docx(tmp_path / "m.docx", "Body.")
    with zipfile.ZipFile(p, "a") as z:
        z.writestr("word/footnotes.xml", f'<w:footnotes {NS}><w:footnote w:id="2">{par("A note.")}</w:footnote></w:footnotes>')
    assert I.Doc(p).paras == R.docxtext().paragraphs(p) and I.Doc(p).paras[-1] == "A note."


# ---- the delivered copy is believed as far as it bears its record out
def test_a_record_of_edits_the_copy_does_not_hold_is_refused(run):
    run.start(ODDS)
    assert run.build({"confirmed": ["R1-001"]}, DONE)[0] == 0
    c = docx(run.tmp / "main-AI.docx", *GOOD)
    errs = I.check_copies(run.out, {c: {"F-001-a-m1": {"instances": 1, "ins": 1, "del": 1}}})
    assert any("no comment in the file: F-001-a-m1" in e for e in errs), errs
    untouched = docx(run.tmp / "main2-AI.docx", "We recruited 100 people.", "The mean was 5.27 and the odds were 1.19.", "F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41].")
    assert any("holds no tracked change" in e for e in I.check_copies(run.out, {untouched: {"F-001-a-m1": {"instances": 1, "ins": 1}}}))


def test_an_address_on_a_private_network_is_named_as_such():
    assert I.link_state([None, None, "not opened: x is on this computer or a private network", True]) == "not a public address"


def test_one_question_with_several_answers_is_one_item(run, monkeypatch, tmp_path):
    stem, one = str(tmp_path / "c"), {**ROW, "check": "TBL-PLACEHOLDER-01", "replace": "x", "choice": "c1"}
    json.dump({**WHOLE, "findings": [{**one, "option": "it means zero"}, {**one, "option": "it means missing"}, ROW]}, open(stem + ".json", "w"))
    monkeypatch.setattr(I, "run_checkers", lambda *a: [{"doc": "main", "name": "main.docx", "checker": "tablecells", "ran": True, "stem": stem, "why": None}])
    got = run.start(ODDS)["checks"]
    assert [x["check"] for x in got] == ["TBL-PLACEHOLDER-01", "COH-N-01"]
    assert "it means zero; or it means missing" in got[0]["what"] and got[0]["replace"] is None and got[0]["edit"] is None


def test_a_question_stands_where_its_subject_is(run, monkeypatch, tmp_path):   # one answer would write into the paragraph before the caption
    stem, one = str(tmp_path / "c"), {**ROW, "check": "COH-XREF-01", "what": "Table 7 is never referred to", "choice": "c1"}
    json.dump({**WHOLE, "findings": [{**one, "para": 0, "text": "last words", "option": "add"}, {**one, "para": 1, "text": "Table 7", "option": "remove"}]}, open(stem + ".json", "w"))
    monkeypatch.setattr(I, "run_checkers", lambda *a: [{"doc": "main", "name": "main.docx", "checker": "tablecells", "ran": True, "stem": stem, "why": None}])
    assert [x["para"] for x in run.start(ODDS)["checks"]] == [1]


def two(a, b):
    return "</w:p>".join([par(a)[:-6], par(b)])


@pytest.mark.parametrize("a,b", [("F2 \u03b72", "[95% CI]"), ("", "\u03b72 [95% CI]"), ("\u03b72 [95%", "CI]")])
def test_a_label_in_the_second_paragraph_of_a_heading_moves_too(tmp_path, a, b):
    d, out, e = judged(tmp_path, "Table 1", table([*HEAD[:3], two(a, b)], *ROWS))
    sure = [r for r in out if r["kind"] == "certain"]
    assert not e or any("90" in new and "95" in old for old, new in e)   # bounds never move without their label
    assert not sure or (a, b) != ("\u03b72 [95%", "CI]") or any("95" in old for old, _ in e)
    if b.endswith("[95% CI]"):
        assert sure and ("95% CI", "90% CI") in e


@pytest.mark.parametrize("lines,own", [
    (["Age 1 210 52.47 1.00"], False), (["Height 52.47 210 1.0"], False), (["Variable k n Mean SD", "Mind 1 210 52.47 8.10"], False), (["Df1 Df2 F p", "Mind 1 210 52.47 <.001"], True),
    (["Effect df1 df2 F", "Mind 1 210 52.47"], True), (["Mind 1 210 52.47 8.2e-12"], True), (["Mind 1 210 52.47 .20"], True), (["Mind 1 210 52.47 .55"], False)])
def test_a_row_of_bare_numbers_needs_a_sign_that_it_is_a_test(lines, own):
    assert I.ours(["\n".join(lines)], [])(("1", "210", "52.47")) == own


@pytest.mark.parametrize("fix,quote,want", [
    ("N = 90 \u2192 123", "N = 90", ["123"]), ("Replace with N = 123", "N = 90", ["123"]), ("Report F(1, 97) = 4.52", "F(1, 98) = 4.52", ["97"]), ("para 12: 't(98)' -> 't(97)'", "x", ["97"]),
    ("Report N = 90", "N = 91", []), ("Delete 3 words in para 12", "x", []), ("Report it as p < .001", "p = .000", []), ("Report it as p < .002", "p = .000", [".002"]), ("Report 95% of N = 90", "x", [])])
def test_a_whole_number_or_threshold_in_any_wording_is_looked_up(fix, quote, want):
    pile = I.Pile(["F = 4.52, p = 1.1e-06, N = 90"])
    assert I.unproven(fix, quote, pile, pile) == (want, [], [])


def test_a_public_link_this_network_hides_was_not_checked():
    said = [None, None, "not opened: osf.io is on this computer or a private network", True]
    assert I.link_state(said, "https://osf.io/abc") == "NOT FETCHED" and I.link_state(said, "http://localhost:1/x") == "not a public address"


def test_open_changes_and_comments_of_the_authors_do_not_prove_an_edit(run):
    """The record claims an edit. The source already had a change and a comment that names the same id; the copy adds nothing."""
    run.start(ODDS)
    assert run.build({"confirmed": ["R1-001"]}, DONE)[0] == 0
    pk, files = I.documents(run.out)
    body = [change("We recruited ", "90", "100", " people."), "The mean was 5.27 and the odds were 1.19.", "F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41]."]

    def commented(path, *more):
        docx(path, *body, *more)
        with zipfile.ZipFile(path, "a") as z:
            z.writestr("word/comments.xml", f'<w:comments {NS}><w:comment w:id="0" w:author="A">{par("F-001-a-m1 of an earlier round")}</w:comment></w:comments>')
        return str(path)
    commented(os.path.join(pk, files[0]["docx"]))
    claims = {"F-001-a-m1": {"instances": 1, "ins": 1, "del": 1}}
    errs = I.check_copies(run.out, {commented(run.tmp / "same-AI.docx"): claims})
    assert any("no comment in the file: F-001-a-m1" in e for e in errs), errs
    assert any("holds no tracked change" in e for e in errs), errs
    new = change("Added ", "1", "2", " words.").replace('w:id="1"', 'w:id="1001"').replace('w:id="2"', 'w:id="1002"')
    errs = I.check_copies(run.out, {commented(run.tmp / "more-AI.docx", new): claims})
    assert not any("holds no tracked change" in e for e in errs), errs
