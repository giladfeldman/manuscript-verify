"""Run three other open tools on a Word file and return their findings in this package's own form.

  effectcheck      R package; recomputes p values, effect sizes and intervals (github.com/giladfeldman/escicheck)
  citelink         Node library; matches citations and reference entries      (github.com/giladfeldman/citelink)
  referencecheck   Node library; retractions and expressions of concern       (github.com/giladfeldman/referencecheck)

Each has a small program beside this one (stats_effectcheck.py, cites_citelink.py, refs_referencecheck.py) with the options
of the other checkers: --doc M.docx --json out.json --emit-edits out.yaml. None proposes a change: each finding is something
to settle at its source. A tool that is missing or fails writes no JSON and exits 2 with the reason, so the item list
reports it as NOT RUN. Only DOIs of the reference list leave this computer, and only in referencecheck.
"""
import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config                                                    # noqa: E402
import docxtext                                                  # noqa: E402

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# a test statistic, a p value or an effect size with its value; the other paragraphs hold nothing effectcheck can read
STAT = re.compile(r"(?:\b[tFrzQHWU]|χ\s*[²2]|\bchi2?|\b[pdg]|η\s*[²2]?\s*p?\s*[²2]?|ω\s*[²2]|\bBF\w*)\s*(?:\([^)]*\))?\s*[=<>≤≥]\s*[-−–]?\s*\d*\.?\d")


HEADING = re.compile(r"(?i)^\s*(?:\d+\.?\s*)?(?:references|bibliography|works cited|literature cited|reference list)\s*:?\s*$")


class NotRun(Exception):
    """The tool did not give a usable answer: a hole in the check, never a clean result."""


def call(cmd, text, limit, what):
    """The program's JSON, read from the file it is told to write: messages on its screen cannot spoil it."""
    with tempfile.TemporaryDirectory(prefix="mv-connect-", ignore_cleanup_errors=True) as d:
        src, dst, script = (os.path.join(d, n) for n in ("in.json", "out.json", "run" + cmd[1]))
        Path(src).write_text(json.dumps(text, ensure_ascii=False), encoding="utf-8")
        Path(script).write_text(cmd[2], encoding="utf-8")
        try:
            r = subprocess.run([cmd[0], script, src, dst, *cmd[3:]], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=limit, stdin=subprocess.DEVNULL, creationflags=NOWIN)
        except FileNotFoundError:
            raise NotRun(f"{what}: {cmd[0]} was not found")
        except subprocess.TimeoutExpired:
            raise NotRun(f"{what} did not finish within {limit} seconds")
        if r.returncode or not os.path.isfile(dst):
            raise NotRun(f"{what} failed (exit {r.returncode}): " + " ".join((r.stderr or r.stdout).split())[-300:])
        try:
            return json.loads(Path(dst).read_text(encoding="utf-8"))
        except ValueError as e:
            raise NotRun(f"{what} wrote no readable result: {e}")


def finding(check, severity, para, find, what, why, evidence):
    return {"check": check, "severity": severity, "para": para, "find": find, "replace": None, "what": what, "why": why, "evidence": evidence}


def place(paras, words, among=None):
    """(paragraph, the words as printed there). The words themselves, else their longest opening that is found."""
    flat = lambda s: re.sub(r"\s+", " ", s)
    w = flat(words).strip()
    for n in sorted({len(w), 60, 30, 15}, reverse=True):
        if n > len(w):
            continue
        for i in (among if among is not None else range(len(paras))):
            m = re.search(r"\s+".join(map(re.escape, w[:n].split())), paras[i])
            if m:
                return i, m.group(0)
    return None, words


# ---------------------------------------------------------------- effectcheck
R_CODE = r"""
a <- commandArgs(TRUE)
if (!requireNamespace("effectcheck", quietly = TRUE)) stop("the R package effectcheck is not installed")
if (!requireNamespace("jsonlite", quietly = TRUE)) stop("the R package jsonlite is not installed")
suppressMessages(library(effectcheck))
x <- jsonlite::fromJSON(a[1], simplifyVector = FALSE)
keep <- c("raw_text", "status", "check_type", "test_type", "p_reported", "p_computed", "decision_error", "effect_reported_name",
          "effect_reported", "matched_variant", "matched_value", "ciL_reported", "ciU_reported", "ci_check_status", "uncertainty_reasons")
rows <- lapply(x, function(p) {
  r <- as.data.frame(suppressWarnings(suppressMessages(check_text(p$text))))
  if (!nrow(r)) return(list(para = p$para, rows = list()))
  r <- r[, intersect(keep, names(r)), drop = FALSE]
  list(para = p$para, rows = lapply(seq_len(nrow(r)), function(i) lapply(r[i, , drop = FALSE], function(v) if (is.na(v[[1]])) NULL else as.character(v[[1]]))))
})
out <- list(version = as.character(packageVersion("effectcheck")), paras = rows)
con <- file(a[2], open = "w", encoding = "UTF-8"); writeLines(jsonlite::toJSON(out, auto_unbox = TRUE, null = "null"), con); close(con)
"""


