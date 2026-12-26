"""Tests for open_read.py (no model calls)."""
import importlib.util
import json
import os
import sys

import pytest
import yaml

SCRIPT = os.environ.get("MV_OPEN_READ") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin", "open_read.py")
spec = importlib.util.spec_from_file_location("open_read", SCRIPT)
R = importlib.util.module_from_spec(spec)
sys.modules["open_read"] = R   # item_list.py imports it by this name
spec.loader.exec_module(R)
PAPER = "[para 1] We recruited 100 people.\n[para 2] The mean was 5.2 (SD = 1.1).\n[para 3] Fine text here.\n"
OUTPUT = "N = 100. N = 90.\nmean 5.4 sd 1.1\nt(97) = 2.21, p = .032\nt(96) = 1.10\n"


def F(sev="must", para=1, quote="We recruited 100 people.", claim="N is 90", fix="'100' -> '90'", **k):
    return {"class": "number", "severity": sev, "doc": "main", "where": f"para {para}", "quote": quote, "claim": claim,
            "evidence": "out.txt", "fix": fix, "confidence": "high", **k}


def log_calls(fh, calls):
    for i, (tool, inp) in enumerate(calls):
        fh.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": str(i), "name": tool, "input": inp}]}}) + "\n")
        fh.write(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": str(i), "content": "x"}]}}) + "\n")


@pytest.fixture
def ws(tmp_path, monkeypatch, capsys):
    """A read set whose reads are written by hand: ws(findings text or list, ...) -> an object that runs commands."""
    monkeypatch.setenv("MV_READS_ROOT", str(tmp_path / "reads"))
    (tmp_path / "paper.txt").write_text(PAPER, encoding="utf-8")
    (tmp_path / "out.txt").write_text(OUTPUT, encoding="utf-8")

    class W:
        out = str(tmp_path / "run" / "reads")

        def run(self, *argv):
            rc = R.main([argv[0], "--out", self.out, *map(str, argv[1:])])
            return rc, capsys.readouterr().out

        def prepare(self, *extra):
            return self.run("prepare", "--main", tmp_path / "paper.txt", "--analysis", tmp_path / "out.txt", *([] if "--target" in extra or "--no-target" in extra else ["--no-target", "none"]), *extra)

        def state(self):
            return json.load(open(os.path.join(self.out, "state.json"), encoding="utf-8"))

        def read(self, content, rc=0, message="done", log=True, calls=None, model="opus", kind="plain"):
            s = self.state()
            calls = [("Read", {"file_path": f["text"]}) for f in s["files"]] if calls is None else calls
            n = f"r{len(s['reads']) + 1}"
            d = os.path.join(s["root"], n)
            os.makedirs(os.path.join(d, "work"))
            if content is not None:
                text = content if isinstance(content, str) else yaml.safe_dump({"findings": content})
                open(os.path.join(d, "work", "FINDINGS.yaml"), "w", encoding="utf-8").write(text)
            if log:
                with open(os.path.join(d, "stream.jsonl"), "w", encoding="utf-8") as fh:
                    log_calls(fh, calls)
                    fh.write(json.dumps({"type": "result", "result": message, "total_cost_usd": 1.0}) + "\n")
            json.dump({"rc": rc, "seconds": 5}, open(os.path.join(d, "done.json"), "w"))
            s["reads"].append({"name": n, "pid": 0, "started": 0, "model": model, "kind": kind})
            s["wanted_plain"] = 1
            json.dump(s, open(os.path.join(self.out, "state.json"), "w"))

        def pool(self):
            return yaml.safe_load(open(os.path.join(self.out, "reads.yaml"), encoding="utf-8"))["pool"]

        def decide(self, cmd, dec, *extra):
            p = tmp_path / "d.yaml"
            dec = {k: v for k, v in {"decided_by": "opus", **dec}.items() if v}   # the model that settles; None = not said
            p.write_text(yaml.safe_dump(dec), encoding="utf-8")
            return self.run(cmd, "--decisions", p, *extra)

        auto_cover = True
        auto_words = True
        auto_items = True

        def build(self, dec, *extra):
            if self.auto_cover and hasattr(R, "covered"):
                ids = [str(x.get("id") if isinstance(x, dict) else x) for g in dec.get("merge") or [] if isinstance(g, dict) for x in g.get("same") or []]
                ids += [i for i, c in (dec["change"].items() if isinstance(dec.get("change"), dict) else ()) if isinstance(c, dict) and {"claim", "fix"} & set(c) and i not in ids]
                if ids:
                    real = R.launch
                    self.second_says("\n".join(f"{i}: AGREE - covered" for i in ids), dec, cmd="covered")
                    monkeypatch.setattr(R, "launch", real)
            if self.auto_words:
                real, state_ = R.launch, os.path.isfile(os.path.join(self.out, "reads.yaml"))
                ids = [x["id"] for x in self.pool()] if state_ else []
                self.second_says("\n".join(f"{i}: AGREE - fine" for i in ids + [f"A{n}" for n in range(1, 9)]), dec, cmd="wording")
                monkeypatch.setattr(R, "launch", real)
            items = os.path.join(self.out, "items.yaml")
            if self.auto_items and not os.path.isfile(items):   # what the programs list is not the subject here
                R.dump({"numbers": [], "checks": [], "figures": [], "links": [], "intervals": [], "limits": [], "not_run": [], "output": True}, items)
            return self.decide("build", dec, *extra)

        def final(self):
            return yaml.safe_load(open(os.path.join(self.out, "FINDINGS-FINAL.yaml"), encoding="utf-8"))["findings"]

        def second_says(self, text, dec, monkeypatch=monkeypatch, seen=None, cmd="second", wait=540, opens=("02-analysis/out.txt",), models=None):
            asked = []

            def fake(root, name, names, model, brief, computed=None):
                d = os.path.join(root, name)
                if seen is not None:
                    seen.append(open(brief, encoding="utf-8").read())
                os.makedirs(os.path.join(d, "work"))
                said = text if isinstance(text, str) else text[len(asked) % len(text)]   # a list = one answer per reader
                asked.append(name)
                if models is not None:
                    models.append(model)
                with open(os.path.join(d, "stream.jsonl"), "w", encoding="utf-8") as fh:
                    log_calls(fh, [("Read", {"file_path": f}) for f in opens])
                    fh.write(json.dumps({"type": "result", "result": said}) + "\n")
                json.dump({"rc": 0, "seconds": 1}, open(os.path.join(d, "done.json"), "w"))
                return {"name": name, "pid": 0, "started": 0, "model": model}
            monkeypatch.setattr(R, "launch", fake)
            return self.decide(cmd, dec, "--timeout", wait)
    w = W()
    w.tmp = tmp_path
    return w


TWO = [F(), F("should", 2, "The mean was 5.2", "mean is 5.4", "'5.2' -> '5.4'")]
REF = {"id": "R1-001", "reason": "r", "evidence_quote": "N = 90", "evidence_file": "out.txt"}


def ready(ws, *reads):
    ws.prepare()
    for r in reads or ([dict(x) for x in TWO],):
        ws.read(r)
    rc, out = ws.run("collect")
    assert rc == 0, out


def test_everything_is_kept(ws):
    ready(ws, [dict(x) for x in TWO], [dict(x) for x in TWO])
    rc, out = ws.build({"merge": [{"keep": "R1-001", "same": ["R2-001"]}], "confirmed": ["R1-002", "R2-002"]})
    assert rc == 0, out
    assert sorted(i for f in ws.final() for i in f["from"]) == ["R1-001", "R1-002", "R2-001", "R2-002"]


def test_real_processes_start_and_finish(ws, monkeypatch):
    fake = ws.tmp / "fake.py"
    fake.write_text("import json,sys\nsys.stdin.read()\nopen('FINDINGS.yaml','w').write('findings:\\n- {severity: must, doc: main, where: para 1, quote: We recruited 100 people., claim: c, fix: f}\\n')\n"
                    "for e in ({'type':'assistant','message':{'content':[{'type':'tool_use','id':'1','name':'Read','input':{'file_path':'01-manuscript/paper.txt'}}]}}, {'type':'user','message':{'content':[{'type':'tool_result','tool_use_id':'1','content':'x'}]}}, {'type':'result','result':'done'}): print(json.dumps(e))\n")
    folder = ws.tmp / "path"   # a stand-in for the `claude` command
    folder.mkdir()
    one = folder / ("claude.bat" if os.name == "nt" else "claude")
    one.write_text(f'@"{sys.executable}" "{fake}"\n' if os.name == "nt" else f'#!/bin/sh\nexec "{sys.executable}" "{fake}"\n')
    one.chmod(0o755)
    monkeypatch.setenv("PATH", str(folder) + os.pathsep + os.environ["PATH"])
    ws.prepare()
    assert ws.run("start", "--n", 2)[0] == 0
    assert ws.run("wait", "--timeout", 60)[0] == 0
    rc, out = ws.run("collect")
    assert rc == 0 and len(ws.pool()) == 2, out


def test_quotes_and_duplicates_are_reported(ws):
    ready(ws, [F(), F("nice", 3, "Text that is not there")], [F()])
    d = yaml.safe_load(open(os.path.join(ws.out, "reads.yaml"), encoding="utf-8"))
    assert [p["quote_ok"] for p in d["pool"]] == [True, False, True]
    assert ["R1-001", "R2-001"] in [x[:2] for x in d["suggested_duplicates"]]


def test_paragraph_references():
    assert R.paras_of("Table 7, paras 317, 324-326 and para 9") == {317, 324, 325, 326, 9}


@pytest.mark.parametrize("content,kw,why", [(None, {}, "no findings"), (TWO, {"rc": 2}, "exit 2"),
                                            (TWO, {"calls": [("Read", {"file_path": "../../secret.txt"})]}, "secret")])
def test_unusable_reads_are_refused(ws, content, kw, why):
    ws.prepare()
    ws.read(content, **kw)
    rc, out = ws.run("collect")
    assert rc == 1 and why in out


def test_undecided_findings_stop_the_build(ws):
    ready(ws)
    rc, out = ws.build({"confirmed": ["R1-001"]})
    assert rc == 1 and "nobody decided" in out and "R1-002" in out


def test_unsettled_ships_as_comment_and_caps_the_verdict(ws):
    ready(ws)
    rc, out = ws.build({"unsettled": [{"id": "R1-001", "why": "the data file is not in the package"}], "confirmed": ["R1-002"]})
    assert rc == 0 and "PARTIAL" in out
    assert [f["ship"] for f in ws.final()] == ["comment", "tracked"]


def test_false_refutation_quote_is_refused(ws):
    ready(ws, [F("should")])
    assert ws.build({"refuted": [{**REF, "evidence_quote": "N = 91"}]})[0] == 1
    assert ws.build({"refuted": [REF]})[0] == 0


def test_unknown_ids_and_double_decisions(ws):
    ready(ws, [F(), F()])
    assert "unknown id" in ws.build({"confirmed": ["R1-001", "R1-002", "R9-999"]})[1]
    m = {"keep": "R1-001", "same": ["R1-002"]}
    assert "both kept and refuted" in ws.build({"merge": [m], "refuted": [REF]})[1]
    assert "two merge entries" in ws.build({"merge": [m, {"keep": "R1-002", "same": ["R1-001"]}]})[1]
    assert "merge entry" in ws.build({"merge": [["R1-001", "R1-002"]]})[1]
    assert "not as a list" in ws.build({"change": [{"id": "R1-001", "fix": "x"}], "confirmed": ["R1-002"]})[1]


def test_added_findings_need_a_source(ws):
    ready(ws, [F()])
    add = {**F(quote="The mean was 5.2", fix="'5.2' -> '5.4'", para=2), "source": "numbers-trace"}
    assert ws.build({"confirmed": ["R1-001"], "added": [add]})[0] == 1
    rc, out = ws.build({"confirmed": ["R1-001"], "added": [{**add, "evidence_file": "out.txt", "evidence_quote": "mean 5.4"}]})
    assert rc == 0 and len(ws.final()) == 2, out
    (ws.tmp / "run" / "computed").mkdir()
    (ws.tmp / "run" / "computed" / "trace.txt").write_text("computed mean 5.4", encoding="utf-8")   # what this run's code printed
    (ws.tmp / "run" / "notes.txt").write_text("computed mean 5.4", encoding="utf-8")
    assert ws.build({"confirmed": ["R1-001"], "added": [{**add, "evidence_file": "../notes.txt", "evidence_quote": "computed mean 5.4"}]})[0] == 1
    assert ws.build({"confirmed": ["R1-001"], "added": [{**add, "evidence_file": "trace.txt", "evidence_quote": "computed mean 5.4"}]})[0] == 0
    (ws.tmp / "elsewhere.txt").write_text("computed mean 5.4", encoding="utf-8")
    assert ws.build({"confirmed": ["R1-001"], "added": [{**add, "evidence_file": "../elsewhere.txt", "evidence_quote": "computed mean 5.4"}]})[0] == 1


def test_second_opinion_decides(ws):
    ready(ws, [F()])
    dec = {"refuted": [REF]}
    assert "second" in ws.build(dec)[1]
    ws.second_says("R1-001: DISAGREE - the error is real", dec)
    rc, out = ws.build(dec)
    assert rc == 1 and "DISAGREE" in out


def test_second_opinion_agrees_but_only_for_that_decision(ws):
    ready(ws, [F()])
    dec = {"refuted": [REF]}
    ws.second_says("Checked.\n**R1-001**: AGREE - N is planned N", dec)
    assert ws.build(dec)[0] == 0
    rc, out = ws.build({"change": {"R1-001": {"severity": "nice", "why": "small"}}})   # another decision: ask again
    assert rc == 1 and "second" in out


@pytest.mark.parametrize("text", ["R1-001: I do NOT AGREE, the error is real", "R1-001: AGREE - x\nR1-001: DISAGREE - y", "All fine."])
def test_bug_dissent_passed_as_agreement(ws, text):
    ready(ws, [F()])
    if hasattr(R, "second"):
        dec = {"refuted": [REF]}
        ws.second_says(text, dec)
    else:
        open(os.path.join(ws.out, "s.md"), "w").write(text + "\n" + " " * 40)
        dec = {"refuted": [{**REF, "second_opinion": "s.md"}]}
    assert ws.build(dec)[0] == 1


def test_bug_read_added_after_collect_is_not_dropped(ws):
    ready(ws, [F()])
    ws.read([F(para=2, quote="The mean was 5.2")])
    assert ws.build({"confirmed": ["R1-001"]})[0] == 1


def test_bug_nothing_reviewed_is_not_a_clean_result(ws):
    ws.prepare()
    ws.run("collect")
    assert ws.build({})[0] == 1


BROKEN = """findings:
  - id: F-001
    severity: must
    doc: main
    where: para 1
    quote: "We recruited 100 people."
    claim: N is wrong: the output says 90
    fix: "'100' -> '90'"
  - id: F-002
    severity: should
    doc: main
    where: para 2
    quote: "The mean was 5.2"
    claim: "mean is 5.4"
    fix: "'5.2' -> '5.4'"
coverage:
  examined: [paper.txt]
"""


def test_bug_broken_file_is_not_replaced_by_the_summary(ws):
    ws.prepare()
    ws.read(BROKEN, message="```yaml\nfindings:\n- {claim: only one here, quote: q}\n```")
    ws.run("collect")
    text = json.dumps(ws.pool())
    assert "the output says 90" in text and "mean is 5.4" in text and "only one here" in text
    assert len(ws.pool()) == 3


def test_bug_two_findings_lists_are_both_kept(ws):
    ws.prepare()
    one = yaml.safe_dump({"findings": [F(claim="first list")]})
    ws.read(one + yaml.safe_dump({"findings": [F(claim="second list")]}))
    ws.run("collect")
    assert "first list" in json.dumps(ws.pool()) and "second list" in json.dumps(ws.pool())


def test_bug_odd_items_are_pooled_not_dropped(ws):
    ws.prepare()
    ws.read([F(), "para 12: N should be 90", {"severity": "must", "evidence": "N = 90", "fix": "N = 100 -> N = 90"},
             {"severity": "critical", "issue": "df is wrong", "quote": 100}])
    ws.run("collect")
    assert len(ws.pool()) == 4 and "df is wrong" in json.dumps(ws.pool())
    assert ws.pool()[3]["severity"] == "must"


def test_bug_change_on_a_merged_report_is_used(ws):
    ready(ws, [F("should")], [F("should", 2, "The mean was 5.2", "same", "'100' -> '95'")])
    m = {"merge": [{"keep": "R1-001", "also": ["R2-001"]}]}
    assert ws.build({**m, "change": {"R2-001": {"fix": "'100' -> '90'", "why": "output"}}})[0] == 0
    assert [a["fix"] for a in ws.final()[0]["actions"]] == ["'100' -> '90'"] * 2
    assert "on the kept finding" in ws.build({**m, "change": {"R2-001": {"severity": "nice", "why": "x"}}})[1]


@pytest.mark.parametrize("sev", ["", None, "low"])
def test_bug_empty_severity_is_not_a_silent_downgrade(ws, sev):
    ready(ws, [F()])
    assert ws.build({"change": {"R1-001": {"severity": sev, "why": "x"}}})[0] == 1


def test_bug_merge_does_not_hide_a_downgrade(ws):
    ready(ws, [F("should")], [F("must")])
    assert ws.build({"merge": [{"keep": "R1-001", "same": ["R2-001"]}], "change": {"R1-001": {"severity": "should", "why": "x"}}})[0] == 1


DF = F("should", quote="t(98) = 2.31, p = .023", claim="df wrong", fix="'t(98)' -> 't(97)'")


@pytest.mark.parametrize("b,more", [
    (F("should", quote="t(98) = 2.31, p = .023", fix="'p = .023' -> 'p = .032'"), "0.032|.032"),        # another value
    (F("should", quote="t(98) = 2.31, p = .023", fix="'t(98)' -> 't(97)'; 'Signal' -> 'No signal'"), "2 replacements"),
    (F("should", quote="p = .023", fix="para 0 't(98)' -> 't(97)'"), ""),                               # a repeat
    (F("should", quote="t(98) = 2.31, p = .023", fix="'t(98)' -> 't(96)'"), "96"),                      # a rival fix
])
def test_bug_a_merge_cannot_hide_a_correction(ws, b, more):   # declared by the editor and checked, never guessed by code
    ready(ws, [DF], [b])
    rc, out = ws.build({"merge": [{"keep": "R1-001", "same": ["R2-001"]}]})
    assert rc == (1 if more else 0) and (not more or any(m in out for m in more.split("|"))), out
    dec = {"merge": [{"keep": "R1-001", "same": [{"id": "R2-001", "why": "the output says 97"}]}]}
    ws.second_says("R2-001: AGREE - it does", dec)   # whatever its grade
    assert ws.build(dec)[0] == 0
    assert ws.build({"merge": [{"keep": "R1-001", "also": ["R2-001"]}]})[0] == 0
    assert [x["id"] for x in ws.final()[0]["actions"]] == ["F-001-a", "F-001-b"]


def test_bug_setting_a_must_fix_correction_aside_needs_the_second_model(ws):
    ready(ws, [F()], [F(fix="'100' -> '95'")])
    assert "second" in ws.build({"merge": [{"keep": "R1-001", "same": [{"id": "R2-001", "why": "output says 90"}]}]})[1]


@pytest.mark.parametrize("c", [{"fix": "reword it"}, {"claim": "style only"}, {"doc": "supplementary"}])
def test_bug_a_must_fix_cannot_be_neutralised_quietly(ws, c):
    ready(ws, [F()])
    dec = {"change": {"R1-001": {**c, "why": "fine"}}}
    assert "second" in ws.build(dec)[1]
    ws.second_says("R1-001: AGREE - ok", dec)
    assert ws.build(dec)[0] == 0
    dec["change"]["R1-001"]["fix"] = "'100' -> '400'"   # an approval covers one exact decision
    assert ws.build(dec)[0] == 1


def test_bug_values_stay_as_written(ws):   # 3.40 became 3.4, `Study #2` became `Study`
    ws.prepare()
    ws.read("findings:\n- severity: must\n  doc: main\n  where: para 2\n  quote: 5.2\n  claim: Study #2 is wrong\n  fix: 3.40\n"
            "- {severity: must, doc: main, where: para 2, quote: .050, claim: 2:1, fix: yes}\n")
    ws.run("collect")
    a, b = ws.pool()
    assert (a["fix"], a["claim"], b["quote"], b["claim"], b["fix"]) == ("3.40", "Study #2 is wrong", ".050", "2:1", "yes")


@pytest.mark.parametrize("text,n", [
    ("findings:\n  - claim: a: b\n    quote: q\n  - claim: c2\n    quote: q\ncoverage:\n- file: x.txt\n  read: all\n", 2),
    ("findings:\n- claim: first\n- second error\n- quote: \"unterminated\n", 3),
    ("findings:\n  - claim: a: b\n  - claim: c2\n- claim: appended at another indent\n", 3),
    ("findings:\n- claim: one\n  quote: q\n  claim: ran into the one above\n- claim: two\n", 2),
])
def test_bug_recovery_loses_nothing(text, n):
    items, _, how = R.parse_findings(text)
    assert len(items) == n and how != "whole", items
    assert "ran into" not in text or "ran into" in json.dumps(items) and "one" in json.dumps(items[0])


def test_bug_a_replaced_read_no_longer_blocks(ws):
    ws.prepare()
    ws.read([F()], rc=124)
    s = ws.state()
    json.dump({**s, "wanted": 1}, open(os.path.join(ws.out, "state.json"), "w"))
    assert ws.run("collect")[0] == 1
    ws.read([F()])
    assert ws.run("collect")[0] == 0
    rc, out = ws.build({"confirmed": ["R2-001"]})
    assert rc == 0 and "PARTIAL" not in out


def test_bug_a_clean_paper_is_not_a_failed_read(ws):
    ws.prepare()
    ws.read("findings: []\ncoverage:\n  examined: [paper.txt]\n")
    assert ws.run("collect")[0] == 0


def test_bug_a_refused_prepare_leaves_nothing(ws):
    assert ws.prepare("--supp", ws.tmp / "typo.docx")[0] == 1
    assert os.listdir(ws.tmp / "reads") == [] and ws.prepare()[0] == 0


def test_bug_brief_lists_only_what_is_packaged(ws):
    (ws.tmp / "plan.rtf").write_text("x")
    ws.prepare("--prereg", ws.tmp / "plan.rtf")
    s = ws.state()
    assert s["skipped"] and "a pre-registration" not in open(os.path.join(s["root"], "brief.md"), encoding="utf-8").read().split("```")[0][:1500]


def test_reads_can_use_different_models(ws, monkeypatch):
    ws.prepare()
    monkeypatch.setattr(R, "launch", lambda root, name, names, model, brief: {"name": name, "pid": 0, "started": 0, "model": model})
    ws.run("start", "--n", 3, "--model", "opus,sonnet")
    assert [r["model"] for r in ws.state()["reads"]] == ["opus", "sonnet", "opus"]


def test_a_replacement_read_is_the_model_it_replaces(ws, monkeypatch):
    ws.prepare()
    ws.read([F()])
    ws.read([F()], rc=1)
    s = ws.state()
    s["reads"][1]["model"] = "sonnet"
    json.dump({**s, "wanted": 2}, open(os.path.join(ws.out, "state.json"), "w"))
    ws.run("collect")
    monkeypatch.setattr(R, "launch", lambda root, name, names, model, brief: {"name": name, "pid": 0, "started": 0, "model": model})
    ws.run("start", "--add", "--n", 1)
    assert ws.state()["reads"][2]["model"] == "sonnet"


def test_the_model_that_answered_is_recorded(ws, tmp_path):
    p = tmp_path / "s.jsonl"
    p.write_text('{"type":"system","model":"claude-opus-5-5"}\n')
    assert R.served(str(p)) == "claude-opus-5-5"


def test_bug_an_added_finding_can_be_unsettled(ws):   # a value no output reproduces had to be guessed
    ready(ws, [F("should")])
    add = {**F(quote="The mean was 5.2", para=2, fix="authors to supply the output"), "source": "numbers-trace", "evidence_file": "out.txt",
           "evidence_quote": "mean 5.4", "unsettled": "no output has it"}
    rc, out = ws.build({"confirmed": ["R1-001"], "added": [add]})
    assert rc == 0 and "PARTIAL" in out and [f["ship"] for f in ws.final()] == ["comment", "tracked"]


def test_bug_changing_where_does_not_lose_the_other_places(ws):
    ready(ws, [F("should", where="para 1")], [F("should", where="para 3")])
    ws.build({"merge": [{"keep": "R1-001", "same": ["R2-001"]}], "change": {"R1-001": {"where": "para 2", "why": "wrong number"}}})
    assert ws.final()[0]["actions"][0]["places"] == ["F-001-a-m2", "F-001-a-m3"]


def test_bug_dropping_a_place_of_a_must_fix_needs_the_second_model(ws):
    ready(ws, [F(where="paras 1, 3")])
    assert "second" in ws.build({"change": {"R1-001": {"where": "para 1", "why": "x"}}})[1]
    assert ws.build({"change": {"R1-001": {"where": "paras 1-3", "why": "x"}}})[0] == 0


def test_bug_unsettled_after_dissent_is_a_way_out(ws):
    ready(ws, [F()])
    dec = {"change": {"R1-001": {"fix": "'100' -> '400'", "why": "x"}}}
    ws.second_says("R1-001: DISAGREE - 90", dec)
    assert ws.build(dec)[0] == 1
    assert ws.build({**dec, "unsettled": [{"id": "R1-001", "why": "two views"}]})[0] == 0


def test_values():
    for text, want in [("change the N in para 12 to 120", {"120"}), ("in Table 3, 45 should be 54", {"45", "54"}), ("baseline 45", {"45"}),
                       ("Table 3, 4.52", {"4.52"}), ("change to -.25", {"-.25"}), ("0.45", {".45"}), ("18-99", {"18", "99"})]:
        assert R.nums(text) == want, text


@pytest.mark.parametrize("text,n", [
    ("- {severity: must, claim: a}\n- {severity: must, claim: b}\n", 2), ("Findings:\n- claim: a\n", 1),
    ("```yaml\nfindings:\n- claim: a\n```\nOne more:\n```yaml\n- severity: must\n  claim: b\n```\n", 2)])
def test_bug_other_shapes_of_a_list(text, n):
    assert len(R.parse_findings(text)[0]) == n


def test_places():
    assert R.places_of("main para 50 (Table 6); supplementary paras 81, 84-86", "both") == [("m", 50, 50), ("s", 81, 81), ("s", 84, 86)]
    assert R.places_of("paras 3, 5 (see supplementary Table 1), para 9", "main") == [("m", 3, 3), ("m", 5, 5), ("m", 9, 9)]
    m = lambda *n: [("m", x, x) for x in n]
    for w, doc, want in [   # every shape here is from a real read or a review (2,434 real `where` replayed)
            ("para 53 (also 54, 55, 68)", "main", m(53, 54, 55, 68)), ("paras 31 (twice) and 34", "main", m(31, 34)),
            ("para 14, 2nd sentence", "main", m(14)), ("para 12, 3 occurrences", "main", m(12)), ("para 43 (comment 7)", "main", m(43)),
            ("paras 17 and 18 against para 5", "main", m(17, 18, 5)), ("para 9 (95% CI)", "main", m(9)),
            ("paras 23, 24 (Table 4); 26, 27 (Table 5)", "main", m(23, 24, 26, 27)),
            ("Table S2, main effect row, para 14", "supplementary", [("s", 14, 14)]),
            ("para 12 (main) and para 4 (supplementary)", "both", [("m", 12, 12), ("s", 4, 4)]), ("Abstract", "main", [("p", 0, 0)])]:
        assert R.places_of(w, doc) == want, w
    ok = [("F-1-a-m321", "F-1-a-m321"), ("F-1-a-m321-2", "F-1-a-m317..327"), ("F-1-a-s9", "F-1-a-p9"), ("F-1-a-p0-1", "F-1-a-p0"), ("F-1-a-m0", "F-1-a-p0")]
    no = [("F-1-a-m3210", "F-1-a-m321"), ("F-1-b-m321", "F-1-a-m321"), ("F-1-a-s321", "F-1-a-m321"), ("F-1-a-m12", "F-1-a-p0")]
    assert all(R.at_place(*x) for x in ok) and not any(R.at_place(*x) for x in no)


def test_bug_second_opinion_sees_every_merged_report(ws):
    ready(ws, [F("should", claim="small")], [F("must", 2, "The mean was 5.2", claim="big")])
    dec = {"merge": [{"keep": "R1-001", "also": ["R2-001"]}], "change": {"R1-001": {"severity": "nice", "why": "style"}}}
    seen = []
    ws.second_says("R1-001: AGREE - ok", dec, seen=seen)
    assert "small" in seen[0] and "big" in seen[0]


def test_bug_unclear_second_opinion_is_asked_again_and_history_kept(ws):
    ready(ws, [F()])
    dec = {"refuted": [REF]}
    ws.second_says("no line for it", dec)
    rc, out = ws.second_says("R1-001: AGREE - planned N", dec)
    assert "AGREE" in out and ws.build(dec)[0] == 0
    assert len(json.load(open(os.path.join(ws.out, "second.json"), encoding="utf-8"))["R1-001"]["history"]) == 2


def test_bug_a_copied_locator_does_not_make_a_quote_wrong(ws):   # many real findings were flagged for it
    ready(ws, [F(quote="[para 2] recruited 100 people"), F(quote="[para 2] recruited 120 people")])
    assert [x["quote_ok"] for x in ws.pool()] == [True, False]


def test_bug_a_changed_quote_must_be_in_the_manuscript(ws):
    ready(ws, [F()])
    assert ws.build({"change": {"R1-001": {"quote": "We recruited 120 people.", "why": "tidied"}}})[0] == 1
    assert ws.build({"change": {"R1-001": {"quote": "recruited 100 people", "why": "shorter"}}})[0] == 0


def test_bug_decisions_file_is_not_evidence(ws):
    ready(ws, [F("should")])
    (ws.tmp / "run" / "d.yaml").write_text("N = 77", encoding="utf-8")
    assert ws.build({"refuted": [{**REF, "evidence_file": "d.yaml", "evidence_quote": "N = 77"}]})[0] == 1


def test_bug_quote_fragments_must_be_in_order(ws):
    ready(ws, [F("should")])
    assert ws.build({"refuted": [{**REF, "evidence_quote": "N = 90 ... N = 100"}]})[0] == 1
    assert ws.build({"refuted": [{**REF, "evidence_quote": "N = 100 ... N = 90"}]})[0] == 0


def test_bug_a_read_without_a_log_is_not_sealed(ws):
    ws.prepare()
    ws.read([F()], log=False)
    assert ws.run("collect")[0] == 1


@pytest.mark.parametrize("call", [("Bash", {"command": "cat C:/x"}), ("Glob", {"pattern": "C:/Users/**/*.yaml"})])
def test_bug_other_ways_out_of_the_folder(ws, call):
    ws.prepare()
    ws.read([F()], calls=[call])
    assert ws.run("collect")[0] == 1


def test_bug_unreadable_main_manuscript(ws):
    (ws.tmp / "paper.doc").write_text("x")
    rc, _ = ws.run("prepare", "--no-target", "none", "--main", ws.tmp / "paper.doc", "--supp", ws.tmp / "out.txt")
    assert rc == 1


def test_bug_names_that_differ_only_in_case(ws):
    (ws.tmp / "b").mkdir()
    (ws.tmp / "b" / "PAPER.txt").write_text("the supplementary", encoding="utf-8")
    ws.prepare("--supp", ws.tmp / "b" / "PAPER.txt")
    d = os.path.join(ws.state()["root"], "package", "01-manuscript")
    assert sorted(open(os.path.join(d, f), encoding="utf-8").read() for f in os.listdir(d)) == sorted([PAPER, "the supplementary"])


def test_bug_clean_only_deletes_its_own_folder(ws):
    ws.prepare()
    other = ws.tmp / "mvread-0123456789"
    other.mkdir()
    s = ws.state()
    json.dump({**s, "root": str(other)}, open(os.path.join(ws.out, "state.json"), "w"))
    assert ws.run("clean")[0] == 1 and other.is_dir()


def test_bug_refused_read_needs_saying_so(ws):
    ws.prepare()
    ws.read([F()])
    ws.read([F(claim="only here")], rc=2)
    ws.run("collect")
    assert ws.build({"confirmed": ["R1-001"]})[0] == 1
    rc, out = ws.build({"confirmed": ["R1-001"]}, "--accept-refused")
    assert rc == 0 and "PARTIAL" in out
    assert "only here" in open(os.path.join(ws.out, "raw", "r2-file.txt"), encoding="utf-8").read()


def test_bug_delivery_is_checked_place_by_place(ws):   # many findings reached fewer places than they name
    ready(ws, [F(), F("should", 2, "The mean was 5.2", "mean is 5.4", "'5.2' -> '5.4'")],
          [F(claim="also elsewhere", doc="both", where="main para 1, para 3; supplementary para 7")])
    dec = {"merge": [{"keep": "R1-001", "same": ["R2-001"]}], "unsettled": [{"id": "R1-002", "why": "x"}]}
    rc, out = ws.build(dec)
    assert rc == 0 and "2 separate corrections at 4 places" in out, out
    assert ws.final()[0]["actions"][0]["places"] == ["F-001-a-m1", "F-001-a-m3", "F-001-a-s7"]
    yes, no = {"proposes_change": True, "instances": 1}, {"proposes_change": False, "instances": 0}
    all_ = {"F-001-a-m1": yes, "F-001-a-m3-2": yes, "F-001-a-s7": yes, "F-002-a-m2": no}

    def go(edits, issues="F-001 F-002", waive=None, copy=True, **k):
        if copy:
            docx(ws.tmp / "x.docx", "<w:p><w:r><w:t>Text.</w:t></w:r></w:p>", "".join(f'<w:comment w:id="{n}"><w:p><w:r><w:t>[AI | TIER 1 | {k}] why</w:t></w:r></w:p></w:comment>' for n, k in enumerate(edits)))
        (ws.tmp / "x.docx.delivery.json").write_text(json.dumps({"edits": edits, "self_check": "ok", "failed": [], **k}))
        cover = os.path.join(ws.out, "COVERAGE.md")
        (ws.tmp / "I.md").write_text((open(cover, encoding="utf-8").read() if os.path.isfile(cover) else "") + "\nverdict=INCONCLUSIVE\n" + issues, encoding="utf-8")
        (ws.tmp / "w.yaml").write_text(yaml.safe_dump(waive or {}))
        return ws.run("delivered", "--delivery", ws.tmp / "x.docx.delivery.json", "--issues", ws.tmp / "I.md", "--waive", ws.tmp / "w.yaml")

    def less(k):
        return {x: v for x, v in all_.items() if x != k}
    for k, place in (("F-001-a-m3-2", "F-001-a-m3"), ("F-001-a-s7", "F-001-a-s7")):
        rc, out = go(less(k))
        assert rc == 1 and place in out
    assert "no tracked change" in go({**all_, "F-001-a-m1": no})[1]
    assert "unsettled" in go({**all_, "F-002-a-m2": yes})[1]
    assert "not in I.md" in go(all_, "F-001")[1]
    assert "no place in the final list" in go({**all_, "F-009-a-m1": yes})[1]
    assert go(all_, failed=["F-009"])[0] == 1
    assert go(all_, self_check="failed")[0] == 1
    w = {"F-001-a-s7": "only cited as the source"}
    assert "does not name it" in go(less("F-001-a-s7"), waive=w)[1]
    root = ws.state()["root"]
    assert os.path.isdir(root)
    go({}, issues="F-001")
    assert ws.build(dec)[0] == 0
    os.utime(os.path.join(ws.out, "FINDINGS-FINAL.yaml"), None)
    os.utime(ws.tmp / "x.docx", (1, 1))
    out = go(all_, copy=False)[1]
    assert "made before the final list" in out and "I.md: written before" not in out
    os.utime(ws.tmp / "I.md", (1, 1))
    rc, out = ws.run("delivered", "--delivery", ws.tmp / "x.docx.delivery.json", "--issues", ws.tmp / "I.md")
    assert "I.md: written before" in out
    rc, out = go(less("F-001-a-s7"), "F-001 F-002; F-001-a-s7 only cited as the source", waive=w)
    assert rc == 0 and "only cited as the source" in out, out
    assert not os.path.exists(root)


def test_building_the_same_list_again_keeps_the_copies_valid(ws):
    ready(ws, [F()])
    p = os.path.join(ws.out, "FINDINGS-FINAL.yaml")
    ws.build({"confirmed": ["R1-001"]})
    os.utime(p, (5, 5))
    ws.build({"confirmed": ["R1-001"]})
    assert os.stat(p).st_mtime == 5
    ws.build({"unsettled": [{"id": "R1-001", "why": "x"}]})
    assert os.stat(p).st_mtime > 5


W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def docx(path, body, comments=""):
    import zipfile
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W_NS}><w:body>{body}</w:body></w:document>")
        if comments:
            z.writestr("word/comments.xml", f"<w:comments {W_NS}>{comments}</w:comments>")


