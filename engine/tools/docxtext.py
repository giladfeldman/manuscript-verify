"""Every part of a .docx that carries visible manuscript text — and a manifest saying so.

WHY THIS EXISTS
    All three Stage-2/3 tools read `word/document.xml` and nothing else. A statistic in a
    FOOTNOTE, an ENDNOTE, a HEADER, a FOOTER or a TEXT BOX was invisible to every check,
    and the run still printed "0 findings" and passed its gate. That is the exact failure
    this project exists to make impossible: not a wrong answer, an unasked question.
    A document's footnotes may be empty, so that nothing is lost and nobody notices, while
    a supplementary with thousands of paragraphs carries numbers that were never read.
    supplementary is a different story: 2112 paragraphs, 147 of them carrying numbers, and
    it had never been run through the pipeline at all.

TWO GUARANTEES

    1. ORDER IS FIXED, AND document.xml COMES FIRST. Paragraph indices 0..N-1 keep meaning
       exactly what they meant before this module existed, so every stored regression
       baseline stays valid. New parts are appended after.

    2. THE MANIFEST IS PART OF THE RESULT. `Doc.manifest` records every part read and how
       many paragraphs it contributed, and every part that EXISTS but was skipped. A
       caller prints it next to its findings, so "0 findings" can never be confused with
       "never looked". A reader that silently returns less is how a green run stops
       meaning anything.

PART-AWARENESS IS THE CALLER'S JOB TOO
    `Doc.parts` names the part of each paragraph, parallel to `Doc.paras`. Any check with
    a look-back or look-forward window MUST clamp it to the paragraph's own part — a
    footnote must never be allowed to govern a body statistic, and a header's running
    title must never bound a table note's scope. `part_span()` gives those bounds.
"""
import re, zipfile
from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

# Deliberate order. document.xml FIRST -- see guarantee 1.
_FIXED = ["word/document.xml", "word/footnotes.xml", "word/endnotes.xml"]
_NUMBERED = re.compile(r"^word/(header|footer)(\d*)\.xml$")


def part_names(z):
    """Every text-bearing part present, in the fixed order."""
    names = set(z.namelist())
    out = [p for p in _FIXED if p in names]
    for kind in ("header", "footer"):
        matches = [n for n in names if _NUMBERED.match(n) and n.startswith(f"word/{kind}")]
        out += sorted(matches, key=lambda n: int(_NUMBERED.match(n).group(2) or 0))
    return out


def paragraph_elements(root):
    """The `w:p` ELEMENTS a reader of the accepted document sees, in document order.

    THREE THINGS THIS DELIBERATELY DROPS, each of which would otherwise corrupt a count:
    THREE THINGS THIS DELIBERATELY DROPS, each of which would otherwise corrupt a count:

    * `mc:Fallback` subtrees. A text box is stored twice -- a modern `mc:Choice` and a
      legacy `mc:Fallback` holding the SAME words -- so reading both counts every text
      box's content twice, which would inflate coverage and let a genuinely missing
      paragraph look present.
    * separator and continuationSeparator notes. Word puts a boilerplate rule at the top
      of every footnote area; they are not content and there is one per section.
    * `w:delText`. Text deleted under tracked changes is not visible in the accepted
      document, so a checker that read it would report statistics the author has already
      removed. `tracked_changes()` counts them separately instead -- dropping them from
      the text is right, dropping them from the REPORT is not. (That one is a property of
      reading `w:t` only, below.)

    WHY THIS RETURNS ELEMENTS AND DOES NOT MUTATE THE TREE.
    redline.py has to WRITE these paragraphs back, so it cannot be handed a tree whose
    legacy text-box copy has already been deleted -- that would silently drop the fallback
    from the author's file. And the tool that APPLIES an edit must enumerate paragraphs
    exactly as the tools that RAISE one do, or `occurrence: N` addresses two different
    paragraphs and an edit can land inside `mc:Fallback`, which Word never renders.
    """
    # ANCESTRY, NOT `id()`. lxml creates element proxies on demand, so the id() of a proxy
    # is not a stable identity for the node behind it: a set of ids collected in one pass
    # does not reliably match the proxies handed out by the next.
    def dropped(p):
        for anc in p.iterancestors():
            if anc.tag == f"{MC}Fallback":
                return True
            if (anc.tag in (f"{W}footnote", f"{W}endnote")
                    and anc.get(f"{W}type") in ("separator", "continuationSeparator")):
                return True
        return False

    return [p for p in root.findall(f".//{W}p") if not dropped(p)]


