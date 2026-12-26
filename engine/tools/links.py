"""Open every link of a Word file and say what answered: found, not found, a page that says "not found", or no answer.

A link that was not opened is reported as UNVERIFIED, never as working. A manuscript can come from somebody else, so only public
addresses are opened: nothing on this computer or its own network, also not after a redirect. Usage: links.py --doc M.docx --resolve --json out.json
"""
import argparse, concurrent.futures, copy, http.client, ipaddress, json, os, re, socket, sys, time, urllib.parse, zipfile
from collections import Counter, namedtuple

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):   # a stream that cannot be reconfigured
    pass
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import docxtext                                                   # noqa: E402
import examined                                                  # noqa: E402
import provenance                                                # noqa: E402

PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"

Resolution = namedtuple("Resolution", "status final error confirmed body",
                        defaults=(True, ""))

SOFT_404 = re.compile(
    r"\b(?:article|page|doi|project|registration|file|resource|record)\s+not\s+found\b"
    r"|\bnot\s+found\b[^.\n]{0,20}\b404\b|\b404\b[^.\n]{0,20}\bnot\s+found\b"
    r"|\bdoi\s+(?:not\s+found|cannot\s+be\s+found)\b"
    r"|\bno\s+longer\s+available\b"
    r"|\bthis\s+(?:project|registration|page|item|dataset)\s+(?:has\s+been\s+|was\s+)?"
    r"(?:withdrawn|deleted|removed)\b"
    r"|\bhas\s+been\s+(?:withdrawn|retracted)\s+by\b", re.I)

IN_PRESS = re.compile(r"\bin\s+press\b|\bforthcoming\b|\badvance\s+online\s+publication\b"
                      r"|\baccepted\s+for\s+publication\b", re.I)
SOFT_404_BYTES = 4096


def to_cache(r):
    return list(r)


def from_cache(v):
    """A cached verdict, WITHOUT inheriting a retry that never happened."""
    v = list(v)
    if len(v) == 3:                      # pre-retry era: status, final, error
        return Resolution(*v, None, "")
    if len(v) == 4:
        return Resolution(*v, "")
    if len(v) == 5:
        return Resolution(*v)
    sys.exit(f"REFUSED: a --cache entry has {len(v)} field(s), which no run has ever "
             f"written: {v!r}. A cache this tool cannot read is not a cache it may guess "
             f"at — delete it and re-resolve.")

URL = re.compile(r"\bhttps?://[^\s\"']+", re.I)
# A DOI as printed in a reference list, with no scheme. The `10.NNNN/` prefix is specific
# enough to be safe: nothing else in a manuscript looks like it.
DOI = re.compile(r"(?<![\w/.])(?:doi:\s*)?(10\.\d{4,9}/[^\s\"']+)", re.I)
TRAILING = ".,;:)]}>'\"…"

REFUSED_WHAT = ("the server refused an automated request for this link (HTTP {status}) "
                "— it was NOT established to be broken")
HTTP_STATUS_WHAT = re.compile(r"\(HTTP (\d{3})\)")

REFUSED = {401, 403, 408, 429, 500, 502, 503, 504, 999}

# A URL rewritten to go through a university's library proxy. It answers 200 — with a
# login page — so no resolver can tell it from a working link.
# Looked for in the host name, and as the login page of such a proxy: a search for the word "ezproxy" is no proxy.
PROXY = re.compile(r"^https?://(?:[^/?#@]*@)?[^/?#]*(ezproxy|\.eproxy\.|proxy\.lib|\.idm\.oclc\.org|libproxy)"
                   r"|^https?://[^?#]*/?(login\?qurl=)", re.I)

# Parts of an address that open something for whoever holds them. They are needed to open the link and have no place in a report.
PARAMETER = re.compile(r"(?i)(?:^|[?&;#]|%3f|%26|%23)([^=&;#?\s]+?)(?:=|%(?:25)*3d)([^&;#\s]*)")
KEY_NAME = re.compile(r"(?i)view_only|.*(?:token|secret|passw(?:or)?d|pwd|key|signature|credentials?)|sv?sig|sig|auth|code")
USER = re.compile(r"(?i)^(https?://)[^/?#@]*@")


def _decoded(text):
    """`%76iew%5Fonly` as `view_only`, also when it was encoded twice."""
    for _ in range(3):
        text, was = urllib.parse.unquote(text), text
        if text == was:
            break
    return text


