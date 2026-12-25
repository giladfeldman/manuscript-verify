"""Tests for Stage 5 — link resolution."""
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import links as L

from test_redline import build_docx, q, W


def para(*runs):
    return "<w:p>" + "".join(f"<w:r><w:t>{t}</w:t></w:r>" for t in runs) + "</w:p>"


def ok(url, final=None):
    return L.Resolution(200, final or url, None)


def find(paras, resolved=None, rels=None):
    F = L.Findings()
    got = L.extract(paras, rels or {})
    L.check_links(got, F, resolved if resolved is not None else {}, paras)
    return F, got


# ------------------------------------------------------------------------- extraction
def test_a_bare_url_in_the_text_is_found():
    _, got = find(["Data are at https://osf.io/abc12/ for anyone to reuse."])
    assert [x.url for x in got] == ["https://osf.io/abc12/"]


def test_a_trailing_sentence_period_is_not_part_of_the_url():
    _, got = find(["Materials: https://osf.io/abc12."])
    assert [x.url for x in got] == ["https://osf.io/abc12"]


def test_a_url_wrapped_in_parentheses_stops_at_the_bracket():
    _, got = find(["(see https://osf.io/abc12/) for the data"])
    assert [x.url for x in got] == ["https://osf.io/abc12/"]


def test_a_doi_written_bare_is_found_and_given_a_resolver():
    """Reference lists print `10.1037/1111-2222.90.4.543`, not a URL."""
    _, got = find(["Doe, M. (2006). Journal of Things, 90, 543. 10.1037/1111-2222.90.4.543"])
    assert [x.url for x in got] == ["https://doi.org/10.1037/1111-2222.90.4.543"]
    assert got[0].kind == "doi"


def test_a_url_that_exists_only_as_a_hyperlink_target_is_found(tmp_path):
    """THE COVERAGE HOLE THIS CHECK EXISTS FOR."""
    body = ('<w:p><w:r><w:t>The data are available </w:t></w:r>'
            '<w:hyperlink r:id="rIdL1" xmlns:r="http://schemas.openxmlformats.org/'
            'officeDocument/2006/relationships"><w:r><w:t>here</w:t></w:r>'
            '</w:hyperlink></w:p>')
    doc = build_docx(tmp_path / "d.docx", body,
                     extra_rels=[('rIdL1', "hyperlink", "https://osf.io/zzz99/", True)])
    got = L.extract_from_docx(doc)
    assert [x.url for x in got] == ["https://osf.io/zzz99/"]
    assert got[0].source == "hyperlink relationship"


def test_the_same_url_twice_is_one_link_with_both_locations():
    _, got = find(["See https://osf.io/abc12/.", "Again: https://osf.io/abc12/."])
    assert len(got) == 1
    assert got[0].paras == [0, 1]


# ------------------------------------------------------------------------ verdicts
def test_an_unfetched_link_is_a_LIMIT_not_a_finding_and_never_silence():
    F, _ = find(["Data: https://osf.io/abc12/"], resolved={})
    assert F.rows == [], "an unfetched link is not a defect; nothing was established"
    assert any("UNVERIFIED" in n for n in F.notes), F.notes
    assert any("1" in n for n in F.notes)
    assert F.checked["LINK-RESOLVE-01"] == 1, dict(F.checked)


def test_a_resolving_link_produces_no_finding():
    F, _ = find(["Data: https://osf.io/abc12/"],
                resolved={"https://osf.io/abc12/": ok("https://osf.io/abc12/")})
    assert F.rows == []
    assert F.notes == []
    assert F.checked["LINK-RESOLVE-01"] == 1


def test_a_404_is_a_must_finding():
    F, _ = find(["Data: https://osf.io/gone99/"],
                resolved={"https://osf.io/gone99/": L.Resolution(404, None, None)})
    assert len(F.rows) == 1
    assert F.rows[0]["severity"] == "must"
    assert F.rows[0]["check"] == "LINK-RESOLVE-01"


