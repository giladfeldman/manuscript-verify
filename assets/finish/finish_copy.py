"""Everything a review copy needs after redline.py, in the order that works. Each pass was written because a page render or a
gate caught the fault it repairs.

  format_new_tables    tables redline inserted: 9 pt, single spaced, full width
  plain_inserted_runs  colour inherited from a red placeholder
  style_inserted       line spacing, indent, inherited bold; subscripts and italics of statistics; a zero page margin
  swap_figures         (with --figures) picture swaps as tracked changes, then its own --check
  empty_headings       empty paragraphs that carry a Heading style -> Normal, tracked
  preservation         undoing the tool's changes gives back every property, link, picture and part of the base
  check_invariants     reject-all == base; accept-all text written to --accepted
  apa_bounded          leading zeros in the accept-all text (needs --accepted)

Usage: python finish_copy.py BASE.docx COPY.docx --accepted accepted.txt [--figures figures.yaml --source-root DIR] [--apa-allow "text of an accepted paragraph"]
Exit 0 only when every pass and check passed; the copy may not be handed over otherwise. The passes work on a temporary file that
takes the copy's place at the very end, so a run that stops leaves the copy as redline.py wrote it. Run it once per redline copy; a
second run on a finished copy is refused."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid

import yaml

from check_invariants import is_input

HERE = os.path.dirname(os.path.abspath(__file__))


def run(script, *args):
    p = subprocess.run([sys.executable, script, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    print((p.stdout + p.stderr).rstrip(), flush=True)
    return p


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def record(copy):
    """The delivery record redline.py keeps beside its copy, or {} when there is none."""
    try:
        with open(copy + ".delivery.json", encoding="utf-8") as f:
            r = json.load(f)
        return r if isinstance(r, dict) else {}
    except (OSError, ValueError):
        return {}


def named(figures):
    """The picture files a figures.yaml names."""
    try:
        with open(figures, encoding="utf-8") as f:
            spec = yaml.safe_load(f)
    except (OSError, yaml.YAMLError):
        return []                              # swap_figures says what is wrong with it
    rows = spec.get("figures", spec) if isinstance(spec, dict) else spec
    return [str(e["new_png"]) for e in rows or [] if isinstance(e, dict) and e.get("new_png")]


def note_finished(copy):
    """Tell the record what the finished file is. Its time stays: other checks compare it with the run's later files."""
    rec, path = record(copy), copy + ".delivery.json"
    if rec:
        t = os.stat(path)
        rec["finished_sha256"] = digest(copy)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rec, f, indent=1)
        os.utime(path, ns=(t.st_atime_ns, t.st_mtime_ns))


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base")
    ap.add_argument("copy")
    ap.add_argument("--accepted", required=True)
    ap.add_argument("--figures")
    ap.add_argument("--source-root", default=".")
    ap.add_argument("--apa-allow", action="append", default=[], help="words of a paragraph that keeps its zeros (text accepted at Stage 1)")
    a = ap.parse_args()
    if is_input(a.copy, a.base):
        sys.exit("the copy is the base file: refused")
    pictures = [os.path.join(a.source_root, m) for m in named(a.figures)] if a.figures else []
    taken = is_input(a.accepted, a.base, a.copy, a.figures, *pictures)
    if taken or a.accepted.lower().endswith((".docx", ".docm", ".doc")):
        sys.exit(f"--accepted names a file that is only read ({taken or a.accepted}): refused. Give the name of a new text file")
    if digest(a.copy) == record(a.copy).get("finished_sha256"):
        sys.exit("this copy is already finished: refused. Make a fresh one with redline.py first")
    mine = uuid.uuid4().hex[:8]                # names nobody else has, so no file of yours is in the way
    work, text = f"{a.copy}.finishing-{mine}.docx", f"{a.accepted}.finishing-{mine}.txt"
    accepted, a.accepted = a.accepted, text
    shutil.copyfile(a.copy, work)
    try:
        passes(a, work)
        os.replace(text, accepted)
        try:
            os.replace(work, a.copy)
        except PermissionError:
            sys.exit(f"STOPPED: {a.copy} is open in another program. Close it and run this again; the copy is unchanged")
    finally:
        for left in (work, text):
            if os.path.exists(left):
                os.remove(left)
    note_finished(a.copy)
    print("finish_copy: all passes and checks done")


def passes(a, copy):
    """Every pass and check, on the file `copy`; SystemExit at the first that fails."""
    f = lambda n: os.path.join(HERE, n)
    swap = os.path.join(HERE, "..", "swap_figures.py")
    steps = [(f(n), copy, a.base) for n in ("format_new_tables.py", "plain_inserted_runs.py", "style_inserted.py")]
    if a.figures:
        steps += [(swap, copy, a.figures, "--source-root", a.source_root), (swap, "--check", a.base, copy, a.figures, "--source-root", a.source_root)]
    preserve = os.path.join(HERE, "..", "..", "engine", "tools", "preservation.py")
    steps += [(f("empty_headings.py"), copy), (f("check_invariants.py"), a.base, copy, a.accepted), (preserve, a.base, copy)]
    for s in steps:
        if run(*s).returncode:
            sys.exit(f"STOPPED at {os.path.basename(s[0])}: do not hand this copy over")
    p = run(f("apa_bounded.py"), "--check-text", a.accepted)
    wrong = [x for x in p.stdout.splitlines() if "APA leading zero wrong" in x and not any(w in x for w in a.apa_allow)]
    if wrong or p.returncode and "paragraph(s) with" not in p.stdout:
        sys.exit(f"STOPPED at apa_bounded.py: {len(wrong)} paragraph(s) to correct")


if __name__ == "__main__":
    main()