# A `w:br`, a `w:cr` and a `w:tab` ARE CHARACTERS THE READER SEES. Contributing nothing for
# them fuses words across lines and cells: a name followed by a line break and an ORCID, or
# a table note "Effect = r<br>CIL = lower bounds", reads as "rCIL", and a check then
# "corrects" a defect that is not there. An extraction that loses a change hands work back;
# an extraction that INVENTS one writes into the manuscript.
#
# THE SEPARATOR IS ONE CHARACTER SO EVERY OFFSET STAYS AN OFFSET. `paragraph_runs`,
# `redline.paragraph_atoms` and `notation.check_italics` all index into what this function
# returns; a multi-character or zero-character rendering would put them in a string nobody
# else builds. `w:lastRenderedPageBreak` is deliberately NOT here: it is Word's layout
# cache, not the author's content, and it moves whenever the document is repaginated.
SEPARATORS = {f"{W}br": "\n", f"{W}cr": "\n", f"{W}tab": "\t"}

#: EVERY WAY WORD SPELLS "OFF" IN AN `ST_OnOff` ATTRIBUTE. The schema admits `0`/`1`,
#: `false`/`true` AND `off`/`on`. Testing only the first two would read a character style
#: carrying `<w:i w:val="off"/>` as ITALIC; `off` is what Word 2003-era templates write and
#: what a converted document carries.
#:
#: `none` IS NOT `ST_OnOff` and is here anyway, because `preservation` treats it as off and
#: two readers disagreeing about one document is worse than one being generous about a
#: value the schema does not define.
OFF_VALUES = frozenset({"0", "false", "off", "none"})


def on_off(el, default=True):
    """Is this `ST_OnOff` element ON? `None` means absent, which is `default`."""
    if el is None:
        return default
    return (el.get(f"{W}val") or "true").strip().lower() not in OFF_VALUES


def paragraph_text(p):
    """THIS paragraph's own visible text — not its descendants'.

    `.//w:t` reaches into everything below, and a paragraph HOSTING a text box holds the
    modern `mc:Choice` and the legacy `mc:Fallback` copies of the box's words. Reading them
    all would give the host those words twice, while `paragraph_elements` also enumerates
    the Choice's inner paragraph in its own right.

    A phantom copy would shift every later anchor, since `occurrence` counts MATCHES, and
    would make `redline.paragraph_atoms` refuse the host outright.

    A text box's words are not lost by this: its own paragraphs are enumerated separately,
    which is where an edit to them belongs.
    """
    out = []
    for t in p.iter(f"{W}t", f"{W}br", f"{W}cr", f"{W}tab"):
        nested = False
        for anc in t.iterancestors():
            if anc is p:
                break
            # A BREAK INSIDE A `w:del` IS DELETED CONTENT and this function reads the
            # document as accepted.
            # `w:moveFrom` IS REJECTED CONTENT TOO: Word records a MOVE as a `w:moveFrom`
            # where the text was and a `w:moveTo` where it went, and the ACCEPTED view
            # keeps the second and drops the first, exactly as for `w:del`/`w:ins`.
            if anc.tag in (f"{W}p", f"{MC}Fallback", f"{W}del", f"{W}moveFrom"):
                nested = True
                break
        # A SEPARATOR IS A CHARACTER ONLY INSIDE A RUN. `w:pPr/w:tabs/w:tab` is a tab STOP
        # DEFINITION (the paragraph's ruler, not its text) and `p.iter` reaches it like
        # anything else. Counting it puts a phantom tab at the head of table-of-contents
        # lines, and `redline.paragraph_atoms`, which walks runs, then refuses every edit
        # there as "paragraph structure not understood".
        if not nested and (t.tag == f"{W}t" or t.getparent().tag == f"{W}r"):
            out.append(t.text or "" if t.tag == f"{W}t" else SEPARATORS[t.tag])
    return "".join(out)