def test_a_403_is_not_reported_as_a_broken_link():
    F, _ = find(["DOI: https://doi.org/10.1126/science.0000000"],
                resolved={"https://doi.org/10.1126/science.0000000":
                          L.Resolution(403, None, None)})
    assert len(F.rows) == 1
    assert F.rows[0]["severity"] == "flag"
    assert "refused" in F.rows[0]["what"]


def test_a_doi_that_redirects_has_resolved():
    F, _ = find(["DOI: https://doi.org/10.1126/science.0000000"],
                resolved={"https://doi.org/10.1126/science.0000000":
                          L.Resolution(302, "https://www.science.org/doi/10.1126/science.0000000", None)})
    assert F.rows == []


def test_a_doi_unknown_to_the_resolver_is_still_a_must():
    F, _ = find(["DOI: https://doi.org/10.9999/nope"],
                resolved={"https://doi.org/10.9999/nope": L.Resolution(404, None, None)})
    assert len(F.rows) == 1 and F.rows[0]["severity"] == "must"


def test_a_failure_seen_once_is_not_a_permanent_dead_link():
    """ONE REQUEST DECIDED A MUST."""
    F, _ = find(["DOI: https://doi.org/10.9999/nope"],
                resolved={"https://doi.org/10.9999/nope":
                          L.Resolution(404, None, None, confirmed=False)})
    assert len(F.rows) == 1
    assert F.rows[0]["severity"] == "flag", F.rows[0]["severity"]
    assert "twice" in F.rows[0]["evidence"], F.rows[0]["evidence"]


def test_an_in_press_reference_whose_doi_is_not_registered_yet_is_not_convicted():
    F, _ = find(["Doe, S. (in press). Soil quality. JPSP. "
                 "https://doi.org/10.9999/inpress"],
                resolved={"https://doi.org/10.9999/inpress":
                          L.Resolution(404, None, None)})
    assert len(F.rows) == 1
    assert F.rows[0]["severity"] == "flag", F.rows[0]["severity"]
    assert "in press" in F.rows[0]["evidence"], F.rows[0]["evidence"]


def test_a_soft_failure_behind_http_200_does_not_pass():
    """THE VERDICT WAS THE STATUS CODE AND NOTHING ELSE."""
    F, _ = find(["Data: https://osf.io/gone99/"],
                resolved={"https://osf.io/gone99/": L.Resolution(
                    200, "https://osf.io/gone99/", None, True,
                    "<title>Page not found | OSF</title> this project has been "
                    "withdrawn by its authors")})
    assert len(F.rows) == 1, [r["what"] for r in F.rows]
    assert F.rows[0]["check"] == "LINK-RESOLVE-01"
    assert F.rows[0]["severity"] == "flag"
    assert "withdrawn" in F.rows[0]["evidence"].lower(), F.rows[0]["evidence"]


def test_an_ordinary_page_mentioning_the_words_not_found_in_prose_is_not_flagged():
    F, _ = find(["Data: https://osf.io/abc12/"],
                resolved={"https://osf.io/abc12/": L.Resolution(
                    200, "https://osf.io/abc12/", None, True,
                    "<title>Soil quality study</title> Some effects were not found "
                    "in the replication.")})
    assert F.rows == [], [r["evidence"] for r in F.rows]


def test_the_fetcher_asks_twice_before_it_convicts(monkeypatch):
    seen = []

    def flaky(url, method="GET"):
        seen.append(url)
        return (L.Resolution(404, None, None) if len(seen) == 1
                else L.Resolution(200, url, None, True, ""))

    got = L.resolve_all(["https://osf.io/abc12/"], probe=flaky)
    assert got["https://osf.io/abc12/"].status == 200, "the second answer was ignored"
    assert len(seen) == 2

    dead = L.resolve_all(["https://osf.io/gone99/"],
                         probe=lambda url, method="GET": L.Resolution(404, None, None))
    assert dead["https://osf.io/gone99/"].status == 404
    assert dead["https://osf.io/gone99/"].confirmed is True