def test_bug_a_comment_says_what_it_is_attached_to(tmp_path):   # every read misread comments on blank table cells
    p = lambda t, cid=None: "<w:p>" + (f'<w:commentRangeStart w:id="{cid}"/>' if cid else "") + f"<w:r><w:t>{t}</w:t></w:r></w:p>"
    c = lambda i, t: f'<w:comment w:id="{i}" w:author="A" w:date="2023-10-05T00:00:00Z">{p(t)}</w:comment>'
    docx(tmp_path / "m.docx", p("Opening text of the paper.", 8) + "<w:tbl><w:tr><w:tc>" + p("6 - Status quo") + "</w:tc><w:tc>" + p("-", 7) +
         "</w:tc></w:tr></w:tbl>", c(7, "Need to recheck this") + c(8, "Shorten"))
    assert R.docx_comments(str(tmp_path / "m.docx"), str(tmp_path / "c.txt")) == 2
    first, second = [x for x in (tmp_path / "c.txt").read_text(encoding="utf-8").split("\n\n") if x.startswith("[para")]
    assert "Shorten" in first and "Opening text of the paper." in first   # in document order
    assert "[para 2] comment 2" in second and "cell 2 of 2" in second and "6 - Status quo | [THIS CELL] -" in second


def test_unaccepted_tracked_changes_are_announced(tmp_path):   # otherwise met only when an edit is refused
    docx(tmp_path / "m.docx", "<w:p><w:r><w:t>One</w:t></w:r></w:p><w:p><w:r><w:t>Two </w:t></w:r><w:del w:id='1' w:author='A'>"
         "<w:r><w:delText>gone</w:delText></w:r></w:del></w:p>")
    assert R.tracked(str(tmp_path / "m.docx")) == [1]