def paragraph_runs(p):
    """[(text, rPr, start)] for the runs belonging to THIS paragraph, in order.

    `start` is the run's offset inside `paragraph_text(p)`, so a check that finds
    something inside a run can say where it sits in the paragraph — which is what
    `occurrence` needs. Exactly the same exclusion rule as `paragraph_text`, because the
    two must agree: a walk that reached into nested paragraphs or the `mc:Fallback` copy
    would produce offsets pointing into a string nobody else builds.
    """
    out, off = [], 0
    for r in p.iter(f"{W}r"):
        nested = False
        for anc in r.iterancestors():
            if anc is p:
                break
            # `w:del` IS EXCLUDED HERE FOR THE SAME REASON `paragraph_text` EXCLUDES IT. A
            # deleted run holds `w:delText` and so produces no text, but a `w:br` inside it
            # would still count, and this function's whole contract is that its `start`
            # indexes the string `paragraph_text` returns.
            if anc.tag in (f"{W}p", f"{MC}Fallback", f"{W}del", f"{W}moveFrom"):
                nested = True
                break
        if nested:
            continue
        # THE SAME SEPARATORS `paragraph_text` READS, IN DOCUMENT ORDER WITHIN THE RUN.
        # These two must agree to the character: `start` is documented as an offset into
        # `paragraph_text(p)`, and a run that skipped a `w:br` its sibling text counted
        # would put every later offset one character short — silently, and only in the 52
        # paragraphs of this pair that carry one.
        text = "".join(c.text or "" if c.tag == f"{W}t" else SEPARATORS[c.tag]
                       for c in r if c.tag in SEPARATORS or c.tag == f"{W}t")
        if text:
            out.append((text, r.find(f"{W}rPr"), off))
            off += len(text)
    return out


def _visible_paragraphs(root):
    """Paragraph texts, in document order, as a reader of the accepted document sees them."""
    return [paragraph_text(p) for p in paragraph_elements(root)]


def matches(text, find):
    """Every start offset of `find` in `text`, non-overlapping, left to right.

    Public because THREE tools must agree on it: the emitter that numbers a finding's
    occurrence, redline which resolves that number back to a character offset, and
    the merge step which decides whether two edits collide. A private copy in any of them is
    how the paragraph-universe defect happened the first time.
    """
    out, at = [], 0
    while True:
        j = text.find(find, at)
        if j < 0:
            return out
        out.append(j)
        at = j + len(find)


def occurrence_of(paras, i, find, at=None):
    """Which MATCH redline.py must be told to use for a finding in paragraph `i`.

    A MATCH, NOT A PARAGRAPH. Counting paragraphs makes a statistic printed TWICE IN ONE
    PARAGRAPH unaddressable: both findings get `occurrence: 1`, and the merge step, seeing two
    edits with an identical key, folds the second into the first and stamps the survivor
    "FOUND INDEPENDENTLY BY 2 CHECKS": a lost finding and a fabricated corroboration.
    `at` is the character offset of the finding's own match within paragraph `i`. A
    checker that walks matches has it (`m.start()`); one that does not may omit it and
    gets the FIRST match in that paragraph, which is what it meant anyway — but two of its
    findings in one paragraph will then collide, so an emitter must say so rather than let
    them merge.

    Returns None when `find` is not in paragraph `i`, or when `at` is not the start of a
    match there -- a caller bug, never a default. An emitter that gets None must report the
    finding as unanchored rather than guess.
    """
    if not find or i is None or not isinstance(i, int) or not (0 <= i < len(paras)):
        return None
    here = matches(paras[i], find)
    if not here:
        return None
    if at is None:
        rank = 1
    elif at in here:
        rank = here.index(at) + 1
    else:
        return None
    return sum(len(matches(t, find)) for t in paras[:i]) + rank


def resolve(paras, find, occurrence=1):
    """(paragraph, start) of the `occurrence`-th match of `find`, or None.

    The INVERSE of `occurrence_of`, and the one implementation of it: redline applies an
    edit here, the merge step decides collisions here, and a test that wants to know where an
    edit lands asks here. Three private copies of this arithmetic is how the two paragraph
    universes came about; one of them counting paragraphs while another counted matches
    would be the same defect with a new face.
    """
    seen = 0
    for i, t in enumerate(paras):
        hits = matches(t, find)
        if seen + len(hits) >= occurrence:
            return i, hits[occurrence - seen - 1]
        seen += len(hits)
    return None


def hits_of(paras, find):
    """Every paragraph index containing `find` -- what an `all: true` edit would reach.

    An emitter may only ask for `all: true` when the check actually flagged every one of
    these. Grouping repeated findings into one document-wide edit would rewrite
    occurrences the checker had examined and EXONERATED.
    """
    return [i for i, t in enumerate(paras) if find and find in t]


