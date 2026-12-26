"""Stages 2d and 7 — the exhibits themselves, not the sentences about them.

WHY THIS EXISTS
    Every check in this pipeline reads PARAGRAPHS. A table's caption is a paragraph, its
    cells are paragraphs, and its note is a paragraph — so all of these pass:

      * a caption with no table under it. The rebuild dropped the body and kept the
        title; the cross-reference resolves, the caption is present, the numbering has no
        gap, and COH-XREF-01 reports nothing. It confirms that Table 5 is CAPTIONED. It
        has never confirmed that Table 5 EXISTS.
      * a table with a heading row and no data.
      * a note describing a different table's columns, carried over by copy-paste.

    Nothing that reads only paragraphs ever reads a `w:tbl`, and the declared mapping of
    tables has to be checked here too, because both questions are about exhibits rather
    than prose.

STAGE 2d IS DECLARED, THEN CHECKED — CAPTION SIMILARITY WAS TRIED AND ABANDONED
    It called tables absent when they were present under new captions. So the
    mapping from each source table to its rebuild counterpart is written down by hand,
    and this tool enforces it: a source table missing from the inventory is a hard
    failure, a mapped counterpart that does not exist is a hard failure, and a table
    declared dropped without a reason is a hard failure. What a human must decide is
    decided by a human; what can then be checked mechanically is checked mechanically,
    every run.

CHECKS
    EXHIBIT-DUPNUM-01  two exhibits captioned with the same number (must)
    EXHIBIT-BODY-01    a caption with no table under it (must)
    EXHIBIT-EMPTY-01   a table with no data rows, or with nothing in any cell (must)
    EXHIBIT-NOTE-01    the note defines a column the table does not have (should — it
                       needs a human, because a note legitimately defines things that
                       are not columns)
    INVENTORY-MAP-01   the declared source -> rebuild mapping, both directions (must)

Usage:
    python exhibits.py --doc M.docx [--source ORIGINAL.docx --inventory inv.yaml]
                       [--json out.json] [--max-findings N]
"""
import argparse, json, os, re, sys
from collections import Counter


try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):   # a stream that cannot be reconfigured
    pass
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import docxtext                                                    # noqa: E402
import examined                                                  # noqa: E402
import provenance                                                # noqa: E402
# THE SAME CAPTION TEST COHERENCE USES, imported rather than rewritten. Two caption
# detectors would drift, and the day they disagree one tool reports a caption the other
# says is a cross-reference — with no way for a reader to tell which is right.
from coherence import XREF_RE, Xref, caption_label, normalise       # noqa: E402

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

# `M = mean`, `SD = standard deviation`. The right-hand side must be PROSE: `N = 1086`
# states a fact about the sample and promises no column, and `*p < .05` is not a
# definition at all. Both appear in almost every real table note, and treating either as
# a column promise would flag every well-formed table in the manuscript.
NOTE_DEF = re.compile(r"(?<![A-Za-z0-9])([A-Za-zα-ωΑ-Ωη²]{1,8}[₂²p]?)\s*=\s*"
                      r"([a-z][a-z \-']{2,40}?)(?=[,.;)]|\s+[A-Z]|$)")

# THE THREE SHAPES A TABLE CELL CARRYING A VALUE TAKES, used by the one-row heading rule
# in `check_exhibits`. Kept together because the rule is only right as a set: each on its
# own admits a heading row.
#   DECIMAL     -- a measurement: `.35`, `14.54`, `<.001`, `1,024`. A heading almost never
#                  prints one, and psychology's numbers almost always do.
#   LABELLED    -- a named statistic, which is how an integer-valued cell announces that
#                  it is data rather than a column index: `N = 204`, `d = 1`, `t = 2`.
#                  The `=` is the discriminator: "Study 1" and "Time 2" have none.
#   BARE_NUMBER -- a number that may be wrapped or decorated: `40`, `(40)`, `[.12]`,
#                  `4.51*`, `12 %`. Used only in the ALL-cells test, never alone.
DECIMAL = re.compile(r"\d[.,]\d|(?<![\w.,])[.,]\d")
LABELLED = re.compile(r"[A-Za-zα-ωΑ-Ω][A-Za-zα-ωΑ-Ω₂²\s-]{0,12}[=<>]\s*[(\[]?\s*[-+]?\d")
BARE_NUMBER = re.compile(r"[(\[]?\s*[<>=~+*†‡-]{0,3}\s*\d+(?:[.,]\d+)?\s*[)\]%*†‡]*")


class Findings:
    def __init__(self, document=None):
        # THE DOCUMENT'S NAME, so a finding whose correction is sourced from the manuscript
        # itself can cite it by name and paragraph. A citation reading "this document" is
        # not one the author can follow once the comment is exported or pasted.
        self.document = document or "this document"
        self.rows, self.checked, self.notes = [], Counter(), []
        # Explanations that take nothing away from the result, kept apart from `notes`,
        # which the coverage report reads as things NOT established.
        self.remarks = []
        # WHERE each check found its candidates — see `examined.py`.
        self.examined = examined.Examined()

    def add(self, check, severity, para, text, what, why, evidence, verify,
            label=None, find=None, replace=None, at=None, block=None,
            source=None, source_ref=None, source_quote=None,
            alternatives=None, layer=None, derivation=None,
            choice=None, option=None):
        # PROVENANCE, WHEN THIS FINDING PROPOSES A CHANGE. `source` / `source_ref` /
        # `source_quote` are what let a correction ship at all: redline refuses a `replace`
        # that cannot quote where its value came from. `layer` is the Word revision author,
        # set per FINDING and not per file, because one checker emits both the determinate
        # and the adjudicable kind. Named in `provenance.CARRIED`, and copied onto the edit
        # by `provenance.carry` — a field a checker sets and an emitter drops is data
        # written to nowhere, which passes every unit test there is.
        # `at` IS WHICH MATCH, and (find, occurrence) is an ADDRESS no two findings may
        # share -- see docxtext.Anchors. A check that walks matches passes `m.start()`;
        # one that cannot say which instance it means passes nothing and its second
        # finding in that paragraph is reported REPORT-ONLY instead of silently merged
        # into the first.
        self.rows.append(dict(check=check, severity=severity, para=para, text=text,
                              label=label, what=what, why=why, evidence=evidence,
                              verify=verify, find=find if find is not None else text,
                              replace=replace, at=at, block=block,
                              source=source, source_ref=source_ref,
                              source_quote=source_quote,
                              alternatives=alternatives, layer=layer,
                              # A COMPUTED VALUE HAS TO SAY HOW IT WAS COMPUTED. A
                              # renumbering's new number is in neither the text it
                              # replaces nor the quote, and `provenance.problems` refuses
                              # a correction it cannot find in its own evidence.
                              derivation=derivation,
                              choice=choice, option=option))

    def ran(self, check, n=1, para=None):
        """A CANDIDATE, AND WHERE IT WAS.

        A candidate count tells "found nothing" from "looked at nothing" only for a WHOLE
        CHECK. `para` is the missing unit, read by the coverage accounting. A site that
        cannot name a paragraph passes None and is counted as unplaced rather than
        credited to paragraph 0.
        """
        self.checked[check] += n
        self.examined.saw(check, para)

    def note(self, msg):
        self.notes.append(msg)

    def remark(self, msg):
        self.remarks.append(msg)