def rscript():
    named = config.get("rscript")
    if named:
        return named
    if shutil.which("Rscript"):
        return shutil.which("Rscript")
    base = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "R"
    found = sorted(base.glob("R-*/bin/Rscript.exe"), key=lambda p: [int(n) for n in re.findall(r"\d+", p.parts[-3])]) if base.is_dir() else []
    return str(found[-1]) if found else "Rscript"


def effectcheck(doc, limit=600):
    todo = [{"para": i, "text": t} for i, t in enumerate(doc.paras) if STAT.search(t)]
    if not todo:
        return [], "no printed test statistic to recompute", []
    parts = [p for p in (todo[k::4] for k in range(4)) if p]
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        got = list(ex.map(lambda p: call([rscript(), ".R", R_CODE], p, limit, "effectcheck"), parts))
    asked, seen = {x["para"] for x in todo}, {x["para"] for g in got for x in g["paras"]}
    if asked != seen:
        raise NotRun(f"effectcheck answered for {len(seen)} of {len(asked)} paragraphs")
    out, count, undecided = [], {}, []
    for para, r in sorted(((x["para"], r) for g in got for x in g["paras"] for r in x["rows"]), key=lambda x: x[0]):
        s = r.get("status") or "UNKNOWN"
        flip, interval = str(r.get("decision_error")).upper() == "TRUE", r.get("ci_check_status") == "INCONSISTENT"
        at, find = place(doc.paras, r.get("raw_text") or "", [para])
        if s in ("PASS", "OK", "SKIP", "NOTE") and not flip and not interval:
            count[s] = count.get(s, 0) + 1
            if s in ("NOTE", "SKIP"):
                undecided.append(f"para {para}: " + (find if len(find) < 130 else find[:40] + " ... " + find[-80:]))   # the numbers stand at the end of the sentence
            continue
        bits = [f"{k} {r[c]}" for k, c in (("printed p", "p_reported"), ("recomputed p", "p_computed"), ("printed effect", "effect_reported"),
                                           ("closest recomputed effect", "matched_value"), ("computed as", "matched_variant"),
                                           ("interval check", "ci_check_status"), ("not certain because", "uncertainty_reasons")) if r.get(c)]
        out.append(finding("STAT-RECALC-01", "must" if s == "ERROR" or flip else "should", para, find,
                           "effectcheck recomputes a different value" if s in ("ERROR", "WARN") or flip else "effectcheck cannot reproduce the printed interval",
                           "The printed numbers do not fit together, or the design is not the one effectcheck assumed: compare them with the analysis output.",
                           f"effectcheck {got[0]['version']}, {s}: " + "; ".join(bits)))
    open_, passed = count.get("NOTE", 0), count.get("SKIP", 0)
    return out, f"version {got[0]['version']} recomputed {len(out) + sum(count.values()) - open_ - passed} results" + (
        f", could not judge {open_}" if open_ else "") + (f" and passed over {passed}" if passed else "") + f" in {len(todo)} paragraphs with statistics", undecided