def test_a_network_error_is_reported_as_unreachable_not_as_broken():
    F, _ = find(["Data: https://osf.io/abc12/"],
                resolved={"https://osf.io/abc12/": L.Resolution(None, None, "timed out")})
    assert len(F.rows) == 1
    assert F.rows[0]["severity"] == "flag"
    assert "could not be reached" in F.rows[0]["what"]


def test_an_osf_anonymised_view_only_link_is_a_must_finding():
    """A `?view_only=` link is a peer-review artifact."""
    F, _ = find(["Data: https://osf.io/abc12/?view_only=deadbeef"],
                resolved={"https://osf.io/abc12/?view_only=deadbeef":
                          ok("https://osf.io/abc12/?view_only=deadbeef")})
    assert [r["check"] for r in F.rows] == ["LINK-VIEWONLY-01"]
    assert F.rows[0]["severity"] == "must"


def test_a_redirect_to_another_host_is_recorded_as_evidence():
    F, _ = find(["DOI: https://doi.org/10.1037/1111-2222.90.4.543"],
                resolved={"https://doi.org/10.1037/1111-2222.90.4.543":
                          ok(None, "https://psycnet.apa.org/doiLanding?doi=10.1037%2Fx")})
    assert F.rows == []
    assert "psycnet.apa.org" in F.resolved_note


def test_an_institutional_proxy_link_is_a_must_with_the_plain_doi_as_the_fix():
    u = "http://dx.doi.org.eproxy.lib.example.ac.uk/10.1016/j.example.2005.10.025"
    F, _ = find([f"Reference. {u}"], resolved={u: ok(u)})
    assert [r["check"] for r in F.rows] == ["LINK-PROXY-01"]
    assert F.rows[0]["severity"] == "must"
    assert F.rows[0]["replace"] == "https://doi.org/10.1016/j.example.2005.10.025"


def test_a_proxied_link_does_not_also_raise_the_http_finding():
    u = "http://dx.doi.org.eproxy.lib.example.ac.uk/10.1016/j.example.2005.10.025"
    F, _ = find([f"Reference. {u}"], resolved={u: ok(u)})
    assert len({(r["find"], r.get("replace")) for r in F.rows}) == len(F.rows)
    assert "LINK-HTTPS-01" not in {r["check"] for r in F.rows}


def test_http_is_flagged_but_not_as_must():
    F, _ = find(["Data: http://osf.io/abc12/"],
                resolved={"http://osf.io/abc12/": ok("http://osf.io/abc12/")})
    assert [r["check"] for r in F.rows] == ["LINK-HTTPS-01"]
    assert F.rows[0]["severity"] == "should"


def test_a_document_with_no_links_at_all_says_so():
    F, got = find(["There is nothing here but prose."])
    assert got == []
    assert any("no link of any kind" in n for n in F.notes), F.notes


# ------------------------------------------------------- reviewer findings, Fable 5
def test_a_balanced_closing_paren_is_part_of_the_url():
    """`.../Statistics_(disambiguation)` was stripped to `...(disambiguation`, fetched, 404, and reported MUST
    "does not resolve" against a working URL."""
    u = "https://en.wikipedia.org/wiki/Statistics_(disambiguation)"
    assert L.tidy(u) == u
    _, got = find([f"See {u} for more."])
    assert [x.url for x in got] == [u]


def test_a_sentence_paren_after_a_url_is_still_stripped():
    _, got = find(["(see https://osf.io/abc12/) for the data"])
    assert [x.url for x in got] == ["https://osf.io/abc12/"]


def test_a_legacy_sici_doi_survives_extraction():
    sici = "10.1002/(SICI)1097-4679(199601)52:1<45::AID-JCLP2270520107>3.0.CO;2-#"
    _, got = find([f"Reference list entry. https://doi.org/{sici}"])
    assert [x.url for x in got] == [f"https://doi.org/{sici}"]