def _order(number):
    """Sort key for an exhibit number: 3 before 12, and `S2` after the plain numbers."""
    m = re.fullmatch(r"([A-Z]*)(\d+)", str(number))
    return (m.group(1), int(m.group(2))) if m else (str(number), 0)


class Exhibits:
    """Paragraphs, plus the table structure that runs alongside them.

    `tables[k]["first_para"]` indexes the SAME paragraph list every other tool in this
    project uses, so a finding here and a finding in coherence.py name the same place.
    """

    def __init__(self, path, paras, tables, captions, figure_at=None, unread=None):
        self.path, self.paras, self.tables, self.captions = path, paras, tables, captions
        # {paragraph index: how many images it holds}. A FIGURE'S BODY.
        self.figure_at = figure_at or {}
        # [(first, last paragraph)] of the tables this reader does not turn into rows: one
        # in a text box, or nested in a layout table's cell.
        self.unread_tables = unread or []

    def numbers(self, kind="Table"):
        """Every number the document CAPTIONS. Read from the captions, not from the tables
        a caption could be matched to: a caption that lost its table is exactly the exhibit
        an inventory has to account for."""
        return sorted({c["number"] for c in self.captions if c["kind"] == kind}
                      | {t["number"] for t in self.tables
                         if t["number"] is not None and t["kind"] == kind}, key=_order)


def _cells(tr):
    return ["".join(t.text or "" for t in tc.findall(f".//{W}t"))
            for tc in tr.findall(f"{W}tc")]


def _cell_paras(tbl, first_para):
    """[[  [paragraph index, ...] per cell ] per row ], or None if it cannot be trusted.

    Nothing else points INTO a table, but `tablecells.py` does, and a finding that cannot
    name the paragraph its value sits in cannot be anchored in the review copy.

    POSITIONAL, NOT BY ELEMENT IDENTITY. Every `w:p` in a table lives inside some
    `w:tc`, and the direct-child `w:tr`/`w:tc` walk visits them in document order, so the
    k-th paragraph of the table is the k-th paragraph of this walk. That is checked: if
    the walk does not account for every paragraph the table holds (a `w:sdt` wrapping a
    row is the way that happens), the map is REFUSED rather than returned shifted. A
    shifted map would put a correction in a neighbouring cell. lxml proxy identity is
    deliberately not used: see `docxtext.paragraph_elements`.
    """
    out, n = [], 0
    for tr in tbl.findall(f"{W}tr"):
        row = []
        for tc in tr.findall(f"{W}tc"):
            k = len(tc.findall(f".//{W}p"))
            row.append(list(range(first_para + n, first_para + n + k)))
            n += k
        out.append(row)
    return out if n == len(tbl.findall(f".//{W}p")) else None


def _document(path):
    with docxtext.open_docx(path) as z:
        return docxtext.read_part(z, "word/document.xml")


