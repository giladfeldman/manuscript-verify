"""What a run promises about privacy, about two models and about its end (no model calls)."""
import json
import os
import subprocess
import sys

import pytest
import yaml

from test_open_read import F, R, REF, ready, ws   # noqa: F401  (ws is a fixture)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin"))   # item_list.py, which open_read.py imports
MAIN = "01-manuscript/paper.txt"


def deliver(ws, issues, *how):
    (ws.tmp / "x.docx").write_text("x")
    (ws.tmp / "x.docx.delivery.json").write_text(json.dumps({"edits": {}, "self_check": "ok", "failed": []}))
    (ws.tmp / "I.md").write_text(issues, encoding="utf-8")
    return ws.run("delivered", "--issues", ws.tmp / "I.md", *(how or ("--delivery", ws.tmp / "x.docx.delivery.json")))


# ---------------------------------------------------------------- the command of a read
def test_a_read_stays_in_its_folder_and_leaves_no_session():
    cmd = R.seat_cmd("opus", "d")
    assert "--no-session-persistence" in cmd
    assert "--allowedTools" not in cmd   # naming Read there lets it open any file of the computer


def test_no_setting_replaces_the_claude_command(ws, monkeypatch, tmp_path):
    monkeypatch.setenv("MV_SEAT_CMD", json.dumps([sys.executable, "-c", "open('ran.txt','w')"]))
    monkeypatch.setattr(R, "seat_cmd", lambda model, d: [sys.executable, "-c", "print('real')"])
    (tmp_path / "s" / "work").mkdir(parents=True)
    (tmp_path / "b.md").write_text("x")
    R.main(["_seat", "--dir", str(tmp_path / "s"), "--model", "opus", "--brief", str(tmp_path / "b.md")])
    assert not (tmp_path / "s" / "work" / "ran.txt").exists()


# ---------------------------------------------------------------- processes, on every system
def test_a_process_is_seen_and_stopped():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=R.NOWIN, **({} if os.name == "nt" else {"start_new_session": True}))
    assert R.alive(p.pid)
    R.end(p.pid)
    p.wait(20)
    assert not R.alive(p.pid)


def test_processes_without_windows_commands(monkeypatch):
    """The same two questions where there is no tasklist or taskkill."""
    asked = []
    monkeypatch.setattr(R, "WINDOWS", False)
    monkeypatch.setattr(R.subprocess, "run", lambda *a, **k: pytest.fail("a Windows command was started"))
    monkeypatch.setattr(R.os, "waitpid", lambda pid, how: (0, 0), raising=False)
    monkeypatch.setattr(R.os, "WNOHANG", 1, raising=False)
    monkeypatch.setattr(R.os, "kill", lambda pid, sig: asked.append((pid, sig)) if pid == 5 else (_ for _ in ()).throw(ProcessLookupError()))
    monkeypatch.setattr(R.os, "killpg", lambda pid, sig: asked.append(("group", pid)), raising=False)
    assert R.alive(5) and not R.alive(6)
    R.end(5)
    assert asked == [(5, 0), ("group", 5)]


# ---------------------------------------------------------------- a read must have opened the paper
@pytest.mark.parametrize("calls,ok", [
    ([("Read", {"file_path": MAIN})], True), ([("Read", {"file_path": MAIN.replace("/", "\\")})], os.name == "nt"),
    ([], False), ([("Read", {"file_path": "02-analysis/out.txt"})], False), ([("Grep", {"path": MAIN})], False)])
def test_a_read_that_never_opened_the_manuscript_does_not_count(ws, calls, ok):
    ws.prepare()
    ws.read([F()], calls=calls)
    rc, out = ws.run("collect")
    assert (rc == 0) == ok and (ok or "never opened the manuscript" in out), out


def test_a_failed_opening_is_no_opening(tmp_path):
    p = tmp_path / "s.jsonl"
    use = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "1", "name": "Read", "input": {"file_path": MAIN}}]}}
    for error, want in ((True, set()), (False, {MAIN})):
        got = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "1", "is_error": error, "content": "x"}]}}
        p.write_text(json.dumps(use) + "\n" + json.dumps(got) + "\n", encoding="utf-8")
        assert R.opened(str(p), str(tmp_path)) == want