def test_an_unanchorable_finding_reaches_the_author_as_a_relocated_comment(tmp_path):
    F = L.Findings()
    F.add("LINK-RESOLVE-01", "must", 0, "https://osf.io/gone/", "w", "w", "e", "v")
    edits, unanchored = L.build_edits(F.rows, ["no url in this paragraph"])
    assert unanchored == 0, "the finding was dropped rather than re-anchored"
    assert len(edits) == 1, edits
    e = edits[0]
    assert e["find"] == "no url in this paragraph", e
    assert e.get("replace") is None, "a relocated finding must not carry a correction"
    assert "RELOCATED" in e["what"] and "osf.io/gone" in e["what"], e["what"]


def test_a_relocated_finding_still_refuses_a_second_identical_one():
    F = L.Findings()
    F.add("LINK-RESOLVE-01", "must", 0, "https://osf.io/gone/", "w", "w", "e", "v")
    F.add("LINK-RESOLVE-01", "must", 0, "https://osf.io/gone/", "w", "w", "e", "v")
    edits, unanchored = L.build_edits(F.rows, ["no url in this paragraph"])
    assert len(edits) == 1 and unanchored == 1, (edits, unanchored)


def test_a_cache_entry_from_before_the_retry_existed_is_not_treated_as_confirmed():
    """A CACHED VERDICT MUST NOT INHERIT A RETRY THAT NEVER HAPPENED."""
    old = L.from_cache([404, None, None])
    assert old.confirmed is not True, (
        "a three-element cache entry claims the retry that the field records")
    assert old.confirmed is not False, (
        "a retry that never ran must not be recorded as one that ran and disagreed")
    new = L.from_cache([404, None, None, True, ""])
    assert new.confirmed is True
    assert L.from_cache([404, None, None, False, ""]).confirmed is False


# ------------------------------------------------- reviewer findings, round five
def test_a_soft_404_survives_a_cache_round_trip():
    """A CACHE MAY NOT SWITCH A CHECK OFF."""
    url = "https://osf.io/abc12/"
    paras = [f"All materials are at {url} for anyone to reuse."]
    live = L.Resolution(200, url, None, True,
                        "<html><h1>Project not found</h1></html>")

    F1 = L.Findings()
    L.check_links(L.extract(paras, {}), F1, {url: live}, paras)
    assert [r["check"] for r in F1.rows] == ["LINK-RESOLVE-01"], F1.rows

    reloaded = L.from_cache(L.to_cache(live))
    F2 = L.Findings()
    L.check_links(L.extract(paras, {}), F2, {url: reloaded}, paras)
    assert [r["check"] for r in F2.rows] == ["LINK-RESOLVE-01"], (
        "the soft-404 finding disappeared on the run that reused --cache; "
        f"the reloaded body is {reloaded.body!r}")


def test_a_cached_verdict_never_claims_a_retry_that_did_not_happen():
    """THE EVIDENCE MUST DESCRIBE WHAT ACTUALLY HAPPENED."""
    url = "https://doi.org/10.1234/abcd"
    paras = [f"Data are at {url}."]
    legacy = L.from_cache([404, None, None])
    assert legacy.confirmed is None, (
        "a pre-retry cache entry must record that the retry is UNKNOWN, not that it failed")

    F = L.Findings()
    L.check_links(L.extract(paras, {}), F, {url: legacy}, paras)
    ev = " ".join(r["evidence"] for r in F.rows)
    assert "answered differently" not in ev, (
        "the evidence describes a second request that was never made: " + ev)
    assert "cache" in ev.lower(), (
        "the reader is not told where this unconfirmed verdict came from: " + ev)
    assert all(r["severity"] != "must" for r in F.rows), F.rows


def test_a_malformed_cache_entry_is_refused_rather_than_padded():
    """A two-field entry was padded into `Resolution(status, final, error=False, confirmed="")` — a verdict
    manufactured out of a corrupt file."""
    for bad in ([404, None], [], [200]):
        try:
            L.from_cache(bad)
        except (SystemExit, ValueError):
            continue
        raise AssertionError(f"from_cache({bad!r}) invented a verdict instead of refusing")


