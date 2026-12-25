"""A SUPERSCRIPT is a formatting change."""
import os
import sys
import tempfile
import zipfile

from lxml import etree

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(os.path.dirname(HERE), "tools")
sys.path.insert(0, TOOLS)
sys.path.insert(0, HERE)
import redline as R                                                  # noqa: E402
from test_redline_format import apply, doc_xml, edit, para, run_xml  # noqa: E402

W = R.W
SUP = "superscript"

BODY = para(run_xml("with an effect of ", ""),
            run_xml("η", "<w:rPr><w:i/></w:rPr>"),
            run_xml("2 = .47, 95%CI = [.22, .66] thereafter.", ""))


def test_the_digit_becomes_its_own_superscript_run():
    with tempfile.TemporaryDirectory() as td:
        r, out = apply(td, BODY, [edit(find="2 = .47, 95%CI = [.22, .66]", occurrence=1,
                                       format={"op": SUP, "span": "2"})])
        assert r.returncode == 0, r.stdout + r.stderr
        root = doc_xml(out)
        runs = [("".join(rn.itertext()), rn.find(f"{{{W}}}rPr"))
                for rn in root.iter(f"{{{W}}}r")
                if rn.find(f"{{{W}}}t") is not None]
        raised = [txt for txt, rpr in runs
                  if rpr is not None
                  and (rpr.find(f"{{{W}}}vertAlign") is not None)
                  and rpr.find(f"{{{W}}}vertAlign").get(f"{{{W}}}val") == SUP]
        assert raised == ["2"], [t for t, _ in runs]
        assert "".join(t for t, _ in runs) == \
            "with an effect of η2 = .47, 95%CI = [.22, .66] thereafter."


def test_rejecting_a_superscript_gives_the_baseline_run_back():
    with tempfile.TemporaryDirectory() as td:
        r, out = apply(td, BODY, [edit(find="2 = .47, 95%CI = [.22, .66]", occurrence=1,
                                       format={"op": SUP, "span": "2"})])
        assert r.returncode == 0, r.stdout + r.stderr
        root = doc_xml(out)
        changed = [rn for rn in root.iter(f"{{{W}}}r")
                   if rn.find(f"{{{W}}}rPr/{{{W}}}rPrChange") is not None]
        assert len(changed) == 1, len(changed)
        rpr = changed[0].find(f"{{{W}}}rPr")
        assert rpr.find(f"{{{W}}}vertAlign").get(f"{{{W}}}val") == SUP
        assert etree.QName(list(rpr)[-1]).localname == "rPrChange", \
            [etree.QName(c).localname for c in rpr]
        assert R.rejected_rpr(rpr).find(f"{{{W}}}vertAlign") is None, \
            etree.tostring(R.rejected_rpr(rpr))


def test_a_run_already_superscript_gets_no_revision():
    rpr = etree.fromstring(
        f'<w:rPr xmlns:w="{W}"><w:vertAlign w:val="superscript"/></w:rPr>')
    assert R.restyled(rpr, SUP, 1, "1-notation") is None


def test_a_vertical_alignment_is_read_as_a_value_and_not_as_a_toggle():
    """THE TRAP THAT MADE THIS A VALUE OP AND NOT A FOURTH TOGGLE."""
    sub = etree.fromstring(
        f'<w:rPr xmlns:w="{W}"><w:vertAlign w:val="subscript"/></w:rPr>')
    new = R.restyled(sub, SUP, 1, "1-notation")
    assert new is not None, "a subscript run was read as already superscript"
    assert new.find(f"{{{W}}}vertAlign").get(f"{{{W}}}val") == SUP
    assert R.rejected_rpr(new).find(f"{{{W}}}vertAlign").get(f"{{{W}}}val") == "subscript"

    up = etree.fromstring(
        f'<w:rPr xmlns:w="{W}"><w:vertAlign w:val="superscript"/></w:rPr>')
    back = R.restyled(up, "baseline", 2, "1-notation")
    assert back is not None
    assert back.find(f"{{{W}}}vertAlign").get(f"{{{W}}}val") == "baseline"
    assert R.rejected_rpr(back).find(f"{{{W}}}vertAlign").get(f"{{{W}}}val") == SUP


def test_vert_align_is_inserted_at_its_schema_position():
    rpr = etree.fromstring(
        f'<w:rPr xmlns:w="{W}"><w:i/><w:sz w:val="24"/><w:rtl/></w:rPr>')
    new = R.restyled(rpr, SUP, 42, "1-notation")
    names = [etree.QName(c).localname for c in new]
    assert names == ["i", "sz", "vertAlign", "rtl", "rPrChange"], names


def test_the_preservation_gate_accepts_a_baseline_revision():
    import preservation as P
    src = para(run_xml("the exponent ", ""),
               run_xml("2", '<w:rPr><w:vertAlign w:val="superscript"/></w:rPr>'),
               run_xml(" was raised in error.", ""))
    with tempfile.TemporaryDirectory() as td:
        r, out = apply(td, src, [edit(find="2 was raised", occurrence=1,
                                      format={"op": "baseline", "span": "2"})])
        assert r.returncode == 0, r.stdout + r.stderr
        srcdoc = os.path.join(td, "d.docx")
        report = P.check(srcdoc, str(out))
        flat = [line for line in (report if isinstance(report, list) else [str(report)])
                if "vertAlign" in str(line)]
        assert not flat, flat
        with zipfile.ZipFile(out) as z:
            counts = P._formatting(etree.fromstring(z.read("word/document.xml")))
        assert counts.get("vertAlign=superscript"), dict(counts)
        assert counts.get("vertAlign=baseline"), dict(counts)