def read_exhibits(path):
    """Every table in document.xml, with the paragraph index it begins at.

    ONE LIMIT, STATED RATHER THAN DISCOVERED LATER: only word/document.xml is walked
    structurally. A table inside a text box, a header or an embedded part is read as
    paragraphs by docxtext, as it always was, but it is not one of these rows.
    """
    doc = docxtext.Doc(path)
    root = _document(path)
    # The same subtrees docxtext drops, dropped here too — otherwise the paragraph index
    # this returns is not the index every other tool means by it.
    for fb in root.findall(f".//{MC}Fallback"):
        fb.getparent().remove(fb)
    body = root.find(f"{W}body")
    # EACH PARAGRAPH CARRIES ITS OWN INDEX, from docxtext's enumeration. Counting along the
    # walk below gave a paragraph hosting a text box one place although docxtext also lists
    # the paragraphs inside the box, so every table after a text box was numbered too low.
    # The attribute lives in this private copy of the tree and is never written out.
    for i, p_el in enumerate(docxtext.paragraph_elements(root)):
        p_el.set("index", str(i))

    def structural(parent):
        """The body's children, LOOKING THROUGH a content control.

        `w:sdt` is how Word wraps a table produced by a template, a citation manager or a
        form field, and this walk read the body's direct children only — so a table inside
        one was invisible and its caption drew a must-severity "the reader is sent to a
        table that is not there" against a document where it plainly is. The wrapper
        contributes nothing to the paragraph index; its CONTENT is what the reader sees.
        (Ledger item 12.)
        """
        for el in (parent if parent is not None else []):
            if el.tag == f"{W}sdt":
                content = el.find(f"{W}sdtContent")
                yield from structural(content)
            elif el.tag == f"{W}customXml":
                yield from structural(el)
            else:
                yield el

    tables, idx, read = [], 0, []
    for el in structural(body):
        inner = el.findall(f".//{W}p")
        if el.tag == f"{W}p":
            idx = int(el.get("index")) + 1 + len(inner)
            continue
        n_p = len(inner)
        if inner:
            idx = int(inner[0].get("index"))
        if el.tag == f"{W}tbl":
            read.append(el)
            rows = [_cells(tr) for tr in el.findall(f"{W}tr")]
            # A CELL WITH NO TEXT IS NOT A CELL WITH NO CONTENT. A supplementary may wrap
            # every code screenshot in a table, so a rule that reads only w:t calls correct
            # exhibits empty.
            drawings = sum(len(el.findall(f".//{W}{t}"))
                           for t in ("drawing", "pict", "object"))
            tables.append({"first_para": idx, "n_paras": n_p, "rows": rows,
                           "drawings": drawings,
                           # PARALLEL TO `rows`, never merged into it: `rows` is what
                           # every stored regression baseline is computed from, and
                           # changing its shape would move findings that have not changed.
                           "cell_paras": _cell_paras(el, idx),
                           "caption": None, "caption_para": None, "number": None,
                           "kind": "Table", "note": None})
        idx += n_p

    unread = []
    for el in root.iter(f"{W}tbl"):
        at = [int(p_el.get("index")) for p_el in el.iter(f"{W}p")]
        if at and not any(el is r for r in read):
            unread.append((at[0], at[-1]))

    # WHERE THE IMAGES ARE, per paragraph. A figure's body is a `w:drawing` (or a legacy
    # `w:pict`, or an embedded `w:object`); without this, a dropped plot with its caption
    # intact would pass. Indices are docxtext's, so they mean what every other tool means.
    figure_at = {}
    for i, p_el in enumerate(docxtext.paragraph_elements(root)):
        n = sum(len(p_el.findall(f".//{W}{t}")) for t in ("drawing", "pict", "object"))
        if n:
            figure_at[i] = n

    # A NUMBER ALONE IN A CELL IS A LABEL OF THAT CELL. A design table can describe what
    # participants saw as "Table 1:", and nobody captions an exhibit there. A caption that
    # opens a cell in the first row of its own table still counts, and so does one with a title.
    inside = set()
    for tb in tables:
        first = {cell[0] for cell in (tb["cell_paras"] or [[]])[0] if cell}
        if tb["cell_paras"]:
            inside |= set(range(tb["first_para"], tb["first_para"] + tb["n_paras"])) - first

    captions = []
    for i, t in enumerate(doc.paras):
        if i in inside and re.fullmatch(r"\s*(?:Table|Figure)\s+S?\d+\s*[.:]?\s*", t):
            continue
        # A RUNNING HEADER OR A FOOTNOTE THAT READS LIKE A CAPTION IS NOT ONE. Tables and
        # images are read from the document part only, so a caption from another part could
        # never have a body here.
        if doc.parts[i] != "word/document.xml":
            continue
        s = t.strip()
        for kind in ("Table", "Figure"):
            lab = caption_label(kind, normalise(s))
            if lab is not None:
                # An int for a plain number, `"S1"` for a lettered one.
                captions.append({"para": i, "kind": kind, "text": s,
                                 "number": f"{lab[0]}{lab[1]}" if lab[0] else lab[1]})
                break

    by_para = {c["para"]: c for c in captions}
    claimed = set()
    for tb in tables:
        start, end = tb["first_para"], tb["first_para"] + tb["n_paras"]
        # A caption sits ABOVE its table in APA 7 and BELOW it in some journals' styles.
        # Look both ways, over NON-EMPTY paragraphs, so a blank spacer line between the
        # two does not hide the association.
        #
        # ONE CAPTION, ONE TABLE. If several tables claim one caption, one table's note is
        # read as describing another's columns, a finding manufactured by the association.
        cand = ([j for j in _nonempty_back(doc.paras, start, 3)
                 if j in by_para and j not in claimed]
                + [j for j in _nonempty_fwd(doc.paras, end, 2)
                   if j in by_para and j not in claimed])
        if cand:
            claimed.add(cand[0])
            c = by_para[cand[0]]
            tb.update(caption=c["text"], caption_para=c["para"], number=c["number"],
                      kind=c["kind"])
        for j in _nonempty_fwd(doc.paras, end, 2):
            if re.match(r"^\s*note[s]?\s*[.:]", doc.paras[j], re.I):
                tb["note"] = doc.paras[j].strip()
                # WHERE THE NOTE IS, not where the table starts: a finding anchored on the
                # note's text but naming `first_para` would not be found there and would be
                # relocated, which strips the repair.
                tb["note_para"] = j
                break
        # Word writers also put the note INSIDE the table, as a final full-width row.
        if tb["note"] is None and tb["rows"] and len(tb["rows"][-1]) == 1:
            last = tb["rows"][-1][0]
            if re.match(r"^\s*note[s]?\s*[.:]", last, re.I):
                tb["note"] = last.strip()
                # A note written as the table's own last row is a paragraph INSIDE the
                # table's span; the anchor resolves there.
                tb["note_para"] = None
    return Exhibits(path, doc.paras, tables, captions, figure_at, unread)


def _nonempty_back(paras, start, n):
    out, i = [], start - 1
    while i >= 0 and len(out) < n:
        if paras[i].strip():
            out.append(i)
        i -= 1
    return out


def _nonempty_fwd(paras, start, n):
    out, i = [], start
    while i < len(paras) and len(out) < n:
        if paras[i].strip():
            out.append(i)
        i += 1
    return out


