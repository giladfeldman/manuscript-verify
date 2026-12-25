import json
import os
import subprocess
import sys
import zipfile

from lxml import etree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
from test_redline import build_docx, run, part, q, PR, RT, TOOL              # noqa: E402
import _provenance_fixture                                                   # noqa: E402

R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PSYCNET = "https://psycnet.apa.org/doi/10.1037/1111-2222.90.4.543"
DOIORG = "https://doi.org/10.1037/1111-2222.90.4.543"
PROXY = "http://dx.doi.org.eproxy.lib.example.ac.uk/10.1016/j.example.2005.10.025"
PLAIN = "https://doi.org/10.1016/j.example.2005.10.025"


def link(rid, text):
    return (f'<w:hyperlink r:id="{rid}" xmlns:r="{R}"><w:r><w:rPr>'
            '<w:rStyle w:val="Hyperlink"/></w:rPr>'
            f'<w:t xml:space="preserve">{text}</w:t></w:r></w:hyperlink>')


def reference(rid, before, url):
    return (f'<w:p><w:r><w:t xml:space="preserve">{before}</w:t></w:r>'
            + link(rid, url) + "</w:p>")


def edits(find, replace, eid="M1", layer="1-links"):
    return (f'- id: {eid}\n  tier: 2\n  layer: {layer}\n  find: "{find}"\n'
            f'  replace: "{replace}"\n  what: "w"\n  why: "y"\n  evidence: "e"\n'
            f'  verify: "v"\n  remedy: "r"\n')


def build(tmp_path, body, rels, find, replace, expect_rc=0):
    src = build_docx(tmp_path / "s.docx", body, extra_rels=rels)
    out = str(tmp_path / "o.docx")
    stdout = run(src, edits(find, replace), out, expect_rc=expect_rc)
    return out, stdout


def rels_of(path):
    root = etree.fromstring(
        zipfile.ZipFile(path).read("word/_rels/document.xml.rels"))
    return {e.get("Id"): e.get("Target") for e in root
            if (e.get("Type") or "").endswith("/hyperlink")}


def revisions(path):
    d = part(path, "word/document.xml")
    struck = "".join(n.text or "" for e in d.findall(".//" + q("del"))
                     for n in e.iter(q("delText")))
    added = "".join(n.text or "" for e in d.findall(".//" + q("ins"))
                    for n in e.iter(q("t")))
    return struck, added


def links_in(path):
    """[(r:id, display text)] for every w:hyperlink, deleted text excluded."""
    d = part(path, "word/document.xml")
    out = []
    for h in d.iter(q("hyperlink")):
        text = "".join(t.text or "" for t in h.iter(q("t"))
                       if not any(a.tag == q("del") for a in t.iterancestors()))
        out.append((h.get(f"{{{R}}}id"), text))
    return out


def test_a_proxied_doi_in_a_hyperlink_ships_as_a_tracked_change(tmp_path):
    """A reference entry with a proxied URL, in a realistic shape."""
    ref = ("Larsen, L., Pratt, K. D., Voss, T., Marek, S., Quinn, M. J., "
           "Sanders, A., &amp; Verhoef, G. (2005). Watching others work: the effects of "
           "goals. Work, 118(3), 285-288. ")
    out, _ = build(tmp_path, reference("rIdL1", ref, PROXY),
                   [("rIdL1", "hyperlink", PROXY, True)],
                   ref.replace("&amp;", "&") + PROXY,
                   ref.replace("&amp;", "&") + PLAIN)
    struck, added = revisions(out)
    assert struck == PROXY, f"the proxied URL must be struck, got {struck!r}"
    assert added == PLAIN, f"the plain DOI must be inserted, got {added!r}"
    assert PLAIN in rels_of(out).values(), rels_of(out)
    live = [t for _, t in links_in(out)]
    assert PLAIN in live and PROXY not in live, live


def test_the_new_link_points_where_it_says_and_the_old_one_survives_a_reject(tmp_path):
    out, _ = build(tmp_path, reference("rIdL1", "See ", PSYCNET),
                   [("rIdL1", "hyperlink", PSYCNET, True)],
                   "https://psycnet.apa.org/doi/", "https://doi.org/")
    rels = rels_of(out)
    by_rid = dict(links_in(out))
    showing = [(rid, t) for rid, t in by_rid.items() if t]
    assert len(showing) == 1, by_rid
    rid, shown = showing[0]
    assert shown == DOIORG, shown
    assert rels[rid] == DOIORG, (rid, rels)
    d = part(out, "word/document.xml")
    back = "".join(t.text or "" for h in d.iter(q("hyperlink"))
                   for t in h.iter(q("t"), q("delText"))
                   if not any(a.tag == q("ins") for a in t.iterancestors()))
    assert back == PSYCNET, back
    assert rels["rIdL1"] == PSYCNET, rels


