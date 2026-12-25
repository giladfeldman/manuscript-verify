#!/usr/bin/env python3
"""rule_lint.py - the skill's own rules may not contradict each other.

Why: rules that contradict each other, or a later decision, tend to sit in several files at once:

  CHOICE      shipping several repairs as a "choice group": there is one best answer, and it ships as a tracked change.
  RESOLVE     "never auto-resolve" a model disagreement / demote it to "Flag for your decision": one agent decides on the
              evidence, and the comment gives the disagreement and the resolution.
  DELIVERY    report-only by default while another line says every finding ships as a tracked change. One default:
              an -AI tracked-changes copy; --report-only opts out.
  TYPO        every replace edit needs source/source_ref/source_quote, which made typo fixes heavy. A mechanical fix is
              sourced by the sentence itself (source: document).

Rules the fixes must NOT break:
  KEEP-DECISION    an authors' decision is named as the authors' decision.
  KEEP-DISCUSSION  a Discussion owned by a co-author gets tracked changes only for facts and house rules.
  KEEP-PREREG      a pre-registered analysis is never withdrawn.

The measured engine:
  MODELS           the programs never stand alone: reads by two different models, or no verdict.
  READS            blind plain reads find the errors and code merges them; the prompt they get is the measured one (its
                   fingerprint is pinned: a change is re-measured before it ships).

Usage:  python rule_lint.py [--root <folder of the skill>]     exit 0 clean, 1 on any finding
        python rule_lint.py --self-test               both controls: planted bad text fires
                                                      every rule, clean text fires none
"""
import argparse
import glob
import hashlib
import os
import re
import shutil
import sys
import tempfile

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))   # the copy this file stands in

NEG_BEFORE = re.compile(
    r"(?i)\b(never|not|no|no longer|instead of|rather than|retired|without)\W+(?:\S+\W+){0,8}?choice.groups?")
RETIRED = re.compile(r"(?i)choice.groups? (are|is|were|was) (retired|gone|removed|replaced)")
CHOICE = re.compile(r"(?i)choice.groups?")

BANNED = [  # (rule, regex) - a sentence matching is a finding
    ("RESOLVE", re.compile(r"(?i)auto.?resolv")),
    ("RESOLVE", re.compile(r"(?i)demote\w*\W+(?:\S+\W+){0,3}?tier 3")),
    ("RESOLVE", re.compile(r"(?i)flag.for.(your.)?decision")),
    ("RESOLVE", re.compile(r"(?i)flagged decisions?")),
    ("DELIVERY", re.compile(r"(?i)\bverify-only\b")),
    ("DELIVERY", re.compile(r"(?i)never edits unless")),
    ("DELIVERY", re.compile(r"(?i)unless explicitly asked")),
    ("DELIVERY", re.compile(r"(?i)no files (changed|edited)")),
    ("DELIVERY", re.compile(r"(?i)instead of report-only")),
    ("DELIVERY", re.compile(r"(?i)report-only by default|default\W+(is\W+)?report-only")),
    ("DELIVERY", re.compile(r"(?i)mode:\W*report-only")),
    ("DELIVERY", re.compile(r"(?i)read-only (verification|by default|unless)")),
    ("DELIVERY", re.compile(r"(?i)--apply\W+appl")),
]

A = "['’]"  # straight or curly apostrophe
REQUIRED = [  # (rule, relative file, regex over whitespace-normalised text)
    ("DELIVERY", "SKILL.md", re.compile(r"`--report-only` writes the report alone")),
    ("TYPO", "SKILL.md", re.compile(
        r"(?i)mechanical fix \([^)]*\) that touches no digit, statistic, symbol, name or technical "
        r"term is sourced by the sentence itself - `source: document`")),
    ("KEEP-DECISION", "SKILL.md", re.compile(r"(?i)comment says it is the authors" + A + r" decision")),
    ("KEEP-DECISION", "references/mv-cross-model.md",
     re.compile(r"(?i)names it as the authors" + A + r" decision, in those words")),
    ("KEEP-DISCUSSION", "references/stage2-and-thesis-prep.md",
     re.compile(r"(?i)Discussion owned by a co-author:\*\* tracked changes only for contradicted facts, house rules")),
    ("KEEP-DISCUSSION", "SKILL.md",
     re.compile(r"(?i)outside a Discussion owned by a co-author, where a disputed rewrite goes to the Discussion review file")),
    ("KEEP-DISCUSSION", "references/mv-cross-model.md",
     re.compile(r"(?i)outside a Discussion owned by a co-author, where a disputed rewrite goes to the Discussion review file")),
    ("KEEP-PREREG", "SKILL.md",
     re.compile(r"(?i)pre-registered analysis is COMPLETED, never withdrawn")),
    ("READS", "SKILL.md", re.compile(r"start --out O --n 3` \(quick 2, deep/prepare 4\)")),
    ("READS", "SKILL.md", re.compile(r"`standard` does NOT hand-read the documents against the checklists")),
    ("READS", "SKILL.md", re.compile(r"R delivered\b.{0,120}: exit 0 or the run is not finished")),
]
REQUIRED += [  # the three steps of the item list and the original-article read
    ("ITEMS", "SKILL.md", re.compile(r"`build` refuses while one is unanswered")),
    ("ITEMS", "SKILL.md", re.compile(r"copy it unchanged to the top of ISSUES\.md, and claim no check beyond it")),
    ("ETA90", "SKILL.md", re.compile(r"Eta-squared takes the \*\*90% interval\*\*.{0,120}never relabel one to 95%")),
    ("ORIGINAL", "SKILL.md", re.compile(r"With `--target` one more read checks every statement about the original article")),
]
MODELS = {"reads by two models": "Blind reads by at least two different AI models are part of every run", "no reads, no verdict": "A run without these reads ends INCONCLUSIVE",
          "a silent program proves nothing": "The silence of a program is never evidence"}