def anchor_fields(paras, row):
    """The anchoring fields one finding's edit must carry, or None if it cannot be placed.

    ONE FINDING, ONE PLACE. Emitters used to group findings sharing an anchor into a single
    `all: true` edit, which redline applies to EVERY body paragraph containing that string.
    That rewrites occurrences the checker itself examined and cleared (a correct statistic
    vindicated by its own table note, rewritten because others were flagged) and defeats
    every per-occurrence exemption. It also means a comment-only group puts a comment on
    the first paragraph and nothing on the others.

    So each finding now names its own occurrence, and `all: true` is left to hand-written
    edits. None means the anchor is not in the paragraph the finding names, which the
    caller must report as unanchored rather than default to the first match in the file.

    `row["at"]`, when the check recorded it, is the offset of THIS finding's match inside
    that paragraph — the difference between addressing one of two identical statistics in
    a sentence and addressing whichever comes first.
    """
    occ = occurrence_of(paras, row.get("para"), row.get("find"), row.get("at"))
    return None if occ is None else {"occurrence": occ}


class Anchors:
    """Hands every finding its own address, and refuses to hand out one address twice.

    An ADDRESS is (anchor, occurrence): what redline resolves and what the merge step keys
    on. Two edits sharing one is not a duplicate, it is a LOST FINDING: the merge step reads
    the second as independent corroboration of the first and deletes it.

    A check that walks matches should record `row["at"]` and gets a distinct address for
    each. One that cannot say which match it means gets `None` and a reason, which the
    emitter must report as REPORT-ONLY rather than emit.
    """

    def __init__(self, paras):
        self.paras = paras
        self.taken = set()
        # Every row this class re-anchored, as (check, paragraph asked for, paragraph
        # used). A caller that wants to say so in its log reads it; nothing depends on it.
        self.replaced_anchors = []

    def _placeable(self, want):
        """The paragraph a finding whose own span is gone should be commented on.

        The one it NAMED if that paragraph exists and has text — a note whose definition
        list has moved is still a fact about that note — otherwise the first paragraph in
        the document, which is where a finding about the document as a whole belongs.
        """
        n = len(self.paras)
        if isinstance(want, int) and 0 <= want < n and self.paras[want].strip():
            return want
        order = ([j for j in range(want, n)] if isinstance(want, int) and 0 <= want < n
                 else []) + list(range(n))
        for j in order:
            if self.paras[j].strip():
                return j
        return None

    def _span(self, text, limit=80):
        """A leading substring of a paragraph, cut on whitespace so it stays readable."""
        t = text.strip()
        if len(t) <= limit:
            return t
        cut = t[:limit]
        return (cut[:cut.rstrip().rfind(" ")] if " " in cut.rstrip() else cut).strip()

    def _relocate(self, row):
        """Re-anchor a finding whose own span is not there, IN PLACE. None if impossible.

        WHY THIS EXISTS: a finding whose `find` string is not in the paragraph it names
        would otherwise be dropped from the edits file and only printed as REPORT-ONLY,
        which means it reaches the LOG and not the author, and no count notices because the
        finding was never an edit.

        The finding is COMMENTED, never corrected: the span its replacement was computed
        against is not there, so any `replace` is unappliable by construction, and a
        `block` anchored to a paragraph chosen by this function would insert text in a
        place nobody chose. Both are dropped and `what` says the finding was moved, what
        it was looking for, and why, so an author reading the comment can tell a located
        finding from a relocated one. A comment adds nothing to the text.
        """
        j = self._placeable(row.get("para"))
        if j is None:
            return None
        anchor = self._span(self.paras[j])
        f = anchor_fields(self.paras, {"para": j, "find": anchor, "at": 0})
        if f is None:
            return None
        wanted, asked = row.get("find"), row.get("para")
        row["find"] = anchor
        row["replace"] = None
        row["block"] = None
        # THE PARAGRAPH MOVES WITH THE ANCHOR. Emitters cite `r["para"]` in the edit's
        # `source_ref`, and `provenance.unquoted` OPENS the document and requires the quote
        # on the paragraph named, so the old index would refuse the very edit this
        # relocation exists to ship.
        row["para"] = j
        where = (f"anchored to the whole of paragraph {j}" if j == asked
                 else f"anchored to paragraph {j}")
        row["what"] = (f"{row.get('what') or ''} [RELOCATED: the text this finding "
                       f"addresses ({(wanted or '')[:60]!r}) is not in paragraph "
                       f"{asked}, so it is {where} as a comment rather than dropped. No "
                       f"correction is proposed here: the span a replacement would be "
                       f"applied to is not in the document.]").strip()
        self.replaced_anchors.append((row.get("check"), asked, j))
        return f

    def fields(self, row):
        """(fields, reason_it_cannot_be_placed) — exactly one of the two is None."""
        f = anchor_fields(self.paras, row)
        if f is None and row.get("at") is not None:
            # AN OFFSET THAT DOES NOT LAND ON THE ANCHOR IS A CALLER BUG, and the right
            # answer to it is the behaviour we had before offsets existed — the first
            # match in the paragraph — not the loss of the finding. A check computing an
            # offset against something other than the paragraph (NOT-ITALIC-01 measures
            # within a single RUN) must not thereby stop reaching the author.
            f = anchor_fields(self.paras, dict(row, at=None))
        if f is None:
            # NOT A DROP. See `_relocate`: a finding whose span is gone becomes a comment
            # on the paragraph it is about, because a must-severity finding that lives
            # only in a log has not reached the author.
            f = self._relocate(row)
        if f is None:
            return None, "the anchor is not in the paragraph the finding names"
        # THE `what` IS PART OF THE ADDRESS, because the merge step keeps it. Two DIFFERENT
        # findings about one span are ordinary, and merge collapses them into one comment
        # carrying BOTH sentences. What must never coexist is two INDISTINGUISHABLE edits
        # (same anchor, instance and sentence), which merge cannot tell from corroboration.
        # `option` IS PART OF THE ADDRESS TOO: two members of one `choice` group over one
        # span are the same finding offering two ANSWERS, distinguishable only by it.
        key = (row.get("find"), f["occurrence"], row.get("what"), row.get("option"))
        if key in self.taken:
            return None, ("another finding already says exactly this about exactly this "
                          "instance, and this check does not record which match it means")
        self.taken.add(key)
        return f, None


