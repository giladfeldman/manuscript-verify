"""NOTHING IS EVER DELETED. The invariant, and the guard that enforces it.

WHY THIS EXISTS
    This pipeline writes a review copy of somebody's manuscript. It is allowed to ADD --
    tracked changes, comments -- and it is allowed to propose a replacement, which Word
    records as a deletion the author can reject. It is NEVER allowed to remove anything
    the author put there in a way they cannot see or undo.

    Two ways to break that rule while every count looks right:

      * a paragraph rebuilt from its text alone loses its inline figure and footnote mark;
      * a comments part written from scratch loses the comments that were already there.

    So this is a gate: compare the written file against the source, element by element,
    and FAIL if anything the author owned is gone.

WHAT IS COMPARED
    Every element type that carries authored content and can be silently lost when a
    paragraph is rebuilt or a part is rewritten -- figures, footnote and endnote
    references, the notes themselves, embedded objects, hyperlinks, bookmarks, comments
    (BY ID, not by count), and the media files in the package.

WHAT IS ALLOWED TO CHANGE
    `w:ins`, `w:del` and comment COUNT may only go UP. Text may be marked deleted by a
    tracked change, because that is a proposal the author can reject -- it is not a
    deletion of the file's content. Everything else must be >= the source.

Usage:
    python preservation.py SOURCE.docx OUTPUT.docx        # exits non-zero on any loss
"""
import argparse, sys, zipfile
from collections import Counter

from lxml import etree

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):   # a stream that cannot be reconfigured
    pass
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
#: THE SAME RENDERING `docxtext.SEPARATORS` GIVES, spelled out rather than imported: this
#: module is the gate on the compositor, and a gate that shares a constant with the thing it
#: checks fails in the same direction when that constant is wrong. The values must agree;
#: they are declared twice on purpose.
SEPARATORS = {f"{W}br": "\n", f"{W}cr": "\n", f"{W}tab": "\t"}

# Element types that represent something the AUTHOR put in the document. Losing one is
# losing content, whatever the tool's own counters say.
PRESERVE = [
    ("drawing", "an inline figure or chart"),
    ("pict", "a legacy picture"),
    ("object", "an embedded object"),
    ("footnoteReference", "a footnote reference (losing it orphans the note)"),
    ("endnoteReference", "an endnote reference"),
    ("footnote", "a footnote"),
    ("endnote", "an endnote"),
    ("hyperlink", "a hyperlink"),
    ("bookmarkStart", "a bookmark (cross-references resolve through these)"),
    # A BOOKMARK WITH NO END IS MALFORMED, and Word repairs it by guessing the range, so
    # every cross-reference resolving through it moves. `bookmarkStart` was preserved and
    # its end was not. (Ledger, round two, item 11.)
    ("bookmarkEnd", "a bookmark's end (an unclosed bookmark is repaired by guesswork)"),
    ("tbl", "a table"),
    ("tc", "a table cell"),
    # THE PROPERTIES ARE CONTENT TOO. `pPr` carries the style, the alignment, the
    # numbering and the spacing; `sectPr` the page layout; `tblPr` the table's borders and
    # widths. Dropping them leaves every character in place and the manuscript
    # unrecognisable, with every text comparison in this file satisfied.
    ("pPr", "a paragraph's properties (style, alignment, numbering, spacing)"),
    ("sectPr", "a section's properties (page size, margins, headers)"),
    ("tblPr", "a table's properties (borders, widths, layout)"),
]


# Run properties that carry MEANING, not decoration. `R²` is an `R` and a superscript `2`;
# flattening it gives `R2`, a different quantity, with identical text and identical element
# counts. APA italicises statistical symbols and not their values, so losing the italic on
# `M` changes what the sentence asserts too.
FORMAT = ("b", "i", "u", "strike", "vertAlign", "smallCaps", "caps", "rStyle")


def _parts(z):
    """Text-bearing parts, EXCLUDING our own comments.

    This tool writes several hundred characters of comment per finding, so counting
    word/comments.xml would let the review copy lose whole paragraphs of the author's
    manuscript and still total more than the source.
    """
    return [n for n in z.namelist() if n.startswith("word/") and n.endswith(".xml")
            and n != "word/comments.xml"]