def test_the_repair_is_not_reported_as_handed_back(tmp_path):
    out, stdout = build(tmp_path, reference("rIdL1", "See ", PSYCNET),
                        [("rIdL1", "hyperlink", PSYCNET, True)],
                        "https://psycnet.apa.org/doi/", "https://doi.org/")
    assert "frozen" not in stdout, stdout
    assert "w:ins=1 w:del=1" in stdout, stdout
    body = "".join(t.text or "" for t in part(out, "word/comments.xml").iter(q("t")))
    assert "must not cut open" not in body, body
    assert "NOT APPLIED" not in body, body


def test_a_link_whose_display_is_not_its_target_is_still_refused(tmp_path):
    out, stdout = build(tmp_path, reference("rIdL1", "Email ", "author@example.ac.uk"),
                   [("rIdL1", "hyperlink", "mailto:author@example.ac.uk", True)],
                   "author@example.ac.uk", "author@example.com")
    struck, added = revisions(out)
    assert (struck, added) == ("", ""), (struck, added)
    assert rels_of(out) == {"rIdL1": "mailto:author@example.ac.uk"}
    assert "1 frozen" in stdout, stdout


def test_a_change_that_also_lands_outside_the_link_is_still_refused(tmp_path):
    ref = "Pain, 118(4), 285-288. "
    out, stdout = build(tmp_path, reference("rIdL1", ref, PROXY),
                        [("rIdL1", "hyperlink", PROXY, True)],
                        ref + PROXY, "Pain, 118(3), 285-288. " + PLAIN)
    struck, added = revisions(out)
    assert (struck, added) == ("", ""), (struck, added)
    assert list(rels_of(out)) == ["rIdL1"]
    assert "1 frozen" in stdout, stdout


def test_an_anchor_crossing_two_links_is_still_refused(tmp_path):
    body = ("<w:p>" + link("rIdL1", PSYCNET)
            + '<w:r><w:t xml:space="preserve"> and </w:t></w:r>'
            + link("rIdL2", PROXY) + "</w:p>")
    out, stdout = build(tmp_path, body,
                        [("rIdL1", "hyperlink", PSYCNET, True),
                         ("rIdL2", "hyperlink", PROXY, True)],
                        PSYCNET + " and " + PROXY, DOIORG + " and " + PLAIN)
    struck, added = revisions(out)
    assert (struck, added) == ("", ""), (struck, added)
    assert sorted(rels_of(out)) == ["rIdL1", "rIdL2"]
    assert "1 frozen" in stdout, stdout


def test_a_swap_to_something_that_is_not_a_web_address_is_refused(tmp_path):
    """A relationship `Target` is not free text."""
    out, stdout = build(tmp_path, reference("rIdL1", "See ", PSYCNET),
                        [("rIdL1", "hyperlink", PSYCNET, True)],
                        PSYCNET, "Rivera et al. (2006)")
    struck, added = revisions(out)
    assert (struck, added) == ("", ""), (struck, added)
    assert list(rels_of(out)) == ["rIdL1"]
    assert "1 frozen" in stdout, stdout


def test_the_minted_relationship_is_well_formed_and_unique(tmp_path):
    out, stdout = build(tmp_path, reference("rIdL1", "See ", PSYCNET),
                        [("rIdL1", "hyperlink", PSYCNET, True)],
                        "https://psycnet.apa.org/doi/", "https://doi.org/")
    assert "package validation: OK" in stdout, stdout
    root = etree.fromstring(
        zipfile.ZipFile(out).read("word/_rels/document.xml.rels"))
    ids = [e.get("Id") for e in root]
    assert len(ids) == len(set(ids)), ids
    new = [e for e in root if e.get("Target") == DOIORG]
    assert len(new) == 1, [(e.get("Id"), e.get("Target")) for e in root]
    assert new[0].tag == f"{{{PR}}}Relationship", new[0].tag
    assert new[0].get("Type") == f"{RT}/hyperlink", new[0].get("Type")
    assert new[0].get("TargetMode") == "External", new[0].get("TargetMode")


