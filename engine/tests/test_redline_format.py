"""A FORMATTING change, tracked."""
import os
import subprocess
import sys
import zipfile
from xml.sax.saxutils import escape

from lxml import etree

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(os.path.dirname(HERE), "tools")
sys.path.insert(0, TOOLS)
sys.path.insert(0, HERE)
import redline as R                                                  # noqa: E402
from test_redline import build_docx                                  # noqa: E402

W = R.W
NS = {"w": W}


def para(*runs):
    return "<w:p>" + "".join(runs) + "</w:p>"


def run_xml(text, rpr=""):
    return f"<w:r>{rpr}<w:t xml:space=\"preserve\">{escape(text)}</w:t></w:r>"


def edit(**kw):
    base = {"id": "NOT-ITALIC-01-001", "tier": 2, "layer": "1-notation",
            "what": "the statistical symbol 'p' is set upright, not italic",
            "why": "APA 7 sets symbols standing for statistics in italic",
            "evidence": "this run is not italic while another in the paragraph is",
            "remedy": "Accept the change.",
            "source": "document", "source_ref": "d.docx:para 0",
            "source_quote": "p <"}
    base.update(kw)
    return base


def apply(tmp_path, body, edits, name="d.docx"):
    import pathlib as _pl
    import yaml
    tmp_path = _pl.Path(tmp_path)
    src = build_docx(tmp_path / name, body)
    ep = tmp_path / "edits.yaml"
    ep.write_text(yaml.safe_dump(edits, allow_unicode=True), encoding="utf-8")
    out = tmp_path / "out.docx"
    r = subprocess.run([sys.executable, os.path.join(TOOLS, "redline.py"),
                        str(src), str(ep), str(out), "--source-root", str(tmp_path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r, out


def doc_xml(path):
    return etree.fromstring(zipfile.ZipFile(path).read("word/document.xml"))


BODY = para(run_xml("The effect was ", ""),
            run_xml("F", "<w:rPr><w:i/></w:rPr>"),
            run_xml("(1, 210) = 4.51, p < .001, and it held.", ""))


def test_the_symbol_becomes_its_own_italic_run():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        r, out = apply(td, BODY, [edit(find="p <", occurrence=1,
                                       format={"op": "italic", "span": "p"})])
        assert r.returncode == 0, r.stdout + r.stderr
        root = doc_xml(out)
        runs = [(("".join(t.itertext())), rn.find(f"{{{W}}}rPr"))
                for rn in root.iter(f"{{{W}}}r")
                for t in [rn] if rn.find(f"{{{W}}}t") is not None]
        italic = [txt for txt, rpr in runs
                  if rpr is not None and rpr.find(f"{{{W}}}i") is not None]
        assert "p" in italic, [t for t, _ in runs]
        assert not any(t.strip() == "< .001, and it held." for t in italic), italic
        # THE TEXT IS UNTOUCHED. A formatting revision adds, removes and moves nothing.
        assert "".join(t for t, _ in runs).replace("  ", " ") == \
            "The effect was F(1, 210) = 4.51, p < .001, and it held."


def test_rejecting_the_revision_gives_the_source_run_back():
    """THE WHOLE CLAIM."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        r, out = apply(td, BODY, [edit(find="p <", occurrence=1,
                                       format={"op": "italic", "span": "p"})])
        assert r.returncode == 0, r.stdout + r.stderr
        root = doc_xml(out)
        changed = [rn for rn in root.iter(f"{{{W}}}r")
                   if rn.find(f"{{{W}}}rPr/{{{W}}}rPrChange") is not None]
        assert len(changed) == 1, len(changed)
        rpr = changed[0].find(f"{{{W}}}rPr")
        assert rpr.find(f"{{{W}}}i") is not None, "the new properties are not italic"
        assert etree.QName(list(rpr)[-1]).localname == "rPrChange", \
            [etree.QName(c).localname for c in rpr]
        rejected = R.rejected_rpr(rpr)
        assert rejected.find(f"{{{W}}}i") is None, \
            "rejecting the revision leaves the run italic — it is not a tracked change"


def test_a_run_that_is_already_italic_is_not_given_a_revision_that_changes_nothing():
    import tempfile
    body = para(run_xml("The value was "),
                run_xml("p <", "<w:rPr><w:i/></w:rPr>"),
                run_xml(" .001 throughout."))
    with tempfile.TemporaryDirectory() as td:
        r, out = apply(td, body, [edit(find="p <", occurrence=1,
                                       format={"op": "italic", "span": "p"})])
        assert "already carries that formatting" in r.stdout, r.stdout[-2000:]
        root = doc_xml(out)
        assert not [rn for rn in root.iter(f"{{{W}}}r")
                    if rn.find(f"{{{W}}}rPr/{{{W}}}rPrChange") is not None]


def test_an_explicit_upright_run_is_flipped_and_its_val_false_is_what_reject_restores():
    """`<w:i w:val="false"/>` is how Word stores a run explicitly de-italicised inside an italic style."""
    import tempfile
    body = para(run_xml("The effect was "),
                run_xml("F", "<w:rPr><w:i/></w:rPr>"),
                run_xml("(1, 210), p < .001.",
                        f'<w:rPr><w:i w:val="false"/></w:rPr>'))
    with tempfile.TemporaryDirectory() as td:
        r, out = apply(td, body, [edit(find="p <", occurrence=1,
                                       format={"op": "italic", "span": "p"})])
        assert r.returncode == 0, r.stdout + r.stderr
        changed = [rn for rn in doc_xml(out).iter(f"{{{W}}}r")
                   if rn.find(f"{{{W}}}rPr/{{{W}}}rPrChange") is not None]
        assert len(changed) == 1, len(changed)
        rpr = changed[0].find(f"{{{W}}}rPr")
        i = rpr.find(f"{{{W}}}i")
        assert i is not None and i.get(f"{{{W}}}val") is None, etree.tostring(rpr)
        was = R.rejected_rpr(rpr).find(f"{{{W}}}i")
        assert was is not None and was.get(f"{{{W}}}val") == "false", \
            "reject would not restore the explicit upright setting"


def test_the_property_is_inserted_at_its_schema_position():
    """`CT_RPr` is a SEQUENCE."""
    rpr = etree.fromstring(
        f'<w:rPr xmlns:w="{W}"><w:rFonts w:ascii="Times"/><w:sz w:val="24"/></w:rPr>')
    new = R.restyled(rpr, "italic", 42, "1-notation")
    names = [etree.QName(c).localname for c in new]
    assert names == ["rFonts", "i", "sz", "rPrChange"], names


def test_a_run_with_no_properties_at_all_still_gets_a_reversible_revision():
    rpr_new = R.restyled(None, "italic", 7, "1-notation")
    assert etree.QName(list(rpr_new)[0]).localname == "i"
    assert etree.QName(list(rpr_new)[-1]).localname == "rPrChange"
    assert list(R.rejected_rpr(rpr_new)) == [], \
        "rejecting must return a run with no properties, which is what it had"
