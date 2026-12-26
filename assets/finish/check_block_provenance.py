"""A preview, before redline.py runs, of the numbers inside block INSERTS (paragraphs and table cells added with
`block: {op: insert}`). redline.py checks them itself and more strictly: there a number must be in the quoted line, or in the
`derivation`, or on a line the `derivation` cites as FILE:LINE; one that is merely somewhere in a named file does not count.
Here every number printed by an insert must appear, as its own token, in the edit's quoted source line
or its `derivation`, or (for identifiers such as ORCIDs, DOIs and page ranges, which the
token rule splits at hyphens) as the same whole identifier in an evidence file the edit names in
`source_ref` or `evidence`. Usage: python check_block_provenance.py --root DIR edits1.yaml [edits2.yaml ...]
Exit 1 if any token is unaccounted for."""
import os
import re
import sys
import yaml
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "engine", "tools"))
from provenance import NUMBER, MINUS, inserted_text   # noqa: E402


def plain(t):
    """One minus sign, and no thousands comma: the token rule cuts `1,299` into 1 and 299."""
    return re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t.translate(MINUS))


ROOT = "."
if "--root" in sys.argv:
    ROOT = sys.argv.pop(sys.argv.index("--root") + 1)
    sys.argv.remove("--root")


def named_files(e):
    """Text of every existing file path mentioned in source_ref / evidence (relative to --root)."""
    out = []
    for f in re.findall(r"[A-Za-z][\w./ -]*?\.(?:txt|csv|md)", " ".join(str(e.get(k) or "") for k in
                                                                ("source_ref", "evidence"))):
        f = os.path.join(ROOT, f.strip())
        if os.path.isfile(f):
            t = open(f, encoding="utf-8").read()
            out.append(plain(t.replace(",", " , ") if f.endswith(".csv") else t))   # a cell border is no thousands comma
    return " ".join(out)


def printed(t, where):
    """APA drops the zero of a proportion: `.08` in the text is `0.08` in the output, and the other way round."""
    other = re.sub(r"^(-?)0(?=\.)", r"\1", t) if re.match(r"-?0\.", t) else re.sub(r"^(-?)(?=\.)", r"\g<1>0", t)
    # not inside a longer number, not half of `1,299`, not with its minus dropped (the dash of 299-308 is none)
    return any(re.search(r"(?<!\d)(?<!\.)" + r"(?<![^\w]-)(?<!^-)" * (x[0] != "-") + re.escape(x) + r"(?!\d|\.\d)", where) for x in (t, other))


def in_files(s, m, files):
    """The number m of the inserted text s stands in the named files as itself: `12.4` is not in `112.45`. A number inside an identifier (DOI,
    ORCID, address) counts when the whole identifier is there."""
    if printed(m.group(), files) or (m.group()[0] == "-" and s[:m.start()][-1:].isalnum() and printed(m.group()[1:], files)):   # 299-308 is no minus
        return True
    a, b = s.rfind(" ", 0, m.start()) + 1, (s + " ").find(" ", m.end())
    word = s[a:b].strip(".,;:()[]").removeprefix("https://doi.org/")
    return "=" not in word and bool(re.search(r"[A-Za-z/]|\d-\d.*-", word)) and bool(re.search(r"(?<![\w.])" + re.escape(word) + r"(?!\w|\.\d)", files))


bad = 0
for path in sys.argv[1:]:
    for e in yaml.safe_load(open(path, encoding="utf-8")):
        spec = e.get("block") or {}
        if spec.get("op") != "insert":
            continue
        evidence = " ".join(str(e.get(k) or "") for k in ("source_quote", "derivation"))
        evidence = plain(evidence)
        toks = [(s, m) for s in (plain(x) for x in inserted_text(spec)) for m in NUMBER.finditer(s)]
        files = named_files(e)
        miss = sorted({m.group() for s, m in toks if not printed(m.group(), evidence) and not in_files(s, m, files)})
        status = "OK" if not miss else "MISSING " + " ".join(miss)
        print(f"{path}  {e['id']}: {len(toks)} number tokens, {status}")
        bad += bool(miss)
sys.exit(1 if bad else 0)
