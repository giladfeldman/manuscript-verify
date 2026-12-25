import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import links as L                                                     # noqa: E402

DNS = "[Errno 11001] getaddrinfo failed"
REFUSED = "[WinError 10061] No connection could be made because the target machine " \
          "actively refused it"
TIMEOUT = "The read operation timed out"


def findings(spec):
    all_links, resolved = [], {}
    for i, (url, err) in enumerate(spec):
        all_links.append(L.Link(url, "url", "body", i + 1))
        resolved[url] = L.Resolution(status=None if err else 200, final=url, error=err)
    F = L.Findings()
    L.check_links(all_links, F, resolved, paras=["t"] * (len(spec) + 2))
    return [r for r in F.rows if r["check"] == "LINK-RESOLVE-01"]


# ------------------------------------------------------------------ G

def test_two_dead_hosts_are_the_authors_defect_not_the_checkers_network():
    """`all_failed` needed only *more than one* host, so a reference list whose two unique domains have both
    lapsed satisfied it exactly."""
    got = findings([("https://dead-one.invalid/a", DNS),
                    ("https://dead-two.invalid/b", DNS)])
    assert len(got) == 2, (
        "two genuinely dead hosts were suppressed as this machine's network, so the "
        f"author is never told about either: {got}")


def test_a_run_where_nothing_at_all_resolved_is_still_one_note():
    """That must stay ONE note."""
    assert findings([(f"https://a{i}.example/x", DNS) for i in range(6)]) == []


def test_a_dead_host_in_a_run_where_others_answered_still_reaches_the_author():
    """THE OTHER CONTROL."""
    assert len(findings([("https://live.example/ok", None),
                         ("https://dead.invalid/x", DNS)])) == 1


def test_everything_failing_for_a_reason_that_is_not_dns_is_not_a_broken_resolver():
    """A machine with no DNS fails to RESOLVE names."""
    got = findings([("https://a.example/x", REFUSED),
                    ("https://b.example/x", REFUSED),
                    ("https://c.example/x", REFUSED)])
    assert len(got) == 3, f"three refused connections read as a broken resolver: {got}"


# ------------------------------------------------------------------ H

def test_a_live_port_does_not_vouch_for_a_refused_one_on_the_same_host():
    """Sol #5."""
    got = findings([("https://example.com/", None),
                    ("https://example.com:65535/data", REFUSED)])
    assert len(got) == 1, (
        "a live :443 vouched for a refused :65535 on the same hostname, so a genuinely "
        f"unreachable endpoint in the manuscript was suppressed: {got}")


def test_a_live_host_still_vouches_for_a_name_resolution_failure_on_itself():
    assert findings([("https://doi.org/10.1/a", None),
                     ("https://doi.org/10.2/b", DNS)]) == []


def test_a_reset_on_an_endpoint_that_answered_is_still_the_checkers():
    assert findings([("https://psycnet.apa.org/a", None),
                     ("https://psycnet.apa.org/b", "ConnectionResetError: [WinError 10054]"),
                     ("https://slow.example/fast", None),
                     ("https://slow.example/huge", TIMEOUT)]) == []