def paras_of(ex, i, needle):
    """Where `needle` starts in paragraph `i`, or None when it is not there.

    `tb["note"]` is the paragraph STRIPPED, so an offset measured inside it is not an
    offset into the paragraph, and `(find, occurrence)` is an ADDRESS. Returning
    None rather than 0 makes "the anchor is not there" a fact the caller can act on
    instead of a silently wrong instance.
    """
    if i is None or i >= len(ex.paras):
        return None
    at = ex.paras[i].find(needle)
    return at if at >= 0 else None


def check_exhibits(ex, F):
    # TWO EXHIBITS UNDER ONE NUMBER. COH-XREF-01 keys its captions by (kind, number), so
    # a duplicate collapses into a single entry, the numbering shows no gap, and every
    # cross-reference resolves -- to whichever of the two the reader finds first. The
    # check that polices exhibit numbering is structurally unable to see this, which is
    # why it lives here, where the exhibits themselves are read.
    seen = {}
    for c in ex.captions:
        seen.setdefault((c["kind"], c["number"]), []).append(c)
    # A FREE NUMBER IS ONLY FREE ONCE, AND THE RUN HAS TO REMEMBER WHICH IT HANDED OUT.
    # `max(used) + 1` recomputed per group is the SAME number for every group of a kind, so
    # an author accepting two proposals would get two exhibits under one number.
    handed_out = {}
    # A NUMBER THE TEXT ALREADY REFERS TO IS NOT FREE, captioned or not: a caption moved onto
    # it would answer a cross-reference that means something else.
    cited = {}
    for t in map(normalise, ex.paras):
        for m in XREF_RE.finditer(t):
            for (k, pre, n), _sure in Xref(0, t, m).keys():
                if n < 1000:
                    cited.setdefault((k, pre), set()).add(n)
    for (kind, num), group in sorted(seen.items(), key=lambda kv: (kv[0][0], _order(kv[0][1]))):
        F.ran("EXHIBIT-DUPNUM-01", para=group[0]["para"])
        # WHAT WAS ESTABLISHED IS THE COUNT, NOT THE CAUSE. Two captions bearing one number
        # is either two exhibits sharing it or one exhibit captioned twice. Both readings
        # give a writable repair, so both ship as tracked changes and the author says which.
        # ONE REPAIR PER DUPLICATE, NOT ONE PER NUMBER: with three captions reading
        # "Table 33", one renumbering would leave two. Each duplicate is its own decision
        # and gets its OWN `choice` group.
        #
        # ABOVE EVERY NUMBER IN USE, NOT THE SMALLEST GAP. With captions 1, 1, 3 the number 2
        # is free, but whether the repeated caption belongs there is the author's to say, and
        # two duplicates must never be sent to one gap.
        prefix = _order(num)[0]
        used = sorted(_order(n)[1] for (k, n) in seen if k == kind and _order(n)[0] == prefix)
        named = cited.get((kind, prefix), set())
        taken = handed_out.setdefault((kind, prefix), [])
        for dup in group[1:]:
            top = max(used + taken)
            free = top + 1
            while free in named:
                free += 1
            taken.append(free)
            gid = f"EXHIBIT-DUPNUM-01:{kind}-{num}@{dup['para']}"
            common = dict(
                para=dup["para"], text=dup["text"], label=f"{kind} {num}",
                what=f"{kind} {num} is captioned {len(group)} times",
                why="Either two exhibits share one number or one exhibit carries two "
                    "captions. In the first case every cross-reference to it is "
                    "ambiguous; in the second the two captions can disagree about what "
                    "the exhibit shows, and here they often do.",
                evidence=f"paragraphs {', '.join(str(g['para']) for g in group)} each "
                         f"caption {kind} {num}: "
                         + "; ".join(f"{g['para']}={ex.paras[g['para'] + 1][:60].strip()!r}"
                                     for g in group
                                     if g["para"] + 1 < len(ex.paras)),
                verify=f"Accept the one that matches what happened, and reject the other. "
                       f"If these are two different exhibits, take the renumbering — and "
                       f"note that {kind} {prefix}{free} places it after every exhibit currently "
                       f"numbered, which is unambiguous but not in reading order; "
                       f"renumbering in sequence would move every later {kind.lower()} as "
                       f"well. If one exhibit was captioned twice, take the deletion."
                       + (f" This {kind.lower()} is captioned {len(group)} times and each "
                          f"extra caption carries its OWN pair of proposals — resolve "
                          f"every one of them or a duplicate remains."
                          if len(group) > 2 else ""),
                source="document", source_ref=f"{F.document}:para {dup['para']}",
                source_quote=docxtext.cut_at_word(dup["text"], 120), choice=gid)
            # (A) TWO EXHIBITS SHARE ONE NUMBER -> the later one takes an unused number.
            printed = re.match(rf"{kind}\s+", dup["text"]).group(0)
            F.add("EXHIBIT-DUPNUM-01", "must",
                  option=f"these are two different {kind.lower()}s: renumber this one "
                         f"{kind} {prefix}{free}, a number above every {kind.lower()} "
                         f"caption here and that nothing in the text refers to",
                  # THE LABEL AS PRINTED, which may hold a no-break space.
                  find=f"{printed}{num}", replace=f"{printed}{prefix}{free}",
                  at=ex.paras[dup["para"]].find(dup["text"]),
                  # THE NUMBER IS COMPUTED, so it is in neither the text replaced nor the
                  # quote, and `provenance.problems` refuses a value it cannot find in its
                  # own evidence. It is the caption CENSUS that determines it, and saying
                  # so names the value rather than the category — what that gate requires.
                  derivation=f"{free} is the next number above {top}, which is the highest "
                             f"any {kind.lower()} caption in this document uses "
                             f"({', '.join(f'{prefix}{x}' for x in used[:12])}"
                             f"{'…' if len(used) > 12 else ''})"
                             + (f" together with the {len(taken) - 1} number(s) this run "
                                f"has already proposed for other duplicate "
                                f"{kind.lower()}s here "
                                f"({', '.join(f'{prefix}{x}' for x in taken[:-1])}) — each "
                                f"duplicate takes its OWN free number, or accepting two "
                                f"of these renumberings would recreate the duplicate"
                                if len(taken) > 1 else "")
                             + (", passing over any number the text already refers to"
                                if free != top + 1 else "")
                             + ", so no cross-reference can already point at it",
                  **common)
            # (B) ONE EXHIBIT WAS CAPTIONED TWICE -> this caption goes. A tracked deletion
            # removes nothing: rejecting it returns the paragraph.
            F.add("EXHIBIT-DUPNUM-01", "must",
                  option=f"one {kind.lower()} was captioned twice: delete this caption",
                  find=docxtext.cut_at_word(dup["text"], 120), at=ex.paras[dup["para"]].find(dup["text"]),
                  # WHICH MATCH. Two captions reading `Table 33` are one string, and without
                  # its occurrence the deletion struck the FIRST caption, the one to keep.
                  block={"op": "delete", "anchor": docxtext.cut_at_word(dup["text"], 120),
                         "occurrence": docxtext.occurrence_of(
                             ex.paras, dup["para"], docxtext.cut_at_word(dup["text"], 120))}, **common)

    satisfied = set()
    for tb in ex.tables:
        if tb["caption_para"] is not None:
            satisfied.add(tb["caption_para"])
    # A FIGURE'S BODY IS A `w:drawing`, NOT A `w:tbl`. "A figure has no w:tbl and never
    # will" was true and was the wrong conclusion: it left EXHIBIT-BODY-01 -- the check
    # this project started from -- guarded for tables only, so a rebuild that dropped a
    # plot and kept its caption passed every stage. The cross-reference resolves, the
    # caption is present, the numbering has no gap, and the reader is sent to a figure
    # that is not there. (Ledger item 12.)
    #
    # A DOCUMENT WITH NO IMAGES AT ALL PROVES NOTHING. A .docx exported without them --
    # a conversion, a plain-text pipeline -- would otherwise have every figure caption
    # reported as broken, which is the false-positive shape this project keeps paying for.
    any_images = bool(ex.figure_at) or any(t["drawings"] for t in ex.tables)
    n_fig_caps = sum(1 for c in ex.captions if c["kind"] == "Figure")
    if n_fig_caps and not any_images:
        F.note(f"EXHIBIT-BODY-01: this document contains no image of any kind, so the "
               f"{n_fig_caps} figure caption(s) in it were NOT checked for a body. A "
               f"file exported without its images looks exactly like a file that lost "
               f"them.")
    # ONE IMAGE, ONE CAPTION, IN DOCUMENT ORDER.
    #
    #  * a window test ALONE lets one image satisfy BOTH captions when two captions sit
    #    close together, which is the shape of "one of the two figures was lost". So each
    #    image is claimed by exactly one caption.
    #  * claiming NEAREST-FIRST is wrong: in a repeating layout (caption label, caption
    #    text, image) each caption steals the image of the one before it and correctly
    #    illustrated figures are reported as missing their body.
    #
    # So the assignment is ORDER-PRESERVING: each caption in turn takes the first
    # unclaimed image AFTER it (APA prints the caption above the figure), and only if
    # there is none does it look just behind (the styles that caption below).
    AFTER, BEFORE = 4, 2
    slots = sorted([i for i, n in ex.figure_at.items() for _ in range(n)]
                   + [t["first_para"] for t in ex.tables for _ in range(t["drawings"])])
    fig_caps = [c for c in ex.captions if c["kind"] == "Figure"]
    # AN IMAGE IS ONE PLACE IN `slots`, NOT ONE PARAGRAPH: two images side by side share a
    # paragraph and still carry two captions.
    used, has_body = set(), set()
    for c in fig_caps:
        after = [j for j, s in enumerate(slots)
                 if j not in used and c["para"] <= s <= c["para"] + AFTER]
        before = [j for j, s in enumerate(slots)
                  if j not in used and c["para"] - BEFORE <= s < c["para"]]
        pick = after[0] if after else (before[-1] if before else None)
        if pick is not None:
            used.add(pick)
            has_body.add(id(c))

    unsure = []
    for c in ex.captions:
        F.ran("EXHIBIT-BODY-01", para=c["para"])
        if c["kind"] == "Figure":
            if not any_images or id(c) in has_body:
                continue
            F.add("EXHIBIT-BODY-01", "must", c["para"], c["text"],
                  f"Figure {c['number']} is captioned but there is no image near it",
                  "A caption with no body passes every check that reads text: the "
                  "cross-reference resolves, the caption is present, and the numbering "
                  "has no gap. The reader is sent to a figure that is not there.",
                  f"paragraph {c['para']} captions Figure {c['number']}; no unclaimed "
                  f"w:drawing, w:pict or w:object occurs in the {AFTER} paragraphs after "
                  f"it or the {BEFORE} before it. The document holds "
                  f"{len(slots)} image(s) and {len(fig_caps)} figure caption(s) in "
                  f"total — compare those two numbers before acting on this.",
                  "Open the document at this caption. Either the figure was lost in a "
                  "conversion, or it is anchored too far from its caption to be found.",
                  label=f"Figure {c['number']}", find=c["text"], replace=None)
            continue
        if c["para"] in satisfied:
            continue
        # SOMETHING IS THERE, IN A FORM THIS READER DOES NOT OPEN: a table pasted as an
        # image, inside a text box or nested in a layout table. The reader is not sent to
        # nothing, so this is not the defect, and it was not checked either.
        lo, hi = c["para"] - BEFORE, c["para"] + AFTER
        if (any(first <= hi and last >= lo for first, last in ex.unread_tables)
                or any(j not in used and lo <= s <= hi for j, s in enumerate(slots))):
            unsure.append(c)
            continue
        F.add("EXHIBIT-BODY-01", "must", c["para"], c["text"],
              f"{c['kind']} {c['number']} is captioned but there is no table under it",
              "A caption with no body passes every check that reads text: the "
              "cross-reference resolves, the caption is present, and the numbering has "
              "no gap. The reader is sent to a table that is not there.",
              f"paragraph {c['para']} captions {c['kind']} {c['number']}; no table "
              f"element begins within the next few paragraphs, and none ends just above "
              f"it. The document holds {len(ex.tables)} table(s) in total.",
              "Open the document at this caption. Either the table was lost in a "
              "conversion, or the caption belongs to a figure.",
              label=f"{c['kind']} {c['number']}", find=c["text"], replace=None)

    if unsure:
        F.note(f"EXHIBIT-BODY-01 could not check {len(unsure)} table caption(s) for a body: "
               f"an image, a text box or a nested table stands there, and its content was "
               f"not read as a table: "
               + ", ".join(f"{c['kind']} {c['number']} (para {c['para']})"
                           for c in unsure[:8]) + ("; ..." if len(unsure) > 8 else ""))

    for tb in ex.tables:
        label = f"Table {tb['number']}" if tb["number"] else "an uncaptioned table"
        anchor = tb["caption"] or (tb["rows"][0][0] if tb["rows"] and tb["rows"][0]
                                   else "")
        F.ran("EXHIBIT-EMPTY-01", para=tb["first_para"])
        n_cells = sum(1 for r in tb["rows"] for c in r if c.strip())
        # TWO SHAPES, AND ONLY TWO. Anything looser fires on a layout table.
        #   * nothing in it at all: no text in any cell AND no figure anywhere;
        #   * a CAPTIONED table with a single row of two or more columns and no figure,
        #     which is a heading row whose data did not survive.
        # A one-row one-cell table wrapping a screenshot is neither.
        blank = n_cells == 0 and not tb["drawings"]
        # A HEADING ROW CARRIES NO VALUES, and that is what separates the two one-row
        # shapes: a one-row comparison table (original beside replication) IS data.
        #
        # A VALUE IS A MEASUREMENT, AND A HEADING ROW LABELS ITS COLUMNS. Neither "any
        # cell contains a digit" (reads "Study 1 | Study 2" as data) nor "any cell IS a
        # number" works: `Variables | M | SD | 1 | 2 | 3` is how an APA correlation matrix
        # numbers its columns, while `N = 204 | N = 198`, `d = 1 | t = 2` and
        # `(40) | (52)` are data.
        #
        # A one-row table of bare numbers with NO label cell (`2018 | 2019`) is read as
        # data. It is genuinely ambiguous, and the check errs toward missing rather than
        # accusing.
        cells = [c.strip() for r in tb["rows"] for c in r if c.strip()]
        has_values = bool(cells) and (
            any(DECIMAL.search(c) or LABELLED.match(c) for c in cells)
            or all(BARE_NUMBER.fullmatch(c) for c in cells))
        header_only = (len(tb["rows"]) == 1 and len(tb["rows"][0]) >= 2
                       and not tb["drawings"] and tb["number"] is not None
                       and not has_values)
        if blank or header_only:
            F.add("EXHIBIT-EMPTY-01", "must", tb["first_para"], anchor,
                  f"{label} has no data in it",
                  "An empty table is a conversion failure that reads as a table. Every "
                  "sentence that cites it is now citing nothing.",
                  f"{len(tb['rows'])} row(s), {n_cells} non-empty cell(s), "
                  f"{tb['drawings']} figure(s), at paragraph {tb['first_para']} — "
                  + ("nothing in it at all" if blank else
                     "one row of column headings and no data under them"),
                  "Open it. A table that survived a rebuild with its heading row alone "
                  "usually means the data frame was empty when it was written.",
                  label=label, find=anchor or None, replace=None)
            continue
        if not tb["note"]:
            continue
        F.ran("EXHIBIT-NOTE-01", para=tb["first_para"])
        cells = [c for r in tb["rows"] for c in r]
        flat = " ".join(cells).lower()
        missing, spans = [], []
        for mdef in NOTE_DEF.finditer(tb["note"]):
            sym, meaning = mdef.group(1), mdef.group(2)
            # Either the SYMBOL is in the table as its own token, or the words it stands
            # for are spelled out in a heading. A note reading `M = mean` over a column
            # headed "Mean" defines nothing that is missing.
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(sym)}(?![A-Za-z0-9])",
                         " ".join(cells)):
                continue
            if meaning.strip().lower() in flat:
                continue
            missing.append((sym, meaning.strip()))
            spans.append(mdef.span())
        if missing:
            # THE DEFINITIONS COME OUT, AND NOTHING ELSE DOES: the note defines symbols the
            # table has no column for, and those clauses are the part that is wrong. A
            # tracked deletion removes nothing; rejecting it returns the note.
            # THE ANCHOR IS THE SPAN THAT HOLDS THE DEFINITIONS, not the note's first 120
            # characters: definitions can sit past that window, and the replacement would
            # then be identical to what it replaced.
            note = tb["note"]
            # EACH DEFINITION RUNS TO THE END OF ITS SENTENCE. `NOTE_DEF`'s `meaning`
            # capture stops before a capitalised word, so `CIL = lower bounds for CIs.`
            # matches only as far as `for` and removing that span would strand `CIs.`.
            # Extend each span to its terminating full stop when one is close enough.
            spans = [(s_i, (note.find(".", e_i) + 1)
                      if 0 <= note.find(".", e_i) - e_i <= 40 else e_i)
                     for s_i, e_i in spans]
            lo = min(s_i for s_i, _ in spans)
            hi = max(e_i for _, e_i in spans)
            # Take the separator that introduced the first clause with it, so the note
            # does not end up reading "M = mean, , N = sample size".
            while lo > 0 and note[lo - 1] in " ,;":
                lo -= 1
            anchor_txt = note[lo:hi]
            kept = anchor_txt
            for s_i, e_i in sorted(spans, reverse=True):
                head, tail = kept[:s_i - lo], kept[e_i - lo:]
                head = re.sub(r"[,;]\s*$", "", head)
                kept = head + tail
            kept = re.sub(r"\s{2,}", " ", re.sub(r"^[,;]\s*", "", kept)).strip()
            note_at = tb.get("note_para")
            at = paras_of(ex, note_at, anchor_txt) if note_at is not None else None
            F.add("EXHIBIT-NOTE-01", "should",
                  note_at if note_at is not None else tb["first_para"],
                  anchor_txt,
                  f"{label}'s note defines "
                  f"{', '.join(s for s, _ in missing)}, which the table does not contain",
                  "A note that describes columns the table does not have was usually "
                  "copied from another table — so the rest of it describes that other "
                  "table too, including its N and its confidence level.",
                  f"note defines {'; '.join(f'{s} = {m}' for s, m in missing)}; neither "
                  f"the symbol nor its wording appears in any of the table's "
                  f"{len(cells)} cells",
                  "Accept it to drop the definitions of symbols this table has no column "
                  "for. THE REST OF THE NOTE IS NOT CHECKED BY THIS CHANGE: if it was "
                  "copied from another table, its N and its confidence level came with "
                  "it, and those are worth reading against the table above.",
                  label=label, find=anchor_txt, at=at,
                  replace=kept if (at is not None and kept != anchor_txt) else None,
                  source="document",
                  source_ref=f"{F.document}:para "
                             f"{note_at if note_at is not None else tb['first_para']}",
                  source_quote=anchor_txt)

    uncaptioned = sum(1 for t in ex.tables if t["number"] is None)
    if uncaptioned:
        # Not a finding: a layout table in a title block is uncaptioned and correct. It
        # is still something the reader of this report has to know, because those tables
        # were not matched to anything and no inventory entry can name them.
        F.note(f"{uncaptioned} table(s) carry no caption and could not be identified. "
               f"They are not checked against the inventory, and nothing here says "
               f"whether they should be there.")