def test_two_repairs_to_the_same_address_mint_one_relationship(tmp_path):
    body = (reference("rIdL1", "First. ", PSYCNET)
            + reference("rIdL2", "Second. ", PSYCNET))
    src = build_docx(tmp_path / "s.docx", body,
                     extra_rels=[("rIdL1", "hyperlink", PSYCNET, True),
                                 ("rIdL2", "hyperlink", PSYCNET, True)])
    out = str(tmp_path / "o.docx")
    second = edits("https://psycnet.apa.org/doi/", "https://doi.org/", eid="M2")
    two = (edits("https://psycnet.apa.org/doi/", "https://doi.org/", eid="M1")
           + second.replace("  find:", "  occurrence: 2" + chr(10) + "  find:"))
    stdout = run(src, two, out)
    assert "w:ins=2 w:del=2" in stdout, stdout
    targets = list(rels_of(out).values())
    assert targets.count(DOIORG) == 1, targets


def test_two_unrelated_adjacent_links_are_not_one_revision(tmp_path):
    import redline                                                          # noqa: E402
    WNS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    p = etree.fromstring(
        '<w:p xmlns:w="' + WNS + '" xmlns:r="' + R + '">'
        '<w:hyperlink r:id="rIdA"><w:del w:id="9001" w:author="G" w:date="D">'
        '<w:r><w:delText>https://example.org/withdrawn-appendix</w:delText></w:r>'
        '</w:del></w:hyperlink>'
        '<w:hyperlink r:id="rIdB"><w:ins w:id="9002" w:author="G" w:date="D">'
        '<w:r><w:t>https://osf.io/abc12/</w:t></w:r></w:ins></w:hyperlink></w:p>')
    assert redline.non_minimal(p) == [], (
        "two unrelated adjacent links were paired as one non-minimal revision; "
        "`main` treats any hit as fatal, so a correct copy would be withheld")


def test_the_run_states_what_the_whole_link_strike_cost(tmp_path):
    _, stdout = build(tmp_path, reference("rIdL1", "See ", PSYCNET),
                      [("rIdL1", "hyperlink", PSYCNET, True)],
                      "https://psycnet.apa.org/doi/", "https://doi.org/")
    assert "whole link replaced" in stdout.lower(), stdout
    assert "35 of 54" in stdout, stdout
    assert "P6" not in stdout, stdout


def test_the_author_is_told_why_the_whole_address_was_struck(tmp_path):
    out, _ = build(tmp_path, reference("rIdL1", "See ", PSYCNET),
                   [("rIdL1", "hyperlink", PSYCNET, True)],
                   "https://psycnet.apa.org/doi/", "https://doi.org/")
    body = "".join(t.text or "" for t in part(out, "word/comments.xml").iter(q("t")))
    assert "WHOLE LINK REPLACED" in body, body
    assert "stored outside the text" in body, body
    assert PSYCNET in body and DOIORG in body, body
    assert "NOT APPLIED" not in body, body


def test_a_link_that_ships_no_revision_gets_no_swap_banner(tmp_path):
    out, _ = build(tmp_path, reference("rIdL1", "Email ", "author@example.ac.uk"),
                   [("rIdL1", "hyperlink", "mailto:author@example.ac.uk", True)],
                   "author@example.ac.uk", "author@example.com")
    body = "".join(t.text or "" for t in part(out, "word/comments.xml").iter(q("t")))
    assert "WHOLE LINK REPLACED" not in body, body
    assert "must not cut open" in body, body


def test_a_restyle_inside_the_anchor_is_not_silently_eaten(tmp_path):
    """A formatting restyle nested into a swap winner wrote NOTHING."""
    src = build_docx(tmp_path / "s.docx",
                     reference("rIdL1", "Pain, 118(3), 285-288. ", PROXY),
                     extra_rels=[("rIdL1", "hyperlink", PROXY, True)])
    out = str(tmp_path / "o.docx")
    fmt = ('- id: M2\n  tier: 2\n  layer: 1-apa7\n'
           '  find: "Pain, 118(3), 285-288. "\n'
           '  format: {op: italic, span: "Pain"}\n'
           '  what: "w"\n  why: "y"\n  evidence: "e"\n'
           '  verify: "v"\n  remedy: "r"\n')
    both = edits("Pain, 118(3), 285-288. " + PROXY,
                 "Pain, 118(3), 285-288. " + PLAIN, eid="M1") + fmt
    run(src, both, out)
    struck, added = revisions(out)
    assert struck == PROXY and added == PLAIN, (struck, added)
    body = "".join(t.text or "" for t in part(out, "word/comments.xml").iter(q("t")))
    assert "cannot say which of its own refusals" not in body, body
    assert "NOT to these characters" in body, body
    assert "The two revisions never meet" in body, body
    assert body.count("WHAT TO DO") >= 2, body


