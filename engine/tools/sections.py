"""Where each section of a manuscript starts and ends, read from its headings."""
import re


HEADINGS = {
    "abstract": r"abstract",
    "introduction": r"introduction|literature review|background",
    "method": r"materials?\s+and\s+methods?|methods?",
    "results": r"results?|findings",
    "discussion": r"(?:general\s+)?discussions?",
    "conclusion": r"conclusions?|(?:concluding|closing) remarks",
    # Boundary-only: no layer targets these, and every one of them ends the section above.
    "references": r"references?|bibliography|works cited|reference list",
    "appendix": r"appendix(?:\s+[a-z0-9]+)?|appendices|supplementary(?:\s+\w+)?",
    "acknowledgements": r"acknowledge?ments?|author note|funding|conflicts? of interest"
                        r"|data availability|transparency statement|open science",
}


HEADING_PREFIX = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+|[ivxlc]+\.\s+)?", re.I)


REFERENCE_ENTRY = re.compile(
    r"^(?:(?:van|von|de|del|della|di|da|dos|du|le|la|el|ter|ten|bin|mac|mc)"
    r"(?:\s*['‘’]t)?(?:\s+(?:der|den|de|het|la|le))?[\s'‘’]*)?"
    r"[A-Z][A-Za-z'’\-]+,\s+[A-Z]\.")


LOCATOR = re.compile(r"https?://|doi\.org|psycnet\.apa\.org|\bdoi:\s*10\.")


def sections(paras):
    """{name: (start, end)} for the sections this document actually has.

    A section a document does not have is ABSENT from the mapping rather than empty, so a
    layer that needs it can say "this document has no Discussion heading, so nothing was
    examined" instead of examining nothing and reporting no findings.
    """
    # A DOCUMENT'S TITLE IS NOT A SECTION HEADING. A supplementary whose first non-empty
    # paragraph is the word "Supplementary" matches the appendix pattern and would make the
    # whole document one appendix, so every target section would be "absent".
    #
    # THE FIRST NON-EMPTY PARAGRAPH, not "the first three": a short manuscript can put its
    # Abstract heading at index 2. Exactly one paragraph is the title.
    title = next((i for i, t in enumerate(paras) if t.strip()), None)
    found = []
    for i, t in enumerate(paras):
        if i == title:
            continue
        s = HEADING_PREFIX.sub("", t.strip().rstrip(".:").strip()).lower()
        if len(s) > 40:
            continue
        for name, pat in HEADINGS.items():
            if re.fullmatch(pat, s):
                found.append((i, name))
                break
    out = {}
    for n, (i, name) in enumerate(found):
        end = found[n + 1][0] if n + 1 < len(found) else len(paras)
        # A heading repeated — a table of contents line and then the section itself —
        # keeps whichever span holds the most REVIEWABLE text. Comparing raw spans instead
        # picks whichever happens to run to the end of the file, which on a document with
        # no References heading is the reference list.
        if name not in out or len(offerable(paras, (i + 1, end))) > len(
                offerable(paras, out[name])):
            out[name] = (i + 1, end)
    return out


MIN_PARA = 120


def offerable(paras, span):
    """[(index, text)] — the paragraphs of `span` a wording edit could sensibly apply to."""
    lo, hi = span
    return [(i, paras[i]) for i in range(lo, min(hi, len(paras)))
            if len(paras[i].strip()) >= MIN_PARA
            and not (REFERENCE_ENTRY.match(paras[i].strip())
                     and LOCATOR.search(paras[i]))]
