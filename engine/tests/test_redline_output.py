"""What redline writes over, when it says a change was made, and what it does to text stored as symbols."""
import json
import os
import re
import subprocess
import sys
import zipfile

import pytest
import yaml
from lxml import etree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
sys.path.insert(0, HERE)
import preservation                                                  # noqa: E402
from test_redline import W, build_docx                               # noqa: E402

TOOL = os.path.join(HERE, "..", "tools", "redline.py")
P = lambda t: f'<w:p><w:r><w:t xml:space="preserve">{t}</w:t></w:r></w:p>'     # noqa: E731


def edit(find, replace, quote="Table 2 Table 2 Table 2 Table 2", **over):
    return {"id": "E1", "tier": 1, "layer": "1-coherence", "what": "w", "evidence": "e", "find": find, "replace": replace,
            "source": "external", "source_ref": "s.txt:1", "source_quote": quote, **over}


def run(tmp_path, body, *edits, out="out.docx", flags=(), env=None):
    src = tmp_path / "src.docx"
    if not src.exists():
        build_docx(src, body)
    (tmp_path / "s.txt").write_text("\n".join(e["source_quote"] for e in edits if isinstance(e.get("source_quote"), str)) + "\n", encoding="utf-8")
    for n, e in enumerate(edits, 1):
        if "source_ref" in e and e["source"] == "external":
            e["source_ref"] = f"s.txt:{n}"
    (tmp_path / "e.yaml").write_text(yaml.safe_dump(list(edits), allow_unicode=True), encoding="utf-8")
    r = subprocess.run([sys.executable, TOOL, str(src), str(tmp_path / "e.yaml"), str(tmp_path / out), *flags],
                       capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})})
    return r.returncode, r.stdout + r.stderr


def root(path):
    return etree.fromstring(zipfile.ZipFile(path).read("word/document.xml"))


def accepted(path):
    q = f"{{{W}}}"
    return ["".join(t.text or "" for t in p.iter(q + "t")) for p in root(path).iter(q + "p")]


# ---------------------------------------------------------------- Table 3 inside Table 30
def test_all_leaves_a_longer_number_alone(tmp_path):
    rc, out = run(tmp_path, P("See Table 3, Table 30 and Table 3a.") + P("Only Table 31.") + P("Table 3."), edit("Table 3", "Table 2", all=True))
    assert rc == 0, out
    assert accepted(tmp_path / "out.docx") == ["See Table 2, Table 30 and Table 2a.", "Only Table 31.", "Table 2."]
    assert "2 place(s) left alone" in out, out


def test_one_edit_never_lands_inside_a_longer_number(tmp_path):
    body = P("See Table 30.") + P("See Table 3.")
    rc, out = run(tmp_path, body, edit("Table 3", "Table 2"))
    assert rc == 2 and "part of a longer number" in out and accepted(tmp_path / "out.docx") == ["See Table 30.", "See Table 3."], out
    rc, out = run(tmp_path, body, edit("Table 3", "Table 2", occurrence=2))
    assert rc == 0 and accepted(tmp_path / "out.docx") == ["See Table 30.", "See Table 2."], out


@pytest.mark.parametrize("block", [{"op": "delete", "anchor": "Table 3"}, {"op": "insert", "after": "Table 3", "content": [{"text": "New"}]}])
def test_a_block_is_not_placed_by_half_a_number(tmp_path, block):
    e = edit(None, None, block=block)
    del e["find"], e["replace"]
    rc, out = run(tmp_path, P("Table 30. Ages") + P("Table 3. Means"), e)
    assert rc == 2 and "part of a longer number" in out, out
    e["block"]["occurrence"] = 2
    assert run(tmp_path, "", e)[0] == 0


# ---------------------------------------------------------------- the date
def dates(path):
    with zipfile.ZipFile(path) as z:
        return set(re.findall(rb'w:date="([^"]+)"', z.read("word/document.xml") + z.read("word/comments.xml")))


def test_a_change_carries_the_time_of_the_run_and_can_be_fixed(tmp_path, monkeypatch):
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    e = edit("old", "new", "x")
    rc, said = run(tmp_path, P("old words"), e)
    assert rc == 0, said
    got = dates(tmp_path / "out.docx")
    assert len(got) == 1 and not got & {b"2026-01-01T00:00:00Z"}, got
    fixed = {"SOURCE_DATE_EPOCH": "1767225600"}
    for name in ("a.docx", "b.docx"):
        rc, said = run(tmp_path, "", e, out=name, env=fixed)
        assert rc == 0, said
    assert dates(tmp_path / "a.docx") == {b"2026-01-01T00:00:00Z"}
    with zipfile.ZipFile(tmp_path / "a.docx") as a, zipfile.ZipFile(tmp_path / "b.docx") as b:
        assert all(a.read(n) == b.read(n) for n in a.namelist())


