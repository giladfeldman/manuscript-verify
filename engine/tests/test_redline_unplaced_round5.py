"""An EXTERNAL document's paragraph number must not be used as this manuscript's."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import test_redline_block_spec as B                                   # noqa: E402


LONG_BODY = "".join(
    '<w:p><w:pPr><w:pStyle w:val="BodyText"/></w:pPr>'
    f'<w:r><w:t xml:space="preserve">{t}</w:t></w:r></w:p>'
    for t in ("Reliability was acceptable, alpha = .81 here.",
              "A second paragraph of ordinary prose.",
              "A third paragraph, about something else entirely.",
              "A fourth paragraph the finding is not about.",
              "A fifth paragraph of ordinary prose."))


def _edit(source, source_ref):
    return f"""- id: BLK-EXT
  tier: 2
  layer: 1-coherence
  what: "a structural change whose anchor resolves nowhere"
  evidence: "-"
  source: {source}
  source_ref: "{source_ref}"
  source_quote: "Reliability was acceptable, alpha = .81 here."
  block:
    op: delete
    anchor: "this text is nowhere in the document at all"
    occurrence: 1
"""


def test_an_external_files_paragraph_number_is_not_this_documents(tmp_path):
    r, out = B.go(tmp_path, _edit("external", "plan.md:para 3"), body=LONG_BODY)
    body = B.comments(out)
    assert "BLK-EXT" in body, "the finding reached the author by no route: " + body[:300]
    assert "COULD NOT BE PLACED" in body.upper(), (
        "an external file's paragraph number was used as this document's, so the comment "
        "claims a location it does not have: " + body[:500])


def test_the_companions_paragraph_number_is_not_this_documents_either(tmp_path):
    """Its paragraph numbering is its own."""
    r, out = B.go(tmp_path, _edit("external", "companion:para 3"), body=LONG_BODY)
    body = B.comments(out)
    assert "COULD NOT BE PLACED" in body.upper(), body[:500]


def test_an_analysis_line_number_is_not_a_paragraph_at_all(tmp_path):
    """`ref-anovas.csv:64` is a CSV LINE."""
    r, out = B.go(tmp_path, _edit("analysis", "ref-anovas.csv:64"), body=LONG_BODY)
    body = B.comments(out)
    assert "COULD NOT BE PLACED" in body.upper(), body[:500]


def test_this_documents_own_paragraph_number_is_still_used(tmp_path):
    r, out = B.go(tmp_path, _edit("document", "doc:para 3"), body=LONG_BODY)
    body = B.comments(out)
    assert "BLK-EXT" in body, body[:300]
    assert "COULD NOT BE PLACED" not in body.upper(), (
        "a citation naming THIS document's own paragraph was treated as unplaceable, so "
        "the comment went to the title page: " + body[:500])
