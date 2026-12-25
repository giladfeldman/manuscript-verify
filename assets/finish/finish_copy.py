"""Everything a review copy needs after redline.py, in the order that works. Each pass was written because a page render or a
gate caught the fault it repairs.

  format_new_tables    tables redline inserted: 9 pt, single spaced, full width
  plain_inserted_runs  colour inherited from a red placeholder
  style_inserted       line spacing, indent, inherited bold; subscripts and italics of statistics; a zero page margin
  swap_figures         (with --figures) picture swaps as tracked changes, then its own --check
  empty_headings       empty paragraphs that carry a Heading style -> Normal, tracked
  check_invariants     reject-all == base; accept-all text written to --accepted
  apa_bounded          leading zeros in the accept-all text (needs --accepted)

Usage: python finish_copy.py BASE.docx COPY.docx --accepted accepted.txt [--figures figures.yaml --source-root DIR] [--apa-allow "text of an accepted paragraph"]
Exit 0 only when every pass and check passed; the copy may not be handed over otherwise. Run it on a fresh redline copy, once."""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(script, *args):
    p = subprocess.run([sys.executable, script, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    print((p.stdout + p.stderr).rstrip(), flush=True)
    return p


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
    if os.path.realpath(a.base) == os.path.realpath(a.copy):
        sys.exit("the copy is the base file: refused")
    f = lambda n: os.path.join(HERE, n)
    swap = os.path.join(HERE, "..", "swap_figures.py")
    steps = [(f(n), a.copy, a.base) for n in ("format_new_tables.py", "plain_inserted_runs.py", "style_inserted.py")]
    if a.figures:
        steps += [(swap, a.copy, a.figures, "--source-root", a.source_root), (swap, "--check", a.base, a.copy, a.figures, "--source-root", a.source_root)]
    steps += [(f("empty_headings.py"), a.copy), (f("check_invariants.py"), a.base, a.copy, a.accepted)]
    for s in steps:
        if run(*s).returncode:
            sys.exit(f"STOPPED at {os.path.basename(s[0])}: do not hand this copy over")
    p = run(f("apa_bounded.py"), "--check-text", a.accepted)
    wrong = [x for x in p.stdout.splitlines() if "APA leading zero wrong" in x and not any(w in x for w in a.apa_allow)]
    if wrong or p.returncode and "paragraph(s) with" not in p.stdout:
        sys.exit(f"STOPPED at apa_bounded.py: {len(wrong)} paragraph(s) to correct")
    print("finish_copy: all passes and checks done")


if __name__ == "__main__":
    main()