def test_a_read_states_its_effort(tmp_path):
    c = R.seat_cmd("opus", str(tmp_path))
    assert c[c.index("--effort") + 1] == "high"


def test_bug_a_comment_names_its_words_and_its_blank_cell(tmp_path):
    t = lambda x: f"<w:r><w:t xml:space='preserve'>{x}</w:t></w:r>"
    cell = lambda *ps: "<w:tc>" + "".join(f"<w:p>{x}</w:p>" for x in ps) + "</w:tc>"
    mark = lambda i, x: f'<w:commentRangeStart w:id="{i}"/>{x}<w:commentRangeEnd w:id="{i}"/>'
    docx(tmp_path / "m.docx", "<w:p>" + t("A long sentence first. Then ") + mark(1, t("r = .34")) + t(" here.") + "</w:p><w:tbl><w:tr>" + cell(t("A" * 600)) +
         cell("") + cell(mark(2, "")) + cell(t("0.12"), t("0.05")) + "</w:tr></w:tbl>",
         "".join(f'<w:comment w:id="{i}" w:author="A"><w:p>{t("Correct this")}</w:p></w:comment>' for i in (1, 2)))
    R.docx_comments(str(tmp_path / "m.docx"), str(tmp_path / "c.txt"))
    text = (tmp_path / "c.txt").read_text(encoding="utf-8")
    assert 'on the words "r = .34"' in text and "cell 3 of 4" in text and "| [THIS CELL] (blank) | 0.12 0.05" in text


