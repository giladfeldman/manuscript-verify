"""Write ISSUES.md from FINDINGS-FINAL.yaml: every finding with its place, evidence, correction and the edit that delivers it, so the
report cannot drift from the copies. Run it after the last build of the copies and before `open_read.py delivered`.

--head is a Markdown file you write: title, files read (full paths), source of truth and provenance class, what was NOT checked.
COVERAGE.md and the block of the stages are copied in unchanged after its first line. Run it again when a stage changes.
Usage: python make_issues.py --out reads --head issues-head.md --delivery A-AI.docx.delivery.json B-AI.docx.delivery.json --waive waive.yaml --to ISSUES.md"""
import argparse
import json
import os
import re
import sys
import yaml

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "bin"))
import open_read as R   # noqa: E402
import stage_gate as S   # noqa: E402

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--out", required=True)
ap.add_argument("--head", required=True)
ap.add_argument("--delivery", nargs="+", help="leave out for a report without copies")
ap.add_argument("--waive")
ap.add_argument("--to", required=True)
a = ap.parse_args()
load = lambda f: yaml.safe_load(open(f, encoding="utf-8"))
F, waive, fold = load(os.path.join(a.out, "FINDINGS-FINAL.yaml")), (load(a.waive) or {}) if a.waive else {}, R.folded(a.out)
edits = [(i, i) for p in a.delivery or [] for i in json.load(open(p, encoding="utf-8"))["edits"]]
c = lambda t, n=600: re.sub(r"\s+", " ", str(t)).strip()[:n]
head = open(a.head, encoding="utf-8").read().strip().split("\n", 1)
o = [head[0], "", open(os.path.join(a.out, "COVERAGE.md"), encoding="utf-8").read().strip(), "", head[1].strip() if len(head) > 1 else "", ""]
if os.path.isfile(S.record(a.out)):
    o[3:3] = ["", S.block(a.out)]
none = []
for sev, title in (("must", "Must fix"), ("should", "Should fix"), ("nice", "Minor")):
    fs = [f for f in F["findings"] if f["severity"] == sev]
    o += [f"## {title} ({len(fs)})", ""]
    for f in fs:
        by = set()
        for x in f["actions"]:
            for q in x["places"]:
                got = R.delivering(q, f, x, edits, fold)
                by.update(got)
                if a.delivery and not got and q not in waive and x.get("id") not in waive:
                    none.append(q)
        o += [f"**{f['id']}** {'(question for the authors, a comment) ' if f['ship'] == 'comment' else ''}{c(f['claim'], 2000)}", "", f"- Where: {c(f['where'])}",
              f"- Printed: \u201c{c(f['quote'], 300)}\u201d", f"- Evidence: {c(f['evidence'])}", f"- Correction: {c(f['fix'])}", f"- Delivered by: {', '.join(sorted(by)) or ('see the reason below' if a.delivery else 'this report only')}", ""]
if waive:
    o += ["## Places where nothing was changed in the documents, and why", "", *(f"- {k}: {v}" for k, v in waive.items()), ""]
o += ["## Reported by a reader and refuted", "", *(f"- {r['id']}: {c(r.get('finding', ''), 300)} Why not: {c(r['reason'], 500)}" for r in F.get("refuted") or [])]
open(a.to, "w", encoding="utf-8", newline="\n").write("\n".join(o) + "\n")
print(f"{a.to}: {len(F['findings'])} findings" + (f"; NO EDIT YET for {len(none)} places: {', '.join(none[:12])}" if none else ""))
sys.exit(1 if none else 0)