def _keys(url):
    """[(name, start and end of the value)] of the parameters that open something, whichever way their names are written."""
    return [(name, m.start(2), m.end(2)) for m in PARAMETER.finditer(url) for name in [_decoded(m[1]).lower()] if KEY_NAME.fullmatch(name)]


def shown(url):
    """An address as a report may print it: without a password, a token or a view-only key."""
    url = USER.sub(r"\1***@", str(url))
    for _name, a, b in reversed(_keys(url)):
        url = url[:a] + "***" + url[b:]
    return url


def up_to_key(url):
    """The part of a printed address that a finding may quote and a comment can be pinned to: it ends where the first key begins."""
    m, keys = USER.match(url), _keys(url)
    return url[:m.end(1)] if m else url[:keys[0][1]] if keys else url


def split(url):
    """An address in its parts, or None for one no program can read (`https://[link removed]`)."""
    try:
        s = urllib.parse.urlsplit(url)
        s.hostname, s.port
        return s
    except ValueError:
        return None


def view_only(url):
    return any(name == "view_only" for name, _a, _b in _keys(url))


NOT_PUBLIC = "not opened: "
UNREADABLE = "its form is not that of a web address"


class NotPublic(OSError):
    """An address on this computer or its own network, which a paper has no business sending anybody to."""


def public_ips(host, port):
    """The addresses of a host, all of them public, or NotPublic. A name with one private address counts as private."""
    try:
        ips = [ipaddress.ip_address(host.strip("[]"))]
    except ValueError:
        ips = [ipaddress.ip_address(x[4][0].split("%")[0]) for x in socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)]
    ips = [getattr(x, "ipv4_mapped", None) or x for x in ips]
    if not all(x.is_global and not x.is_multicast for x in ips):
        raise NotPublic(f"{NOT_PUBLIC}{host} is on this computer or a private network")
    return [str(x) for x in ips]


def local_name(url):
    """Does the address itself say that it is no public place: localhost, a bare name, or a private number?"""
    s = split(url)
    host = (s.hostname or "").rstrip(".").lower() if s else ""
    try:
        x = ipaddress.ip_address(host)
        return not x.is_global
    except ValueError:
        return not host or "." not in host or bool(re.fullmatch(r"\d+|0x[0-9a-f]*", host.rsplit(".", 1)[-1])) or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa"))