def rejected_text(root):
    """The part's text with every revision REJECTED: `w:t` outside `w:ins`, plus `delText`.

    THIS IS THE INVARIANT. A tool allowed only to ADD REVISIONS must satisfy it exactly:
    reject everything in the review copy and you get the source back, character for
    character. A character total cannot express that — duplication ADDS and passes, and an
    equal-length substitution (`p = .04` -> `p = .05` typed straight into the run) changes
    nothing it can see.

    ONE PARAGRAPH PER LINE, because the concatenation was per PART. Delete the boundary
    between two paragraphs and the part's rejected text is character for character what it
    was, so the strongest check in this file could not see a heading absorbed into the
    paragraph below it, a table note glued to its last row, or two Results sentences
    merged into one claim. The separator is a newline, which no `w:t` can contain — Word
    stores a line break as `w:br`, not as a character. (Ledger, round two, item 11.)
    """
    out, loose, carry = [], [], ""
    for para in root.iter(f"{W}p"):
        got = []
        for node in para.iter():
            if node.tag == f"{W}t":
                if any(a.tag == f"{W}ins" for a in node.iterancestors()):   # inserted text
                    continue
                got.append(node.text or "")
            elif node.tag in SEPARATORS:
                # A LINE BREAK AND A TAB ARE CONTENT. Reading only `w:t` and `w:delText`
                # would let a duplicated or lost `w:br` or `w:tab` leave the rejected text
                # identical and pass this gate. An author who opens the review copy sees
                # these, so a gate that promises "reject and you get your document back"
                # has to see them too.
                if any(a.tag == f"{W}ins" for a in node.iterancestors()):
                    continue
                got.append(SEPARATORS[node.tag])
            elif node.tag == f"{W}delText":
                # TEXT DELETED INSIDE AN INSERTION WAS NEVER IN THE SOURCE. When
                # `6-consolidate` deletes a table another layer had inserted into, the run
                # is `<w:ins><w:del><w:delText>` — rejecting BOTH revisions leaves nothing,
                # because the insertion is what put it there. Counting the `delText`
                # unconditionally made the rejected view carry text the source never had,
                # and the only-add invariant then failed on a review copy that was correct.
                if any(a.tag == f"{W}ins" for a in node.iterancestors()):   # del in ins
                    continue
                got.append(node.text or "")
        # A PARAGRAPH WHOSE *MARK* IS AN INSERTION DOES NOT EXIST IN THE SOURCE. Rejecting
        # the mark removes the boundary, so this paragraph's surviving text joins the next
        # one — which for a wholly inserted paragraph means it vanishes. Emitting a line
        # for it instead added a blank line to the rejected view, and `check()` reported
        # PRESERVATION FAILED for a perfectly legal tracked insertion: the invariant is
        # what makes block insertion safe, so it has to model what Word actually does.
        pPr = para.find(f"{W}pPr")
        rPr = pPr.find(f"{W}rPr") if pPr is not None else None
        if rPr is not None and rPr.find(f"{W}ins") is not None:
            carry += "".join(got)
            continue
        out.append(carry + "".join(got))
        carry = ""
    if carry:
        out.append(carry)
    # Text outside any paragraph is vanishingly rare and must still be compared rather
    # than silently dropped, so it is appended under its own line.
    for node in root.iter():
        if node.tag in (f"{W}t", f"{W}delText") and not any(
                a.tag == f"{W}p" for a in node.iterancestors()):
            loose.append(node.text or "")
    return "\n".join(out + (["".join(loose)] if loose else []))


def field_instructions(root):
    """Every `w:instrText` in the part, in order — what a FIELD actually does.

    A Zotero citation's key, a cross-reference's target, a hyperlink field's address: none
    of it is visible text, so all of it could change with every element count, every
    character and the rejected-text invariant unchanged — and Word regenerates the visible
    text from the instruction on the next field update, so the author sees the change only
    after it has happened. (Ledger, round two, item 11.)
    """
    return [node.text or "" for node in root.iter(f"{W}instrText")]