@pytest.mark.parametrize("change", ["<w:moveFrom w:id='1'><w:r><w:t>x</w:t></w:r></w:moveFrom>", "<w:moveTo w:id='1'><w:r><w:t>x</w:t></w:r></w:moveTo>",
                                    "<w:r><w:rPr><w:rPrChange w:id='1'/></w:rPr><w:t>x</w:t></w:r>", "<w:pPr><w:pPrChange w:id='1'/></w:pPr>"])
def test_every_kind_of_tracked_change_is_announced(tmp_path, change):
    docx(tmp_path / "m.docx", f"<w:p><w:r><w:t>One</w:t></w:r></w:p><w:p>{change}</w:p>")
    assert R.tracked(str(tmp_path / "m.docx")) == [1]


def test_a_tracked_row_is_announced(tmp_path):   # its marker is not inside any paragraph
    docx(tmp_path / "m.docx", "<w:p/><w:tbl><w:tr><w:trPr><w:ins w:id='1'/></w:trPr><w:tc><w:p/></w:tc></w:tr></w:tbl>")
    assert R.tracked(str(tmp_path / "m.docx")) == [1]


def test_blank_means_blank_and_every_commented_cell_is_marked(tmp_path):
    t = lambda x: f"<w:r><w:t>{x}</w:t></w:r>"
    c = lambda x, pr="": f"<w:tc>{pr}<w:p>{x}</w:p></w:tc>"
    docx(tmp_path / "m.docx", "<w:tbl><w:tr>" + c(t("Age")) + c('<w:commentRangeStart w:id="1"/>') + c('<w:commentRangeEnd w:id="1"/>') +
         c("<w:r><w:noBreakHyphen/><w:t>0.12</w:t></w:r>") + c('<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:r><m:t>.05</m:t></m:r></m:oMath>') +
         c("", "<w:tcPr><w:vMerge/></w:tcPr>") + "</w:tr></w:tbl>", f'<w:comment w:id="1" w:author="A"><w:p>{t("Correct this")}</w:p></w:comment>')
    R.docx_comments(str(tmp_path / "m.docx"), str(tmp_path / "c.txt"))
    assert "Age | [THIS CELL] (blank) | [THIS CELL] (blank) | -0.12 | .05 | (merged with the cell above)" in (tmp_path / "c.txt").read_text(encoding="utf-8")