# ---------------------------------------------------------------- the two Node libraries
CITE_CODE = r"""
import { readFileSync, writeFileSync } from "node:fs";
const { analyze } = await import(process.argv[4]);
const g = analyze(JSON.parse(readFileSync(process.argv[2], "utf8")));
const key = (r) => r && r.raw;
const used = new Set(g.matches.map((m) => key(m.reference)).filter(Boolean));
writeFileSync(process.argv[3], JSON.stringify({
  style: g.style && g.style.paradigm, citations: g.citations.length,
  matches: g.matches.map((m) => ({ raw: m.citation && m.citation.raw, context: m.citation && m.citation.context, status: m.status, reference: key(m.reference),
    year: m.citation && m.citation.year, refYear: m.reference && m.reference.year, group: !!(m.reference && m.reference.isGroupAuthor), listed: m.reference ? m.reference.authorCount : null,
    names: ((m.citation && m.citation.authors) || []).map((a) => a.isEtAl ? null : a.raw) })),
  references: g.references.map((r) => ({ raw: r.raw, doi: r.doi || null, cited: used.has(r.raw) })),
}));
"""
REF_CODE = r"""
import { readFileSync, writeFileSync } from "node:fs";
const R = await import(process.argv[4]);
const refs = JSON.parse(readFileSync(process.argv[2], "utf8")), out = [];
const one = async (f) => { try { return await f(); } catch (e) { return { failed: String(e && e.message || e) }; } };
const work = async () => { for (let r; (r = refs.shift()); ) {
  const ret = await one(() => R.checkRetractionDetailed(r.doi, {}));
  const eoc = await one(() => R.checkReferenceForEOCDetailed({ id: String(r.n), raw_text: r.doi, doi: r.doi }));
  out.push({ n: r.n, ret, eoc });
} };
await Promise.all([work(), work(), work()]);
writeFileSync(process.argv[3], JSON.stringify(out));
"""


def library(name):
    """The file:// address of an installed library: the folder named in the settings, else the one `install.py --tools` put beside them."""
    named = config.get(name)
    folders = [Path(named).expanduser()] if named else [Path(config.path()).parent / "node_modules" / name]
    for f in folders:
        if (f / "dist" / "index.js").is_file():
            pkg = f / "package.json"
            return (f / "dist" / "index.js").resolve().as_uri(), json.loads(pkg.read_text(encoding="utf-8")).get("version") if pkg.is_file() else None
    raise NotRun(f"{name} is not installed (looked in {', '.join(map(str, folders))}); see docs/configuration.md")


def reading_text(doc):
    """Notes first, then the body: a note or a running head that follows the reference list would be read as one more entry."""
    note = [t for t, p in zip(doc.paras, doc.parts) if "notes" in p]
    return "\n\n".join(note + [t for t, p in zip(doc.paras, doc.parts) if p.endswith("document.xml")])


def cited(doc):
    url, version = library("citelink")
    return call(["node", ".mjs", CITE_CODE, url], reading_text(doc), 300, "citelink"), version


def other_name(m):
    """"name" when a cited surname is not printed in the entry as cited, "number" when two authors are cited of a work with more. "et al." is no name."""
    if m.get("group") or not m.get("reference"):
        return None
    plain = lambda t: re.sub(r"[\u2018\u2019\u02bc`\u00b4]", "'", re.sub(r"[\u2010-\u2013]", "-", t))
    names = [re.sub(r"'s?$", "", plain(n).strip()) for n in m.get("names") or [] if n]
    if any(n and n not in plain(m["reference"]) for n in names):
        return "name"
    return "number" if len(names) == 2 == len(m["names"]) and (m.get("listed") or 0) > 2 else None


def citelink(doc):
    got, version = cited(doc)
    did = f"version {version} compared {got['citations']} citations with {len(got['references'])} reference entries"
    if not got["references"]:
        if not any(HEADING.match(t) for t in doc.paras):
            return [], "no reference list in this document, so nothing to match", []
        raise NotRun("citelink found no reference list in this document")
    out, undecided, seen = [], [], set()
    start = min((i for i in (place(doc.paras, r["raw"])[0] for r in got["references"]) if i is not None), default=len(doc.paras))
    for m in got["matches"]:
        years = [str(m.get(k) or "") for k in ("year", "refYear")]
        off = m["status"] == "matched" and (other_name(m) or ("year" if all(re.match(r"\d{4}", y) for y in years) and years[0][:4] != years[1][:4] else None))
        if m["status"] == "matched" and not off or not m["raw"] or m["raw"] in seen:
            continue
        seen.add(m["raw"])
        para, find = place(doc.paras, m["raw"], [i for i in range(len(doc.paras)) if i < start or "notes" in doc.parts[i]])
        if m["status"] == "no_match":
            out.append(finding("CITE-XREF-01", "should", para, find, "citelink finds no entry in the reference list for this citation",
                               "A cited work needs an entry; a different spelling or year in one of the two places looks the same.",
                               f"citelink {version}: {m['raw']!r} matched none of {len(got['references'])} entries"))
        elif off:
            out.append(finding("CITE-YEAR-01" if off == "year" else "CITE-XREF-01", "should", para, find, f"the {off} in this citation differs from its entry in the reference list" if off != "number" else
                               f"this citation names two authors, its entry in the reference list {m['listed']}",
                               "One of the two is wrong, or the entry of another work is missing: open the work itself.", f"citelink {version}: {m['raw']!r} fits best with {str(m['reference'])[:120]!r}"))
        else:
            undecided.append(f"{m['raw']}: {m['status']}, nearest entry {str(m['reference'])[:80]!r}")
    for r in got["references"]:
        if not r["cited"]:
            para, find = place(doc.paras, r["raw"])
            out.append(finding("CITE-XREF-01", "should", para, docxtext.cut_at_word(find, 120), "citelink finds no citation of this entry in the text",
                               "An entry nobody cites is left over, or its citation is spelled differently.", f"citelink {version}: entry {r['raw'][:120]!r}"))
    return out, did, undecided