def _formatting(root):
    """characters carrying each run property. Monotone for this tool: a replacement keeps
    the original characters as `delText` under their ORIGINAL run properties, so a count
    that FALLS means formatting was flattened rather than proposed away."""
    c = Counter()
    for r in root.iter(f"{W}r"):
        rPr = r.find(f"{W}rPr")
        if rPr is None:
            continue
        n = sum(len(t.text or "") for t in r
                if t.tag in (f"{W}t", f"{W}delText"))
        if not n:
            continue
        # A `w:rPrChange` HOLDS THE PROPERTIES THE RUN HAD, and they count. Rejecting the
        # revision gives them back, exactly as rejecting a `w:del` gives its `delText`
        # back. Without this, turning italic OFF (a correct APA repair, where the run's
        # `w:i` becomes `val="0"`, skipped below) would be refused.
        #
        # THE HOLE STAYS CLOSED because the UNION is taken: a tool that flattens an
        # author's italic WITHOUT recording a `w:rPrChange` has nothing here to find, so
        # the count still falls and the run is refused.
        # `w:rPrChange` WRAPS ITS OWN `w:rPr`: the previous properties are a GRANDCHILD
        # (`rPr/rPrChange/rPr/i`), so reading `rPrChange` directly finds nothing.
        was = rPr.find(f"{W}rPrChange/{W}rPr")
        sources = [rPr] + ([was] if was is not None else [])
        for tag in FORMAT:
            # EVERY SOURCE, NOT THE FIRST ONE THAT ANSWERS. A VALUE HAS NO OFF STATE: a
            # revision writing `w:vertAlign w:val="baseline"` is not skipped, so a
            # first-wins read would never count the `superscript` in the change record and
            # would refuse a change that Reject restores perfectly.
            #
            # COUNTING BOTH IS SAFE IN THE DIRECTION THAT MATTERS. The SOURCE has no
            # `w:rPrChange`, so its census is unchanged; only the review copy gains a key,
            # and this gate asks whether the review copy has LESS than the source.
            seen = set()
            for props in sources:
                el = props.find(f"{W}{tag}")
                if el is None:
                    continue
                val = el.get(f"{W}val")
                if val in ("0", "false", "none"):
                    continue
                seen.add(f"{tag}={val}" if val else tag)
            for key in seen:
                c[key] += n
    return c


def _format_sequence(root):
    """[(text, formatting)] of the part's REJECTED view, one segment per formatting change.

    A SEQUENCE, NOT A TOTAL. `_formatting` counts characters per property, so italic MOVED
    from run A to run B with no `w:rPrChange` keeps the same count and passes, although
    rejecting every revision does not give the author's formatting back. Here each
    character of the rejected view carries the properties it would have after Reject All
    (the `w:rPrChange`'s recorded properties where one exists, else the run's own), and
    adjacent segments that agree are merged, so a split run is not a difference.

    Characters are read exactly as `rejected_text` reads them: `w:t` and `w:delText`
    outside any `w:ins`. Separators and paragraph boundaries are that function's job.
    """
    segs = []
    for r in root.iter(f"{W}r"):
        if any(a.tag == f"{W}ins" for a in r.iterancestors()):
            continue
        text = "".join(t.text or "" for t in r if t.tag in (f"{W}t", f"{W}delText"))
        if not text:
            continue
        rPr = r.find(f"{W}rPr")
        props = None
        if rPr is not None:
            prev = rPr.find(f"{W}rPrChange/{W}rPr")
            props = prev if rPr.find(f"{W}rPrChange") is not None else rPr
        fmt = set()
        for name in FORMAT:
            el = props.find(f"{W}{name}") if props is not None else None
            if el is None:
                continue
            val = el.get(f"{W}val")
            if val in ("0", "false", "none") or (name == "vertAlign" and val == "baseline"):
                continue
            fmt.add(f"{name}={val}" if val else name)
        fmt = frozenset(fmt)
        if segs and segs[-1][1] == fmt:
            segs[-1] = (segs[-1][0] + text, fmt)
        else:
            segs.append((text, fmt))
    return segs


def _relationships(z, unreadable=None):
    """(part, Id) -> (Type, Target, TargetMode) for every relationship in the package.

    `_parts` requires `.endswith(".xml")`, so `word/_rels/document.xml.rels`, where a
    hyperlink's ADDRESS and an image's file live, needs its own comparison: every link
    could otherwise be retargeted or deleted with every element count unchanged.

    AN UNPARSEABLE `.rels` IS A LOSS, NOT A ZERO. Skipping it would contribute nothing to
    the comparison, and with the SOURCE's rels unreadable there would be nothing to lose.
    It goes into the `unreadable` list, which `check` reports as a loss.
    """
    out = {}
    for n in z.namelist():
        if not n.endswith(".rels"):
            continue
        try:
            root = etree.fromstring(z.read(n))
        except etree.XMLSyntaxError as exc:
            if unreadable is not None:
                unreadable.append(f"{n} (relationships): {exc}")
            continue
        for e in root:
            out[(n, e.get("Id"))] = (e.get("Type"), e.get("Target"), e.get("TargetMode"))
    return out