def test_the_work_a_read_did_is_recorded(ws):
    p = os.path.join(ws.state()["root"] if os.path.isfile(os.path.join(ws.out, "state.json")) else os.path.dirname(ws.out), "s.jsonl")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(json.dumps({"type": "result", "usage": {"output_tokens": 97000}}) + "\n")
    assert R.tokens_out(p) == 97000 and R.tokens_out(p + ".none") is None


# ---- an error that was read can vanish when a merge calls its report covered
def cover_case(ws):
    ws.auto_cover = False
    ready(ws, [F()], [F(claim="N is 90, and a sample of students cannot support a claim about adults")])
    return {"merge": [{"keep": "R1-001", "same": ["R2-001"]}]}


def test_bug_a_merged_report_is_dropped_only_when_the_entry_says_it_all(ws):
    dec, seen = cover_case(ws), []
    rc, out = ws.build(dec)
    assert rc == 1 and "covered" in out
    ws.second_says("R2-001: DISAGREE - students cannot support a claim about adults", dec, seen=seen, cmd="covered")
    assert "cannot support a claim about adults" in seen[0] and "ENTRY" in seen[0]
    rc, out = ws.build(dec)
    assert rc == 1 and "students" in out
    dec["change"] = {"R1-001": {"claim": "N is 90, and students cannot support a claim about adults", "why": "both reports"}}
    ws.second_says("R2-001: AGREE - covered\nR1-001: AGREE - covered", dec, cmd="covered")   # a changed entry is asked about again
    ws.second_says("R1-001: AGREE - right", dec)
    assert ws.build(dec)[0] == 0


def test_a_report_kept_as_also_or_alone_needs_no_cover_check(ws):
    cover_case(ws)
    assert ws.build({"merge": [{"keep": "R1-001", "also": ["R2-001"]}]})[0] == 0
    assert "students" in ws.final()[0]["actions"][1]["claim"]   # its own point travels with its correction
    assert ws.build({"confirmed": ["R1-001", "R2-001"]})[0] == 0


def test_setting_part_of_a_must_fix_aside_always_needs_the_second_model(ws):
    cover_case(ws)
    dec = {"merge": [{"keep": "R1-001", "same": [{"id": "R2-001", "why": "the claim is about students only"}]}]}
    ws.second_says("R2-001: AGREE - covered", dec, cmd="covered")
    rc, out = ws.build(dec)
    assert rc == 1 and "second" in out


# ----
def test_a_part_set_aside_needs_the_second_model_whatever_its_grade(ws):
    ws.auto_cover = False
    ready(ws, [F()], [F("should", claim="N is 90, and students are not adults")])
    dec = {"merge": [{"keep": "R1-001", "same": [{"id": "R2-001", "why": "irrelevant"}]}]}
    ws.second_says("R2-001: AGREE - covered", dec, cmd="covered")
    assert "R2-001" in ws.build(dec)[1]


def test_rewriting_a_report_cannot_drop_its_own_point(ws):
    ws.auto_cover = False
    ready(ws, [F("should", claim="N is 90, and students are not adults")])
    dec, seen = {"change": {"R1-001": {"claim": "N is 90", "why": "shorter"}}}, []
    rc, out = ws.build(dec)
    assert rc == 1 and "covered" in out
    ws.second_says("R1-001: DISAGREE - students are not adults", dec, seen=seen, cmd="covered")
    assert "students are not adults" in seen[0] and "shorter" in seen[0]
    assert ws.build(dec)[0] == 1
    assert ws.build({"change": {"R1-001": {"severity": "nice", "why": "small"}}})[0] == 0   # its text is untouched


def test_editing_the_dropped_report_does_not_clear_it(ws):
    dec, seen = cover_case(ws), []
    dec["change"] = {"R2-001": {"claim": "N is 90", "why": "same thing"}}
    ws.second_says("R2-001: AGREE - covered", dec, seen=seen, cmd="covered")
    assert "cannot support a claim about adults" in seen[0]


def test_a_new_reader_is_told_what_the_earlier_one_missed(ws):
    dec, seen = cover_case(ws), []
    ws.second_says("R2-001: DISAGREE - students versus adults", dec, cmd="covered")
    dec["change"] = {"R1-001": {"claim": "N is 90!", "why": "x"}}
    ws.second_says("R2-001: AGREE - covered", dec, seen=seen, cmd="covered")
    assert "students versus adults" in seen[0]


@pytest.mark.parametrize("text", ["R1-001: AGREE\nR1-002: AGREE - x", "### REPORT R1-001: AGREE - covered\nREPORT R1-002: AGREE"])
def test_answer_lines_are_read_one_by_one(ws, text):
    ready(ws)
    dec = {"change": {i: {"claim": "short", "why": "w"} for i in ("R1-001", "R1-002")}}
    assert "NO CLEAR" not in ws.second_says(text, dec, cmd="covered")[1]


def test_either_of_two_readers_can_stop_a_merge(ws):
    dec = cover_case(ws)
    rc, out = ws.second_says(["R2-001: AGREE - covered", "R2-001: DISAGREE - students versus adults"], dec, cmd="covered")
    assert "students versus adults" in out and ws.build(dec)[0] == 1
    dec["merge"][0]["also"] = dec["merge"][0].pop("same")
    assert ws.build(dec)[0] == 0