DEAD = "[Errno 11001] getaddrinfo failed"


def test_a_checker_with_no_network_writes_one_note_and_no_finding():
    """Not twenty-eight comments in somebody's manuscript."""
    paras = ["Data at https://osf.io/abc12/ and code at https://github.com/x/y for reuse.",
             "The preregistration is https://doi.org/10.17605/OSF.IO/ZZZZZ as well."]
    F, got = find(paras, resolved={x.url: L.Resolution(None, None, DEAD) for x in
                                   L.extract(paras, {})})
    assert len(got) >= 3, got
    hits = [f for f in F.rows if f["check"] == "LINK-RESOLVE-01"]
    assert hits == [], f"the checker's own network failure reached the author: {hits}"
    said = " ".join(F.notes)
    assert "DEGRADED" in said and "ESTABLISHED NOTHING" in said, F.notes
    assert DEAD in said, f"the note does not say what actually failed: {F.notes}"


def test_one_unreachable_link_among_working_ones_is_still_the_authors_to_check():
    paras = ["Data at https://osf.io/abc12/ and code at https://github.com/x/y for reuse."]
    urls = [x.url for x in L.extract(paras, {})]
    res = {urls[0]: ok(urls[0]), urls[1]: L.Resolution(None, None, DEAD)}
    F, _ = find(paras, resolved=res)
    hits = [f for f in F.rows if f["check"] == "LINK-RESOLVE-01"]
    assert len(hits) == 1, f"expected the one unreachable link to be raised: {hits}"
    assert "could not be reached" in hits[0]["what"], hits
    assert not any("DEGRADED" in x for x in F.notes), F.notes


def test_an_unfetched_link_does_not_make_the_network_look_dead():
    paras = ["Data at https://osf.io/abc12/ and code at https://github.com/x/y for reuse."]
    urls = [x.url for x in L.extract(paras, {})]
    F, _ = find(paras, resolved={urls[1]: L.Resolution(404, None, None)})
    assert not any("DEGRADED" in x for x in F.notes), F.notes
    assert [f["check"] for f in F.rows].count("LINK-RESOLVE-01") == 1
    assert any("UNVERIFIED" in x for x in F.notes), F.notes


def test_a_host_that_answered_once_in_this_run_cannot_also_not_exist():
    """THE MAIN MANUSCRIPT'S CASE, and no count could have caught it."""
    paras = ["See https://doi.org/10.1111/aaa and https://doi.org/10.1111/bbb and "
             "https://doi.org/10.1111/ccc for the three studies."]
    urls = [x.url for x in L.extract(paras, {})]
    assert len(urls) == 3, urls
    res = {urls[0]: ok(urls[0]),
           urls[1]: L.Resolution(None, None, DEAD),
           urls[2]: L.Resolution(None, None, DEAD)}
    F, _ = find(paras, resolved=res)
    hits = [f for f in F.rows if f["check"] == "LINK-RESOLVE-01"]
    assert hits == [], f"a host that answered in this same run was reported dead: {hits}"
    said = " ".join(F.notes)
    assert "ANSWERED other requests in this same run" in said, F.notes
    assert "doi.org" in said, F.notes


def test_a_host_that_never_answered_is_still_the_authors_to_check():
    paras = ["Data at https://osf.io/abc12/ and https://osf.io/def34/ and the code at "
             "https://gone.example/x/y for reuse."]
    urls = [x.url for x in L.extract(paras, {})]
    res = {u: (ok(u) if "osf.io" in u else L.Resolution(None, None, DEAD)) for u in urls}
    F, _ = find(paras, resolved=res)
    hits = [f for f in F.rows if f["check"] == "LINK-RESOLVE-01"]
    assert len(hits) == 1, f"expected the never-answering host to be raised: {hits}"
    assert "gone.example" in hits[0]["text"], hits
