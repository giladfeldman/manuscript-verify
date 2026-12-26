"""What the link check may open and what it may print: a manuscript is written by somebody else."""
import http.server
import json
import os
import socket
import subprocess
import sys
import threading

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import links as L                                                # noqa: E402

from test_redline import build_docx                              # noqa: E402

#: Made up here, and put together at run time, so that a scan for keys finds none in this file.
TOKEN = "".join(("3f9c", "1d7e", "5b2a", "48f0"))
LOGIN = f"me{chr(58)}{TOKEN}"


@pytest.fixture
def server(monkeypatch):
    """A web server on this computer, as a manuscript must never reach it."""
    for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(k, raising=False)
    asked = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            if self.path == "/away":
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/secret")
            else:
                self.send_response(200)
            self.end_headers()
        do_HEAD = do_GET

        def log_message(self, *a):
            pass
    s = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_port, asked
    s.shutdown()
    s.server_close()


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]", "0.0.0.0", "2130706433"])
def test_this_computer_is_never_asked(server, host):
    port, asked = server
    r = L.resolve_all([f"http://{host}:{port}/x"], timeout=5)[f"http://{host}:{port}/x"]
    assert not asked and r.status is None and ("not opened" in r.error or host.isdigit())   # Windows does not even look up a bare number


@pytest.mark.parametrize("ip", ["10.0.0.5", "192.168.1.1", "172.16.0.9", "169.254.169.254", "100.64.0.1", "::ffff:127.0.0.1", "fd00::1", "fe80::1"])
def test_a_name_that_leads_into_a_private_network_is_not_opened(monkeypatch, ip):
    monkeypatch.setattr(L.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.215.14", 80)), (0, 0, 0, "", (ip, 80))])
    monkeypatch.setattr(L.socket, "create_connection", lambda *a, **k: pytest.fail("connected"))
    with pytest.raises(OSError, match="private network"):
        L._connect(("rebind.example", 80), 2)


def test_the_address_that_was_checked_is_the_one_connected_to(monkeypatch):
    seen = []
    monkeypatch.setattr(L.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.215.14", 443))])
    monkeypatch.setattr(L.socket, "create_connection", lambda a, *k: seen.append(a))
    L._connect(("example.org", 443), 2)
    assert seen == [("93.184.215.14", 443)]


def test_a_redirect_to_this_computer_is_not_followed(server, monkeypatch):
    port, asked = server
    real = L.public_ips   # `public.example` stands for a public site that sends its visitor here
    monkeypatch.setattr(L, "public_ips", lambda host, p: ["127.0.0.1"] if host == "public.example" else real(host, p))
    r = L.resolve_all([f"http://public.example:{port}/away"], timeout=5)
    assert set(asked) == {"/away"} and "not opened" in list(r.values())[0].error


def test_behind_a_proxy_a_local_address_is_still_not_asked_for(server, monkeypatch):
    port, asked = server
    monkeypatch.setenv("http_proxy", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("no_proxy", "")
    monkeypatch.setattr(L, "local_name", lambda u: "intranet" in u)
    r = L.resolve_all(["http://intranet/x"], timeout=5)["http://intranet/x"]
    assert not asked and "not opened" in r.error


@pytest.mark.parametrize("url,sev", [("http://localhost:8787/", "must"), ("http://192.168.0.4/data", "must"), ("https://data.uni.example/x", "flag")])
def test_an_address_nobody_else_can_open_is_a_finding(url, sev):
    F = L.Findings()
    L.check_links(L.extract([f"Data: {url}"]), F, {url: L.Resolution(None, None, "not opened: h is on this computer or a private network", True, "")})
    assert [(r["check"], r["severity"]) for r in F.rows if "public internet" in r["what"]] == [("LINK-RESOLVE-01", sev)]


# ------------------------------------------------------------------ what is printed
@pytest.mark.parametrize("url", [f"https://osf.io/abc12/?view_only={TOKEN}", f"https://osf.io/abc12/?view%5Fonly={TOKEN}", f"https://osf.io/abc12/?a=1&view_only%3D{TOKEN}",
                                 f"https://{LOGIN}@example.org/x", f"https://example.org/x?access_token={TOKEN}&y=1", f"https://s3.example.org/f?X-Amz-Signature={TOKEN}",
                                 f"https://x.blob.example.org/f?sv=1&sig={TOKEN}", f"https://example.org/x#token={TOKEN}"])
def test_a_key_in_an_address_is_not_repeated(url):
    assert TOKEN not in L.shown(url) and "***" in L.shown(url)


def test_an_ordinary_address_is_printed_whole():
    for u in ("https://osf.io/abc12/", "https://example.org/a?page=2&keyword=token#top", "https://doi.org/10.1037/0033-2909.112.1.155"):
        assert L.shown(u) == u


@pytest.mark.parametrize("url", [f"https://osf.io/abc12/?view_only={TOKEN}", f"https://osf.io/abc12/?view%5Fonly={TOKEN}", f"https://osf.io/abc12/?VIEW_ONLY={TOKEN}"])
def test_every_spelling_of_a_view_only_link_is_found_and_hidden(tmp_path, url):
    doc = build_docx(tmp_path / "d.docx", f"<w:p><w:r><w:t>Data: {url}</w:t></w:r></w:p>")
    out = tmp_path / "o.json"
    r = subprocess.run([sys.executable, L.__file__, "--doc", str(doc), "--json", str(out)], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    d = json.loads(out.read_text(encoding="utf-8"))
    assert r.returncode == 0 and [f["check"] for f in d["findings"]] == ["LINK-VIEWONLY-01"]
    assert TOKEN not in d["findings"][0]["evidence"] and all(TOKEN not in x["url"] for x in d["links"])
    assert not d["limits"] and any("NOT fetched" in n for n in d["notes"])   # counted per link; a person who switched links off owes no answer


# ------------------------------------------------------------------ reading an address right
@pytest.mark.parametrize("url,kind", [("https://osf.io/x", "osf"), ("https://api.osf.io/x", "osf"), ("https://osf.io.evil.example/x", "other"), ("https://notosf.io/x", "other"),
                                      ("https://doi.org/10.1/x", "doi"), ("https://dx.doi.org/10.1/x", "doi"), ("https://mydoi.org/x", "other"), ("https://a.example/github.com", "other")])
def test_the_kind_is_the_host(url, kind):
    assert L.kind_of(url) == kind


@pytest.mark.parametrize("url,proxy", [("https://www-jstor-org.ezproxy.uni.example/stable/1", True), ("https://doi-org.libproxy.uni.example/10.1/x", True), ("https://login.uni.example/login?qurl=https%3a%2f%2fx", True),
                                       ("https://example.org/how-ezproxy-works", False), ("https://example.org/?q=libproxy", False)])
def test_a_proxy_is_a_host_not_a_word(url, proxy):
    assert bool(L.PROXY.search(url)) == proxy


HREF = '<w:hyperlink r:id="r1" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">%s</w:hyperlink>'
WORD = "<w:r><w:t>here</w:t></w:r>"


def linked(tmp_path, body):
    return build_docx(tmp_path / "d.docx", body, extra_rels=[("r1", "hyperlink", "https://osf.io/zzz99/", True)])


def test_a_link_in_a_tracked_deletion_is_gone(tmp_path):
    d = "<w:del w:id='1' w:author='a' w:date='2026-01-01T00:00:00Z'>%s</w:del>"
    gone = "<w:r><w:delText>here</w:delText></w:r>"
    for body in (d % (HREF % gone), HREF % (d % gone)):
        assert L.extract_from_docx(linked(tmp_path, f"<w:p><w:r><w:t>See </w:t></w:r>{body}</w:p>")) == []


def test_the_comment_goes_to_the_words_that_carry_the_link(tmp_path):
    doc = linked(tmp_path, f"<w:p><w:r><w:t>The data are here, and here is </w:t></w:r>{HREF % WORD}<w:r><w:t>, or here.</w:t></w:r></w:p>")
    got = L.extract_from_docx(doc)
    F = L.Findings()
    L.check_links(got, F, {got[0].url: L.Resolution(404, None, None, True, "")})
    paras = L.docxtext.Doc(doc).paras
    at = F.rows[0]["at"]
    assert paras[0][at:at + 4] == "here" and paras[0][:at].count("here") == 2
    assert L.build_edits(F.rows, paras)[0][0]["occurrence"] == 3


def test_a_doi_that_is_registered_but_leads_nowhere_is_a_question():
    page = L.Resolution(404, "https://journal.example/gone", None, True, "")
    ask = []

    def probe(u, method="GET"):
        ask.append(method)
        return L.Resolution(302, "https://journal.example/gone", None, True, "") if method == "DOI-HEAD" else page
    u = "https://doi.org/10.1234/abc"
    r = L.resolve_all([u], kinds={u: "doi"}, probe=probe)
    F = L.Findings()
    L.check_links(L.extract([u]), F, r)
    assert ask.count("GET") == 2 and [x["severity"] for x in F.rows] == ["flag"] and "doi.org knows this DOI" in F.rows[0]["evidence"]


def test_a_publisher_that_refuses_programs_does_not_make_a_doi_doubtful():
    u = "https://doi.org/10.1234/abc"
    r = L.resolve_all([u], kinds={u: "doi"}, probe=lambda _, m="GET": L.Resolution(302 if m == "DOI-HEAD" else 403, None, None, True, ""))
    assert r[u].status == 302


def test_time_that_runs_out_keeps_what_was_found(monkeypatch):
    now = [0]
    monkeypatch.setattr(L.time, "monotonic", lambda: now[0])

    def probe(u, method="GET"):
        now[0] += 10
        return L.Resolution(200, u, None, True, "")
    urls = [f"https://example.org/{i}" for i in range(9)]
    got = L.resolve_all(urls, probe=probe, seconds=25)
    assert 0 < len(got) < 9
    F = L.Findings()
    L.check_links(L.extract(urls), F, got)
    assert not F.rows and "NOT fetched" in F.notes[0]


@pytest.mark.parametrize("env", [{"HTTPS_PROXY": "http://127.0.0.1:9"}, {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": "example.com"}])
def test_an_address_that_bypasses_the_proxy_is_checked_like_any_other(server, monkeypatch, env):
    port, asked = server
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    real = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, *a, **k: real("127.0.0.1" if h == "intranet.example.com" else h, p, *a, **k))
    r = L._real_probe(5)(f"http://intranet.example.com:{port}/admin")
    assert not asked and "not opened" in r.error


def test_a_public_address_still_goes_through_the_proxy(server, monkeypatch):
    port, asked = server
    monkeypatch.setenv("HTTP_PROXY", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("NO_PROXY", "")
    assert L._real_probe(5)("http://data.example.org/x").status == 200 and asked == ["http://data.example.org/x"]


@pytest.mark.parametrize("host,local", [("127.1", True), ("2130706433", True), ("0x7f.1", True), ("8.8.8.8", False), ("osf.io", False), ("a1.example.org", False)])
def test_a_number_written_another_way_is_no_public_name(host, local):
    assert L.local_name(f"http://{host}/x") == local


@pytest.mark.parametrize("name", ["client_secret", "accessToken", "session_token", "x-api-key", "AWSSecretKey", "user_password"])
def test_a_key_under_any_name_is_hidden(name):
    assert TOKEN not in L.shown(f"https://example.org/x?a=1&{name}={TOKEN}")


@pytest.mark.parametrize("url", [f"https://osf.io/abc12/?view_only={TOKEN}", f"https://osf.io/abc12/?view%5Fonly%3D{TOKEN}", f"http://{LOGIN}@localhost/x", f"http://localhost/x?client_secret={TOKEN}"])
def test_no_finding_carries_the_key_it_warns_about(url):
    text = f"The data are at {url} for reviewers."
    F, links = L.Findings("m.docx"), L.extract([text])
    L.check_links(links, F, L.resolve_all([x.url for x in links], timeout=2) if "localhost" in url else {}, [text])
    assert F.rows and TOKEN not in json.dumps([F.rows, F.notes])
    edits, lost = L.build_edits(F.rows, [text])
    assert len(edits) == len(F.rows) and not lost   # the comment still finds its place


def test_a_placeholder_in_place_of_an_address_does_not_stop_the_check():
    text = "See https://[bad]/x and https://osf.io/a and http://[1 for more."
    links, F = L.extract([text]), L.Findings("m.docx")
    got = L.resolve_all([x.url for x in links], probe=lambda *a: L.Resolution(200, None, None, True, ""))
    assert got["https://osf.io/a"].status == 200
    L.check_links(links, F, got, [text])
    assert sorted(r["find"] for r in F.rows if r["check"] == "LINK-RESOLVE-01") == ["http://[1", "https://[bad]/x"]