def census(path):
    """Counts of every preserved element type, plus comment ids and media files."""
    z = zipfile.ZipFile(path)
    counts = {tag: 0 for tag, _ in PRESERVE}
    unreadable = []
    text, per_part, fmt, instr, fmt_seq = 0, {}, Counter(), {}, {}
    for part in _parts(z):
        try:
            root = etree.fromstring(z.read(part))
        except etree.XMLSyntaxError as exc:
            # NOT `continue`. A part that cannot be parsed contributes zero to every count
            # in BOTH censuses, so everything in it can vanish while the comparison stays
            # green — an all-clear from an input that was never read.
            unreadable.append(f"{part}: {exc}")
            continue
        for tag, _ in PRESERVE:
            counts[tag] += len(root.findall(f".//{W}{tag}"))
        per_part[part] = rejected_text(root)
        text += len(per_part[part])
        fmt += _formatting(root)
        fmt_seq[part] = _format_sequence(root)
        instr[part] = field_instructions(root)
    comment_ids, authors, bodies = set(), set(), {}
    if "word/comments.xml" in z.namelist():
        root = etree.fromstring(z.read("word/comments.xml"))
        for c in root.findall(f"{W}comment"):
            comment_ids.add(c.get(f"{W}id"))
            authors.add(c.get(f"{W}author"))
            bodies[c.get(f"{W}id")] = "".join(t.text or "" for t in c.iter(f"{W}t"))
    # EMBEDDINGS TOO. `word/embeddings/` is where an embedded spreadsheet, a chart's
    # data workbook and any OLE object live: the `w:object` element pointing at one
    # survives every count while the file it points at does not.
    media = {n for n in z.namelist()
             if n.startswith(("word/media/", "word/embeddings/"))}
    return {"counts": counts, "comment_ids": comment_ids, "authors": authors,
            "bodies": bodies, "media": media, "text": text, "per_part": per_part,
            "formatting": fmt, "format_sequence": fmt_seq, "unreadable": unreadable,
            "rels": _relationships(z, unreadable),
            "instr": instr}