# ---------------------------------------------------------------- the output file
def test_a_copy_somebody_worked_in_is_not_written_over(tmp_path):
    e, out = edit("old", "new", "x"), tmp_path / "out.docx"
    assert run(tmp_path, P("old words"), e)[0] == 0
    assert run(tmp_path, "", e)[0] == 0, "its own untouched output may be replaced"
    build_docx(out, P("the author typed here"))
    before = out.read_bytes()
    rc, said = run(tmp_path, "", e)
    assert rc == 1 and "REFUSED" in said and "--overwrite" in said and out.read_bytes() == before, said
    assert run(tmp_path, "", e, flags=["--overwrite"])[0] == 0 and out.read_bytes() != before


def test_a_link_to_the_source_is_refused_in_words(tmp_path):
    src = tmp_path / "src.docx"
    build_docx(src, P("old words"))
    os.link(src, tmp_path / "out.docx")
    before = src.read_bytes()
    rc, said = run(tmp_path, "", edit("old", "new", "x"), flags=["--overwrite"])
    assert rc == 1 and "must differ from source" in said and "Traceback" not in said and src.read_bytes() == before, said


# ---------------------------------------------------------------- input it cannot use
def test_a_file_that_is_no_manuscript_is_refused_in_words(tmp_path):
    with zipfile.ZipFile(tmp_path / "src.docx", "w") as z:
        z.writestr("word/header1.xml", f'<w:hdr xmlns:w="{W}">{P("Title")}</w:hdr>')
    rc, said = run(tmp_path, "", edit("Title", "New", "x"))
    assert rc == 1 and "REFUSED" in said and "Traceback" not in said and not (tmp_path / "out.docx").exists(), said


@pytest.mark.parametrize("bad", [dict(replace=0.22), dict(find=22), dict(find=""), dict(id=7, replace=5)])
def test_one_malformed_edit_does_not_cost_the_others(tmp_path, bad):
    rc, said = run(tmp_path, P("old words 22"), {**edit("22", "23", "x"), **bad}, edit("old", "new", "x", id="E2"))
    assert rc == 2 and "Traceback" not in said, said
    assert accepted(tmp_path / "out.docx") == ["new words 22"], said


def test_a_list_of_something_else_is_refused(tmp_path):
    build_docx(tmp_path / "src.docx", P("a"))
    (tmp_path / "e.yaml").write_text("just: text\n", encoding="utf-8")
    r = subprocess.run([sys.executable, TOOL, str(tmp_path / "src.docx"), str(tmp_path / "e.yaml"), str(tmp_path / "o.docx")], capture_output=True, text=True)
    assert r.returncode == 1 and "REFUSED" in r.stderr and "Traceback" not in r.stderr


# ---------------------------------------------------------------- characters stored as elements
SYM = '<w:sym w:font="Symbol" w:char="F061"/>'
SPECIAL = f'<w:p><w:r><w:t xml:space="preserve">Here </w:t>{SYM}<w:t xml:space="preserve"> = </w:t><w:noBreakHyphen/><w:t>.94 held.</w:t></w:r></w:p>'


def test_an_edit_across_a_symbol_keeps_the_symbol(tmp_path):
    rc, said = run(tmp_path, SPECIAL, edit("\u03b1 = \u2011.94 held", "\u03b1 = \u2011.93 held", "\u03b1 = -.93"))
    assert rc == 0, said
    r = root(tmp_path / "out.docx")
    assert len(r.findall(f".//{{{W}}}sym")) == len(r.findall(f".//{{{W}}}noBreakHyphen")) == 1
    assert ".93" in accepted(tmp_path / "out.docx")[0] and preservation.check(tmp_path / "src.docx", tmp_path / "out.docx") == []


def test_a_symbol_can_be_struck_and_comes_back_on_reject(tmp_path):
    rc, said = run(tmp_path, SPECIAL, edit("Here \u03b1 =", "Here omega =", "omega"))
    assert rc == 0, said
    r = root(tmp_path / "out.docx")
    assert len(r.findall(f".//{{{W}}}del//{{{W}}}sym")) == 1 and preservation.check(tmp_path / "src.docx", tmp_path / "out.docx") == []


def test_a_page_break_an_edit_spans_stays_a_page_break(tmp_path):
    rc, said = run(tmp_path, '<w:p><w:r><w:t>old words</w:t><w:br w:type="page"/><w:t>next page</w:t></w:r></w:p>',
                   edit("old words\nnext", "new words\nnext", "x"))
    assert rc == 0, said
    br, = root(tmp_path / "out.docx").iter(f"{{{W}}}br")
    assert br.get(f"{{{W}}}type") == "page"


def test_an_unsupported_block_number_is_withheld_and_the_rest_ships(tmp_path):
    e = edit(None, None, "N = 128", block={"op": "insert", "after": "old", "content": [{"text": "N = 99999, a made-up sentence."}]}, id="B1")
    del e["find"], e["replace"]
    rc, said = run(tmp_path, P("old words"), e, edit("old", "new", "x", id="E2"))
    assert rc == 2 and "99999" in said and accepted(tmp_path / "out.docx") == ["new words"], said
    rec = json.load(open(tmp_path / "out.docx.delivery.json", encoding="utf-8"))
    assert rec["edits"]["E2"]["ins"] == 1 and rec["edits"].get("B1", {}).get("ins", 0) == 0 and rec["sha256"]