REQUIRED += [("MODELS", "SKILL.md", re.compile("(?i)" + re.escape(x))) for x in MODELS.values()]
REQUIRED += [("MODELS", "references/mv-principles.md", re.compile(r"(?i)programs never stand alone"))]   # programs find little of what needs understanding; one model repeats its own misses
BRIEF, BRIEF_SHA = "references/open-read-brief.md", "db3d37c03b7fade2"  # whitespace-normalised


def fingerprint(text):
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()[:16]


def scanned(root):
    mv = root
    files = [os.path.join(mv, "SKILL.md")]
    for pat in ("references/*.md", "templates/*.md", "checks/*.md", "evals/*.json", "assets/*.md", "docs/*.md"):
        files += sorted(glob.glob(os.path.join(mv, pat)))
    files += [os.path.join(mv, "checks", "registry.yaml"), os.path.join(mv, "README.md")]
    return [f for f in files if os.path.isfile(f)]


def units(text):
    """(start line, sentence) pairs. Paragraphs are joined first, so a phrase wrapped across
    two lines is still one phrase; a new paragraph starts at a blank line or a list item."""
    para, start, out = [], 1, []
    def flush():
        if para:
            joined = " ".join(x.strip() for x in para)
            for sent in re.split(r"(?<=[.;!?])\s+", joined):
                out.append((start, sent))
    for n, line in enumerate(text.splitlines(), 1):
        new = not line.strip() or re.match(r"\s*([-*]|\d+\.)\s", line) or line.lstrip().startswith("#")
        if new:
            flush(); para = []; start = n
        if line.strip():
            if not para:
                start = n
            para.append(line)
    flush()
    return out


def lint(root):
    out = []
    for path in scanned(root):
        rel = os.path.relpath(path, root).replace("\\", "/")
        text = open(path, encoding="utf-8", errors="replace").read()
        for n, sent in units(text):
            for clause in re.split(r",\s+|\s+[-\u2014]\s+", sent):  # a negation counts in its own clause only
                if CHOICE.search(clause) and not (NEG_BEFORE.search(clause) or RETIRED.search(clause)):
                    out.append(f"CHOICE   {rel}:{n}: prescribes a choice group: {sent[:120]}")
                    break
            for rule in sorted({r for r, rx in BANNED if rx.search(sent)}):
                out.append(f"{rule:<8} {rel}:{n}: {sent[:120]}")
    for rule, rel, rx in REQUIRED:
        path = os.path.join(root, rel)
        text = open(path, encoding="utf-8", errors="replace").read() if os.path.isfile(path) else ""
        if not rx.search(re.sub(r"\s+", " ", text)):
            out.append(f"{rule:<8} {rel}: missing required rule /{rx.pattern[:80]}/")
    path = os.path.join(root, BRIEF)
    if not os.path.isfile(path) or fingerprint(open(path, encoding="utf-8").read()) != BRIEF_SHA:
        out.append(f"READS    {BRIEF}: not the measured prompt; re-measure, then update BRIEF_SHA")
    return out


SK, XM, S2 = ("SKILL.md", "references/mv-cross-model.md",
              "references/stage2-and-thesis-prep.md")
