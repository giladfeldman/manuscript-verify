"""The list of stages of a run: what has to be done at this depth, what was done, and what was not.

`open_read.py prepare --depth ...` writes the list, O/stages.yaml, with every stage open; `open_read.py delivered` reads it.

  list    --out O                                   the stages and their state
  read    --out O STAGE [--part N]                  the rules of a stage, in parts; each part holds a code word in two halves
  done    --out O STAGE --words W --evidence FILE [FILE ...] --what "what was done"
  na      --out O STAGE --words W --reason "why this paper does not need it"
  notdone --out O STAGE --reason "why, and what was done in its place"      stays open; the report says why
  copies  --out O COPY-AI.docx [COPY2-AI.docx]      the copies as they are now, one per Word file of the run, in its order
                                                    (a file that needs no copy: name the source)
  depth   --out O DEPTH --reason "why"              change the depth; the report says so
  block   --out O                                   the lines for the report, also written to O/STAGES.md
  check   --out O                                   exit 0 when nothing is open

Long runs lose stages in five ways, and each rule here answers one: a rule file is opened with a cut (code words), one line of a plan
stands for many stages (one entry each), a by-product counts as the stage (code looks into the Word files for new pictures), a later
round undoes a finished stage (a stage marked `fresh` goes stale when text or pictures of a copy change), and the report says only
what was done (`delivered` wants the block in the report).

It proves that a stage was claimed, with files that exist. It cannot judge whether the work was good.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path[:0] = [x for x in (HERE, os.path.join(SKILL, "engine", "tools")) if x not in sys.path]
import config        # noqa: E402
import docxtext      # noqa: E402

DEPTHS = ("quick", "standard", "deep", "prepare")
READS = {"quick": 2, "standard": 3, "deep": 4, "prepare": 4}
PART = 14000
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
V = "{urn:schemas-microsoft-com:vml}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
RN = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
WORD = (".docx", ".docm")
KEYS = {"id", "depth", "what", "evidence", "required", "fresh", "probe", "copies", "how", "rules"}
FRESH = {True: "text or pictures", "pictures": "a picture", "findings": "a must-fix finding"}


class Refused(Exception):
    pass


def read_yaml(p):
    with open(p, encoding="utf-8") as fh:
        return yaml.load(fh, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))


def now():
    return datetime.datetime.now().isoformat(timespec="minutes")


def sha(b):
    return hashlib.sha256(b).hexdigest()


# ---------------------------------------------------------------- the list
def stages(depth=None):
    """Every stage up to this depth. The user's own file (setting `stages`) adds stages, or replaces one of the same id."""
    out, own = {}, config.get("stages")
    for f in [os.path.join(SKILL, "checks", "stages.yaml"), *([os.path.expanduser(own)] if own else [])]:
        if not os.path.isfile(f):
            raise Refused(f"the list of stages is missing: {f}")
        try:
            listed = read_yaml(f) or []
        except yaml.YAMLError as e:
            raise Refused(f"{f} cannot be read: {' '.join(str(e).split())[:200]}") from None
        if not isinstance(listed, list) or not all(isinstance(s, dict) for s in listed):
            raise Refused(f"{f} is a list of stages, in the form of checks/stages.yaml")
        for s in listed:
            bad = {"id", "depth", "what", "evidence"} - set(s) or set(s) - KEYS
            if bad or s["depth"] not in DEPTHS or s.get("fresh", True) not in FRESH or not (s.get("how") or s.get("rules")):
                raise Refused(f"{f}: stage {s.get('id')!r}: " + (f"check the key(s) {', '.join(sorted(bad))}" if bad else f"depth is one of {', '.join(DEPTHS)}, fresh is true, pictures or findings, and `how` or `rules` says what to do"))
            out[s["id"]] = {**s, "from": os.path.dirname(os.path.abspath(f))}
    return [s for s in out.values() if depth is None or DEPTHS.index(s["depth"]) <= DEPTHS.index(depth)]