def test_one_silent_reader_is_not_agreement(ws):
    dec = cover_case(ws)
    ws.second_says(["R2-001: AGREE - covered", "Looks fine."], dec, cmd="covered")
    assert ws.build(dec)[0] == 1


def test_a_half_started_pair_of_readers_starts_again(ws, monkeypatch):
    dec, real = cover_case(ws), R.launch

    def once(root, name, *a, calls=[]):
        calls.append(name)
        if len(calls) > 1:
            raise R.Refused("no more processes")
        return {"name": name, "pid": 0, "started": 0, "model": "opus"}
    monkeypatch.setattr(R, "launch", once)
    ws.decide("covered", dec, "--timeout", 0)
    ws.second_says("R2-001: AGREE - covered", dec, cmd="covered", wait=0)
    assert len([x for x in ws.state()["seconds"] if x["name"] in ("s2", "s3")]) == 2


def test_a_dead_reader_can_be_replaced(ws, monkeypatch):
    dec = cover_case(ws)

    def dead(root, name, *a):
        os.makedirs(os.path.join(root, name))
        json.dump({"rc": 1, "seconds": 1}, open(os.path.join(root, name, "done.json"), "w"))
        return {"name": name, "pid": 0, "started": 0, "model": "opus"}
    monkeypatch.setattr(R, "launch", dead)
    assert ws.decide("covered", dec)[0] == 1
    ws.second_says("R2-001: AGREE - covered", dec, cmd="covered")
    assert ws.build(dec)[0] == 0


# ---- three counted runs lost a caution, delivered a null result as proof, and hid a repair in another finding
NULL = "'no support for an interaction' -> 'no support for an interaction, which shows that the effects add up'"


def test_bug_a_correction_that_claims_too_much_is_not_built(ws):
    ws.auto_words, seen = False, []
    ready(ws, [F("nice", fix=NULL)])   # unchanged, unmerged and minor: neither `covered` nor `second` ever saw it
    dec = {"confirmed": ["R1-001"]}
    rc, out = ws.build(dec)
    assert rc == 1 and "wording" in out
    ws.second_says("R1-001: DISAGREE - 'shows that the effects add up'; write 'consistent with'", dec, seen=seen, cmd="wording")
    assert "add up'" in seen[0] and "equivalence test" in seen[0]
    assert "add up" in ws.build(dec)[1]
    dec = {"change": {"R1-001": {"fix": "'a' -> 'no support for an interaction'", "why": "a null is not proof"}}}
    assert "again" in ws.build(dec)[1]
    ws.second_says("R1-001: AGREE - fine", dec, cmd="wording")
    ws.auto_cover = True
    assert ws.build(dec)[0] == 0


def test_wording_covers_further_corrections_and_added_findings(ws):
    ws.auto_words, seen = False, []
    ready(ws, [F()], [F(fix=NULL)])
    dec = {"merge": [{"keep": "R1-001", "also": ["R2-001"]}],
           "added": [{"source": "numbers-trace", "class": "number", "severity": "must", "doc": "main", "where": "para 1", "quote": "We recruited 100 people.",
                      "claim": "added claim", "evidence_file": "out.txt", "evidence_quote": "N = 90", "fix": "added fix"}]}
    ws.second_says("R1-001: AGREE - fine\nA1: DISAGREE - too strong", dec, seen=seen, cmd="wording")
    assert "add up" in seen[0] and "added fix" in seen[0]
    assert "A1" in ws.build(dec)[1]
    ws.second_says("A1: AGREE - fine", dec, cmd="wording")
    assert "A1" in ws.build(dec)[1]
    dec["added"][0]["why"] = "the test is an equivalence test"
    ws.second_says("A1: AGREE - fine", dec, cmd="wording")
    assert ws.build(dec)[0] == 0


def see_case(ws, sev="must"):
    ws.auto_cover = False
    ready(ws, [F(), F(sev, 2, "The mean was 5.2", "the note names no contrast", "name the contrast in the note")], [F(claim="N is 90; and the note names no contrast")])
    return {"confirmed": ["R1-002"], "merge": [{"keep": "R1-001", "same": [{"id": "R2-001", "why": "the note is repaired there", "see": ["R1-002"]}]}]}


def test_a_point_repaired_elsewhere_is_shown_and_named(ws):
    dec, seen = see_case(ws), []
    ws.second_says("R2-001: AGREE - covered", dec, seen=seen, cmd="covered")
    assert "also corrected under" in seen[0].split("REPORT R2-001")[1] and "name the contrast" in seen[0]
    ws.second_says("R2-001: AGREE - right", dec)
    rc, out = ws.build(dec)
    assert rc == 0, out
    f = {x["from"][0]: x for x in ws.final()}
    assert f["R1-001"]["see_also"] == [f["R1-002"]["id"]] and f["R1-002"]["id"] in f["R1-001"]["claim"]
    dec["change"], dec["confirmed"] = {"R1-002": {"fix": "delete the note", "why": "x"}}, []
    assert "R2-001" in ws.build(dec)[1]


@pytest.mark.parametrize("edit, says", [
    (lambda d: d["merge"][0]["same"][0].update(see=["R9-001"]), "no such report"),
    (lambda d: d["merge"][0]["same"][0].update(see="R1-001"), "same finding"),
    (lambda d: d["merge"][0]["same"][0].pop("why"), "needs a `why`"),
    (lambda d: (d.update(confirmed=[]), d.update(refuted=[{**REF, "id": "R1-002"}])), "refuted"),
    (lambda d: (d.update(confirmed=[]), d.update(unsettled=[{"id": "R1-002", "why": "x"}])), "comment only"),
    (lambda d: d.update(change={"R1-002": {"severity": "nice", "why": "small"}}), "below this point"),
])
def test_elsewhere_has_to_be_a_real_repair(ws, edit, says):
    dec = see_case(ws)
    edit(dec)
    rc, out = ws.build(dec)
    assert rc == 1 and says in out, out


def test_see_beside_a_change_is_checked_too(ws):
    see_case(ws)
    dec = {"confirmed": ["R1-002", "R2-001"], "change": {"R1-001": {"see": ["R1-002"], "why": "the note is repaired there"}}}
    assert "covered" in ws.build(dec)[1]
    ws.second_says("R1-001: AGREE - covered", dec, cmd="covered")
    assert ws.build(dec)[0] == 0


def test_the_readers_are_told_that_a_limit_is_a_point():
    assert "limits a claim" in R.COVERED and "more than its source shows" in R.SECOND


# ---------------------------------------------------------------- two different models, or no verdict
@pytest.mark.parametrize("models,n", [(["claude-opus-5-6", "claude-sonnet-5-6"], 2), (["opus", "claude-opus-5-6"], 1), (["claude-opus-5-6", "claude-opus-4-1-20250805"], 1),
                                      (["claude-3-5-sonnet-20241022", "sonnet"], 1), (["opus", "opus"], 1), (["gpt-6", "opus"], 2), (["claude-opus-5-6[1m]", "opus"], 1), ([], 0)])
def test_two_versions_of_a_model_are_one_model(models, n):
    assert len(R.families([{"status": "ok", "model": m} for m in models])) == n


def test_reads_that_do_not_count_are_no_second_model():
    ok = {"status": "ok", "model": "opus"}
    assert R.families([ok, {"status": "refused: exit 1", "model": "sonnet"}, {**ok, "model": "sonnet", "kind": "original"}]) == ["opus"]


@pytest.mark.parametrize("second,limit", [("opus", "INCONCLUSIVE"), ("sonnet", None)])
@pytest.mark.parametrize("said", ["PASS", "PARTIAL", "INCONCLUSIVE", "FAIL"])
def test_one_model_can_only_end_inconclusive(ws, second, limit, said):
    ws.prepare()
    ws.read([F()])
    ws.read([F("nice", 2, "The mean was 5.2", "wording")], model=second)
    assert ws.run("collect")[0] == 0
    rc, out = ws.build({"confirmed": ["R1-001", "R2-001"]})
    assert rc == 0 and ("INCONCLUSIVE" in out) == bool(limit), out
    cover = os.path.join(ws.out, "COVERAGE.md")
    block = open(cover, encoding="utf-8").read() if os.path.isfile(cover) else ""
    assert ("INCONCLUSIVE" in block) == bool(limit)
    docx(ws.tmp / "x.docx", "<w:p><w:r><w:t>Text.</w:t></w:r></w:p>")
    (ws.tmp / "x.docx.delivery.json").write_text(json.dumps({"edits": {}, "self_check": "ok", "failed": []}))
    (ws.tmp / "I.md").write_text(block + " F-001 F-002", encoding="utf-8")
    (ws.tmp / "VERDICT.md").write_text(f"**verdict={said}**", encoding="utf-8")
    out = ws.run("delivered", "--delivery", ws.tmp / "x.docx.delivery.json", "--issues", ws.tmp / "I.md")[1]
    assert ("this run allows at most" in out) == bool(limit and said != limit), out


@pytest.mark.parametrize("said,refused", [("PASS", True), ("PARTIAL", False), ("FAIL", False)])
def test_an_unsettled_serious_finding_allows_no_pass(ws, said, refused):
    ws.prepare()
    ws.read([F()])
    ws.read([F("nice", 2, "The mean was 5.2", "wording")], model="sonnet")
    ws.run("collect")
    rc, out = ws.build({"confirmed": ["R2-001"], "unsettled": [{"id": "R1-001", "why": "no data"}]})
    assert rc == 0, out
    docx(ws.tmp / "x.docx", "<w:p><w:r><w:t>Text.</w:t></w:r></w:p>")
    (ws.tmp / "x.docx.delivery.json").write_text(json.dumps({"edits": {}, "self_check": "ok", "failed": []}))
    (ws.tmp / "I.md").write_text(f"F-001 F-002 verdict={said}")
    assert ("this run allows at most" in ws.run("delivered", "--delivery", ws.tmp / "x.docx.delivery.json", "--issues", ws.tmp / "I.md")[1]) == refused


