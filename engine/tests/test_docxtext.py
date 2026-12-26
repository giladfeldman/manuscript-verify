"""Reading a .docx: what is refused, what is text, and when a quote is really there."""
import os
import re
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import docxtext as D                                                 # noqa: E402

NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
P = lambda t: f"<w:p><w:r><w:t xml:space=\"preserve\">{t}</w:t></w:r></w:p>"     # noqa: E731


def make(path, body=P("Hello"), extra=(), main="word/document.xml", head=""):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        if main:
            z.writestr(main, f'<?xml version="1.0"?>{head}<w:document xmlns:w="{NS}" '
                             f'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
                             f"<w:body>{body}</w:body></w:document>")
        for name, data in extra:
            z.writestr(name, data)
    return str(path)


def notes(inner):
    return f'<w:footnotes xmlns:w="{NS}">{inner}</w:footnotes>'


# ---------------------------------------------------------------- files that are refused
def test_a_zip_without_a_document_is_refused(tmp_path):
    f = make(tmp_path / "x.docx", main=None, extra=[("word/header1.xml", f'<w:hdr xmlns:w="{NS}">{P("Title")}</w:hdr>')])
    with pytest.raises(D.DocxRefused, match="no word/document.xml"):
        D.Doc(f)
    with pytest.raises(D.DocxRefused):
        D.elements(f)


def test_a_file_that_is_no_zip_is_refused_in_words(tmp_path):
    (tmp_path / "x.docx").write_bytes(b"\xd0\xcf\x11\xe0 old word file")
    with pytest.raises(D.DocxRefused, match="not a .docx"):
        D.Doc(tmp_path / "x.docx")
    assert issubclass(D.DocxRefused, zipfile.BadZipFile), "callers that catch BadZipFile still do"


def test_a_part_that_is_there_twice_is_refused(tmp_path):
    f = make(tmp_path / "x.docx")
    for name in ("word/document.xml", "word/Document.xml"):
        g = make(tmp_path / "y.docx")
        with zipfile.ZipFile(g, "a") as z, pytest.warns(UserWarning) if name == "word/document.xml" else _nothing():
            z.writestr(name, "<x/>")
        with pytest.raises(D.DocxRefused, match="twice"):
            D.Doc(g)
    assert D.Doc(f).paras == ["Hello"]


class _nothing:
    __enter__ = lambda s: s                                                     # noqa: E731
    __exit__ = lambda s, *a: False                                              # noqa: E731


def test_entities_are_not_expanded_and_not_dropped_in_silence(tmp_path):
    bomb = '<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>'
    f = make(tmp_path / "x.docx", P("&b;"), head=bomb)
    with pytest.raises(D.DocxRefused, match="DTD"):
        D.Doc(f)
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    f = make(tmp_path / "y.docx", P("&s;"), head=f'<!DOCTYPE x [<!ENTITY s SYSTEM "{outside.as_uri()}">]>')
    with pytest.raises(D.DocxRefused):
        D.Doc(f)


def test_the_size_limits(tmp_path, monkeypatch):
    f = make(tmp_path / "x.docx", P("a" * 300_000), extra=[("word/media/image1.png", b"0" * 3_000_000)])
    assert len(D.Doc(f).paras[0]) == 300_000, "a big picture that packs well is no attack"
    for name, value in (("MAX_XML", 200_000), ("MAX_XML_TOTAL", 200_000), ("RATIO_FROM", 100_000), ("MAX_ENTRIES", 1),
                        ("MAX_ENTRY", 1_000_000), ("MAX_TOTAL", 1_000_000)):
        with monkeypatch.context() as m:
            m.setattr(D, name, value)
            with pytest.raises(D.DocxRefused):
                D.Doc(f)
    assert D.MAX_TOTAL > 4 * 1024 ** 3 > D.MAX_XML, "pictures may take gigabytes, text may not"


# ---------------------------------------------------------------- what counts as text
def test_the_footnote_lines_word_supplies_are_not_text(tmp_path):
    kinds = "".join(f'<w:footnote w:type="{t}" w:id="{i}">{P(t)}</w:footnote>' for i, t in
                    enumerate(("separator", "continuationSeparator", "continuationNotice")))
    f = make(tmp_path / "x.docx", extra=[("word/footnotes.xml", notes(kinds + f'<w:footnote w:id="5">{P("Mine")}</w:footnote>'))])
    assert D.Doc(f).paras == ["Hello", "Mine"]


@pytest.mark.parametrize("el, char", [
    ('<w:sym w:font="Symbol" w:char="F061"/>', "\u03b1"), ('<w:sym w:font="Symbol" w:char="F02D"/>', "\u2212"),
    ('<w:sym w:font="Symbol" w:char="0062"/>', "\u03b2"), ('<w:sym w:font="Symbol" w:char="F0B3"/>', "\u2265"),
    ('<w:sym w:font="Times New Roman" w:char="03B7"/>', "\u03b7"), ('<w:sym w:font="Wingdings" w:char="F0E0"/>', "\ufffd"),
    ('<w:sym w:font="Symbol" w:char="zz"/>', "\ufffd"), ("<w:noBreakHyphen/>", "\u2011")])