def rule_text(st):
    """What to do in this stage: `how`, and whole files or one section of a file (`file.md#start of a heading`)."""
    out = [f"STAGE {st['id']}: {st['what']}\nEvidence: {st['evidence']}\n" + (f"\n{st['how']}\n" if st.get("how") else "")]
    for r in st.get("rules") or []:
        f, _, sec = r.partition("#")
        f = os.path.expanduser(f)
        p = next((x for x in (os.path.join(st["from"], f), os.path.join(SKILL, f)) if os.path.isfile(x)), None)
        if not p:
            raise Refused(f"stage {st['id']}: the rule file {f} is missing")
        t = open(p, encoding="utf-8").read()
        if sec:
            lines = t.split("\n")
            at = [k for k, x in enumerate(lines) if re.match(r"#+ ", x) and x.lstrip("# ").startswith(sec)]
            if len(at) != 1:
                raise Refused(f"stage {st['id']}: {len(at)} headings of {f} begin with {sec!r}")
            level = lambda x: len(x) - len(x.lstrip("#"))                                                          # noqa: E731
            end = next((k for k in range(at[0] + 1, len(lines)) if re.match(r"#+ ", lines[k]) and level(lines[k]) <= level(lines[at[0]])), None)
            t = "\n".join(lines[at[0]:end])
        out.append(f"\n===== {r}\n{t}")
    return "\n".join(out)