def referencecheck(doc):
    refs, _ = cited(doc)
    url, version = library("referencecheck")
    with_doi = [{"n": n, "doi": r["doi"]} for n, r in enumerate(refs["references"]) if r["doi"]]
    undecided = [f"no DOI, not checked: {r['raw'][:90]}" for r in refs["references"] if not r["doi"]]
    if not refs["references"] and any(HEADING.match(t) for t in doc.paras):
        raise NotRun("citelink found no entries in the reference list")
    if not with_doi:
        return [], f"{len(undecided)} reference entries, none with a DOI: nothing could be looked up", undecided
    got = call(["node", ".mjs", REF_CODE, url], with_doi, 850, "referencecheck")
    if len(got) != len(with_doi):
        raise NotRun(f"referencecheck answered for {len(got)} of {len(with_doi)} entries")
    out, silent = [], 0
    for g in sorted(got, key=lambda x: x["n"]):
        r, ret, eoc = refs["references"][g["n"]], g["ret"].get("retraction") or {}, g["eoc"]
        para, find = place(doc.paras, r["raw"])
        if ret.get("verdict") in ("flagged", "disputed"):
            out.append(finding("CITE-RETRACTED-01", "must", para, docxtext.cut_at_word(find, 120),
                               f"referencecheck: {ret.get('retractionType') or 'retraction'}" + (" (the sources disagree)" if ret["verdict"] == "disputed" else ""),
                               "A retracted or withdrawn work may only be cited as such: open the notice and decide.",
                               f"referencecheck {version}, {r['doi']}: {ret.get('retractionDate')}, notice {ret.get('retractionNoticeUrl')}, source {ret.get('source')}"))
        elif ret.get("verdict") != "clean" or not g["ret"].get("complete"):
            silent += 1
            undecided.append(f"could not check {r['doi']} for retraction: {g['ret'].get('failed') or g['ret'].get('sourcesUnavailable')}")
        for i in eoc.get("issues") or []:
            out.append(finding("CITE-RETRACTED-01", "should", para, docxtext.cut_at_word(find, 120), "referencecheck: expression of concern", "Open the notice and decide whether the citation can stand.",
                               f"referencecheck {version}, {r['doi']}: {i.get('description')}"))
        if eoc.get("failed") or eoc.get("complete") is False:
            undecided.append(f"could not check {r['doi']} for an expression of concern: {eoc.get('failed') or eoc.get('sourcesUnavailable')}")
    if silent == len(with_doi) and not out:   # with something found, that is passed on, and what stayed open is named below
        raise NotRun("no source answered for any DOI: " + undecided[-1][:200])
    return out, f"version {version} looked up {len(with_doi)} DOIs of {len(refs['references'])} reference entries; no answer about a retraction for {silent}", undecided


def main(tool, argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc", required=True)
    ap.add_argument("--json")
    ap.add_argument("--emit-edits", help="accepted like in the other checkers; these tools propose no change, so nothing is written")
    ap.add_argument("--offline", action="store_true", help="contact no server: referencecheck then does not run")
    a = ap.parse_args(argv)
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    try:
        if a.offline and tool == "referencecheck":
            raise NotRun("the run was asked to contact no server (--no-fetch)")
        found, did, undecided = {"effectcheck": effectcheck, "citelink": citelink, "referencecheck": referencecheck}[tool](docxtext.Doc(a.doc))
    except NotRun as e:
        print(f"NOT RUN: {e}")
        return 2
    if a.json:
        Path(a.json).write_text(json.dumps({"tool": tool, "did": did, "findings": found, "undecided": undecided}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{tool}: {len(found)} finding(s), {len(undecided)} it could not decide; {did}")
    for f in found:
        print(f"  para {f['para']} {f['find'][:70]!r}: {f['what']} | {f['evidence'][:200]}")
    return 0
