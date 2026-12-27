"""No stage of a run can be left out without the report saying so."""
import json
import os
import re
import sys
import zipfile

import pytest
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stage_gate as G                                                # noqa: E402
from test_finish import FIXED, MAIN                                   # noqa: E402
from test_item_list import DONE, NS, ODDS, R, run                     # noqa: E402,F401

RNS = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
WHY = "nobody here can do this with the files that we have"


def word(path, *body, rels=(), foot=""):
    """A small Word file; `rels` = {id: bytes of a picture}."""
    rels = dict(rels)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml", f"<w:document {NS} {RNS}><w:body>" + "".join(b if b.startswith("<") else f"<w:p><w:r><w:t>{b}</w:t></w:r></w:p>" for b in body) + "</w:body></w:document>")
        z.writestr("word/_rels/document.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(f'<Relationship Id="{i}" Type="x/image" Target="media/{i}.png"/>' for i in rels) + "</Relationships>")
        for i, b in rels.items():
            z.writestr(f"word/media/{i}.png", b)
        if foot:
            z.writestr("word/footnotes.xml", f"<w:footnotes {NS}><w:footnote w:id=\"2\"><w:p><w:r><w:t>{foot}</w:t></w:r></w:p></w:footnote></w:footnotes>")
    return str(path)


pic = lambda i, how="": (f"<w:{how} w:id=\"1\" w:author=\"a\">" if how else "") + f'<w:r><w:drawing><a:blip r:embed="{i}"/></w:drawing></w:r>' + (f"</w:{how}>" if how else "")   # noqa: E731
para = lambda *x: "<w:p>" + "".join(x) + "</w:p>"                                               # noqa: E731


class Run:
    def __init__(self, tmp, capsys, depth="prepare", base=None):
        self.tmp, self.capsys, self.out = tmp, capsys, str(tmp / "reads")
        os.makedirs(self.out)
        self.base = base or word(tmp / "m.docx", "One text.", foot="A note.")
        G.begin(self.out, depth, [self.base])
        self.copy = word(tmp / "m-AI.docx", "One text.", foot="A note.")
        self.proof = tmp / "proof.txt"
        self.proof.write_text("what was seen", encoding="utf-8")

    def go(self, cmd, *a):
        self.capsys.readouterr()
        rc = G.main([cmd, "--out", self.out, *map(str, a)])
        return rc, self.capsys.readouterr().out

    def words(self, stage):
        got, k = [], 1
        while True:
            _, t = self.go("read", stage, "--part", k)
            got.append(re.search(r"first half: (\w+)\]", t)[1] + re.search(r"second half: (\w+);", t)[1])
            at = re.search(r"end of part (\d+) of (\d+)", t)
            if at[1] == at[2]:
                return "-".join(got)
            k += 1

    def done(self, stage, *proof, **over):
        return self.go("done", stage, "--words", over.get("words") or self.words(stage), "--what", "all of it was done today", "--evidence", *(proof or [self.proof]))

    def state(self, stage):
        return next(t for t in G.table(self.out) if t[0] == stage)[1:3]


@pytest.fixture
def r(tmp_path, capsys):
    x = Run(tmp_path, capsys)
    assert x.go("copies", x.copy)[0] == 0
    return x


# ---------------------------------------------------------------- the list itself
def test_each_depth_has_the_stages_of_the_one_before():
    n = [{s["id"] for s in G.stages(d)} for d in G.DEPTHS]
    assert n[0] and n[0] <= n[1] < n[2] < n[3] and n[3] == {s["id"] for s in G.stages()}
    assert {"lessons", "pages"} <= n[0] and {"references", "critic"} <= n[2] and {"figure-swap", "final-read"} <= n[3] - n[2]


def test_the_rules_of_every_stage_can_be_read_to_the_end(r):
    salt = G.load(r.out)["salt"]
    assert not [s["id"] for s in G.stages() if r.words(s["id"]) != G.words(s, salt)]


def test_a_long_rule_needs_all_its_parts(r, monkeypatch):
    monkeypatch.setattr(G, "PART", 700)
    w = r.words("references")
    assert w.count("-") > 1 and r.done("references", words=w.split("-")[0])[0] == 1 and r.done("references", words=w)[0] == 0


def test_neither_the_start_nor_the_end_shows_the_word(r):
    t = r.go("read", "references")[1].rstrip().split("\n")
    assert "second half" in t[-1] and not any("half" in x for x in t[-5:-1]) and not any("half" in x for x in t[:5])


def test_ones_own_list_adds_and_replaces(r, tmp_path, monkeypatch):
    (tmp_path / "rules.md").write_text("Do it the way we do.", encoding="utf-8")
    own = tmp_path / "own.yaml"
    own.write_text(yaml.safe_dump([dict(id="lab-check", depth="deep", what="Ours", evidence="a note", rules=["rules.md"]), dict(id="scorecard", depth="deep", what="Our card", evidence="x", how="Fill it.")]), encoding="utf-8")
    real = G.config.get
    monkeypatch.setattr(G.config, "get", lambda k: str(own) if k == "stages" else real(k))
    S = {s["id"]: s for s in G.stages("deep")}
    assert "the way we do" in G.rule_text(S["lab-check"]) and S["scorecard"]["what"] == "Our card" and r.state("lab-check")[0] == "OPEN"
    own.write_text(yaml.safe_dump([dict(id="x", depth="deeep", what="", evidence="", how="y")]), encoding="utf-8")
    with pytest.raises(G.Refused):
        G.stages()


# ---------------------------------------------------------------- entering a stage
def test_a_stage_with_evidence_is_done(r):
    assert r.done("scorecard")[0] == 0 and r.state("scorecard")[0] == "done"


@pytest.mark.parametrize("how", ["none", "empty file", "empty folder", "the manuscript", "the record", "no words"])
def test_what_is_no_evidence(r, how):
    (r.tmp / "empty.txt").write_text(" \n", encoding="utf-8")
    (r.tmp / "folder").mkdir()
    p = {"none": r.tmp / "gone.txt", "empty file": r.tmp / "empty.txt", "empty folder": r.tmp / "folder", "the manuscript": r.base, "the record": os.path.join(r.out, "stages.yaml"), "no words": r.proof}[how]
    rc, out = r.done("scorecard", p, words="abcd1234" if how == "no words" else None)
    assert rc == 1 and "REFUSED" in out and r.state("scorecard")[0] == "OPEN"


def test_not_applicable_needs_a_reason_and_is_not_for_every_stage(r):
    assert r.go("na", "reply-letter", "--words", r.words("reply-letter"), "--reason", "no")[0] == 1
    assert r.go("na", "reply-letter", "--words", r.words("reply-letter"), "--reason", "this is a first submission, without a letter")[0] == 0
    assert r.state("reply-letter")[0] == "n/a"
    assert r.go("na", "scorecard", "--words", r.words("scorecard"), "--reason", WHY)[0] == 1


@pytest.mark.parametrize("change, want", [(lambda p: p.write_text("other", encoding="utf-8"), "STALE"), (lambda p: p.unlink(), "OPEN")])
def test_evidence_that_changed_or_went_away(r, change, want):
    r.done("scorecard")
    change(r.proof)
    assert r.state("scorecard")[0] == want


@pytest.mark.parametrize("body, foot", [("Another text.", "A note."), ("One text.", "Another note."), ("One  text", "")])
def test_a_later_change_of_the_text_opens_the_last_read_again(r, body, foot):
    assert r.done("final-read")[0] == 0 and r.done("scorecard")[0] == 0
    word(r.copy, body, foot=foot)
    assert r.state("final-read")[0] == "STALE" and r.state("scorecard")[0] == "done"


def test_a_comment_or_a_rejected_word_changes_nothing(r):
    r.done("final-read")
    word(r.copy, para('<w:commentRangeStart w:id="0"/>', "<w:r><w:t>One text.</w:t></w:r>", '<w:del w:id="3" w:author="a"><w:r><w:delText>old</w:delText></w:r></w:del>'), foot="A note.")
    assert r.state("final-read")[0] == "done"


def test_a_changed_rule_is_read_again(r, monkeypatch):
    r.done("scorecard")
    old = G.rule_text
    monkeypatch.setattr(G, "rule_text", lambda s: old(s) + "\nOne more step.")
    assert r.state("scorecard")[0] == "STALE"


def test_a_stage_about_the_copies_waits_for_them(tmp_path, capsys):
    x = Run(tmp_path, capsys)
    assert "copies" in x.done("final-read")[1] and x.state("final-read")[0] == "OPEN"


def test_one_file_for_two_stages_is_pointed_out(r):
    r.done("scorecard")
    assert "also stands for scorecard" in r.done("critic")[1]


def test_a_changed_equation_is_a_changed_text(r):
    eq = lambda t: para(f'<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:r><m:t>{t}</m:t></m:r></m:oMath>')   # noqa: E731
    word(r.copy, eq("p=.03"))
    r.done("hygiene")
    word(r.copy, eq("p=.30"))
    assert r.state("hygiene")[0] == "STALE"


def test_a_new_must_fix_finding_is_refuted_too(r):
    f = os.path.join(r.out, "FINDINGS-FINAL.yaml")
    R.dump({"findings": [{"severity": "must", "claim": "a"}]}, f)
    r.done("refute-must")
    R.dump({"findings": [{"severity": "must", "claim": "a"}, {"severity": "nice", "claim": "c"}]}, f)
    assert r.state("refute-must")[0] == "done"
    R.dump({"findings": [{"severity": "must", "claim": "a"}, {"severity": "must", "claim": "b"}]}, f)
    assert r.state("refute-must")[0] == "STALE"


def test_a_run_with_copies_looks_at_their_pages(r):
    assert r.go("na", "pages", "--words", r.words("pages"), "--reason", "it will surely look all right")[0] == 1


def test_a_copy_that_is_not_there(r):
    assert "there is no file" in r.go("copies", r.tmp / "typo.docx")[1]


# ---------------------------------------------------------------- pictures
@pytest.fixture
def figs(tmp_path, capsys):
    x = Run(tmp_path, capsys, base=word(tmp_path / "m.docx", "One text.", para(pic("old")), para(pic("two")), rels={"old": b"OLD", "two": b"TWO"}))
    x.show = lambda *body, **rels: (word(x.copy, "One text.", *body, rels={"old": b"OLD", "two": b"TWO", **rels}), x.go("copies", x.copy))
    x.decide = lambda **k: open(os.path.join(x.out, "FIGURES.yaml"), "w").write(yaml.safe_dump([dict(doc="m.docx", media=f"{m}.png", decision=d, reason="r") for m, d in k.items()]))
    x.show(para(pic("old")), para(pic("two")))
    return x


def test_every_picture_needs_a_decision(figs):
    assert "FIGURES.yaml is missing" in figs.done("figure-choice")[1]
    figs.decide(old="swap")
    assert "two.png has no decision" in figs.done("figure-choice")[1]
    figs.decide(old="swap", two="keep")
    assert figs.done("figure-choice")[0] == 0


def test_a_new_picture_file_is_not_yet_a_new_picture(figs):
    figs.decide(old="swap", two="keep")
    assert "still shows it" in figs.done("figure-swap")[1]
    figs.show(para(pic("old", "del")), para(pic("two")))
    assert "only 0 inserted" in figs.done("figure-swap")[1]
    figs.show(para(pic("two")), para(pic("new", "ins")), new=b"NEW")
    assert "without a tracked deletion" in figs.done("figure-swap")[1]
    figs.show(para(pic("old", "del"), pic("new", "ins")), new=b"NEW")
    assert "no longer shows it" in figs.done("figure-swap")[1]
    figs.show(para(pic("old", "del"), pic("new", "ins")), para(pic("two")), new=b"NEW")
    assert figs.done("figure-swap")[0] == 0


def test_a_new_picture_that_replaces_none_has_to_arrive_too(figs):
    figs.decide(old="keep", two="keep", extra="add")
    assert figs.go("na", "figure-swap", "--words", figs.words("figure-swap"), "--reason", "all the old pictures stay as they are")[0] == 1
    assert "only 0 inserted" in figs.done("figure-swap")[1]
    figs.show(para(pic("old")), para(pic("two")), para(pic("new", "ins")), new=b"NEW")
    assert figs.done("figure-swap")[0] == 0 and figs.done("figure-check")[0] == 0
    figs.show(para(pic("old")), para(pic("two")), para(pic("new", "ins")), new=b"DRAWN AGAIN")
    assert figs.state("figure-check")[0] == "STALE"
    figs.show("More text.", para(pic("old")), para(pic("two")), para(pic("new", "ins")), new=b"NEW")
    assert figs.state("figure-check")[0] == "done"


def test_one_picture_file_in_two_places(tmp_path, capsys):
    x = Run(tmp_path, capsys, base=word(tmp_path / "m.docx", para(pic("old")), para(pic("old")), rels={"old": b"OLD"}))
    write = lambda *e: open(os.path.join(x.out, "FIGURES.yaml"), "w").write(yaml.safe_dump([dict(doc="m.docx", media="old.png", reason="r", **y) for y in e]))   # noqa: E731
    write(dict(decision="keep"), dict(decision="delete"))
    assert "two decisions" in x.done("figure-choice")[1]
    write(dict(decision="keep", place=1), dict(decision="delete", place=2))
    x.go("copies", word(x.copy, para(pic("old")), para(pic("old")), rels={"old": b"OLD"}))
    assert "still shows it" in x.done("figure-swap")[1]
    x.go("copies", word(x.copy, para(pic("old")), para(pic("old", "del")), rels={"old": b"OLD"}))
    assert x.done("figure-swap")[0] == 0


@pytest.mark.parametrize("text", ["- {doc: m.docx, media: old.png, decision: keep, reason: Keep: a photo}", "- m.docx old.png keep", "doc: m.docx", "- {doc: other.docx, media: old.png, decision: keep, reason: r}"])
def test_a_slip_in_the_list_of_figures_is_named(figs, text):
    open(os.path.join(figs.out, "FIGURES.yaml"), "w").write(text)
    rc, out = figs.done("figure-choice")
    assert rc == 1 and "REFUSED" in out


def test_figures_apply_when_there_are_pictures(figs):
    na = lambda s: figs.go("na", s, "--words", figs.words(s), "--reason", "there are no pictures in this paper at all")[0]   # noqa: E731
    assert na("figure-choice") == 1 and na("figure-swap") == 1
    figs.decide(old="keep", two="keep")
    assert na("figure-choice") == 1 and na("figure-swap") == 0 and na("figure-check") == 0
    figs.decide(old="swap", two="keep")
    assert figs.state("figure-swap")[0] == "OPEN"


def test_without_pictures_they_do_not_apply(r):
    assert r.go("na", "figure-swap", "--words", r.words("figure-swap"), "--reason", "there are no pictures in this paper at all")[0] == 0


# ---------------------------------------------------------------- what the report has to say
def finish(r, *but):
    for s in G.stages(G.load(r.out)["depth"]):
        if s["id"] in but:
            continue
        if s.get("probe"):
            assert r.go("na", s["id"], "--words", r.words(s["id"]), "--reason", "there are no pictures in this paper at all")[0] == 0
        else:
            assert r.done(s["id"])[0] == 0, s["id"]


def test_a_run_with_everything_done(r):
    finish(r)
    assert r.go("check")[0] == 0 and G.verify(r.out, [r.copy], G.block(r.out)) == ([], False)
    assert "missing in the report" in G.verify(r.out, [r.copy], "a report")[0][0]


def test_an_open_stage_needs_a_reason_and_a_place_in_the_report(r):
    finish(r, "critic")
    assert r.go("check")[0] == 1
    errs, unfinished = G.verify(r.out, [r.copy], G.block(r.out))
    assert unfinished and len(errs) == 1 and "critic is OPEN" in errs[0]
    r.go("notdone", "critic", "--reason", WHY)
    assert f"NOT DONE: critic: {WHY}" in G.block(r.out) and G.verify(r.out, [r.copy], G.block(r.out)) == ([], True)


def test_a_reason_given_earlier_does_not_cover_a_stage_that_went_stale(r):
    finish(r)
    word(r.copy, "Another text.")
    assert any("final-read is STALE" in e for e in G.verify(r.out, [r.copy], G.block(r.out))[0])


def test_the_delivered_copy_is_the_one_the_stages_are_about(r):
    finish(r)
    other = word(r.tmp / "other.docx", "Another text.")
    assert any("other copies" in e for e in G.verify(r.out, [other], G.block(r.out))[0])


def test_the_depth_can_change_and_the_report_says_so(r):
    assert r.go("depth", "quick", "--reason", "no")[0] == 1
    assert r.go("depth", "quick", "--reason", "the authors need the answer today")[0] == 0
    assert "Depth changed from prepare to quick" in G.block(r.out) and "NOT DONE: critic: left out" in G.block(r.out)
    finish(r)
    assert G.verify(r.out, [r.copy], G.block(r.out)) == ([], True)   # allowed, and never a PASS
    r.go("depth", "deep", "--reason", "now there is time for it after all")
    assert not r.state("critic")[1]


def test_fewer_reads_than_the_depth_asks_for(r):
    started = lambda n: json.dump({"wanted_plain": 2, "reads": [{"kind": "original"}] + [{"kind": "plain"}] * n}, open(os.path.join(r.out, "state.json"), "w"))   # noqa: E731
    started(4)   # two and then two more
    assert "reads" not in {t[0] for t in G.table(r.out)}
    R.dump({"reads": [{"status": "ok"}] * 3 + [{"status": "refused: x"}]}, os.path.join(r.out, "reads.yaml"))
    assert "3 usable plain read(s)" in r.state("reads")[1]
    r.go("notdone", "reads", "--reason", WHY)
    assert f"NOT DONE: reads: {WHY}" in G.block(r.out)


def test_a_list_that_was_deleted_is_no_way_round_it(r):
    json.dump({"depth": "deep"}, open(os.path.join(r.out, "state.json"), "w"))
    os.remove(os.path.join(r.out, "stages.yaml"))
    assert "is gone" in G.verify(r.out, [], "Stages: not recorded")[0][0]
    json.dump({}, open(os.path.join(r.out, "state.json"), "w"))   # a run that an earlier version prepared
    assert G.verify(r.out, [], "Stages: not recorded") == ([], True) and G.verify(r.out, [], "")[0]


def test_a_stage_that_was_taken_out_of_the_list_stays_open(r, monkeypatch):
    real = G.stages
    monkeypatch.setattr(G, "stages", lambda depth=None: [s for s in real(depth) if s["id"] != "critic"])
    assert r.state("critic")[0] == "OPEN"


# ---------------------------------------------------------------- a whole run
def test_the_last_check_of_a_run_asks_for_the_stages(run):   # noqa: F811
    run.start(ODDS)
    assert G.load(run.out)["depth"] == "standard" and len(G.load(run.out)["stages"]) == len(G.stages("standard"))
    assert run.build({"confirmed": ["R1-001"]}, DONE)[0] == 0
    copy = word(run.tmp / "main-AI.docx", MAIN[0], FIXED, MAIN[2])
    json.dump({"edits": {}, "failed": [], "self_check": "ok"}, open(copy + ".delivery.json", "w"))
    issues = run.tmp / "ISSUES.md"
    issues.write_text("verdict=PASS\n" + G.block(run.out), encoding="utf-8")
    out = run.go(R, "delivered", "--delivery", copy + ".delivery.json", "--issues", issues)[1]
    assert "stage lessons is OPEN" in out and "other copies" in out


def test_nothing_better_than_partial_while_a_stage_is_open(run):   # noqa: F811
    run.start(ODDS)
    assert run.build({"refuted": {"R1-001": "it is right"}}, DONE)[0] in (0, 1)
    p = os.path.join(run.out, "FINDINGS-FINAL.yaml")
    R.dump({"findings": [], "coverage": {}}, p)
    for s in G.stages("standard"):
        assert G.main(["notdone", "--out", run.out, s["id"], "--reason", WHY]) == 0
    assert G.main(["notdone", "--out", run.out, "reads", "--reason", WHY]) == 0
    issues = run.tmp / "ISSUES.md"
    for verdict, ok in (("PASS", False), ("PARTIAL", True)):
        issues.write_text(f"verdict={verdict}\n" + G.block(run.out), encoding="utf-8")
        os.utime(issues, ns=(2 ** 61, 2 ** 61))
        out = run.go(R, "delivered", "--report-only", "--issues", issues)[1]
        assert ("at most PARTIAL (see STAGES.md)" not in out) == ok, out