def parts(st, salt):
    """[(text, first half, second half)]. One half of the word stands inside the text and one at its end, so neither `head` nor `tail` shows both."""
    t, out = rule_text(st), []
    for i in range(0, len(t), PART):
        x = t[i:i + PART]
        h = sha((salt + st["id"] + x).encode())
        lines = x.split("\n")
        lines.insert(len(lines) // 4 + int(h[8:12], 16) % max(1, len(lines) // 2), f"[code word, first half: {h[:4]}]")
        out.append(("\n".join(lines), h[:4], h[4:8]))
    return out


def words(st, salt):
    return "-".join(x + y for _, x, y in parts(st, salt))


# ---------------------------------------------------------------- the record of a run
def record(out):
    return os.path.join(out, "stages.yaml")


def load(out):
    if not os.path.isfile(record(out)):
        raise Refused(f"{record(out)} is missing: `open_read.py prepare` writes it")
    return read_yaml(record(out))


def save(out, d):
    with open(record(out) + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
        yaml.safe_dump(d, fh, allow_unicode=True, sort_keys=False, width=10000)
    os.replace(record(out) + ".tmp", record(out))


def begin(out, depth, base):
    """A new list, every stage open. `base`: the documents of the manuscript, main text first."""
    S = stages(depth)
    for s in S:
        rule_text(s)   # a rule file that is missing shows now and not at the end of the run
    save(out, {"depth": depth, "salt": os.urandom(4).hex(), "started": now(), "base": [os.path.abspath(x) for x in base], "copies": [], "stages": {s["id"]: {"status": "open"} for s in S}})
    return S


# ---------------------------------------------------------------- the Word files
def drawn(docx):
    """(tag, text or name, bytes, deleted?, inserted?) for every piece of text and picture in order, in the text, notes, headers and footers."""
    with docxtext.open_docx(docx) as z:
        names = set(z.namelist())
        for n in ["word/document.xml", *sorted(x for x in names if re.fullmatch(r"word/(footnotes|endnotes|header\d*|footer\d*)\.xml", x))]:
            rels = f"word/_rels/{os.path.basename(n)}.rels"
            rel = {r.get("Id"): r for r in docxtext.read_part(z, rels)} if rels in names else {}
            for x in docxtext.read_part(z, n).iter(W + "p", W + "t", M + "t", A + "blip", V + "imagedata", C + "chart"):
                over = {a.tag for a in x.iterancestors()}
                if MC + "Fallback" in over:   # the second drawing that Word keeps for old programs
                    continue
                gone, new = bool({W + "del", W + "moveFrom"} & over), bool({W + "ins", W + "moveTo"} & over)
                if x.tag in (W + "p", W + "t", M + "t"):
                    yield "text", (x.text or "") if x.tag != W + "p" else "\n", b"", gone, new
                    continue
                i = x.get(RN + "embed") or x.get(RN + "link") or x.get(RN + "id")
                if not i:
                    continue
                r = rel.get(i)
                if r is None:
                    yield "picture", "(no file)", b"no file", gone, new
                    continue
                t = r.get("Target") or ""
                p = t.lstrip("/") if t.startswith("/") else os.path.normpath("word/" + t).replace("\\", "/")
                yield "picture", os.path.basename(t), b"linked or missing: " + t.encode() if r.get("TargetMode") == "External" or p not in names else z.read(p), gone, new


def pictures(docx):
    return [(n, sha(b), gone, new) for kind, n, b, gone, new in drawn(docx) if kind == "picture"] if docx.lower().endswith(WORD) else []


def fingerprint(files, only_pictures=False):
    """What a reader sees with every change accepted. Comments, dates and ids do not count."""
    h = hashlib.sha256()
    for f in files:
        if not f.lower().endswith(WORD):
            h.update(open(f, "rb").read())
            continue
        for kind, n, b, gone, _ in drawn(f):
            if not gone and (kind == "picture" or not only_pictures):
                h.update(n.encode() if kind == "text" else b"\0picture" + sha(b).encode())
    return h.hexdigest()[:16]


def digest(out, x):
    """Checksum of an evidence file; of a folder its names and sizes. None when there is nothing in it."""
    p = os.path.join(out, x)
    if os.path.isfile(p):
        b = open(p, "rb").read()
        return sha(b)[:16] if b.strip() else None
    files = sorted((os.path.relpath(os.path.join(d, f), p), os.path.getsize(os.path.join(d, f))) for d, _, fs in os.walk(p) for f in fs)
    return sha(repr(files).encode())[:16] if any(n for _, n in files) else None


def shown(docx):
    """{(name, how many times it was shown before): checksum} of the pictures that a reader of the authors' file sees."""
    seen, out = {}, {}
    for n, s, gone, _ in pictures(docx):
        if not gone:
            seen[n] = seen.get(n, 0) + 1
            out[n, seen[n]] = s
    return out


def decisions(out, d):
    """({(document, picture, place): decision}, {document: new pictures}, problems) of FIGURES.yaml.

    One decision for every picture that the authors' files show: one entry for all places of a picture file, or one for each with `place: 1, 2, ...`.
    """
    f = os.path.join(out, "FIGURES.yaml")
    docs = {os.path.basename(b): shown(b) for b in d["base"]}
    want = {(doc, n, k) for doc, P in docs.items() for n, k in P}
    if not os.path.isfile(f):
        return {}, {}, [f"{f} is missing: a list with doc, media, decision (swap, delete, keep or add) and reason for each of {len(want)} picture(s)"] if want else []
    try:
        entries = read_yaml(f) or []
    except yaml.YAMLError as e:
        return {}, {}, [f"FIGURES.yaml cannot be read: {' '.join(str(e).split())[:200]}"]
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        return {}, {}, ["FIGURES.yaml is a list; each entry has doc, media, decision and reason"]
    M, added, bad = {}, {}, []
    for e in entries:
        doc, media, how = str(e.get("doc")), str(e.get("media")), e.get("decision")
        if how not in ("swap", "delete", "keep", "add"):
            bad.append(f"{doc}: {media}: decision is swap, delete, keep or add")
        elif not str(e.get("reason") or "").strip():
            bad.append(f"{doc}: {media}: '{how}' without a reason")
        if doc not in docs:
            bad.append(f"{doc} is no document of this run ({', '.join(docs)})")
        elif how == "add":
            added[doc] = added.get(doc, 0) + 1
        else:
            places = [k for k in sorted(want) if k[:2] == (doc, media) and e.get("place") in (None, k[2])]
            if not places:
                bad.append(f"{doc}: {media} is no picture of the authors' files" + (f" at place {e['place']}" if e.get("place") else ""))
            if any(k in M for k in places):
                bad.append(f"{doc}: {media} has two decisions; a picture file that stands in two places gets one for each, with `place: 1` and `place: 2`")
            M.update({k: how for k in places})
    return M, added, bad + [f"{k[0]}: {k[1]} has no decision" for k in sorted(want - set(M))]


def swapped(out, d):
    """Problems: the copies agree with FIGURES.yaml. Picture files in a folder are not yet pictures in the paper."""
    M, added, bad = decisions(out, d)
    if bad:
        return bad
    if (added or any(x != "keep" for x in M.values())) and not d["copies"]:
        return ["the copies are not named yet: `copies`"]
    for base, copy in zip(d["base"], d["copies"] or d["base"]):
        doc, was, here = os.path.basename(base), shown(base), pictures(copy)
        for s in sorted(set(was.values())):   # one picture file can stand in several places, so the places are counted
            mine = {k: M[(doc, *k)] for k, x in was.items() if x == s}
            name, stays = sorted(mine)[0][0], sum(x == "keep" for x in mine.values())
            left = sum(x[1] == s and not x[2] for x in here)
            struck = sum(x[1] == s and x[2] for x in here) - sum(x[1] == s and x[2] for x in pictures(base))
            if left > stays:
                bad.append(f"{doc}: {name} is marked '{next(x for x in mine.values() if x != 'keep') if stays < len(mine) else 'keep'}', but the copy still shows it" + (f" {left} times" if left > 1 else ""))
            elif left < stays:
                bad.append(f"{doc}: {name} is marked 'keep', but the copy no longer shows it")
            elif struck < len(mine) - stays:
                bad.append(f"{doc}: {name} is gone without a tracked deletion")
        n = sum(x == "swap" for k, x in M.items() if k[0] == doc) + added.get(doc, 0)
        new = sum(not x[2] and x[3] and x[1] not in was.values() for x in here)
        if new < n:
            bad.append(f"{doc}: {n} new picture(s) decided (swap or add), only {new} inserted as tracked changes")
    return bad


def marks(out, d):
    """The three things that make a stage stale when they change."""
    files, p = d["copies"] or d["base"], os.path.join(out, "FINDINGS-FINAL.yaml")
    must = [(f.get("claim"), f.get("fix")) for f in (read_yaml(p) or {}).get("findings") or [] if f.get("severity") == "must"] if os.path.isfile(p) else []
    return {True: fingerprint(files), "pictures": fingerprint(files, True), "findings": sha(repr(sorted(map(repr, must))).encode())[:16]}


# ---------------------------------------------------------------- the state of a stage
def state(st, e, d, out, fp):
    """(done | n/a | OPEN | STALE, why)"""
    if e.get("status") == "na":
        if st.get("required"):
            return "OPEN", "this stage can never be 'not applicable'"
        if st.get("copies") and any(x.lower().endswith(WORD) and not any(same_file(x, y) for y in d["base"]) for x in d["copies"]):
            return "OPEN", "the run makes copies, so this stage applies"
        if st.get("probe"):
            M, added, bad = decisions(out, d)
            new = bool(added) or "swap" in M.values() or st["probe"] == "swapped" and "delete" in M.values()
            if new or any(shown(b) for b in d["base"]) and (st["probe"] == "decisions" or bad):
                return "OPEN", "the paper has pictures" + ("" if st["probe"] == "decisions" else ", and FIGURES.yaml does not say that they all stay") + ", so this stage applies"
    elif e.get("status") != "done":
        return "OPEN", e.get("reason", "")
    if sha(rule_text(st).encode())[:16] != e.get("rules"):
        return "STALE", "the rules of this stage changed: read them again"
    if e["status"] == "na":
        return "n/a", e["reason"]
    gone = [x for x in e["evidence"] if not digest(out, x)]
    if gone:
        return "OPEN", "evidence missing or empty: " + ", ".join(gone)
    late = [x for x in e["evidence"] if digest(out, x) != e["sums"].get(x)]
    if late:
        return "STALE", "evidence changed after the stage was entered: " + ", ".join(late)
    if st.get("fresh") and e.get("text") != fp.get(st["fresh"]):
        return "STALE", f"{FRESH[st['fresh']]} changed after this stage: do it again for what changed"
    bad = {"decisions": lambda: decisions(out, d)[2], "swapped": lambda: swapped(out, d), "drawn": lambda: decisions(out, d)[2]}.get(st.get("probe"), list)()
    if bad:
        return "OPEN", f"{len(bad)} problem(s): " + "; ".join(bad[:3])
    return "done", e["what"]


def table(out):
    """[(id, state, why, reason given?)] for every stage of this depth, also one that was taken out of the list since."""
    d = load(out)
    S = stages(d["depth"])
    try:
        fp = marks(out, d)
    except (OSError, ValueError, KeyError, docxtext.DocxRefused):   # a file that cannot be read makes nothing fresh
        fp = {}
    T = []
    for s in S:
        e = d["stages"].get(s["id"]) or {"status": "open"}
        T.append((s["id"], *state(s, e, d, out, fp), bool(e.get("status") == "open" and e.get("reason"))))
    every, here = {s["id"]: s for s in stages()}, {s["id"] for s in S}
    for k, e in d["stages"].items():
        if k not in every:
            T.append((k, "OPEN", "this stage stood in the list of this run and is no longer in the list of stages", False))
        elif k not in here:   # the run began at a greater depth: what it left out stays visible
            s, why = state(every[k], e, d, out, fp)
            cut = d["depth_changes"][-1]
            T.append((k, s, why, True) if s in ("done", "n/a") else (k, "OPEN", e.get("reason") or f"left out when the run was cut from {cut['from']} to {cut['to']}", True))
    n, need = plain_reads(out), READS[d["depth"]]
    if n is not None and n < need:
        why = (d.get("reads") or {}).get("reason", "")
        T.append(("reads", "OPEN", why or f"{n} usable plain read(s); a {d['depth']} run has {need}", bool(why)))
    return T


def read_state(out):
    p = os.path.join(out, "state.json")
    return json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else {}


def plain_reads(out):
    """Blind reads of the manuscript: the usable ones once they are collected, else the ones that were started."""
    p, plain = os.path.join(out, "reads.yaml"), lambda R: [r for r in R if (r.get("kind") or "plain") == "plain"]
    if os.path.isfile(p):
        return sum(r.get("status") == "ok" for r in plain((read_yaml(p) or {}).get("reads") or []))
    s = read_state(out)
    return len(plain(s["reads"])) if "reads" in s else None


def block(out):
    """The lines the report has to carry, whatever the state: nobody has to ask what was left out."""
    d, T = load(out), table(out)
    left = [t for t in T if t[1] in ("OPEN", "STALE")]
    na = [t for t in T if t[1] == "n/a"]
    lines = [f"**Stages of a {d['depth']} run:** {sum(t[1] == 'done' for t in T)} of {len(T)} done" + (f", {len(na)} not applicable" if na else "") + (f", **{len(left)} NOT DONE**." if left else ".")]
    lines += [f"- NOT DONE: {i}: {why or 'no reason given'}" for i, _, why, _ in left]
    lines += [f"- Not applicable: {i}: {why}" for i, _, why, _ in na]
    lines += [f"- Depth changed from {x['from']} to {x['to']}: {x['reason']}" for x in d.get("depth_changes") or []]
    text = "\n".join(lines)
    with open(os.path.join(out, "STAGES.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text + "\n")
    return text


def same_file(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def verify(out, copies, report):
    """(errors, is a stage open?) for `open_read.py delivered`. An open stage is allowed only with a reason and named in the report."""
    if not os.path.isfile(record(out)):
        if read_state(out).get("depth"):
            return [f"{record(out)} is gone; `prepare` wrote it, and this run cannot be judged without it"], True
        # prepared by a version before 1.2.0
        line = "Stages: not recorded"
        return ([] if line in report else [f"this run has no list of stages (an earlier version prepared it); write '{line}' in the report"]), True
    d = load(out)
    errs = []
    if copies:
        other = [c for c in copies if not any(same_file(c, x) for x in d["copies"])]
        extra = [x for x in d["copies"] if not any(same_file(x, y) for y in [*copies, *d["base"]])]
        if other or extra:
            errs.append("the list of stages is about other copies than the ones delivered; run `stage_gate.py copies`, then `list`")
    T = table(out)
    for i, s, why, given in T:
        if s in ("OPEN", "STALE") and not given:
            errs.append(f"stage {i} is {s}" + (f" ({why})" if why else "") + ": do it, or say why not with `stage_gate.py notdone`")
    if " ".join(block(out).split()) not in " ".join(report.split()):
        errs.append("the block in STAGES.md is missing in the report or was changed; copy it in unchanged")
    return errs, any(t[1] in ("OPEN", "STALE") for t in T)


# ---------------------------------------------------------------- the commands
def reason(a):
    if len(a.reason.strip()) < 20:
        raise Refused("--reason: one sentence that somebody else can check")
    return " ".join(a.reason.split())


def enter(a, d, st):
    if a.words != words(st, d["salt"]):
        raise Refused("wrong code words. Read every part of the rules in full (`read`), then give one word for each part, its two halves together, joined by '-'")
    e = {"status": a.cmd, "rules": sha(rule_text(st).encode())[:16], "at": now()}
    if a.cmd == "na":
        if st.get("required"):
            raise Refused("this stage can never be 'not applicable'")
        e["reason"] = reason(a)
        want = "n/a"
    else:
        if not a.evidence or len(a.what.strip()) < 20:
            raise Refused("--evidence (files) and --what (one sentence) are needed")
        if st.get("fresh") in (True, "pictures") and any(x.lower().endswith(WORD) for x in d["base"]) and not d["copies"] and not a.report_only:
            raise Refused("this stage is about the finished copies: name them first with `copies`, or pass --report-only when the run makes none")
        e["evidence"] = [os.path.relpath(x, a.out) if os.path.splitdrive(os.path.abspath(x))[0] == os.path.splitdrive(os.path.abspath(a.out))[0] else os.path.abspath(x) for x in a.evidence]
        own = [x for x in a.evidence if any(same_file(x, y) for y in (*d["base"], record(a.out)))]
        if own:
            raise Refused(f"{own[0]} shows nothing that was done in this run")
        e.update(what=" ".join(a.what.split()), sums={x: digest(a.out, x) for x in e["evidence"]})
        if st.get("fresh"):
            e["text"] = marks(a.out, d)[st["fresh"]]
        same = [k for k, v in d["stages"].items() if k != a.stage and set(v.get("evidence") or []) & set(e["evidence"])]
        if same:
            print(f"NOTE: this evidence also stands for {', '.join(same)}. It has to show each of these stages by itself.")
        want = "done"
    s, why = state(st, e, d, a.out, {st.get("fresh"): e.get("text")})
    if s != want:
        raise Refused(f"not accepted: {why}")
    d["stages"][a.stage] = e
    save(a.out, d)
    print(f"{a.stage}: {s}")


def run(a):
    d = load(a.out)
    if a.cmd in ("list", "check", "block"):
        T, text = table(a.out), block(a.out)
        print(text if a.cmd == "block" else "\n".join(f"{s:6} {i:18} {why[:300]}" for i, s, why, _ in T))
        left = [t[0] for t in T if t[1] in ("OPEN", "STALE")]
        if a.cmd == "check" and left:
            print(f"\nNOT FINISHED: {len(left)} of {len(T)} stages: {', '.join(left)}")
        return 1 if a.cmd == "check" and left else 0
    if a.cmd == "copies":
        if len(a.files) != len(d["base"]):
            raise Refused("one file for each document of the run, in this order: " + ", ".join(map(os.path.basename, d["base"])))
        for x in a.files:
            if not os.path.isfile(x):
                raise Refused(f"there is no file {x}")
            fingerprint([x])
        d["copies"] = [os.path.abspath(x) for x in a.files]
        save(a.out, d)
        return run(argparse.Namespace(cmd="list", out=a.out))
    if a.cmd == "depth":
        if a.stage not in DEPTHS or a.stage == d["depth"]:
            raise Refused(f"this is a {d['depth']} run; the others are {', '.join(x for x in DEPTHS if x != d['depth'])}")
        d.setdefault("depth_changes", []).append({"from": d["depth"], "to": a.stage, "reason": reason(a), "at": now()})
        d["depth"] = a.stage
        for s in stages(a.stage):
            d["stages"].setdefault(s["id"], {"status": "open"})
        save(a.out, d)
        return run(argparse.Namespace(cmd="list", out=a.out))
    by = {s["id"]: s for s in stages(d["depth"])}
    if a.cmd == "notdone" and a.stage == "reads":
        d["reads"] = {"reason": reason(a), "at": now()}
        save(a.out, d)
        return 0
    if a.stage not in by:
        raise Refused(f"no stage {a.stage!r} in a {d['depth']} run; its stages: {', '.join(by)}")
    st = by[a.stage]
    if a.cmd == "read":
        p = parts(st, d["salt"])
        if not 1 <= a.part <= len(p):
            raise Refused(f"this stage has {len(p)} part(s)")
        t, _, half = p[a.part - 1]
        print(f"{t}\n\n[end of part {a.part} of {len(p)} | code word, second half: {half}; the first half stands inside the text" + (f" | next: --part {a.part + 1}]" if a.part < len(p) else "]"))
    elif a.cmd == "notdone":
        d["stages"][a.stage] = {"status": "open", "reason": reason(a), "at": now()}
        save(a.out, d)
        print(f"{a.stage}: open, with a reason")
    else:
        enter(a, d, st)
    return 0


def main(argv=None):
    if argv is None:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    P = {n: sub.add_parser(n) for n in ("list", "read", "done", "na", "notdone", "copies", "depth", "block", "check")}
    for n, p in P.items():
        p.add_argument("--out", required=True)
        if n in ("read", "done", "na", "notdone", "depth"):
            p.add_argument("stage")
        if n in ("done", "na"):
            p.add_argument("--words", default="", help="the code words that `read` shows")
        if n in ("na", "notdone", "depth"):
            p.add_argument("--reason", default="")
    P["read"].add_argument("--part", type=int, default=1)
    P["done"].add_argument("--evidence", nargs="+", default=[])
    P["done"].add_argument("--what", default="")
    P["done"].add_argument("--report-only", action="store_true", help="the run makes a report and no copies")
    P["copies"].add_argument("files", nargs="+")
    a = ap.parse_args(argv)
    try:
        return run(a) or 0
    except (Refused, docxtext.DocxRefused) as e:
        print("REFUSED:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