def check(src, out):
    """Returns a list of losses. Empty means nothing the author owned was removed."""
    a, b = census(src), census(out)
    losses = []
    for tag, what in PRESERVE:
        if b["counts"][tag] < a["counts"][tag]:
            losses.append(f"{a['counts'][tag] - b['counts'][tag]} x {what} "
                          f"({tag}) LOST: {a['counts'][tag]} -> {b['counts'][tag]}")
    # COMMENTS BY ID, NOT BY COUNT. Replacing four co-author comments with four of our
    # own keeps the count identical and destroys every one of them.
    gone = a["comment_ids"] - b["comment_ids"]
    if gone:
        losses.append(f"{len(gone)} pre-existing comment(s) LOST (ids {sorted(gone)}); "
                      f"a matching count is not preservation")
    lost_authors = a["authors"] - b["authors"]
    if lost_authors:
        losses.append(f"comment author(s) LOST: {sorted(lost_authors)}")
    lost_media = a["media"] - b["media"]
    if lost_media:
        losses.append(f"{len(lost_media)} media file(s) LOST: {sorted(lost_media)[:5]}")
    # COMMENT BODIES, not just their ids. Keeping a co-author's comment id and emptying its
    # text destroys the comment while every count and every id survives.
    for cid, body in a["bodies"].items():
        if cid in b["bodies"] and b["bodies"][cid] != body:
            losses.append(f"pre-existing comment {cid} was REWRITTEN: "
                          f"{body[:60]!r} -> {b['bodies'][cid][:60]!r}")
    for part in a["per_part"]:
        if part not in b["per_part"]:
            losses.append(f"{part}: the part is gone from the review copy")
    # THE INVARIANT. Reject every revision in the review copy and the source must come
    # back exactly. This is what makes the gate bind: it catches duplication (which a
    # growing character total cannot), equal-length substitution, paragraph merges, text
    # moved between stories, and any edit applied where the source said something else.
    for part, before in a["per_part"].items():
        after = b["per_part"].get(part)
        if after is None or after == before:
            continue
        i = next((k for k in range(min(len(before), len(after)))
                  if before[k] != after[k]), min(len(before), len(after)))
        losses.append(
            f"{part}: REJECTING every tracked change does not give the source back "
            f"({len(before)} -> {len(after)} characters; first difference at {i}: "
            f"source {before[i:i + 40]!r} vs copy {after[i:i + 40]!r}). This tool may only "
            f"ADD revisions, so the rejected view is the source, character for character.")
    # A FIELD INSTRUCTION IS NOT VISIBLE TEXT, so nothing above can see it change.
    for part, before in a["instr"].items():
        after = b["instr"].get(part, [])
        if after != before:
            lost = [x for x in before if x not in after]
            losses.append(
                f"{part}: field instructions CHANGED ({len(before)} -> {len(after)}). A "
                f"field's instruction is what it DOES — a citation key, a "
                f"cross-reference's target, a hyperlink field's address — and Word "
                f"regenerates the visible text from it on the next update, so this is a "
                f"change the author sees only after it has happened. "
                + (f"Gone: {lost[:3]!r}" if lost else "Changed in place."))
    for k, n in a["formatting"].items():
        if b["formatting"].get(k, 0) < n:
            losses.append(f"run formatting FLATTENED: {n - b['formatting'].get(k, 0)} "
                          f"character(s) lost `{k}` ({n} -> {b['formatting'].get(k, 0)}). "
                          f"A replacement keeps the original under its own formatting, so "
                          f"this count can only rise; R² is not R².".replace("R².", "R2.", 1))
    # WHERE the formatting sits, not only how much of it. Compared only where the rejected
    # TEXT already matches: otherwise the text loss above is the finding, and a
    # character-aligned comparison of two different texts says nothing.
    for part, before in a["format_sequence"].items():
        after = b["format_sequence"].get(part)
        if after is None or after == before:
            continue
        if "".join(t for t, _f in before) != "".join(t for t, _f in after):
            continue

        def per_char(segs):
            return [f for t, f in segs for _c in t]
        fa, fb = per_char(before), per_char(after)
        flat = "".join(t for t, _f in before)
        k = next(i for i in range(len(fa)) if fa[i] != fb[i])
        losses.append(
            f"{part}: run formatting MOVED without a tracked change — rejecting every "
            f"revision leaves {flat[max(0, k - 10):k + 30]!r} (character {k}) formatted "
            f"{sorted(fb[k]) or ['plain']} where the source has {sorted(fa[k]) or ['plain']}. "
            f"A per-property total cannot see a swap; the rejected view must carry the "
            f"source's formatting character for character.")
    for key, val in a["rels"].items():
        if b["rels"].get(key) != val:
            losses.append(f"relationship {key[1]} in {key[0]} was RETARGETED or removed: "
                          f"{val} -> {b['rels'].get(key)}. A hyperlink's address and an "
                          f"image's file live here, not in any element count.")
    for u in a["unreadable"] + b["unreadable"]:
        losses.append(f"a part could not be READ, so nothing in it was compared: {u}")
    # A GREEN RESULT FROM AN EMPTY INPUT IS A FALSE GREEN. "0 elements vs 0 elements,
    # 0 characters vs 0 characters, preservation: OK" is a well-known named
    # corollary, and this gate printed it.
    if not a["text"]:
        losses.append("the SOURCE has no readable text at all, so this comparison "
                      "establishes nothing; an all-clear here would be a false green")
    return losses


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source")
    ap.add_argument("output")
    a = ap.parse_args()
    losses = check(a.source, a.output)
    if losses:
        print("PRESERVATION FAILED — rejecting every change does not give the "
              "author's own document back:")
        for x in losses:
            print(f"   ! {x}")
        print("\nThis tool may only ADD. A replacement is a proposal the author can "
              "reject; a removal they cannot see is not something it is allowed to make.")
        return 1
    print("preservation: OK (figures, notes, links, bookmarks, tables, comments by id "
          "and body, media, relationship targets, run formatting, and the rejected-view "
          "text of every story character for character)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