@pytest.mark.parametrize("args,warns", [(("--n", 1), True), (("--n", 2), False), (("--n", 2, "--model", "opus"), True), (("--n", 2, "--model", "opus,sonnet"), False)])
def test_start_warns_when_one_model_does_all(ws, monkeypatch, args, warns):
    monkeypatch.setattr(R, "launch", lambda root, name, names, model, brief, computed=None: {"name": name, "pid": 0, "started": 0, "model": model})
    monkeypatch.setenv("MV_READ_MODEL", "opus,sonnet")
    ws.prepare()
    assert ("WARNING" in ws.run("start", *args)[1]) == warns


# ---------------------------------------------------------------- the user's own rules for the reads
def test_house_rules_reach_the_reads_only_when_set(ws, monkeypatch):
    rules = ws.tmp / "rules.md"
    rules.write_text("## House rules\nNever say utilise.", encoding="utf-8")
    real = R.config.get
    monkeypatch.setattr(R.config, "get", lambda k: str(rules) if k == "house_rules_brief" else real(k))
    ws.prepare()
    text = open(os.path.join(ws.state()["root"], "brief.md"), encoding="utf-8").read()
    assert "Never say utilise." in text and "{{" not in text


def test_without_house_rules_the_task_has_no_gap(ws):
    ws.prepare()
    text = open(os.path.join(ws.state()["root"], "brief.md"), encoding="utf-8").read()
    assert "{{" not in text and "significance language" not in text


def test_the_folders_a_read_may_not_open_are_named_as_this_system_writes_them(tmp_path, monkeypatch):
    real = R.config.get
    monkeypatch.setattr(R.config, "get", lambda k: [str(tmp_path / "secret")] if k == "private_folders" else real(k))
    deny = R.settings_for(str(tmp_path / "root"), "r1", ["r1", "r2"])["permissions"]["deny"]
    assert f"Read({os.path.join(str(tmp_path / 'secret'), '**')})" in deny and f"Edit({os.path.join(str(tmp_path / 'root' / 'r2'), '**')})" in deny


# ---------------------------------------------------------------- what a read writes in another shape is still a finding
ENTRY = "- severity: must\n  doc: main\n  where: para {p}\n  quote: \"{q}\"\n  claim: \"{c}\"\n  fix: x\n"


@pytest.mark.parametrize("text", [
    "```yaml\nfindings:\n" + ENTRY.format(p=1, q="We recruited 100 people.", c="one") + "```\n\nI also saw:\n\nfindings:\n" + ENTRY.format(p=2, q="The mean was 5.2", c="two"),
    "```yaml\nfindings:\n" + ENTRY.format(p=1, q="We recruited 100 people.", c="one") + "```\n\nLater:\n\n" + ENTRY.format(p=2, q="The mean was 5.2", c="two"),
    "```yaml\nfindings:\n" + ENTRY.format(p=1, q="We recruited 100 people.", c="one") + "```\n```yaml\nfindings:\n" + ENTRY.format(p=2, q="The mean was 5.2", c="two"),   # the second block never closed
])
def test_a_finding_outside_the_fence_counts(ws, text):
    ready(ws, text)
    assert [x["claim"] for x in ws.pool()] == ["one", "two"]


def test_a_bare_list_with_one_slip_is_salvaged(ws):
    ready(ws, ENTRY.format(p=1, q="We recruited 100 people.", c="one") + "- severity: must\n  where: para 2\n  quote: \"The mean was 5.2\"\n  claim: it is wrong: 5.4\n  fix: x\n")
    assert len(ws.pool()) == 2 and "5.4" in ws.pool()[1]["claim"]


@pytest.mark.parametrize("second, n", [({"where": "para 3"}, 2), ({"doc": "supplementary"}, 2), ({}, 1), ({"where": ""}, 1)])
def test_the_same_words_at_a_second_place_are_a_second_finding(ws, second, n):
    ws.prepare()
    ws.read([F()], message=yaml.safe_dump({"findings": [F(**{}) | second]}))
    ws.run("collect")
    assert len(ws.pool()) == n


# ---------------------------------------------------------------- audit of version 1.0.0
def verdict(ws, said, block="", extra=""):
    docx(ws.tmp / "x.docx", "<w:p><w:r><w:t>Text.</w:t></w:r></w:p>")
    (ws.tmp / "x.docx.delivery.json").write_text(json.dumps({"edits": {}, "self_check": "ok", "failed": []}))
    (ws.tmp / "I.md").write_text(f"{block} F-001 F-002 {extra}\n{said}\n", encoding="utf-8")
    return ws.run("delivered", "--delivery", ws.tmp / "x.docx.delivery.json", "--issues", ws.tmp / "I.md")[1]


def cover(ws):
    p = os.path.join(ws.out, "COVERAGE.md")
    return open(p, encoding="utf-8").read() if os.path.isfile(p) else ""


def two_models(ws, dec=None, files=None):
    ws.prepare()
    ws.read([F()], calls=files)
    ws.read([F("nice", 2, "The mean was 5.2", "wording")], model="sonnet", calls=files)
    assert ws.run("collect")[0] == 0
    rc, out = ws.build(dec or {"confirmed": ["R1-001", "R2-001"]})
    assert rc == 0, out
    return cover(ws)


@pytest.mark.parametrize("said,ok", [("verdict=PASS", False), ("verdict=PARTIAL", False), ("verdict=FAIL", True), ("", False), ("verdict=FAIL\n\nverdict=PASS", False),
                                     ("**Verdict:** PASS", False), ("The verdict is PASS", False), ("| Verdict | PASS |", False), ("## Verdict\nPASS", False)])
def test_a_must_fix_that_ships_means_fail_however_it_is_written(ws, said, ok):
    out = verdict(ws, said, two_models(ws))
    assert ("verdict" not in out) == ok, out


def test_a_report_without_a_verdict_is_not_finished(ws):
    ws.prepare()
    ws.read([F("nice", 2, "The mean was 5.2", "wording")])
    ws.read([F("nice", 2, "The mean was 5.2", "wording")], model="sonnet")
    ws.run("collect")
    ids = [x["id"] for x in ws.pool()]
    assert ws.build({"confirmed": ids})[0] == 0
    assert "gives no verdict" in verdict(ws, "All is well.", cover(ws)) and "verdict" not in verdict(ws, "verdict=PASS", cover(ws))


@pytest.mark.parametrize("opens,capped", [(["01-manuscript/paper.txt"], True), (["01-manuscript/paper.txt", "02-analysis/out.txt"], False)])
def test_a_document_no_read_opened_allows_no_pass(ws, opens, capped):
    ws.prepare()
    for m in ("opus", "sonnet"):
        ws.read([F("nice", 2, "The mean was 5.2", "wording")], model=m, calls=[("Read", {"file_path": x}) for x in opens])
    ws.run("collect")
    assert ws.build({"confirmed": [x["id"] for x in ws.pool()]})[0] == 0
    assert ("no read opened out" in cover(ws)) == capped
    assert ("allows at most PARTIAL" in verdict(ws, "verdict=PASS", cover(ws))) == capped


def test_several_reads_without_the_programs_list_do_not_build(ws):
    ws.prepare()
    ws.read([F()])
    ws.read([F("nice", 2, "The mean was 5.2", "wording")], model="sonnet")
    ws.run("collect")
    ws.auto_items = False
    rc, out = ws.build({"confirmed": ["R1-001", "R2-001"]})
    assert rc != 0 and "item_list" in out


def test_a_manuscript_changed_after_prepare_is_noticed(ws):
    ready(ws)
    (ws.tmp / "paper.txt").write_text(PAPER.replace("Fine", "New"), encoding="utf-8")
    rc, out = ws.build({"confirmed": ["R1-001", "R1-002"]})
    assert rc == 1 and "paper.txt was changed after `prepare`" in out


@pytest.mark.parametrize("n", [0, -1])
def test_no_reads_is_no_start(ws, n):
    ws.prepare()
    rc, out = ws.run("start", "--n", n)
    assert rc != 0 and "1 or more" in out


def test_a_waiver_gives_its_reason_to_the_authors(ws):
    ready(ws, [F()])
    assert ws.build({"confirmed": ["R1-001"]})[0] == 0
    w = ws.tmp / "w.yaml"
    w.write_text("F-001-a: it is only cited as the source\n", encoding="utf-8")

    def said(extra):
        verdict(ws, "verdict=FAIL", cover(ws), extra)
        return ws.run("delivered", "--delivery", ws.tmp / "x.docx.delivery.json", "--issues", ws.tmp / "I.md", "--waive", w)[1]
    assert "does not give the reason" in said("F-001-a waived") and "does not give the reason" not in said("F-001-a waived: It is only cited as the source.")


@pytest.mark.parametrize("q,text,ok", [("N = 10", "N = 100", False), ("N = 100", "N = 100.", True), (".30", "r = -.30", False), ("-.30", "r = -.30", True), ("5.4", "15.4", False), ("5", "5.4", False),
                                       ("1", "1,000", False), ("100", "100, 200", True), ("p = .03", "p = .032", False), ("30", "20-30", True), ("30", "n30", True)])
def test_a_quoted_number_is_the_whole_number(q, text, ok):
    assert R.quote_found(q, [R.flat(text)]) == ok


@pytest.mark.parametrize("t,want", [("Tables 3 and 4", set()), ("Figures 2, 3 and 5", set()), ("Table 3 shows 4 groups", {"4"}), ("N = 90", {"90"})])
def test_the_number_of_a_table_is_no_result(t, want):
    assert R.nums(t) == want