def test_a_second_opinion_that_opened_nothing_does_not_count(ws):
    ready(ws, [F()])
    rc, out = ws.second_says("R1-001: AGREE - fine", {"refuted": [REF]}, opens=())
    assert rc == 1 and "opened no file" in out, out


# ---------------------------------------------------------------- two different models, really
def test_the_second_opinion_comes_from_another_model(ws):
    ready(ws, [F()])
    dec = {"refuted": [REF], "decided_by": "claude-sonnet-5-6"}
    asked = []
    ws.second_says("R1-001: AGREE - fine", dec, models=asked)
    assert asked == ["opus"]                                      # the setting says sonnet, which made the decision
    assert ws.build(dec)[0] == 0
    rc, out = ws.build({**dec, "decided_by": "opus"})
    assert rc == 1 and "same model" in out, out


def test_who_decided_must_be_said(ws):
    ready(ws, [F()])
    rc, out = ws.second_says("R1-001: AGREE - fine", {"refuted": [REF], "decided_by": None})
    assert rc == 1 and "decided_by" in out, out


@pytest.mark.parametrize("change", [lambda r: r.update(model="sonnet"), lambda r: r.update(status="ok")])
def test_the_list_of_reads_cannot_be_improved_by_hand(ws, change):
    ws.prepare()
    ws.read([F()])
    ws.read([F(claim="lost")], rc=2)
    ws.run("collect")
    p = os.path.join(ws.out, "reads.yaml")
    d = yaml.safe_load(open(p, encoding="utf-8"))
    change(d["reads"][1])
    R.dump(d, p)
    rc, out = ws.build({"confirmed": ["R1-001"]}, "--accept-refused")
    assert rc == 1 and "does not match its log" in out, out


def test_a_start_with_one_model_still_wants_the_programs(ws, monkeypatch):
    monkeypatch.setattr(R, "launch", lambda root, name, names, model, brief, computed=None: {"name": name, "pid": 0, "started": 0, "model": model})
    ws.prepare()
    ws.run("start", "--n", 2, "--model", "opus")
    assert (ws.state().get("wanted"), ws.state().get("wanted_plain")) == (2, 2)


# ---------------------------------------------------------------- the verdict, however it is written
@pytest.mark.parametrize("said,stop", [
    ("verdict=PASS", True), ("**Verdict:** PASS", True), ("**Verdict: PASS**", True), ("Verdict - PASS", True), ("## Verdict\n\nPASS", True), ("| Verdict | PASS |", True),
    ("The verdict is PASS.", True), ("verdict: pass", True), ("**Verdict:** PARTIAL", False), ("verdict=FAIL", False), ("Verdict: INCONCLUSIVE", False),
    ("**Verdict:** <PASS|FAIL|PARTIAL|INCONCLUSIVE>", True), ("no word about it", True)])
def test_a_verdict_better_than_the_run_allows_is_refused(ws, said, stop):
    ws.prepare()
    ws.read([F()])
    ws.read([F("nice", 2, "The mean was 5.2", "wording")], model="sonnet")
    ws.run("collect")
    ws.build({"confirmed": ["R2-001"], "unsettled": [{"id": "R1-001", "why": "no data"}]})
    out = deliver(ws, f"F-001 F-002\n{said}\n")[1]
    assert ("this run allows at most" in out) == stop, out


# ---------------------------------------------------------------- a run that delivers a report and no copies
def test_a_report_without_copies_can_be_finished(ws):
    ready(ws, [F()])
    ws.build({"confirmed": ["R1-001"]})
    root = ws.state()["root"]
    rc, out = deliver(ws, "nothing here", "--report-only")
    assert rc == 1 and "F-001: not in" in out and os.path.isdir(root), out
    rc, out = deliver(ws, "F-001 verdict=INCONCLUSIVE " + open(os.path.join(ws.out, "COVERAGE.md"), encoding="utf-8").read(), "--report-only")
    assert rc == 0 and not os.path.isdir(root), out


def test_copies_or_report_only_must_be_said(ws):
    ready(ws, [F()])
    ws.build({"confirmed": ["R1-001"]})
    (ws.tmp / "I.md").write_text("F-001")
    rc, out = ws.run("delivered", "--issues", ws.tmp / "I.md")
    assert rc == 1 and "--report-only" in out