def test_a_second_repair_to_the_same_link_is_not_silently_dropped(tmp_path):
    """Two anchors inside one URL each validated on their own."""
    src = build_docx(tmp_path / "s.docx", reference("rIdL1", "See ", PROXY),
                     extra_rels=[("rIdL1", "hyperlink", PROXY, True)])
    out = str(tmp_path / "o.docx")
    two = (edits("http://dx.doi.org.eproxy.lib.example.ac.uk/", "https://doi.org/", eid="M1")
           + edits("10.1016/j.example.2005.10.025", "10.1016/j.example.2005.10.026", eid="M2"))
    stdout = run(src, two, out)
    body = "".join(t.text or "" for t in part(out, "word/comments.xml").iter(q("t")))
    assert "cannot say which of its own refusals" not in body, body
    # Exactly one whole-link replacement, never two competing rewrites of one node.
    assert "w:ins=1 w:del=1" in stdout, stdout
    assert "belongs to that other reviewer" in body, body
    assert "must not cut open" not in body, body
    assert body.count("WHAT TO DO") >= 2, body


def test_a_choice_group_never_ships_one_answer_as_the_whole_link(tmp_path):
    """A choice group is one deletion and N insertions; a swap writes one."""
    src = build_docx(tmp_path / "s.docx", reference("rIdL1", "See ", PSYCNET),
                     extra_rels=[("rIdL1", "hyperlink", PSYCNET, True)])
    out = str(tmp_path / "o.docx")
    grp = ""
    for eid, opt, repl in (("M1", "doi.org", DOIORG),
                           ("M2", "dx.doi.org", DOIORG.replace("doi.org", "dx.doi.org"))):
        grp += ('- id: ' + eid + '\n  tier: 2\n  layer: 1-links\n  choice: G1\n'
                '  option: "' + opt + '"\n'
                '  find: "' + PSYCNET + '"\n  replace: "' + repl + '"\n'
                '  what: "w"\n  why: "y"\n  evidence: "e"\n'
                '  verify: "v"\n  remedy: "r"\n')
    run(src, grp, out)
    added = revisions(out)[1]
    body = "".join(t.text or "" for t in part(out, "word/comments.xml").iter(q("t")))
    if added:
        assert added.count("doi.org") >= 2, (added, "one answer of a choice group shipped")
    assert "cannot say which of its own refusals" not in body, body
    # THE SENTENCE IS TRUE OF A LINK NOBODY CUT.
    assert "must not cut open" in body, body


def test_a_loser_is_never_routed_against_a_winner_that_writes_nothing(tmp_path):
    src = build_docx(tmp_path / "s.docx",
                     reference("rIdL1", "Pain, 118(3), 285-288. ", PSYCNET),
                     extra_rels=[("rIdL1", "hyperlink", PSYCNET, True)])
    out = str(tmp_path / "o.docx")
    anchor = "Pain, 118(3), 285-288. " + PSYCNET
    grp = ""
    for eid, opt, host in (("M1", "doi.org", "https://doi.org/"),
                           ("M2", "dx.doi.org", "https://dx.doi.org/")):
        grp += ('- id: ' + eid + '\n  tier: 2\n  layer: 1-links\n  choice: G1\n'
                '  option: "' + opt + '"\n'
                '  find: "' + anchor + '"\n'
                '  replace: "Pain, 118(3), 285-288. ' + host
                + '10.1037/1111-2222.90.4.543"\n'
                '  what: "w"\n  why: "y"\n  evidence: "e"\n'
                '  verify: "v"\n  remedy: "r"\n')
    grp += ('- id: M3\n  tier: 2\n  layer: 1-apa7\n'
            '  find: "Pain, 118(3), 285-288. "\n'
            '  format: {op: italic, span: "Pain"}\n'
            '  what: "w"\n  why: "y"\n  evidence: "e"\n'
            '  verify: "v"\n  remedy: "r"\n')
    stdout = run(src, grp, out)
    struck, added = revisions(out)
    assert (struck, added) == ("", ""), (struck, added)
    body = "".join(t.text or "" for t in part(out, "word/comments.xml").iter(q("t")))
    assert "reject that one" not in body, body
    assert "belongs to that other reviewer" not in body, body
    assert "could not be written either" in body, body
    assert "NOT to these characters" not in body, body
    assert "The two revisions never meet" not in body, body
    assert "cannot say which of its own refusals" not in body, body
    assert "w:ins=0 w:del=0" in stdout, stdout