def _connect(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
    """Connect to the very address that was checked, so a name cannot answer differently the second time. Used for every hop of a redirect."""
    host, port = address[:2]
    last = None
    for ip in dict.fromkeys(public_ips(host, port)):
        try:
            return socket.create_connection((ip, port), timeout, source_address)
        except OSError as e:
            last = e
    raise last or OSError(f"{host} has no address")


class _Http(http.client.HTTPConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = _connect


class _Https(http.client.HTTPSConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = _connect


class Link:
    __slots__ = ("url", "kind", "source", "paras", "display", "at")

    def __init__(self, url, kind, source, para, display=None, at=None):
        self.url, self.kind, self.source = url, kind, source
        self.paras, self.display, self.at = [para] if para is not None else [], display, at

    def __repr__(self):                                            # pragma: no cover
        return f"Link({self.url!r}, {self.kind}, {self.source})"


class Findings:
    def __init__(self, document=None):
        self.document = document or "this document"
        self.rows, self.checked, self.notes = [], Counter(), []
        self.resolved_note = ""
        # WHERE each check found its candidates — see `examined.py`.
        self.examined = examined.Examined()

    def add(self, check, severity, para, text, what, why, evidence, verify,
            find=None, replace=None, at=None,
            source=None, source_ref=None, source_quote=None,
            alternatives=None, layer=None,
            choice=None, option=None):
        self.rows.append(dict(check=check, severity=severity, para=para, text=text,
                              what=what, why=why, evidence=evidence, verify=verify,
                              find=find if find is not None else text, replace=replace,
                              at=at,
                              source=source, source_ref=source_ref,
                              source_quote=source_quote,
                              alternatives=alternatives, layer=layer,
                              choice=choice, option=option))

    def ran(self, check, n=1, para=None):
        """A CANDIDATE, AND WHERE IT WAS."""
        self.checked[check] += n
        self.examined.saw(check, para)

    def note(self, msg):
        self.notes.append(msg)


def tidy(u):
    while u and u[-1] in TRAILING:
        if u[-1] == ")" and u.count("(") >= u.count(")"):
            break
        u = u[:-1]
    return u


def kind_of(u):
    try:
        host = (urllib.parse.urlsplit(u).hostname or "").lower().rstrip(".")
    except ValueError:
        return "other"

    def at(name):   # osf.io and api.osf.io, not osf.io.example.net
        return host == name or host.endswith("." + name)
    if at("doi.org"):
        return "doi"
    if at("osf.io"):
        return "osf"
    if any(at(h) for h in ("github.com", "gitlab.com", "codeberg.org",
                               "bitbucket.org")):
        return "repository"
    return "other"


def _add(out, url, kind, source, para, display=None, at=None):
    """One Link per URL, remembering every paragraph it appeared in."""
    for x in out:
        if x.url == url:
            if para is not None and para not in x.paras:
                x.paras.append(para)
            return
    out.append(Link(url, kind, source, para, display, at))


def extract(paras, rels=None):
    out = []
    for i, t in enumerate(paras):
        for m in URL.finditer(t):
            u = tidy(m.group(0))
            if u:
                _add(out, u, kind_of(u), "text", i, at=m.start())
        for m in DOI.finditer(t):
            d = tidy(m.group(1))
            u = f"https://doi.org/{d}"
            # A DOI written out as a full doi.org URL is already caught above; adding it
            # again under its bare form would report one link as two.
            if d and not any(x.url.lower() == u.lower() for x in out):
                _add(out, u, "doi", "text", i)
    for i, hyperlinks in (rels or {}).items():
        for url, display, *at in hyperlinks:
            u = tidy(url)
            if u and u.lower().startswith(("http://", "https://")):
                _add(out, u, kind_of(u), "hyperlink relationship", i, display, *at)
    return out


def _where(p, link, text):
    """Where the words of a hyperlink start in the text of their paragraph, or None. The same words may stand there twice."""
    path, el = [], link
    while el is not p:
        path.append(el.getparent().index(el))
        el = el.getparent()
    before = copy.deepcopy(p)
    el = before
    for i in reversed(path):
        for later in list(el)[i + 1:]:
            el.remove(later)
        el = el[i]
    el.getparent().remove(el)
    at = len(docxtext.paragraph_text(before))
    return at if text and docxtext.paragraph_text(p).startswith(text, at) else None


def extract_from_docx(path):
    """Every link a reader of the document can follow. One whose words are all in a tracked deletion is gone."""
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    doc = docxtext.Doc(path)
    rels, targets = {}, {}
    with docxtext.open_docx(path) as z:
        names = set(z.namelist())
        for part in docxtext.part_names(z):
            rel_name = f"{os.path.dirname(part)}/_rels/{os.path.basename(part)}.rels"
            if rel_name in names:
                for rel in docxtext.read_part(z, rel_name).findall(f"{PR}Relationship"):
                    if rel.get("Type", "").endswith("/hyperlink"):
                        targets[part, rel.get("Id")] = rel.get("Target")
    for i, (part, p) in enumerate(docxtext.elements(path)):
        for h in p.iter(f"{W}hyperlink"):
            tgt = targets.get((part, h.get(f"{R}id")))
            if not tgt or next(a for a in h.iterancestors() if a.tag == f"{W}p") is not p:   # a text box's own paragraph has its turn
                continue
            gone = [a.tag for a in h.iterancestors()] + [x.tag for x in h.iter()]
            text = "".join(t.text or "" for t in h.iter(f"{W}t") if not any(a.tag in (f"{W}del", f"{W}moveFrom") for a in t.iterancestors()))
            if not text and (f"{W}del" in gone or f"{W}moveFrom" in gone):
                continue
            rels.setdefault(i, []).append((tgt, text, _where(p, h, text)))
    return extract(doc.paras, rels)


def resolver_works(names=("one.one.one.one", "dns.google", "example.com"), timeout=5):
    """Does THIS MACHINE resolve names right now?"""
    import socket, threading
    out = {}

    def probe():
        saw = False
        for n in names:
            try:
                socket.getaddrinfo(n, 443, proto=socket.IPPROTO_TCP)
                out["r"] = True
                return
            except socket.gaierror:
                saw = True
            except Exception:                                    # pragma: no cover
                return
        out["r"] = False if saw else None

    t = threading.Thread(target=probe, daemon=True)
    t.start()
    t.join(timeout)
    return out.get("r")


def check_links(all_links, F, resolved, paras=None, dns_ok=None):
    """`resolved` maps url -> Resolution, or omits it entirely for NOT ATTEMPTED."""
    if not all_links:
        F.note("this document contains no link of any kind — no OSF project, no DOI, no "
               "repository. Nothing was resolved because there was nothing to resolve, "
               "and a manuscript with no availability link has a bigger problem than a "
               "broken one.")
        return
    unverified, redirects = [], []
    def _host(u):
        s = split(u)
        return (s.hostname or "").lower() if s else ""

    def _endpoint(u):
        s = split(u)
        if not s:
            return ("", u, 0)
        return ((s.scheme or "").lower(), (s.hostname or "").lower(),
                s.port or (443 if (s.scheme or "").lower() == "https" else 80))

    def _is_dns(err):
        e = str(err or "").lower()
        return any(s in e for s in (
            "getaddrinfo", "name or service not known", "nodename nor servname",
            "temporary failure in name resolution", "name resolution",
            "eai_noname", "[errno 11001]", "[errno -2]", "[errno -3]", "[errno -5]",
            "[winerror 11001]", "no such host is known"))

    attempted = [x for x in all_links if resolved.get(x.url) is not None]
    live = {_endpoint(x.url) for x in attempted if resolved[x.url].error is None}
    live_names = {_host(x.url) for x in attempted if resolved[x.url].error is None}
    failed = [x for x in attempted if resolved[x.url].error is not None]
    dns_failed = [x for x in failed if _is_dns(resolved[x.url].error)]
    ALL_FAILED_MIN_HOSTS = 3
    all_failed = (bool(attempted) and len(dns_failed) == len(attempted)
                  and len({_host(x.url) for x in dns_failed}) >= ALL_FAILED_MIN_HOSTS)
    if dns_ok is True:
        all_failed = False
    elif dns_ok is False:
        all_failed = bool(dns_failed) and len(dns_failed) == len(attempted)
    ours = {x.url for x in failed
            if all_failed
            or (_host(x.url) in live_names if _is_dns(resolved[x.url].error)
                else _endpoint(x.url) in live)}
    for link in all_links:
        para = where = link.paras[0] if link.paras else None
        anchor = link.display or up_to_key(link.url)
        # A CANDIDATE IS AN OPPORTUNITY, NOT A HIT. Counted per link rather than per
        # finding, so a clean document reports "28 links examined, 0 view-only" instead
        # of "extracted nothing", which reads identically to a check that never ran.
        for c in ("LINK-VIEWONLY-01", "LINK-HTTPS-01", "LINK-PROXY-01"):
            F.ran(c, para=where)
        if view_only(link.url):
            F.add("LINK-VIEWONLY-01", "must", para, anchor,
                  "this is an OSF anonymised view-only link",
                  "A view-only link exists so reviewers can see a project without the "
                  "authors' identities. Published, it either expires or hands every "
                  "reader a token-gated view of a project that should simply be public.",
                  f"{shown(link.url)} carries a view_only token; found in "
                  f"{link.source}, paragraph(s) "
                  f"{', '.join(str(p) for p in link.paras)}",
                  "Make the OSF project public and replace this with its plain URL.",
                  find=anchor, replace=None, at=link.at)
        proxied = PROXY.search(link.url)
        if proxied:
            m = re.search(r"(10\.\d{4,9}/[^\s?&#]+)", link.url)
            fix = f"https://doi.org/{tidy(m.group(1))}" if m else None
            suppressed = None
            if link.display and fix:
                suppressed, fix = fix, None
            anchor = link.url if fix else anchor   # the whole address is replaced
            F.add("LINK-PROXY-01", "must", para, anchor,
                  "this link is routed through an institutional library proxy",
                  "It resolves — to a login page — for members of one university and "
                  "for nobody else. A resolver cannot tell the difference, which is why "
                  "a link that passes the check can still be unusable to every reader.",
                  f"{shown(link.url)} contains {proxied.group(1) or proxied.group(2)}"
                  + (f"; the underlying DOI is {m.group(1)}" if m else
                     "; no DOI could be recovered from it, so the fix has to be made by "
                     "hand")
                  + (f". Replace it with {suppressed} — proposed here rather than as a "
                     f"tracked change, because this link's anchor in the document is its "
                     f"display text ({anchor!r}), which is not unique enough to edit "
                     f"safely" if suppressed else ""),
                  "Replace it with the publisher's own address.",
                  find=anchor, replace=fix, at=link.at,
                  source="document" if fix else None,
                  source_ref=f"{F.document}:para {para}" if fix else None,
                  source_quote=link.url if fix else None,
                  layer="1-links")
        elif link.url.lower().startswith("http://"):
            F.add("LINK-HTTPS-01", "should", para, anchor,
                  "this link is plain http",
                  "An http link is rewritten or blocked by many readers' networks, and "
                  "a redirect is one more thing between the reader and the data.",
                  f"{shown(link.url)} ({link.source})",
                  "Use the https form.",
                  find=anchor, replace=None, at=link.at)
        r = resolved.get(link.url)
        F.ran("LINK-RESOLVE-01", para=where)
        if r is None:
            unverified.append(link)
            continue
        if r.error is not None:
            if link.url in ours:
                continue
            if r.error == UNREADABLE:
                F.add("LINK-RESOLVE-01", "must", para, anchor, "this is not a web address any browser can open",
                      "A placeholder or a misprint stands where the reader expects a link.", f"{shown(link.url)}: {r.error}",
                      "Give the address, or take the placeholder out.", find=anchor, replace=None, at=link.at)
                continue
            if str(r.error).startswith(NOT_PUBLIC) or NOT_PUBLIC in str(r.error):
                own = local_name(link.url)
                F.add("LINK-RESOLVE-01", "must" if own else "flag", para, anchor,
                      "this link points to a computer that is not on the public internet",
                      "No reader outside that network can open it. It was not opened here either: a manuscript must not make the "
                      "checker look at this computer or the network it is in.",
                      f"{shown(link.url)}: {str(r.error).split(NOT_PUBLIC)[-1]}" + ("" if own else " when looked up from here; elsewhere it may be public"),
                      "Give the public address." if own else "Open it from outside this network.", find=anchor, replace=None, at=link.at)
                continue
            F.add("LINK-RESOLVE-01", "flag", para, anchor,
                  "this link could not be reached from the machine that ran the check",
                  "An unreachable link is not the same fact as a dead one. A proxy, a "
                  "rate limit or a timeout is the checker's problem; reporting it as the "
                  "author's defect sends them to fix something that is not broken.",
                  f"{shown(link.url)}: {r.error}",
                  "Open it in a browser. If it loads, this finding is the checker's.",
                  find=anchor, replace=None, at=link.at)
        elif r.status in REFUSED:
            F.add("LINK-RESOLVE-01", "flag", para, anchor,
                  REFUSED_WHAT.format(status=r.status),
                  "Publishers routinely block non-browser requests. This verdict is "
                  "about the checker's access, not about the link, and it must not be "
                  "read as either a pass or a failure.",
                  f"{shown(link.url)} returned HTTP {r.status} to both GET and HEAD"
                  + ("; the DOI resolver itself was not asked separately"
                     if link.kind == "doi" else ""),
                  "Open it in a browser. UNVERIFIED until someone does.",
                  find=anchor, replace=None, at=link.at)
        elif r.status is not None and not (200 <= r.status < 400):
            in_press = IN_PRESS.search(" ".join(
                (paras or [])[p] for p in link.paras if p < len(paras or []))) \
                if paras else None
            why_not = []
            if r.confirmed is None:
                why_not.append("this verdict was read from --cache and was written before "
                               "the second request existed, so the failure has never been "
                               "reproduced — delete the cache and re-resolve to settle it")
            elif not r.confirmed:
                why_not.append("this status was NOT seen twice — a second request "
                               "answered differently, so the failure did not reproduce")
            if in_press and r.status in (404, 410):
                why_not.append(f"the reference calling this link says "
                               f"{in_press.group(0)!r}: a DOI is registered when the "
                               f"article publishes, so a resolver that does not know it "
                               f"yet is reporting the calendar, not a defect")
            if link.kind == "doi" and r.final:
                why_not.append(f"doi.org knows this DOI; the page it leads to, {shown(r.final)}, is the one that is missing")
            F.add("LINK-RESOLVE-01", "flag" if why_not else "must", para, anchor,
                  (f"this link did not resolve (HTTP {r.status}) — NOT established to be "
                   f"broken" if why_not else f"this link does not resolve (HTTP {r.status})"),
                  "Every transparency claim in the paper rests on its link. A dead one "
                  "turns 'the data are available' into a sentence with nothing behind it.",
                  f"{shown(link.url)} returned HTTP {r.status}; found in {link.source}, "
                  f"paragraph(s) {', '.join(str(p) for p in link.paras)}"
                  + ("; " + "; ".join(why_not) + " — ADJUDICATE" if why_not else
                     " on two separate requests"),
                  "Open it. Repair or replace the address.",
                  find=anchor, replace=None, at=link.at)
        elif r.body and SOFT_404.search(r.body):
            hit = SOFT_404.search(r.body)
            F.add("LINK-RESOLVE-01", "flag", para, anchor,
                  "this link answers HTTP 200 with a page that says the content is not "
                  "there",
                  "A soft 404 passes every status-code check. The link works; what it "
                  "points at does not.",
                  f"{shown(link.url)} returned HTTP {r.status} and the start of the page reads "
                  f"{hit.group(0)!r}; the surrounding text is "
                  f"{r.body[max(0, hit.start() - 60):hit.end() + 60].strip()!r} — "
                  f"ADJUDICATE: this is read from the first "
                  f"{SOFT_404_BYTES} bytes of the page, not from a status code",
                  "Open it. If the page really is gone, repair or replace the address.",
                  find=anchor, replace=None, at=link.at)
        elif r.final and r.final != link.url:
            redirects.append((shown(link.url), shown(r.final)))
    if ours:
        one = sorted(ours)[0]
        F.note(f"LINK RESOLUTION WAS DEGRADED AND THIS RUN ESTABLISHED NOTHING ABOUT "
               f"{len(ours)} OF ITS {len(attempted)} ATTEMPTED LINK(S): they could not be "
               f"reached from the machine that ran the check, on host(s) "
               f"{', '.join(sorted({_host(u) for u in ours}))} "
               f"({resolved[one].error}). "
               + ((f"A CONTROL NAME KNOWN TO EXIST ALSO FAILED TO RESOLVE from this "
                   f"machine, so its resolver is down and these failures are the "
                   f"checker's, not the author's links. "
                   if dns_ok is False else
                   f"Every host it asked failed to RESOLVE, across "
                   f"{len({_host(u) for u in ours})} host(s), and NO CONTROL NAME WAS "
                   f"PROBED — so this is inferred from the count rather than measured. "
                   f"Re-run where `resolver_works()` can reach a control host to settle "
                   f"it. ")
                  if all_failed else
                  f"Those same endpoint(s) ANSWERED other requests in this same run, so "
                  f"a host that could not be reached here was reachable seconds earlier "
                  f"— the failures are this machine's and not the author's links. ")
               + f"No per-link finding was raised. Re-run with a working connection to "
                 f"check them.")
    if unverified:
        # THE POINT OF THE WHOLE FILE. Not a finding -- an unfetched link is not a defect
        # -- but never an absence either, because an absence reads as a pass.
        F.note(f"{len(unverified)} link(s) were NOT fetched and are UNVERIFIED: "
               f"{', '.join(shown(x.url) for x in unverified[:8])}"
               f"{' …' if len(unverified) > 8 else ''}. This run says NOTHING about "
               f"whether they resolve. Pass --resolve to fetch them.")
    if redirects:
        F.resolved_note = "; ".join(f"{a} -> {b}" for a, b in redirects)


def _real_probe(timeout=20):
    """One request, one answer."""
    import urllib.error, urllib.request
    UA = ("Mozilla/5.0 (compatible; manuscript-verify link check; "
          "verifying links printed in a manuscript)")

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    def through_proxy(req):
        """Does this very request go to a proxy? That is settled per address: one scheme may have none, and a host may be exempt.
        The connection then goes to the proxy, which may well be private; what is left to check is the address itself."""
        if not (req.has_proxy() or getattr(req, "_tunnel_host", None)):
            return False
        if local_name(req.full_url):
            raise NotPublic(f"{NOT_PUBLIC}{split(req.full_url).hostname} is on this computer or a private network")
        return True

    class Http(urllib.request.HTTPHandler):
        def http_open(self, req):
            return super().http_open(req) if through_proxy(req) else self.do_open(_Http, req)

    class Https(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return super().https_open(req) if through_proxy(req) else self.do_open(_Https, req)

    guard = [Http(), Https()]
    plain = urllib.request.build_opener(*guard)
    stop = urllib.request.build_opener(*guard, NoRedirect)
    for o in (plain, stop):   # a paper links to pages, not to files of this computer
        for k in ("file", "ftp", "data"):
            o.handle_open.pop(k, None)

    def probe(url, method="GET"):
        opener = stop if method == "DOI-HEAD" else plain
        req = urllib.request.Request(
            USER.sub(r"\1", url), method="HEAD" if method == "DOI-HEAD" else method,
            headers={"User-Agent": UA})
        try:
            with opener.open(req, timeout=timeout) as r:
                body = ""
                if method == "GET" and 200 <= (r.status or 0) < 400:
                    try:
                        body = r.read(SOFT_404_BYTES).decode("utf-8", "replace")
                    except Exception:                              # pragma: no cover
                        body = ""
                return Resolution(r.status, r.headers.get("Location") or r.geturl(),
                                  None, True, body)
        except urllib.error.HTTPError as e:
            return Resolution(e.code, e.headers.get("Location"), None, True, "")
        except Exception as e:                                     # pragma: no cover
            why = str(getattr(e, "reason", None) or e)
            return Resolution(None, None, why if why.startswith(NOT_PUBLIC) else f"{type(e).__name__}: {e}", True, "")
    return probe


def resolve_one(u, probe, kind=None):
    """What one address answers, asked again before it is called dead. Classification belongs to `check_links`."""
    got = None
    if kind == "doi":
        got = probe(u, "DOI-HEAD")
        if got.status is not None and got.status < 400:   # registered; is there anything behind it?
            page = probe(u, "GET")
            if page.status in (404, 410) and probe(u, "GET").status == page.status:
                return page._replace(final=got.final or page.final, confirmed=True)
            return got._replace(body=page.body) if page.status is not None and page.status < 400 else got
        if got.status not in (404, 410):
            got = None
    if got is None:
        got = probe(u, "GET")
        if got.status in (400, 403, 405, 501):
            head = probe(u, "HEAD")
            if head.status is not None and 200 <= head.status < 400:
                got = head
    if (got.status is not None and not (200 <= got.status < 400)
            and got.status not in REFUSED):
        again = probe(u, "DOI-HEAD" if kind == "doi" else "GET")
        if again.status is not None and 200 <= again.status < 400:
            got = again
        else:
            got = got._replace(confirmed=again.status == got.status)
    return got


def resolve_all(urls, timeout=20, cache=None, kinds=None, probe=None, seconds=None):
    """{address: what it answered}. Addresses of one site are asked one after the other, sites side by side. With `seconds`, what was
    not reached in that time is left out, which `check_links` reports as not fetched."""
    probe = probe or _real_probe(timeout)
    out, kinds = dict(cache or {}), kinds or {}
    end = time.monotonic() + seconds if seconds else None
    sites = {}
    for u in dict.fromkeys(urls):
        if u not in out:
            if not split(u):
                out[u] = Resolution(None, None, UNREADABLE, True, "")
                continue
            sites.setdefault(split(u).netloc.lower(), []).append(u)
    if "doi.org" in sites:   # made for many requests, and often most of the list
        many = sites.pop("doi.org")
        sites.update({f"doi.org {k}": many[k::4] for k in range(4) if many[k::4]})

    def site(todo):
        for u in todo:
            if end and time.monotonic() > end:
                return
            out[u] = resolve_one(u, probe, kinds.get(u))
    if len(sites) < 2:
        for todo in sites.values():
            site(todo)
    else:
        with concurrent.futures.ThreadPoolExecutor(8) as ex:
            list(ex.map(site, sites.values()))
    return out


def build_edits(rows, paras):
    """(edits, unanchored)."""
    edits, unanchored = [], 0
    place = docxtext.Anchors(paras)
    for n, r in enumerate(rows, 1):
        if r.get("para") is None and not any((r.get("find") or "\0") in t for t in paras):
            unanchored += 1
            continue
        anchor, _ = place.fields(r)
        if anchor is None:
            unanchored += 1
            continue
        e = {"id": f"{r['check']}-{n:03d}",
             "tier": {"must": 1, "should": 2, "flag": 3}[r["severity"]],
             "find": r["find"], **anchor, "what": r["what"], "why": r["why"],
             "evidence": r["evidence"], "remedy": r["verify"]}
        e["layer"] = "1-links"
        provenance.carry(e, r)
        if r.get("replace") is not None:      # "" is a DELETION, not "no replacement"
            e["replace"] = r["replace"]
        edits.append(e)
    return edits, unanchored


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc", required=True)
    ap.add_argument("--resolve", action="store_true",
                    help="actually fetch every link. Without this the run reports them "
                         "as UNVERIFIED, which is the honest default.")
    ap.add_argument("--timeout", type=float, default=20)
    ap.add_argument("--seconds", type=float, default=600,
                    help="stop asking after this long; what is left is reported as not fetched")
    ap.add_argument("--cache", help="JSON cache of previous resolutions")
    ap.add_argument("--json")
    ap.add_argument("--emit-edits")
    ap.add_argument("--max-findings", type=int, default=None)
    a = ap.parse_args()

    doc = docxtext.Doc(a.doc)
    all_links = extract_from_docx(a.doc)
    F = Findings(os.path.basename(a.doc))

    cache = {}
    if a.cache and os.path.isfile(a.cache):
        cache = {k: from_cache(v) for k, v in
                 json.load(open(a.cache, encoding="utf-8")).items()}
    resolved = {}
    if a.resolve:
        resolved = resolve_all([x.url for x in all_links], a.timeout, cache,
                               {x.url: x.kind for x in all_links}, seconds=a.seconds)
        if a.cache:
            json.dump({k: to_cache(v) for k, v in resolved.items()},
                      open(a.cache, "w", encoding="utf-8"), indent=1)
    dns_ok = resolver_works() if (a.resolve and not a.cache) else None
    check_links(all_links, F, resolved, doc.paras, dns_ok=dns_ok)

    print(f"document : {a.doc}")
    for line in doc.manifest_lines():
        print(line)
    by_check = Counter(r["check"] for r in F.rows)
    by_sev = Counter(r["severity"] for r in F.rows)
    from_rels = sum(1 for x in all_links if x.source == "hyperlink relationship")
    print(f"\nlinks found: {len(all_links)}  ({from_rels} of them ONLY in a hyperlink "
          f"relationship, invisible to a text scan)")
    for k in sorted({x.kind for x in all_links}):
        print(f"  {k:<12}{sum(1 for x in all_links if x.kind == k):>4}")
    print(f"\n{'check':<20}{'candidates':>11}{'findings':>10}")
    ALL_CHECKS = ("LINK-RESOLVE-01", "LINK-VIEWONLY-01", "LINK-PROXY-01",
              "LINK-HTTPS-01")
    for c in ALL_CHECKS:
        print(f"  {c:<18}{F.checked.get(c, 0):>11}{by_check.get(c, 0):>10}"
              f"{'   <- extracted nothing' if not F.checked.get(c) else ''}")
    print(f"\nfindings: {len(F.rows)}  (must={by_sev.get('must', 0)} "
          f"should={by_sev.get('should', 0)} flag={by_sev.get('flag', 0)})")
    if F.resolved_note:
        print(f"\nredirects followed: {F.resolved_note[:600]}")
    if F.notes:
        print(f"\nLIMITS OF THIS RUN ({len(F.notes)}):")
        for n in F.notes:
            print(f"  ! {n}")
    for r in F.rows:
        print(f"\n[{r['severity'].upper():<6}] {r['check']}  para {r['para']}")
        print(f"  text     : {r['text'][:150]}")
        print(f"  what     : {r['what']}")
        print(f"  evidence : {r['evidence'][:220]}")

    if a.emit_edits:
        import yaml
        edits, unanchored = build_edits(F.rows, doc.paras)
        os.makedirs(os.path.dirname(a.emit_edits) or ".", exist_ok=True)
        with open(a.emit_edits, "w", encoding="utf-8") as f:
            yaml.safe_dump(edits, f, sort_keys=False, allow_unicode=True, width=100)
        print(f"-> {a.emit_edits}  ({len(edits)} proposed tracked changes)")
        if unanchored:
            print(f"  ! {unanchored} finding(s) have no locatable anchor in the document "
                  f"and are REPORT-ONLY: they are in the JSON and this log, and they "
                  f"will NOT appear in the review copy. A hyperlink on an image has no "
                  f"display text, so its anchor falls back to a URL that is by "
                  f"definition not in the text — which is exactly how a must-severity "
                  f"dead link could reach nobody.")

    if a.json:
        os.makedirs(os.path.dirname(a.json) or ".", exist_ok=True)
        json.dump({"document": a.doc, "checks": list(ALL_CHECKS),
                   "candidates": dict(F.checked),
                   "examined_paras": F.examined.payload(),
                   # what was not opened is counted per link, from `links`; the notes only explain it
                   "limits": [], "notes": F.notes,
                   "resolved": a.resolve,
                   "links": [{"url": shown(x.url), "kind": x.kind, "source": x.source,
                              "paragraphs": x.paras,
                              "verdict": ([resolved[x.url][0], shown(resolved[x.url][1]) if resolved[x.url][1] else None, *resolved[x.url][2:4]] if x.url in resolved
                                          else "UNVERIFIED")} for x in all_links],
                   "findings": F.rows},
                  open(a.json, "w", encoding="utf-8"), indent=1)
        print(f"\n-> {a.json}")

    if a.max_findings is not None and by_sev.get("must", 0) > a.max_findings:
        print(f"\nFAIL: {by_sev.get('must', 0)} must-severity findings, "
              f"limit is {a.max_findings}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