REF, REG = "references/x.md", "checks/registry.yaml"
GOOD = {
    SK: ("Every run delivers an -AI copy; `--report-only` writes the report alone.\n"
         "A mechanical fix (spelling) that touches no digit, statistic, symbol, name or technical\n"
         "term is sourced by the sentence itself - `source: document`.\n"
         "Decide on the source; outside a Discussion owned by a co-author, where a disputed rewrite goes\n"
         "to the Discussion review file, ship it. The comment says it is the authors' decision.\n"
         "A pre-registered analysis is COMPLETED,\n"
         "never withdrawn.\n"
         "`python R start --out O --n 3` (quick 2, deep/prepare 4).\n"
         "Then R delivered: exit 0 or the run is not finished.\n"
         "`standard` does NOT hand-read the documents against the checklists.\n"
         "`build` refuses while one is unanswered; copy it unchanged to the top of ISSUES.md, and claim no check beyond it.\n"
         "Eta-squared takes the **90% interval**: code recomputes; never relabel one to 95%.\n"
         "With `--target` one more read checks every statement about the original article.\n" + "".join(x + ".\n" for x in MODELS.values())),
    "references/mv-principles.md": "The programs never stand alone.\n",
    XM: ("the comment names it as the authors' decision, in those words. Ship it (outside a Discussion\n"
         "owned by a co-author, where a disputed rewrite goes to the Discussion review file).\n"),
    S2: "7. **Discussion owned by a co-author:** tracked changes only for contradicted facts, house rules and\n   duplicates.\n",
    REF: "One best change, never as a second tracked change or a choice group.\n\nChoice groups are retired.\n",
    REG: "change: ship the active one\n",
    BRIEF: open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references", "open-read-brief.md"),
                encoding="utf-8").read(),
}
# (expected rule, file, "+" append | "=" replace whole file, text)
CASES = [
    ("CHOICE", REF, "+", "\nShip both as a choice group; do not skip either.\n"),
    ("CHOICE", REF, "+", "\nWhen several fit, ship each as its own change in one choice\ngroup and ask the author to pick.\n"),
    ("CHOICE", REF, "+", "\n- ship EVERY one of them as its own tracked change in one choice group and ask the author to accept exactly one - never a reason to ship none.\n"),
    ("CHOICE", REG, "+", "  change: ship BOTH as a choice group.\n"),
    ("CHOICE", REF, "+", "\nDo not skip either, ship both as a choice group.\n"),
    ("DELIVERY", REF, "+", "\nIt edits the manuscript unless explicitly asked not to.\n"),
    ("DELIVERY", REF, "+", "\n--apply applies the fixes after the report instead of report-only.\n"),
    ("KEEP-DISCUSSION", XM, "=", "the comment names it as the authors' decision, in those words.\n"),
    ("RESOLVE", S2, "+", "\nDisagreements go to the\nco-author as flagged decisions, never auto-resolved.\n"),
    ("RESOLVE", XM, "+", "\nDemote it to Tier 3 and show every position.\n"),
    ("RESOLVE", REF, "+", "\n## Tier 3 - FLAG FOR YOUR DECISION\n"),
    ("DELIVERY", SK, "+", "\nDefault: report-only; read-only unless --apply.\n"),
    ("DELIVERY", SK, "+", "\n**Never edits unless asked.** Verify-only by default.\n"),
    ("DELIVERY", REF, "+", "\n**Mode:** report-only (no files changed) | --apply.\n"),
    ("DELIVERY", SK, "=", GOOD[SK].replace("`--report-only` writes the report alone", "reports")),
    ("TYPO", SK, "=", GOOD[SK].replace("that touches no digit, statistic, symbol, name or technical\nterm ", "")),
    ("KEEP-DECISION", XM, "=", GOOD[XM].replace("names it as the authors' decision, in those words", "shows the disagreement")),
    ("KEEP-DISCUSSION", S2, "=", "7. **Discussion owned by a co-author:** rewrite it freely.\n"),
    ("KEEP-PREREG", SK, "=", GOOD[SK].replace("never withdrawn", "withdrawn if needed")),
    ("READS", SK, "=", GOOD[SK].replace("--n 3`", "--n 1`")),
    ("READS", SK, "=", GOOD[SK].replace("exit 0 or", "ideally exit 0 or")),
    ("READS", SK, "=", GOOD[SK].replace("does NOT hand-read", "hand-reads")),
    ("ITEMS", SK, "=", GOOD[SK].replace("refuses while", "warns while")),
    ("ITEMS", SK, "=", GOOD[SK].replace(", and claim no check beyond it", "")),
    ("ETA90", SK, "=", GOOD[SK].replace("**90% interval**", "**95% interval**")),
    ("ORIGINAL", SK, "=", GOOD[SK].replace("one more read checks", "you may check")),
    *[("MODELS", SK, "=", GOOD[SK].replace(x, "Models may help")) for x in MODELS.values()],
    ("MODELS", "references/mv-principles.md", "=", "The programs are enough.\n"),
    ("READS", BRIEF, "+", "\nAlso check the reliabilities.\n"),
    (None, XM, "=", GOOD[XM].replace("authors'", "authors\u2019")),  # curly apostrophe: clean
]


def _plant(files):
    root = tempfile.mkdtemp(prefix="mv-rule-lint-")
    for rel, text in files.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
    return root


def _run(files):
    root = _plant(files)
    try:
        return lint(root)
    finally:
        if os.path.basename(root).startswith("mv-rule-lint-"):  # mkdtemp path made above
            shutil.rmtree(root)


def self_test():
    ok = True
    clean = _run(GOOD)
    print(f"control, clean text (incl. allowed negations): {len(clean)} findings (want 0)")
    for f in clean:
        print("  unexpected:", f)
    ok &= not clean
    for want, rel, mode, text in CASES:
        files = dict(GOOD)
        files[rel] = files.get(rel, "") + text if mode == "+" else text
        fired = {f.split()[0] for f in _run(files)}
        good = fired == ({want} if want else set())
        ok &= good
        print(f"{'ok ' if good else 'BAD'} want {want or 'nothing':<16} fired {sorted(fired)}  <- {text.strip()[:60]!r}")
    print("SELF-TEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    found = lint(a.root)
    for f in found:
        print(f)
    print(f"rule_lint: {len(found)} finding(s) in {len(scanned(a.root))} files")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