def _choice_group(anchor, answers):
    grp = ""
    for eid, opt, repl in answers:
        grp += ('- id: ' + eid + '\n  tier: 2\n  layer: 1-links\n  choice: G1\n'
                '  option: "' + opt + '"\n'
                '  find: "' + anchor + '"\n  replace: "' + repl + '"\n'
                '  what: "w"\n  why: "y"\n  evidence: "e"\n'
                '  verify: "v"\n  remedy: "r"\n')
    return grp


def _run_with_summary(tmp_path, src, edits_yaml):
    d = str(tmp_path)
    ep, out = os.path.join(d, "edits.yaml"), os.path.join(d, "o.docx")
    open(ep, "w", encoding="utf-8").write(_provenance_fixture.with_provenance(edits_yaml, d))
    r = subprocess.run([sys.executable, TOOL, src, ep, out, "--summary"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout + r.stderr
    return out, r.stdout


def _comment_texts(path):
    root = part(path, "word/comments.xml")
    got = {}
    for c in root.findall(q("comment")):
        text = "\n".join(p.xpath("string()") for p in c.findall(q("p")))
        got[text.split("\n")[0]] = text
    return got


def test_a_choice_group_that_wrote_nothing_is_not_counted_as_a_tracked_change(tmp_path):
    """A `choice` alternative's key is in `alt_uids`, and the `no_revision` loops skipped those keys before
    asking whether anything had been emitted."""
    src = build_docx(tmp_path / "s.docx", reference("rIdL1", "See ", PSYCNET),
                     extra_rels=[("rIdL1", "hyperlink", PSYCNET, True)])
    out, stdout = _run_with_summary(tmp_path, src, _choice_group(PSYCNET, (
        ("M1", "doi.org", DOIORG),
        ("M2", "dx.doi.org", DOIORG.replace("doi.org", "dx.doi.org")))))
    assert revisions(out) == ("", ""), revisions(out)
    assert "w:ins=0 w:del=0" in stdout, stdout
    by_head = _comment_texts(out)
    m1 = next(v for k, v in by_head.items() if "M1" in k)
    m2 = next(v for k, v in by_head.items() if "M2" in k)
    head = next(v for k, v in by_head.items() if k.startswith("SUMMARY"))
    for eid, text in (("M1", m1), ("M2", m2)):
        assert "NOT APPLIED — this change was NOT made to the document:" in text, (eid, text)
        assert "must not cut open" in text, (eid, text)
        assert "cannot say which of its own refusals" not in text, (eid, text)
        assert "there is no tracked change to accept" in text, (eid, text)
        # THE OPTIONS ARE STILL OFFERED, and truthfully.
        assert "CHOOSE ONE" in text, (eid, text)
        assert "NONE of them is in the document as a tracked change" in text, (eid, text)
        assert "every one of them is proposed as a tracked change" not in text, (eid, text)
    assert "0 arrive as a TRACKED CHANGE" in head, head
    assert "2 state a change this tool could NOT make" in head, head
    assert "1-links: 0 tracked change(s), 2 comment(s)" in head, head
    assert "M2 — states a change that is NOT in the document" in head, head
    rec = json.load(open(out + ".delivery.json", encoding="utf-8"))["edits"]
    assert rec["M2"]["no_revision"] and "must not cut open" in rec["M2"]["no_revision"], rec


def test_a_choice_group_that_wrote_its_revisions_keeps_the_exemption(tmp_path):
    src = build_docx(tmp_path / "s.docx",
                     f'<w:p><w:r><w:t xml:space="preserve">See {PSYCNET}</w:t></w:r></w:p>')
    out, stdout = _run_with_summary(tmp_path, src, _choice_group(PSYCNET, (
        ("M1", "doi.org", DOIORG),
        ("M2", "dx.doi.org", DOIORG.replace("doi.org", "dx.doi.org")))))
    struck, added = revisions(out)
    assert struck and added.count("doi.org") >= 2, (struck, added)
    by_head = _comment_texts(out)
    head = next(v for k, v in by_head.items() if k.startswith("SUMMARY"))
    for eid in ("M1", "M2"):
        text = next(v for k, v in by_head.items() if eid in k)
        assert "NOT APPLIED" not in text, (eid, text)
        assert "every one of them is proposed as a tracked change" in text, (eid, text)
    assert "2 arrive as a TRACKED CHANGE" in head, head
    assert "1-links: 2 tracked change(s), 0 comment(s)" in head, head


def test_a_choice_block_names_the_option_that_did_not_land(tmp_path):
    """THE SIBLING SHAPE: members of one `choice` group may quote DIFFERENT spans."""
    src = build_docx(tmp_path / "s.docx", reference("rIdL1", "See ", PSYCNET),
                     extra_rels=[("rIdL1", "hyperlink", PSYCNET, True)])
    grp = _choice_group(PSYCNET, (("M1", "doi.org", DOIORG),))
    grp += _choice_group("See ", (("M2", "a prose pointer", "Available at "),))
    out, stdout = _run_with_summary(tmp_path, src, grp)
    struck, added = revisions(out)
    assert "Available at" in added and "doi.org" not in added, (struck, added)
    by_head = _comment_texts(out)
    m1 = next(v for k, v in by_head.items() if "M1" in k)
    m2 = next(v for k, v in by_head.items() if "M2" in k)
    head = next(v for k, v in by_head.items() if k.startswith("SUMMARY"))
    assert "NOT APPLIED — this change was NOT made to the document:" in m1, m1
    assert "NOT APPLIED" not in m2, m2
    for eid, text in (("M1", m1), ("M2", m2)):
        assert "every one of them is proposed as a tracked change" not in text, (eid, text)
        assert "marked NOT IN THE DOCUMENT could not be made" in text, (eid, text)
        marked = [ln for ln in text.split("\n") if "[NOT IN THE DOCUMENT]" in ln]
        assert len(marked) == 1 and "doi.org —" in marked[0], (eid, marked)
    assert "1 arrive as a TRACKED CHANGE" in head, head
    assert "M1 — states a change that is NOT in the document" in head, head


def test_an_all_true_choice_is_judged_at_each_occurrence(tmp_path):
    """One two-option `all: true` group whose text occurs once in plain prose (where it lands) and once inside a
    `w:hyperlink` (where a `choice` member is refused)."""
    body = (f'<w:p><w:r><w:t xml:space="preserve">Plain {PSYCNET}</w:t></w:r></w:p>'
            + reference("rIdL1", "See ", PSYCNET))
    src = build_docx(tmp_path / "s.docx", body,
                     extra_rels=[("rIdL1", "hyperlink", PSYCNET, True)])
    grp = _choice_group(PSYCNET, (
        ("M1", "doi.org", DOIORG),
        ("M2", "dx.doi.org", DOIORG.replace("doi.org", "dx.doi.org"))))
    grp = grp.replace("  choice: G1\n", "  choice: G1\n  all: true\n")
    out, stdout = _run_with_summary(tmp_path, src, grp)
    assert "w:ins=2 w:del=1" in stdout, stdout
    root = part(out, "word/comments.xml")
    texts = ["\n".join(p.xpath("string()") for p in c.findall(q("p")))
             for c in root.findall(q("comment"))]
    members = [t for t in texts if t.startswith("[1-links")]
    refused = [t for t in members if "NOT APPLIED" in t]
    landed = [t for t in members if "NOT APPLIED" not in t]
    assert len(refused) == 2 and len(landed) == 2, members
    for t in refused:
        assert "NONE of them is in the document as a tracked change" in t, t
        assert "every one of them is proposed as a tracked change" not in t, t
    for t in landed:
        assert "every one of them is proposed as a tracked change" in t, t
    head = next(t for t in texts if t.startswith("SUMMARY"))
    assert "(2 tracked change(s) in all, counting every occurrence)" in head, head
    assert "1-links: 2 tracked change(s), 2 comment(s)" in head, head
    assert "2 comment(s) in this copy carry a NOT APPLIED banner" in stdout, stdout


def test_a_link_carrying_a_screen_tip_is_refused(tmp_path):
    body = ('<w:p><w:r><w:t xml:space="preserve">See </w:t></w:r>'
            '<w:hyperlink r:id="rIdL1" w:tooltip="' + PSYCNET + '" xmlns:r="' + R + '">'
            '<w:r><w:rPr><w:rStyle w:val="Hyperlink"/></w:rPr>'
            '<w:t xml:space="preserve">' + PSYCNET + '</w:t></w:r></w:hyperlink></w:p>')
    out, stdout = build(tmp_path, body, [("rIdL1", "hyperlink", PSYCNET, True)],
                        "https://psycnet.apa.org/doi/", "https://doi.org/")
    assert revisions(out) == ("", ""), revisions(out)
    assert "1 frozen" in stdout, stdout
    assert list(rels_of(out)) == ["rIdL1"]


def _swap_refused(out, stdout):
    assert revisions(out) == ("", ""), revisions(out)
    assert list(rels_of(out)) == ["rIdL1"], rels_of(out)
    assert "1 frozen" in stdout, stdout


def test_a_link_split_across_two_runs_is_refused(tmp_path):
    body = ('<w:p><w:r><w:t xml:space="preserve">See </w:t></w:r>'
            f'<w:hyperlink r:id="rIdL1" xmlns:r="{R}">'
            '<w:r><w:t xml:space="preserve">https://psycnet.apa.org/doi/</w:t></w:r>'
            '<w:r><w:t xml:space="preserve">10.1037/1111-2222.90.4.543</w:t></w:r>'
            '</w:hyperlink></w:p>')
    out, stdout = build(tmp_path, body, [("rIdL1", "hyperlink", PSYCNET, True)],
                        "https://psycnet.apa.org/doi/", "https://doi.org/")
    _swap_refused(out, stdout)


def test_a_run_holding_two_text_nodes_is_refused(tmp_path):
    body = ('<w:p><w:r><w:t xml:space="preserve">See </w:t></w:r>'
            f'<w:hyperlink r:id="rIdL1" xmlns:r="{R}"><w:r>'
            '<w:t xml:space="preserve">https://psycnet.apa.org/doi/</w:t>'
            '<w:t xml:space="preserve">10.1037/1111-2222.90.4.543</w:t>'
            '</w:r></w:hyperlink></w:p>')
    out, stdout = build(tmp_path, body, [("rIdL1", "hyperlink", PSYCNET, True)],
                        "https://psycnet.apa.org/doi/", "https://doi.org/")
    _swap_refused(out, stdout)


def _field_para(anchor_text):
    return ('<w:p>'
            '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
            '<w:r><w:instrText xml:space="preserve"> ADDIN ZOTERO_BIBL </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
            f'<w:r><w:t xml:space="preserve">{anchor_text}</w:t></w:r>'
            + link("rIdL1", PSYCNET)
            + '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')


def test_a_whole_entry_anchor_inside_a_field_result_is_refused(tmp_path):
    out, stdout = build(tmp_path, _field_para("Pain, 118(3), 285-288. "),
                        [("rIdL1", "hyperlink", PSYCNET, True)],
                        "Pain, 118(3), 285-288. " + PSYCNET,
                        "Pain, 118(3), 285-288. " + DOIORG)
    _swap_refused(out, stdout)


def test_a_link_anchored_alone_inside_a_field_result_is_refused(tmp_path):
    """THE SAME FIELD, ANCHORED ON THE URL ALONE — which is how most link findings quote."""
    out, stdout = build(tmp_path, _field_para("Pain, 118(3), 285-288. "),
                        [("rIdL1", "hyperlink", PSYCNET, True)],
                        "https://psycnet.apa.org/doi/", "https://doi.org/")
    _swap_refused(out, stdout)


def test_a_link_in_a_footnote_moves_its_address_in_the_footnotes_part(tmp_path):
    fn = ('<w:footnote w:id="2"><w:p><w:r><w:footnoteRef/></w:r>'
          '<w:r><w:t xml:space="preserve"> See </w:t></w:r>'
          + link("rIdF1", PSYCNET) + '</w:p></w:footnote>')
    src = build_docx(tmp_path / "s.docx", '<w:p><w:r><w:t>Body text.</w:t></w:r></w:p>',
                     footnotes_xml=fn)
    tmp = str(tmp_path / "s2.docx")
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w") as zo:
        for item in zin.infolist():
            zo.writestr(item, zin.read(item.filename))
        zo.writestr("word/_rels/footnotes.xml.rels",
                    f'<?xml version="1.0"?><Relationships xmlns="{PR}">'
                    f'<Relationship Id="rIdF1" Type="{RT}/hyperlink" Target="{PSYCNET}"'
                    ' TargetMode="External"/></Relationships>')
    out = str(tmp_path / "o.docx")
    stdout = run(tmp, edits("https://psycnet.apa.org/doi/", "https://doi.org/"), out)
    assert "w:ins=1 w:del=1" in stdout, stdout
    fr = etree.fromstring(zipfile.ZipFile(out).read("word/_rels/footnotes.xml.rels"))
    targets = {e.get("Id"): e.get("Target") for e in fr}
    assert targets.get("rIdF1") == PSYCNET, targets
    notes = part(out, "word/footnotes.xml")
    live = [(h.get(f"{{{R}}}id"),
             "".join(t.text or "" for t in h.iter(q("t"))
                     if not any(a.tag == q("del") for a in t.iterancestors())))
            for h in notes.iter(q("hyperlink"))]
    shown = [(rid, t) for rid, t in live if t]
    assert len(shown) == 1 and shown[0][1] == DOIORG, live
    assert targets.get(shown[0][0]) == DOIORG, (shown, targets)


def test_a_link_that_shows_one_address_and_opens_another_is_refused(tmp_path):
    target = "https://psycnet.apa.org/record/2006-00000-004"
    out, stdout = build(tmp_path, reference("rIdL1", "See ", PSYCNET),
                        [("rIdL1", "hyperlink", target, True)],
                        "https://psycnet.apa.org/doi/", "https://doi.org/")
    _swap_refused(out, stdout)
    assert rels_of(out) == {"rIdL1": target}, rels_of(out)


def test_a_link_to_a_bookmark_in_the_document_is_refused(tmp_path):
    """Nothing can be read, so nothing is swapped."""
    body = ('<w:p><w:r><w:t xml:space="preserve">See </w:t></w:r>'
            '<w:hyperlink w:anchor="_Ref1"><w:r>'
            f'<w:t xml:space="preserve">{PSYCNET}</w:t></w:r></w:hyperlink></w:p>')
    out, stdout = build(tmp_path, body, [("rIdL1", "hyperlink", PSYCNET, True)],
                        "https://psycnet.apa.org/doi/", "https://doi.org/")
    _swap_refused(out, stdout)


def test_a_link_inside_a_content_control_is_refused(tmp_path):
    """Swapping would rebuild a content control as a hyperlink and drop its properties."""
    body = ('<w:p><w:r><w:t xml:space="preserve">See </w:t></w:r>'
            '<w:sdt><w:sdtPr><w:alias w:val="Reference"/></w:sdtPr><w:sdtContent>'
            + link("rIdL1", PSYCNET) + '</w:sdtContent></w:sdt></w:p>')
    out, stdout = build(tmp_path, body, [("rIdL1", "hyperlink", PSYCNET, True)],
                        "https://psycnet.apa.org/doi/", "https://doi.org/")
    _swap_refused(out, stdout)


def test_a_simple_field_carrying_a_stray_relationship_id_is_not_rebuilt_as_a_link(tmp_path):
    """Only a `w:hyperlink` may be replaced by one."""
    body = ('<w:p><w:r><w:t xml:space="preserve">See </w:t></w:r>'
            f'<w:fldSimple w:instr=" HYPERLINK &quot;{PSYCNET}&quot; " r:id="rIdL1"'
            f' xmlns:r="{R}"><w:r><w:t xml:space="preserve">{PSYCNET}</w:t></w:r>'
            '</w:fldSimple></w:p>')
    out, stdout = build(tmp_path, body, [("rIdL1", "hyperlink", PSYCNET, True)],
                        "https://psycnet.apa.org/doi/", "https://doi.org/")
    _swap_refused(out, stdout)
    d = part(out, "word/document.xml")
    assert len(d.findall(".//" + q("fldSimple"))) == 1, "the field must survive untouched"
    assert not d.findall(".//" + q("hyperlink")), "a field was turned into a hyperlink"


def test_a_link_with_no_relationship_id_does_not_crash_on_an_unnamed_relationship(tmp_path):
    """A `w:hyperlink` with no `r:id` reads as `links.target(None)`, which a relationship entry with no `Id`
    answers."""
    body = ('<w:p><w:r><w:t xml:space="preserve">See </w:t></w:r>'
            '<w:hyperlink w:anchor="_Ref1"><w:r>'
            f'<w:t xml:space="preserve">{PSYCNET}</w:t></w:r></w:hyperlink></w:p>')
    src = build_docx(tmp_path / "s.docx", body)
    tmp = str(tmp_path / "s2.docx")
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w") as zo:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/_rels/document.xml.rels":
                data = data.replace(
                    b"</Relationships>",
                    (f'<Relationship Type="{RT}/hyperlink" Target="{PSYCNET}"'
                     ' TargetMode="External"/></Relationships>').encode())
            zo.writestr(item, data)
    out = str(tmp_path / "o.docx")
    r = subprocess.run([sys.executable, TOOL, tmp, _edits_file(tmp_path), out],
                       capture_output=True, text=True, encoding="utf-8")
    assert "Traceback" not in r.stderr, r.stderr[-1500:]
    assert os.path.exists(out), (r.returncode, r.stdout[-800:], r.stderr[-800:])
    assert revisions(out) == ("", ""), revisions(out)
    assert "1 frozen" in r.stdout, r.stdout


def _edits_file(tmp_path):
    p = tmp_path / "edits.yaml"
    p.write_text(_provenance_fixture.with_provenance(
        edits("https://psycnet.apa.org/doi/", "https://doi.org/"), str(tmp_path)),
        encoding="utf-8")
    return str(p)