@pytest.mark.parametrize("where,first,last", [("paras 9-5", 5, 9), ("paras 112-15", 112, 115), ("paras 1-9999", 1, 9999), ("para 7", 7, 7)])
def test_both_readings_of_a_range_agree(where, first, last):
    assert R.places_of(where, "main") == [("m", first, last)]
    got = R.paras_of(where)
    assert (min(got), max(got), len(got)) == (first, last, last - first + 1)


# ---- what a read may see, and how its log proves it
@pytest.mark.parametrize("call,out", [
    (("Grep", {"pattern": "x", "glob": "../*"}), True), (("Glob", {"pattern": "../../**"}), True), (("Glob", {"pattern": "**/*.txt"}), False),
    (("Grep", {"pattern": "\\d+/\\d+", "path": "01-manuscript"}), False), (("Read", {"file_path": "../OWNER.json"}), True), (("Read", {"file_path": "~/.claude/settings.json"}), True)])
def test_every_way_a_call_names_a_place_is_checked(ws, call, out):
    ws.prepare()
    ws.read([F()], calls=[("Read", {"file_path": "01-manuscript/paper.txt"}), call])
    ws.run("collect")
    st = yaml.safe_load(open(os.path.join(ws.out, "reads.yaml"), encoding="utf-8"))["reads"][0]["status"]
    assert (st != "ok") == out, st


def test_a_link_out_of_the_folder_is_a_way_out(ws, tmp_path):
    (tmp_path / "w" / "sub").mkdir(parents=True)
    (tmp_path / "secret").mkdir()
    try:
        os.symlink(tmp_path / "secret", tmp_path / "w" / "sub" / "l", target_is_directory=True)
    except OSError:
        import subprocess
        subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "w" / "sub" / "l"), str(tmp_path / "secret")], capture_output=True, creationflags=R.NOWIN)
    with open(tmp_path / "s.jsonl", "w", encoding="utf-8") as fh:
        log_calls(fh, [("Read", {"file_path": "sub/l/key.txt"})])
        fh.write(json.dumps({"type": "result", "result": "x"}) + "\n")
    assert R.stream_facts(str(tmp_path / "s.jsonl"), str(tmp_path / "w"))[2]


def test_a_call_whose_end_is_not_in_the_log_is_not_taken_on_trust(tmp_path):
    call = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "1", "name": "Read", "input": {"file_path": "../x"}}]}}
    (tmp_path / "s.jsonl").write_text(json.dumps(call) + "\n" + json.dumps({"type": "result", "result": "x"}) + "\n", encoding="utf-8")
    assert "does not say how that ended" in R.stream_facts(str(tmp_path / "s.jsonl"), str(tmp_path))[2][0]


def test_the_environment_cannot_replace_the_rules_of_a_read(tmp_path, monkeypatch):
    loose = tmp_path / "loose.json"
    loose.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("MV_READ_SETTINGS", str(loose))
    deny = R.settings_for(str(tmp_path / "root"), "r1", ["r1"])["permissions"]["deny"]
    assert any(".claude" in x for x in deny) and any(x.endswith("*.json)") for x in deny)


def test_the_word_file_with_its_deleted_words_stays_out_of_the_reads(tmp_path, monkeypatch):
    p = tmp_path / "package" / "01-manuscript"
    p.mkdir(parents=True)
    for n in ("a.docx", "a.txt"):
        (p / n).write_text("x", encoding="utf-8")

    class P:
        pid = 0

        def __init__(self, *a, **k):
            pass
    monkeypatch.setattr(R.subprocess, "Popen", P)
    monkeypatch.setattr(R, "born", lambda pid: None)
    R.launch(str(tmp_path), "r1", ["r1"], "opus", "b")
    assert os.listdir(tmp_path / "r1" / "work" / "01-manuscript") == ["a.txt"]


def test_a_read_gets_no_key_of_another_program():
    env = {"PATH": "p", "GITHUB_TOKEN": "x", "OPENAI_API_KEY": "x", "ANTHROPIC_API_KEY": "x", "DB_PASSWORD": "x", "AWS_SECRET_ACCESS_KEY": "x", "CLAUDE_CODE_OAUTH_TOKEN": "own", "CLAUDE_CONFIG_DIR": "c"}  # hard-rule-ok: a fixture, the test proves these are taken away
    assert R.seat_env(env) == {"PATH": "p", "CLAUDE_CODE_OAUTH_TOKEN": "own", "CLAUDE_CONFIG_DIR": "c"}
    assert "AWS_SECRET_ACCESS_KEY" in R.seat_env({**env, "CLAUDE_CODE_USE_BEDROCK": "1"})


def test_reads_are_not_put_where_they_may_not_look(ws, monkeypatch):
    real = R.config.get
    monkeypatch.setattr(R.config, "get", lambda k: [str(ws.tmp)] if k == "private_folders" else real(k))
    rc, out = ws.prepare()
    assert rc != 0 and "MV_READS_ROOT" in out and not (ws.tmp / "reads").exists()


def test_a_process_number_used_again_is_not_ours():
    me = os.getpid()
    assert R.born(me) and R.running({"pid": me, "born": R.born(me)}) and not R.running({"pid": me, "born": "1"})


def test_clean_leaves_the_folder_of_another_run_alone(ws):
    ws.prepare()
    root = ws.state()["root"]
    own = os.path.join(root, "OWNER.json")
    json.dump({**json.load(open(own)), "made": "another"}, open(own, "w"))
    rc, out = ws.run("clean")
    assert rc != 0 and "not deleting" in out and os.path.isdir(root)


def test_a_broken_settings_file_does_not_stop_the_cleaning(ws, monkeypatch):
    ws.prepare()
    root = ws.state()["root"]
    bad = ws.tmp / "config.yaml"
    bad.write_text("read_models: [opus]\n", encoding="utf-8")
    monkeypatch.setenv("MV_CONFIG", str(bad))
    assert ws.run("clean")[0] == 0 and not os.path.exists(root)


def test_the_read_of_the_original_has_to_open_it(ws):
    (ws.tmp / "orig.txt").write_text("The original found d = 0.50.\n", encoding="utf-8")
    ws.prepare("--target", ws.tmp / "orig.txt")
    ws.read([F()], kind="original", calls=[("Read", {"file_path": "01-manuscript/paper.txt"})])
    ws.run("collect")
    assert "never opened the original article" in yaml.safe_load(open(os.path.join(ws.out, "reads.yaml"), encoding="utf-8"))["reads"][0]["status"]


def test_the_careful_reads_use_a_model_the_user_has(ws, monkeypatch):
    cfg = ws.tmp / "config.yaml"
    cfg.write_text("read_models: [sonnet, haiku]\nsecond_model: haiku\n", encoding="utf-8")
    monkeypatch.setenv("MV_CONFIG", str(cfg))
    monkeypatch.delenv("MV_READ_MODEL", raising=False)
    monkeypatch.setattr(R, "launch", lambda root, name, names, model, brief, computed=None: {"name": name, "pid": 0, "started": 0, "model": model})
    (ws.tmp / "orig.txt").write_text("The original found d = 0.50.\n", encoding="utf-8")
    ws.prepare("--target", ws.tmp / "orig.txt")
    out = ws.run("start", "--n", 2)[1]
    assert "opus" not in out and "r3 (sonnet, original article)" in out


def test_a_word_file_with_a_trap_in_it_is_refused(tmp_path):
    import zipfile
    p = tmp_path / "t.docx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/document.xml", '<!DOCTYPE d [<!ENTITY a "aaaa">]><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>&a;</w:t></w:r></w:p></w:body></w:document>')
    with pytest.raises(ValueError, match="document type"):
        R.tracked(str(p))


@pytest.mark.parametrize("name,inp,out", [
    ("Glob", {"pattern": "*/../../../**/*.txt"}, True), ("Glob", {"pattern": "**/../../OWNER.json"}, True), ("Glob", {"pattern": "{a,../..}/x"}, True), ("Grep", {"pattern": "x", "glob": "*/../../*"}, True),
    ("Read", {"file_path": "a [1]/../../secret.txt"}, True), ("Read", {"file_path": "a [1]/x.txt"}, False), ("Glob", {"pattern": "**/*.txt"}, False), ("Glob", {"pattern": "a..b/*.txt"}, False),
    ("Grep", {"pattern": "../..", "path": "."}, False)])
def test_a_step_up_behind_a_wildcard_is_a_way_out(tmp_path, name, inp, out):
    (tmp_path / "w").mkdir()
    with open(tmp_path / "s.jsonl", "w", encoding="utf-8") as fh:
        log_calls(fh, [(name, inp)])
        fh.write(json.dumps({"type": "result", "result": "x"}) + "\n")
    assert bool(R.stream_facts(str(tmp_path / "s.jsonl"), str(tmp_path / "w"))[2]) == out


def test_a_setting_that_counts_tokens_is_no_key_and_claude_codes_own_settings_count(tmp_path):
    env = {"CLAUDE_CODE_MAX_OUTPUT_TOKENS": "64000", "MAX_THINKING_TOKENS": "1", "AWS_SESSION_TOKEN": "x", "CLAUDE_CODE_OAUTH_TOKEN": "own", "CLAUDE_CONFIG_DIR": str(tmp_path)}
    assert set(env) - set(R.seat_env(env)) == {"AWS_SESSION_TOKEN"}
    (tmp_path / "settings.json").write_text('{"env": {"CLAUDE_CODE_USE_BEDROCK": "1"}}', encoding="utf-8")
    assert R.seat_env(env) == env
    assert set(env) - set(R.no_keys(env)) == {"AWS_SESSION_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"}   # the checkers call no model