def test_a_symbol_is_a_character(tmp_path, el, char):
    f = make(tmp_path / "x.docx", f"<w:p><w:r><w:t>r = </w:t>{el}<w:t>.94</w:t></w:r></w:p>")
    assert D.Doc(f).paras == [f"r = {char}.94"]
    (_part, p), = D.elements(f)
    assert "".join(t for t, _f, _s in D.paragraph_runs(p)) == D.paragraph_text(p)


def test_text_nobody_reads_is_named(tmp_path):
    a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    f = make(tmp_path / "x.docx", P("Hello") + "<w:p><m:oMath><m:r><m:t>x=3</m:t></m:r></m:oMath></w:p>", extra=[
        ("word/comments.xml", f'<w:comments xmlns:w="{NS}"><w:comment w:id="1">{P("Check this")}</w:comment></w:comments>'),
        ("word/charts/chart1.xml", f"<c {a}><a:t>Mean 4.2</a:t></c>"), ("word/diagrams/data1.xml", f"<c {a}><a:t>Step 1</a:t></c>"),
        ("word/afchunk1.htm", "<p>imported</p>")])
    said = "\n".join(D.Doc(f).manifest_lines())
    for name in ("word/comments.xml", "chart1.xml", "data1.xml", "afchunk1.htm"):
        assert re.search(rf"{re.escape(name)}\s+NOT READ", said), said
    assert "1 equation(s)" in said and "EMPTY" not in said
    assert "NOT READ" not in "\n".join(D.Doc(make(tmp_path / "y.docx")).manifest_lines())


def test_elements_carry_the_numbering_of_doc(tmp_path):
    f = make(tmp_path / "x.docx", P("One") + P("Two"), extra=[("word/footnotes.xml", notes(f'<w:footnote w:id="5">{P("Note")}</w:footnote>'))])
    doc, els = D.Doc(f), D.elements(f)
    assert [D.paragraph_text(p) for _n, p in els] == doc.paras == ["One", "Two", "Note"]
    assert [n for n, _p in els] == doc.parts


# ---------------------------------------------------------------- finding text
def test_searching_for_nothing_ends():
    assert D.matches("abc", "") == [] and D.resolve(["abc"], "", 1) is None
    assert D.resolve(["abc"], "a", 0) is None and D.resolve(["abc"], "a", -1) is None
    assert D.quote_at("abc", "") == -1


NOT_THERE = [("N = 10", "N = 100"), (".30", "r = -.30"), (".30", "r = \u2212.30"), ("r = -.3", "r = -.30"), ("0.94", "0.9412"),
             ("N = 1", "N = 1,000"), ("000", "N = 1,000"), ("Table 3", "Table 30"), ("5", "0.5"), ("5", ".5"), ("3", "3.5"),
             (".30", "r = - .30"), ("p = 3.2", "p = 3.2e-5"), ("12", "112"), ("the r was .3", "the r was .35")]
THERE = [("N = 10", "N = 10."), ("N = 10", "N = 10, p = .3"), ("0.94", "it was 0.94."), ("308", "299-308"), ("-.30", "r = -.30"),
         ("BIF,25", "BIF,25,940,collected"), ("940,collected", "BIF,25,940,collected"), ("Table 3", "Table 3a"), ("Table 3", "Table 30 and Table 3"),
         ("r = .3", "r = .35, then r = .3"), ("mean", "means"), ("19", "COVID-19"), ("2 (1)", "x2 (1)")]


@pytest.mark.parametrize("quote, text, there", [(*x, False) for x in NOT_THERE] + [(*x, True) for x in THERE])
def test_a_quote_is_never_a_piece_of_another_number(quote, text, there):
    assert (D.quote_at(text, quote) >= 0) is there


def test_a_finding_moved_to_a_paragraph_with_leading_spaces_is_kept():
    paras = ["  \tIndented first line of the text."]
    row = {"find": "gone", "para": 0, "what": "w", "replace": "x", "format": {"italic": True}}
    fields, why = D.Anchors(paras).fields(row)
    assert why is None and fields == {"occurrence": 1} and row["find"].startswith("Indented")
    assert row["format"] is None, "a moved comment must not restyle where it lands"


def test_cut_at_word():
    assert D.cut_at_word("N = 128 people", 5) == "N =" and D.cut_at_word("short") == "short"


# ---------------------------------------------------------------- the date
def test_the_date_is_now_unless_it_is_fixed(monkeypatch):
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    now = __import__("datetime").datetime.now()
    got = __import__("datetime").datetime.strptime(D.revision_stamp(), "%Y-%m-%dT%H:%M:%SZ")
    assert abs((now - got).total_seconds()) < 5
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1767225600")
    assert D.revision_stamp() == "2026-01-01T00:00:00Z"
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "yesterday")
    with pytest.raises(SystemExit):
        D.revision_stamp()