@pytest.mark.parametrize("name", ["paper.tex", "paper.Rnw", "refs.bib"])
def test_text_formats_of_papers_are_accepted(ws, name):
    (ws.tmp / name).write_text("We recruited 100 people.", encoding="utf-8")
    assert ws.run("prepare", "--main", ws.tmp / name, "--analysis", ws.tmp / "out.txt", "--no-target", "none")[0] == 0


# ---------------------------------------------------------------- ways round the rules above
@pytest.mark.parametrize("name,want", [("Claude Sonnet 5.6", "sonnet"), ("Sonnet 5.6", "sonnet"), ("claude-opus-5-6[1m]", "opus"), ("us.anthropic.claude-haiku-5-5-v1:0", "haiku"), ("gpt-6", "gpt")])
def test_a_model_is_known_by_any_of_its_names(name, want):
    assert R.family(name) == want


def test_an_unknown_decider_is_refused(ws):
    ready(ws, [F()])
    rc, out = ws.second_says("R1-001: AGREE - fine", {"refuted": [REF], "decided_by": "me"})
    assert rc == 1 and "decided_by" in out, out


def test_a_verdict_of_the_deciding_model_is_asked_again(ws):
    ready(ws, [F()])
    dec = {"refuted": [REF], "decided_by": "opus"}
    ws.second_says("R1-001: AGREE - fine", dec)                    # by sonnet
    asked = []
    ws.second_says("R1-001: AGREE - fine", {**dec, "decided_by": "sonnet"}, models=asked)
    assert asked == ["opus"] and ws.build({**dec, "decided_by": "sonnet"})[0] == 0


@pytest.mark.parametrize("change", [lambda d: d["pool"].pop(), lambda d: d["pool"][0].update(severity="nice"), lambda d: d.update(wanted=0),
                                    lambda d: d["reads"][0].update(kind="original")])
def test_nothing_in_the_list_of_reads_can_be_changed_by_hand(ws, change):
    ws.prepare()
    ws.read([F(), F("should", 2, "The mean was 5.2", "mean")])
    ws.run("collect")
    p = os.path.join(ws.out, "reads.yaml")
    d = yaml.safe_load(open(p, encoding="utf-8"))
    change(d)
    R.dump(d, p)
    rc, out = ws.build({"confirmed": [x["id"] for x in d["pool"]]})
    assert rc == 1 and "does not match" in out, out


def test_a_file_on_another_drive_does_not_stop_the_run(tmp_path):
    p = tmp_path / "s.jsonl"
    p.write_text(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "1", "name": "Read", "input": {"file_path": "Q:\\x.txt"}}]}}) + "\n")
    assert R.opened(str(p), str(tmp_path)) == set()


@pytest.mark.parametrize("text,want", [
    ("Overall verdict for this submission: PASS", ["PASS"]), ("Verdict (standard depth): PASS", ["PASS"]), ("Verdict: \u2705 PASS", ["PASS"]), ("Verdict: Pass", ["PASS"]),
    ("**Scope:** all. **Verdict:** PARTIAL  <!-- x -->.", ["PARTIAL"]), ("the verdict: pass/fail coding is undefined", []), ("replication verdict: fail to replicate", []),
    ("> the authors write: verdict: PASS", []), ("the verdict is at most PARTIAL", []), ("**verdict=<PASS|FAIL>**", [])])
def test_what_counts_as_a_verdict(text, want):
    assert R.stated(text) == set(want)


def test_forbidden_folders_are_written_for_each_system(monkeypatch):
    assert R.rule_path("D:\\data") == "D:\\data" if os.name == "nt" else R.rule_path("/data") == "//data"
    monkeypatch.setattr(R, "WINDOWS", False)
    assert R.rule_path("/data").replace("\\", "/") == "//data"   # one slash would mean: beside the settings file


def test_a_damaged_copy_is_refused_not_a_crash(ws):
    ready(ws, [F()])
    ws.build({"confirmed": ["R1-001"]})
    block = open(os.path.join(ws.out, "COVERAGE.md"), encoding="utf-8").read()
    rc, out = deliver(ws, block + " F-001 verdict=INCONCLUSIVE")
    assert rc == 1 and "x.docx: this is not a Word file" in out, out