def tracked_changes(root):
    """(insertions, deletions) still unaccepted in this part.

    Counted from PARSED ELEMENTS, never from a substring search: counting '<w:ins' in the
    raw XML returns table-border elements too (`w:insideH`, `w:insideV`) and reported 38
    tracked changes in a document that had none.
    """
    return len(root.findall(f".//{W}ins")), len(root.findall(f".//{W}del"))


class Doc:
    """paras / parts / part_index run parallel; manifest explains how they were built."""

    def __init__(self, path):
        self.path = path
        self.paras, self.parts, self.part_index = [], [], []
        self.manifest, self.ins, self.dele = [], 0, 0
        z = zipfile.ZipFile(path)
        present = set(part_names(z))
        for name in part_names(z):
            root = etree.fromstring(z.read(name))
            n_ins, n_del = tracked_changes(root)
            self.ins += n_ins
            self.dele += n_del
            texts = _visible_paragraphs(root)
            for k, t in enumerate(texts):
                self.paras.append(t)
                self.parts.append(name)
                self.part_index.append(k)
            self.manifest.append({"part": name, "paragraphs": len(texts),
                                  "non_empty": sum(1 for t in texts if t.strip()),
                                  "insertions": n_ins, "deletions": n_del})
        # Parts that exist in the package but carry no text still get a manifest line, so
        # the report distinguishes "this document has no footnotes" from "footnotes were
        # not read". Those are different facts and only one of them is reassuring.
        for name in sorted(n for n in z.namelist()
                           if re.match(r"^word/(footnotes|endnotes|comments)\.xml$", n)
                           and n not in present):
            self.manifest.append({"part": name, "paragraphs": 0, "non_empty": 0,
                                  "insertions": 0, "deletions": 0})

    def span(self, i):
        """(start, end) of the part containing paragraph i — the clamp for any window."""
        part = self.parts[i]
        start = i - self.part_index[i]
        end = start
        while end < len(self.parts) and self.parts[end] == part:
            end += 1
        return start, end

    def manifest_lines(self):
        out = [f"parts read: {len(self.manifest)}"]
        for m in self.manifest:
            note = "   <- present but EMPTY" if not m["non_empty"] else ""
            out.append(f"  {m['part']:<24} paragraphs={m['paragraphs']:>5} "
                       f"non-empty={m['non_empty']:>5}{note}")
        if self.ins or self.dele:
            out.append(f"  UNACCEPTED TRACKED CHANGES: {self.ins} insertion(s), "
                       f"{self.dele} deletion(s) — the text checked is the ACCEPTED "
                       f"version (HYGIENE-TRACKCHANGES-01)")
        return out


def paragraphs(path):
    """Flat paragraph list. Same contract the three tools already had, wider coverage."""
    return Doc(path).paras
