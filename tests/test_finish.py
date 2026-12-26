import json
import os
import subprocess
import sys

import pytest
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_item_list import DONE, I, NS, ODDS, R, change, docx, par, run, table   # noqa: E402,F401

FIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "finish")
MAIN = ["We recruited 100 people.", "The mean was 5.27 and the odds were 1.19.", "F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41]."]
FIXED = change("The mean was 5.27 and the odds were ", "1.19", "1.31", ".")
NEW = lambda t: f'<w:p><w:pPr><w:rPr><w:ins w:id="9" w:author="a" w:date="2026-01-01T00:00:00Z"/></w:rPr></w:pPr><w:ins w:id="10" w:author="a" w:date="2026-01-01T00:00:00Z"><w:r><w:rPr><w:color w:val="FF0000"/></w:rPr><w:t>{t}</w:t></w:r></w:ins></w:p>'


def tool(name, *args):
    p = subprocess.run([sys.executable, os.path.join(FIN, name), *map(str, args)], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return p.returncode, p.stdout + p.stderr


# ---------------------------------------------------------------- which document a copy belongs to
def test_a_copy_with_a_big_new_table_is_still_a_copy(run):   # many inserted cells once made a copy "no copy of anything"
    run.start(ODDS)
    assert run.build({"confirmed": ["R1-001"]}, DONE)[0] == 0
    c = docx(run.tmp / "main-AI.docx", MAIN[0], FIXED, *[NEW("cell")] * 40, MAIN[2])
    assert not any("not a copy" in e for e in I.check_copies(run.out, {c: {}}))


# ---------------------------------------------------------------- fold
def folding(run, covers, body=(MAIN[0], FIXED, MAIN[2]), changes=True, name="M-1"):
    run.start(ODDS)
    assert run.build({"confirmed": ["R1-001"]}, DONE)[0] == 0
    c = docx(run.tmp / "main-AI.docx", *body)
    json.dump({"edits": {name: {"proposes_change": changes, "instances": 1}}, "failed": [], "self_check": "ok"}, open(c + ".delivery.json", "w"))
    p = run.tmp / "covers.yaml"
    R.dump(covers, str(p))
    rc, out = run.go(R, "fold", "--doc", "main", "--copy", c, "--covers", p)
    return rc, out, R.folded(run.out)


def test_fold_records_an_edit_with_another_id(run):
    rc, out, got = folding(run, {"M-1": ["F-001-a-m1"]})
    assert rc == 0 and got == {"F-001-a-m1": "M-1"}, out
    d = run.tmp / "main-AI.docx.delivery.json"
    issues = run.tmp / "ISSUES.md"
    issues.write_text(run.final()["coverage"]["block"] + "\nF-001", encoding="utf-8")
    rc, out = run.go(R, "delivered", "--delivery", d, "--issues", issues)
    assert "2 places; 1 reached" in out and "F-001-a-m1" not in out, out   # F-002 is code's own interval edit, not in this copy


@pytest.mark.parametrize("covers, kw, says", [
    ({"M-2": ["F-001-a-m1"]}, {}, "no such edit"),
    ({"M-1": ["F-009-a-m1"]}, {}, "no place"),
    ({"M-1": ["F-001-a-m1"]}, {"changes": False}, "only a comment"),
    ({"M-1": ["F-001-a-m1"]}, {"body": MAIN}, "reads as before"),
    ({"M-1": [{"F-001-a-m1": ""}]}, {"body": MAIN}, "reads as before"),
])
def test_fold_refuses(run, covers, kw, says):
    rc, out, got = folding(run, covers, **kw)
    assert rc == 1 and says in out and got == {}, out


def test_fold_takes_a_reason_and_prints_it(run):
    rc, out, got = folding(run, {"M-1": [{"F-001-a-m1": "the note under Table 2 says it"}]}, body=MAIN)
    assert rc == 0 and "on your word" in out and "the note under Table 2" in out and got


def test_fold_refuses_another_document(run):
    with pytest.raises(R.Refused):
        folding_other = ["Nothing alike.", "At all.", "Here."]
        run.start(ODDS)
        assert run.build({"confirmed": ["R1-001"]}, DONE)[0] == 0
        c = docx(run.tmp / "x-AI.docx", *folding_other)
        json.dump({"edits": {"M-1": {"proposes_change": True}}}, open(c + ".delivery.json", "w"))
        p = run.tmp / "covers.yaml"
        R.dump({"M-1": ["F-001-a-m1"]}, str(p))
        R.fold(type("A", (), {"out": run.out, "doc": "main", "copy": c, "covers": str(p)}))


@pytest.mark.parametrize("cell, ok", [(change("", "= 1.19", "= 1.31 (rebuilt)", ""), True), ("= 1.19", False)])
def test_words_another_edit_replaced_need_no_code_edit(run, monkeypatch, cell, ok):
    base = docx(run.tmp / "b.docx", "One here.", "Two here.", "Three here.", "= 1.19")
    copy = docx(run.tmp / "c.docx", "One here.", "Two here.", "Three here.", cell)
    monkeypatch.setattr(I, "documents", lambda out: (str(run.tmp), [{"role": "main", "docx": "b.docx"}]))
    monkeypatch.setattr(I, "raw_texts", lambda out: {})
    monkeypatch.setattr(R, "state", lambda out: {"files": []})
    os.makedirs(run.out, exist_ok=True)
    R.dump({"findings": [{"id": "F-001", "ship": "tracked", "actions": [{"id": "F-001-a", "doc": "main", "places": ["F-001-a-m3"], "code_edit": {"find": "= 1.19", "replace": "=1.19"}}]}]}, os.path.join(run.out, "FINDINGS-FINAL.yaml"))
    assert I.check_copies(run.out, {copy: {}})
    json.dump({"F-001-a-m3": "M-7"}, open(os.path.join(run.out, "fold-main.json"), "w"))
    assert (I.check_copies(run.out, {copy: {}}) == []) == ok


def test_a_refused_fold_leaves_no_old_record(run):
    assert folding(run, {"M-1": ["F-001-a-m1"]})[2]
    p = run.tmp / "covers.yaml"
    R.dump({"M-2": ["F-001-a-m1"]}, str(p))
    assert run.go(R, "fold", "--doc", "main", "--copy", run.tmp / "main-AI.docx", "--covers", p)[0] == 1
    assert R.folded(run.out) == {}


def test_delivered_refuses_a_fold_older_than_the_copy(run):
    folding(run, {"M-1": ["F-001-a-m1"]})
    d = run.tmp / "main-AI.docx.delivery.json"
    t = os.stat(d).st_mtime + 60
    os.utime(d, (t, t))
    issues = run.tmp / "ISSUES.md"
    issues.write_text(run.final()["coverage"]["block"] + "\nF-001", encoding="utf-8")
    assert "run `fold` again" in run.go(R, "delivered", "--delivery", d, "--issues", issues)[1]


def test_fold_prints_a_place_changed_by_an_edit_of_another_paragraph(run):
    out = folding(run, {"M-77": ["F-001-a-m1"]}, name="M-77")[1]
    assert "read each once more" in out and "1.31" in out


@pytest.mark.parametrize("why, rc_", [("", 1), ("the cell was recomputed; output line 3", 0)])
def test_a_wrong_new_value_needs_a_reason(run, why, rc_):   # F-002-a-m2: code would write 90% CI [.24, .40]
    wrong = change("F(1, 210) = 98.31, \u03b72 = .32, ", "95% CI [.22, .41]", "90% CI [.11, .99]", ".")
    rc, out, got = folding(run, {"M-2": [{"F-002-a-m2": why}]}, body=(MAIN[0], FIXED, wrong), name="M-2")
    assert rc == rc_ and ("does not read it" in out) == (rc_ == 1), out


def test_finish_runs_and_keeps_the_base(tmp_path):
    base = docx(tmp_path / "b.docx", *MAIN)
    copy = docx(tmp_path / "c.docx", MAIN[0], FIXED, NEW("A new red paragraph, r = .20."), MAIN[2])
    rc, out = tool("finish_copy.py", base, copy, "--accepted", tmp_path / "a.txt")
    assert rc == 0 and "1 inherited colour(s) removed" in out and "reject-all == base: True" in out, out
    assert "1.31" in (tmp_path / "a.txt").read_text(encoding="utf-8")


def test_finish_stops_when_the_base_text_changed(tmp_path):
    base = docx(tmp_path / "b.docx", *MAIN)
    copy = docx(tmp_path / "c.docx", "We recruited 90 people.", FIXED, MAIN[2])   # an untracked change
    rc, out = tool("finish_copy.py", base, copy, "--accepted", tmp_path / "a.txt")
    assert rc != 0 and "STOPPED at check_invariants" in out, out


def test_finish_stops_on_a_leading_zero_unless_allowed(tmp_path):
    body = [*MAIN, "The accepted power text used V = 0.19 here."]
    base, copy = docx(tmp_path / "b.docx", *body), docx(tmp_path / "c.docx", *body)
    a = ["finish_copy.py", base, copy, "--accepted", tmp_path / "a.txt"]
    assert tool(*a)[0] != 0
    rc, out = tool(*a, "--apa-allow", "accepted power text")
    assert rc == 0, out


def test_the_authors_own_insertions_do_not_stop_it(tmp_path):
    mine = change("We recruited ", "90", "100", " people.")
    base, copy = docx(tmp_path / "b.docx", mine, *MAIN[1:]), docx(tmp_path / "c.docx", mine, FIXED, MAIN[2])
    rc, out = tool("finish_copy.py", base, copy, "--accepted", tmp_path / "a.txt")
    assert rc == 0, out


def test_bold_that_is_meant_and_a_zero_margin(tmp_path):
    B = lambda t, b: f"<w:r><w:rPr>{'<w:b/>' * b}</w:rPr><w:t xml:space='preserve'>{t}</w:t></w:r>"
    new = lambda *r: '<w:p><w:pPr><w:outlineLvl w:val="9"/><w:rPr><w:ins w:id="9" w:author="a" w:date="2026-01-01T00:00:00Z"/></w:rPr></w:pPr><w:ins w:id="10" w:author="a" w:date="2026-01-01T00:00:00Z">' + "".join(r) + "</w:ins></w:p>"
    long = "word " * 40
    model = f'<w:p><w:pPr><w:spacing w:line="480"/></w:pPr><w:r><w:t>{long}</w:t></w:r></w:p>'
    c = docx(tmp_path / "c.docx", *(b.replace("<w:p>", "<w:p>", 1) for b in (MAIN[0],)))
    import zipfile
    body = par(MAIN[0]) + model + new(B("Table 3", 1)) + new(B("Run-in.", 1), B(long, 0)) + new(B(long, 1)) + new(B("Table S5 shows the smallest effect.", 0)) + '<w:sectPr><w:pgMar w:left="1440" w:right="0"/></w:sectPr>'
    with zipfile.ZipFile(c, "w") as z:
        z.writestr("word/document.xml", f"<w:document {NS}><w:body>{body}</w:body></w:document>")
    rc, out = tool("style_inserted.py", c)
    x = zipfile.ZipFile(c).read("word/document.xml").decode()
    assert rc == 0 and x.count("<w:b/>") == 2 and "1 page margin(s)" in out, out
    assert "spacing set on 3 inserted" in out, out
    assert x.index("w:spacing", x.index("Table 3")) < x.index("w:outlineLvl", x.index("Table 3"))
    with zipfile.ZipFile(c, "w") as z:   # comments only: no insertion anywhere
        z.writestr("word/document.xml", f"<w:document {NS}><w:body>{par('x')}<w:sectPr><w:pgMar w:left='1440' w:right='0'/></w:sectPr></w:body></w:document>")
    assert tool("style_inserted.py", c)[0] == 0


def test_finish_never_writes_on_the_base(tmp_path):
    base = docx(tmp_path / "b.docx", *MAIN)
    assert tool("finish_copy.py", base, base, "--accepted", tmp_path / "a.txt")[0] != 0


def test_block_numbers_need_a_source(tmp_path):
    e = {"id": "M-1", "block": {"op": "insert", "after": "x", "content": [{"text": "The mean was 987.65."}]}, "source_quote": "mean 5.27"}
    p = tmp_path / "e.yaml"
    p.write_text(yaml.safe_dump([e]), encoding="utf-8")
    assert tool("check_block_provenance.py", "--root", tmp_path, p)[0] == 1
    p.write_text(yaml.safe_dump([{**e, "source_quote": "mean 987.65"}]), encoding="utf-8")
    rc, out = tool("check_block_provenance.py", "--root", tmp_path, p)
    assert rc == 0, out


def test_apa_selftest():
    assert tool("apa_bounded.py", "--selftest")[0] == 0


def test_make_issues_names_every_finding_and_every_gap(run):
    run.start(ODDS)
    assert run.build({"confirmed": ["R1-001"]}, DONE)[0] == 0
    h, d, to = run.tmp / "h.md", run.tmp / "x.delivery.json", run.tmp / "ISSUES.md"
    h.write_text("# Issues\n\nFiles read: main.docx", encoding="utf-8")
    a = ["make_issues.py", "--out", run.out, "--head", h, "--delivery", d, "--to", to]
    json.dump({"edits": {}}, open(d, "w"))
    rc, out = tool(*a)
    assert rc == 1 and "NO EDIT YET" in out, out
    json.dump({"edits": {"F-001-a-m1": {}, "F-002-a-m2": {}}}, open(d, "w"))
    rc, out = tool(*a)
    t = to.read_text(encoding="utf-8")
    assert rc == 0 and "**F-001**" in t and "Delivered by: F-001-a-m1" in t and " ".join(run.final()["coverage"]["block"].split()) in " ".join(t.split()), out


# ---------------------------------------------------------------- found in a release review
def test_a_code_edit_does_not_deliver_another_correction_at_its_place(run):
    run.start(ODDS, {"where": "para 2", "quote": "F(1, 210) = 98.31, \u03b72 = .32, 95% CI [.22, .41]", "claim": "the F and the interval are wrong",
                     "fix": "98.31 -> 98.3; 95% CI [.22, .41] -> 90% CI [.24, .40]"})
    d = {"confirmed": ["R1-001", "R1-002"]}
    rc, out = run.build(d, {**DONE, "intervals": {"E-main-2": {"finding": "R1-002"}}})
    assert rc == 0, out
    f = next(x for x in run.final()["findings"] if "R1-002" in x["from"])
    hand, code = f["actions"]
    edits = [(code["places"][0], "the interval edit")]
    assert R.delivering(hand["places"][0], f, hand, edits, {}) == []
    words = {**hand, "fix": "'significant' -> 'non-significant'; 95% CI [.22, .41] -> 90% CI [.24, .40]"}
    assert R.delivering(hand["places"][0], f, words, edits, {}) == []     # no reading of a free-text fix can tell; `fold` says it in so many words
    assert R.delivering(hand["places"][0], f, hand, edits, {hand["places"][0]: code["places"][0]}) == ["the interval edit"]


def test_fold_does_not_take_the_authors_own_change_for_ours(run):
    theirs = change("The mean was 5.27 and the odds ", "are", "were", " 1.19.")
    docx(run.tmp / "main.docx", MAIN[0], theirs, MAIN[2])
    rc, out, got = folding(run, {"M-9": ["F-001-a-m1"]}, body=(MAIN[0], theirs, MAIN[2]), name="M-9")
    assert rc == 1 and "reads as before" in out and got == {}, out


def test_fold_prints_a_place_changed_by_an_edit_of_the_same_paragraph(run):
    rc, out, got = folding(run, {"M-1": ["F-001-a-m1"]})
    assert rc == 0 and "read each once more" in out and "F-001-a-m1 by M-1" in out, out


def test_a_value_inside_a_longer_one_is_not_that_value():
    assert not R.took("p = 0.05 here", "p = 0.05 here", "0.05", ".05")     # never applied
    assert R.took("p = 0.05 here", "p = .05 here", "0.05", ".05")
    assert not R.took("b = 1.2, c = 3.4", "b = 1.2, c = 3.4", "1.2", "3.4")
    assert R.took("b = 1.2, c = 3.4", "b = 3.4, c = 3.4", "1.2", "3.4")
    assert R.took("p=.05", "p = .05", "p=.05", "p = .05")
    assert not R.took("b = 1.2, c = 3.4", "b = 9.9, c = 3.4", "1.2", "3.4")   # something else was written there
    assert R.took("We used Mturk.", "We used MTurk.", "Mturk", "MTurk") and not R.took("We used Mturk.", "We used Mturk.", "Mturk", "MTurk")
    assert R.took("a very very long", "a very long", "very very", "very") and R.took("the the end", "the end", "the ", "")


def test_the_authors_own_open_change_is_not_the_code_edit(run, monkeypatch):
    theirs = change("b = 1.2", "", ", c = 3.4", ".")
    docx(run.tmp / "b.docx", "One here.", "Two here.", "Three here.", theirs)
    copy = docx(run.tmp / "c.docx", "One here.", "Two here.", "Three here.", theirs)
    monkeypatch.setattr(I, "documents", lambda out: (str(run.tmp), [{"role": "main", "docx": "b.docx"}]))
    monkeypatch.setattr(I, "raw_texts", lambda out: {})
    monkeypatch.setattr(R, "state", lambda out: {"files": []})
    os.makedirs(run.out, exist_ok=True)
    R.dump({"findings": [{"id": "F-001", "ship": "tracked", "actions": [{"id": "F-001-a", "doc": "main", "places": ["F-001-a-m3"], "code_edit": {"find": "1.2", "replace": "3.4"}}]}]}, os.path.join(run.out, "FINDINGS-FINAL.yaml"))
    assert any("does not read '3.4'" in e for e in I.check_copies(run.out, {copy: {}}))


def test_delivered_refuses_reads_that_were_never_collected(run):
    rc, out, _ = folding(run, {"M-1": ["F-001-a-m1"]})
    assert rc == 0, out
    p = os.path.join(run.out, "state.json")
    d = json.load(open(p))
    d["reads"].append({"name": "late", "pid": 0, "model": "opus", "kind": "plain"})
    json.dump(d, open(p, "w"))
    issues = run.tmp / "ISSUES.md"
    issues.write_text(run.final()["coverage"]["block"] + "\nF-001", encoding="utf-8")
    rc, out = run.go(R, "delivered", "--delivery", run.tmp / "main-AI.docx.delivery.json", "--issues", issues)
    assert rc == 1 and "late" in out and "collect" in out, out


def test_a_repeated_key_in_the_decisions_is_refused(tmp_path):
    p = tmp_path / "d.yaml"
    p.write_text("added:\n- {a: 1}\nconfirmed: [R1-001]\nadded:\n- {b: 2}\n", encoding="utf-8")
    with pytest.raises(R.Refused, match="added"):
        R.load(str(p))
    p.write_text("a: {x: 1, y: 2.50}\nb: [x, x]\n", encoding="utf-8")
    assert R.load(str(p)) == {"a": {"x": 1, "y": 2.5}, "b": ["x", "x"]}


def test_delivered_refuses_a_list_that_lacks_a_pooled_finding(run):
    rc, out, _ = folding(run, {"M-1": ["F-001-a-m1"]})
    assert rc == 0, out
    p = os.path.join(run.out, "reads.yaml")
    d = yaml.safe_load(open(p, encoding="utf-8"))
    d["pool"].append({**d["pool"][0], "id": "R9-001"})
    R.dump(d, p)
    issues = run.tmp / "ISSUES.md"
    issues.write_text(run.final()["coverage"]["block"] + "\nF-001", encoding="utf-8")
    rc, out = run.go(R, "delivered", "--delivery", run.tmp / "main-AI.docx.delivery.json", "--issues", issues)
    assert rc == 1 and "R9-001" in out and "build again" in out, out


THEIRS = 'w:author="Rivera" w:date="2025-05-05T00:00:00Z"'
OURS = 'w:author="a" w:date="2026-01-01T00:00:00Z"'


def test_the_passes_leave_the_authors_own_tracked_insertions_alone(tmp_path):
    long = "word " * 40
    model = f'<w:p><w:pPr><w:spacing w:line="480"/></w:pPr><w:r><w:t>{long}</w:t></w:r></w:p>'
    block = lambda who: (f'<w:p><w:pPr><w:ind w:left="720"/><w:rPr><w:ins w:id="9" {who}/></w:rPr></w:pPr><w:ins w:id="10" {who}><w:r><w:rPr><w:b/><w:color w:val="FF0000"/></w:rPr>'
                         f'<w:t>{long} BF01 = 3</w:t></w:r></w:ins></w:p>'
                         f'<w:tbl><w:tblPr/><w:tr><w:trPr><w:ins w:id="11" {who}/></w:trPr><w:tc><w:p><w:r><w:t>cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')
    import zipfile
    def write(name, body):
        with zipfile.ZipFile(tmp_path / name, "w") as z:
            z.writestr("word/document.xml", f"<w:document {NS}><w:body>{body}</w:body></w:document>")
        return tmp_path / name
    base = write("b.docx", model + block(THEIRS))
    for t in ("format_new_tables.py", "plain_inserted_runs.py", "style_inserted.py"):
        c = write("c.docx", model + block(THEIRS))
        rc, out = tool(t, c, base)
        x = zipfile.ZipFile(c).read("word/document.xml").decode()
        assert rc == 0 and '<w:ind w:left="720"/>' in x and "<w:b/>" in x and "FF0000" in x and "w:sz " not in x and "subscript" not in x, (t, out)
        c = write("c.docx", model + block(OURS))
        tool(t, c, base)
        assert zipfile.ZipFile(c).read("word/document.xml").decode() != zipfile.ZipFile(write("d.docx", model + block(OURS))).read("word/document.xml").decode(), t
        again = lambda n: block(OURS).replace('w:id="9"', f'w:id="{n}09"').replace('w:id="10"', f'w:id="{n}10"').replace('w:id="11"', f'w:id="{n}11"')
        old = write("b2.docx", model + again(1))
        c = write("c.docx", model + again(1) + again(2))
        tool(t, c, old)
        x = zipfile.ZipFile(c).read("word/document.xml").decode()
        mark = {"format_new_tables.py": 'w:w="5000"', "plain_inserted_runs.py": "FF0000", "style_inserted.py": "<w:b/>"}[t]
        assert x.count(mark) == 1, (t, x)


@pytest.mark.parametrize("text, facts, ok", [
    ("M = 12.4", "mean 112.45", False), ("M = 12.4", "mean 12.4", True), ("M = -0.30", "mean 0.30", False),
    ("https://doi.org/10.1016/j.example.2011.05.004", "10.1016/j.example.2011.05.004", True), ("pp. 299-308", "299-308", True),
    ("0000-0002-1825-0097", "ORCID 0000-0002-1825-0097", True), ("d=1.2", "d=1.25", False), ("[.08, .43]", "[0.08, 0.43]", True), ("0.08", ".08", True), (".08", "10.08", False),
    ("M = 12.4", "The mean was 12.4.", True), ("M = 0.30", "mean -0.30", False), ("n = 299", "n = 1,299", False), ("n = 1,299", "n = 1,299", True), ("[-0.3, 0.2]", "[-0.30, 0.2] [-0.3, 0.2]", True),
    ("12,40", "a,12,40,b", True)])
def test_a_number_in_the_named_file_counts_only_as_itself(tmp_path, text, facts, ok):
    (tmp_path / "facts.txt").write_text(facts, encoding="utf-8")
    p = tmp_path / "e.yaml"
    p.write_text(yaml.safe_dump([{"id": "M-1", "block": {"op": "insert", "after": "x", "content": [{"text": text}]}, "source_quote": "see file", "source_ref": "facts.txt"}]), encoding="utf-8")
    rc, out = tool("check_block_provenance.py", "--root", tmp_path, p)
    assert (rc == 0) == ok, out


def test_rule_lint_reads_the_checkout_it_stands_in():
    import rule_lint
    here = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    assert os.path.realpath(rule_lint.ROOT) == here


def test_a_main_text_that_is_no_word_file_is_said_to_be_unchecked(run):
    s = run.tmp / "s.txt"
    s.write_text("Table S1. The mean was 5.27.\n" * 20, encoding="utf-8")
    m = docx(run.tmp / "m2.docx", *MAIN)
    assert run.go(R, "prepare", "--main", m, "--supp", s, "--analysis", run.tmp / "out.txt", "--no-target", "none")[0] == 0
    assert run.go(I, "make", "--no-fetch")[0] == 0
    it = yaml.safe_load(open(os.path.join(run.out, "items.yaml"), encoding="utf-8"))
    assert [x["id"] for x in it["not_run"]] == ["X-supplementary-checkers"], it["not_run"]


# ---------------------------------------------------------------- finish_copy: all or nothing, and once
def test_a_run_that_stops_leaves_the_copy_as_it_was(tmp_path):
    base = docx(tmp_path / "b.docx", *MAIN, "The power text used V = 0.19 here.")
    copy = docx(tmp_path / "c.docx", MAIN[0], FIXED, NEW("A new red paragraph."), MAIN[2], "The power text used V = 0.19 here.")
    before = open(copy, "rb").read()
    rc, out = tool("finish_copy.py", base, copy, "--accepted", tmp_path / "a.txt")
    assert rc != 0 and "STOPPED at apa_bounded" in out and "1 inherited colour(s) removed" in out, out
    assert open(copy, "rb").read() == before and not [f for f in os.listdir(tmp_path) if "finishing" in f]


def test_a_finished_copy_is_not_finished_again(tmp_path):
    base, copy = docx(tmp_path / "b.docx", *MAIN), docx(tmp_path / "c.docx", MAIN[0], FIXED, NEW("New."), MAIN[2])
    rec = copy + ".delivery.json"
    json.dump({"edits": {}, "self_check": "ok", "failed": []}, open(rec, "w"))
    os.utime(rec, (1_700_000_000, 1_700_000_000))
    a = ["finish_copy.py", base, copy, "--accepted", tmp_path / "a.txt"]
    assert tool(*a)[0] == 0 and json.load(open(rec))["finished_sha256"] and os.stat(rec).st_mtime == 1_700_000_000
    rc, out = tool(*a)
    assert rc != 0 and "already finished" in out, out


def test_finish_stops_when_the_base_lost_a_property(tmp_path):   # the text check cannot see it
    big = '<w:p><w:r><w:rPr><w:sz w:val="40"/></w:rPr><w:t>Title</w:t></w:r></w:p>'
    base, copy = docx(tmp_path / "b.docx", big, *MAIN), docx(tmp_path / "c.docx", big.replace("40", "20"), MAIN[0], FIXED, MAIN[2])
    rc, out = tool("finish_copy.py", base, copy, "--accepted", tmp_path / "a.txt")
    assert rc != 0 and "STOPPED at preservation" in out, out


def test_a_repair_is_dated_now_and_signed_by_the_tool(tmp_path):
    empty = '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr></w:p>'
    c = docx(tmp_path / "c.docx", MAIN[0], empty)
    assert tool("empty_headings.py", c)[0] == 0
    import zipfile
    xml = zipfile.ZipFile(c).read("word/document.xml").decode()
    assert "pPrChange" in xml and "2026-01-01T00:00:00Z" not in xml


def test_a_margin_repair_is_not_signed_by_a_co_author(tmp_path):
    theirs = change("We recruited ", "90", "100", " people.").replace('w:author="a"', 'w:author="Co-author"')
    sect = '<w:sectPr><w:pgMar w:left="1440" w:right="0"/></w:sectPr>'
    b, c = docx(tmp_path / "b.docx", theirs, f"<w:p><w:pPr>{sect}</w:pPr></w:p>"), docx(tmp_path / "c.docx", theirs, f"<w:p><w:pPr>{sect}</w:pPr></w:p>")
    rc, out = tool("style_inserted.py", c, b)
    assert rc == 0 and "1 page margin(s) restored" in out, out
    import re
    import zipfile
    mark = re.search(r"<w:sectPrChange[^>]*>", zipfile.ZipFile(c).read("word/document.xml").decode()).group(0)
    assert "5-prose" in mark and "Co-author" not in mark, mark