def check_inventory(src, new, inventory, F):
    """The declared source -> rebuild mapping, checked in both directions."""
    if not inventory:
        F.note("no inventory declared: NOTHING about which source table became which "
               "rebuild table was checked. A rebuild can drop an exhibit and still pass "
               "every other gate in this pipeline.")
        return
    items = inventory.get("tables") or []
    loose = sum(1 for t in src.tables if t["number"] is None)
    if loose:
        F.note(f"INVENTORY-MAP-01: {loose} table(s) in the source carry no caption this check "
               f"could match, so no inventory entry can name them and nothing here says "
               f"whether the rebuild kept them.")
    declared = {str(i.get("source", "")).strip(): i for i in items}
    new_labels = {f"{c['kind']} {c['number']}" for c in new.captions}

    for n in src.numbers("Table"):
        label = f"Table {n}"
        # NO PARAGRAPH IN *THIS* DOCUMENT: the candidate is a table in the SOURCE
        # document, which by construction may be absent from the one being checked.
        F.ran("INVENTORY-MAP-01")
        if label not in declared:
            F.add("INVENTORY-MAP-01", "must", 0, label,
                  f"the source's {label} is not declared in the inventory",
                  "An exhibit nobody declared is an exhibit nobody decided about. The "
                  "point of the inventory is that every source table was either carried "
                  "over on purpose or dropped on purpose.",
                  f"{label} exists in {os.path.basename(src.path)} and appears in no "
                  f"inventory entry (declared: "
                  f"{', '.join(sorted(declared)) or 'none'})",
                  f"Add an entry mapping {label} to its counterpart, or to `dropped` "
                  f"with a reason.",
                  label=label)

    for item in items:
        label = str(item.get("source", "?")).strip()
        target = str(item.get("rebuild", "")).strip()
        if target.lower() in ("", "dropped", "merged", "none"):
            if not str(item.get("reason", "")).strip():
                F.add("INVENTORY-MAP-01", "must", 0, label,
                      f"{label} is declared dropped with no reason",
                      "A dropped exhibit is a decision, and a decision with no stated "
                      "reason cannot be reviewed by anybody — including the author, six "
                      "months later.",
                      f"inventory entry for {label}: rebuild={target or 'unset'!r}, "
                      f"reason empty",
                      "State why it is gone, and where its content went.",
                      label=label)
            continue
        if target not in new_labels:
            F.add("INVENTORY-MAP-01", "must", 0, label,
                  f"{label} is mapped to {target}, which does not exist in the rebuild",
                  "A mapping that points at nothing is worse than no mapping: it reads "
                  "as a checked correspondence and is an unchecked one.",
                  f"the inventory maps {label} -> {target}; "
                  f"{os.path.basename(new.path)} captions "
                  f"{', '.join(sorted(new_labels)) or 'no exhibits at all'}",
                  "Fix the target, or declare it dropped with a reason.",
                  label=label)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc", required=True)
    ap.add_argument("--source", help="the ORIGINAL document a rebuild is measured "
                                     "against (stage 2d)")
    ap.add_argument("--inventory", help="the declared source -> rebuild map (YAML)")
    ap.add_argument("--json")
    ap.add_argument("--emit-edits")
    ap.add_argument("--max-findings", type=int, default=None)
    a = ap.parse_args()

    ex = read_exhibits(a.doc)
    F = Findings(os.path.basename(a.doc))
    check_exhibits(ex, F)

    inv = None
    if a.inventory:
        import yaml
        with open(a.inventory, encoding="utf-8") as f:
            inv = yaml.safe_load(f)
    if a.source:
        check_inventory(read_exhibits(a.source), ex, inv, F)
    elif inv:
        sys.exit("REFUSED: --inventory without --source. The mapping is FROM the source "
                 "document; with nothing to map from, the check would only confirm that "
                 "the entries you wrote name exhibits that exist.")
    else:
        F.remark("no --source and no --inventory: stage 2d did not run. Nothing here says "
                 "whether this document still contains the exhibits it was built from.")

    print(f"document : {a.doc}")
    n_tab = sum(1 for c in ex.captions if c["kind"] == "Table")
    n_fig = sum(1 for c in ex.captions if c["kind"] == "Figure")
    print(f"table elements: {len(ex.tables)}   captions: {n_tab} table, {n_fig} figure   "
          f"with a note: {sum(1 for t in ex.tables if t['note'])}")
    by_check = Counter(r["check"] for r in F.rows)
    by_sev = Counter(r["severity"] for r in F.rows)
    print(f"\n{'check':<22}{'candidates':>11}{'findings':>10}")
    # EVERY CHECK THIS TOOL CAN RUN, written into the JSON so the driver can
    # compare DECLARED against EXAMINED. A candidate count of zero is visible;
    # an ABSENT key is not, and absent is what a check that returned before its
    # first `F.ran` looks like.
    ALL_CHECKS = ("EXHIBIT-DUPNUM-01", "EXHIBIT-BODY-01", "EXHIBIT-EMPTY-01",
              "EXHIBIT-NOTE-01", "INVENTORY-MAP-01")
    for c in ALL_CHECKS:
        print(f"  {c:<20}{F.checked.get(c, 0):>11}{by_check.get(c, 0):>10}"
              f"{'   <- extracted nothing' if not F.checked.get(c) else ''}")
    print(f"\nfindings: {len(F.rows)}  (must={by_sev.get('must', 0)} "
          f"should={by_sev.get('should', 0)})")
    if F.notes:
        print(f"\nLIMITS OF THIS RUN ({len(F.notes)}):")
        for n in F.notes:
            print(f"  ! {n}")
    if F.remarks:
        print(f"\nNOTES ({len(F.remarks)}):")
        for n in F.remarks:
            print(f"  - {n}")
    for r in F.rows:
        print(f"\n[{r['severity'].upper():<6}] {r['check']}  para {r['para']}  "
              f"[{r['label']}]")
        print(f"  text     : {r['text'][:150]}")
        print(f"  what     : {r['what']}")
        print(f"  evidence : {r['evidence'][:240]}")

    # THE EDITS ARE BUILT FIRST, so that anything the emitter learns (above all, a finding
    # it could NOT anchor) is in `F.notes` before the JSON serialises them.
    if a.emit_edits:
        import yaml
        edits, unanchored = [], []
        place = docxtext.Anchors(ex.paras)
        for n, r in enumerate(F.rows, 1):
            anchor, why_not = place.fields(r)
            if anchor is None:
                # NEVER A SILENT `continue`. INVENTORY-MAP-01's anchor is a SOURCE table's
                # label, which may not exist in the rebuild, so the must-severity finding
                # would otherwise live in the JSON and nowhere else.
                unanchored.append((r["check"], r.get("para"),
                                   f'{(r["find"] or "")[:50]} — {why_not}'))
                continue
            e = provenance.carry({
                "id": f"{r['check']}-{n:03d}",
                "tier": {"must": 1, "should": 2, "flag": 3}[r["severity"]],
                "find": r["find"], **anchor,
                "what": r["what"], "why": r["why"],
                "evidence": r["evidence"], "remedy": r["verify"],
                "layer": "1-exhibits"}, r)
            # A CHANGE THIS STAGE COMPUTES HAS TO REACH THE EDIT: a field a checker sets
            # and an emitter drops is a dead feature.
            if r.get("replace") is not None:
                e["replace"] = r["replace"]
            if r.get("block"):
                e["block"] = {k: v for k, v in r["block"].items() if v is not None}
            edits.append(e)
        # A GROUP THAT LOST A MEMBER STOPS BEING A CHOICE, TOGETHER. Otherwise the
        # survivor's comment offers a choice with one option nowhere in the document.
        for g in provenance.close_broken_choices(edits):
            F.remark(f"`choice` group {g} lost a member before it could be shipped, "
                   f"so its remaining repair travels alone rather than as a choice.")
        # THE PROVENANCE GATE RUNS HERE TOO. Until this stage could ship a change it had
        # nothing to check; now that it writes renumberings and deletions, an unsourced one
        # must be refused where the stage is still identifiable rather than in the merge.
        bad = provenance.problems(edits)
        if bad:
            print(f"\nREFUSED: {len(bad)} edit(s) do not satisfy the provenance rule:")
            for b in bad[:10]:
                print(f"   ! {b}")
            return 1
        os.makedirs(os.path.dirname(a.emit_edits) or ".", exist_ok=True)
        with open(a.emit_edits, "w", encoding="utf-8") as f:
            yaml.safe_dump(edits, f, sort_keys=False, allow_unicode=True, width=100)
        print(f"-> {a.emit_edits}  ({len(edits)} proposed tracked changes)")
        if unanchored:
            F.note(f"{len(unanchored)} finding(s) have no locatable anchor in this "
                   f"document and are REPORT-ONLY — they will NOT appear in the review "
                   f"copy: "
                   + "; ".join(f"{c} {t}" for c, _, t in unanchored[:6]))
            print(f"   ! {len(unanchored)} finding(s) have no locatable anchor in this "
                  f"document and are REPORT-ONLY — they are in the JSON and this log, and "
                  f"they will NOT appear in the review copy:")
            for check, para, txt in unanchored[:10]:
                print(f"     - {check} para {para}: {txt!r}")

    if a.json:
        os.makedirs(os.path.dirname(a.json) or ".", exist_ok=True)
        json.dump({"document": a.doc, "checks": list(ALL_CHECKS),
                   "candidates": dict(F.checked),
                   "examined_paras": F.examined.payload(), "limits": F.notes,
                   "notes": F.remarks,
                   # `cell_paras` is excluded with `rows` for the same reason: it is
                   # per-cell machinery for `tablecells.py`, and 979 paragraph indices in
                   # a report nobody reads is not evidence. Stage 7's stored baselines
                   # are computed from this JSON, so a new bulk key would move every one
                   # of them without a single finding having changed.
                   "tables": [{k: v for k, v in t.items()
                               if k not in ("rows", "cell_paras")}
                              for t in ex.tables],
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
