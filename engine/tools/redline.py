"""Produce a REVIEW COPY of a .docx with real Word tracked changes + anchored comments.

Guarantees:
  * The SOURCE FILE IS NEVER MODIFIED. Output is always a new file.
  * Every edit becomes a real <w:del>+<w:ins> pair that Word shows in Review mode and
    that Accept/Reject actually operates on -- not coloured text pretending to be one.
  * Every edit carries a comment anchored to the changed text, stating the tier, the
    defect, the EVIDENCE PATH (which file proves it), and how to verify it.
  * An edit whose anchor text is not found is REPORTED AS UNAPPLIED, never silently
    dropped. Exit code is non-zero if any edit fails to apply.

Usage:
    python engine/tools/redline.py <source.docx> <edits.yaml> <output.docx> [--source-root DIR] [--overwrite]

An existing output is replaced only when it is still exactly what this program (or
finish_copy.py) wrote; a copy somebody has worked in is kept unless --overwrite is given.
Changes carry the time of the run; SOURCE_DATE_EPOCH fixes it for reproducible output.

edits.yaml is a list of:
    - id: DOC-01                  # stable id, appears in the comment
      tier: 1                     # 1=must-fix, 2=should-fix, 3=flag
      find: "exact text in doc"   # anchor; must appear in a single paragraph
      replace: "corrected text"   # omit or null for a comment-only annotation
      what: "one-line defect"
      evidence: "path or locator that PROVES it"
      verify: "how a reader confirms it themselves"
      occurrence: 1               # which match to use (1-based), default 1
"""
import sys, os, collections, copy, difflib, hashlib, json, posixpath, re, zipfile, shutil
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):   # a stream that cannot be reconfigured
    pass
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import docxtext
import preservation
import provenance
from lxml import etree
import yaml

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}
def q(t): return f"{{{W}}}{t}"

AUTHOR = "manuscript-verify"          # fallback when an edit declares no stage


def author_of(e):
    """The revision author Word will show for this edit: its LAYER, else its stage.

    One document, one author per layer, layered. Word's revision model is built for
    several collaborators editing the same text, and using it means overlapping proposals
    from different stages no longer have to be resolved BEFORE the author has seen them --
    which is resolving in the dark. In Review mode each layer can be filtered, accepted or
    rejected on its own.

    `layer` OUTRANKS `stage` BECAUSE THE SPLIT IS PER EDIT, NOT PER FILE. One stage emits
    both kinds of finding: the numbers trace knows the right reliability and does not know
    the right df, and those two must not arrive under one author name — the author accepts
    `1-numbers-certain` wholesale, and cannot do that if a guess is filed with it. The
    layer names carry a numeric prefix so Word's alphabetical author filter presents them
    in the order they should be worked.
    """
    return str(e.get("layer") or e.get("stage") or AUTHOR)[:60]
#: The date on every revision and comment of one run: when it was made. `main` takes it once,
#: so a run carries one time. See `docxtext.revision_stamp` for how to fix it.
STAMP = docxtext.revision_stamp()

CT = "http://schemas.openxmlformats.org/package/2006/content-types"
# TWO DIFFERENT NAMESPACES, easily confused — getting this wrong makes Word show
# "unreadable content ... do you want to recover" and silently repair the file:
#   PKG_REL is the namespace of the <Relationship> ELEMENT inside a .rels part.
#   REL_TYPE only ever appears as the VALUE of that element's Type attribute.
PKG_REL  = "http://schemas.openxmlformats.org/package/2006/relationships"
REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
COMMENTS_CT = ("application/vnd.openxmlformats-officedocument"
               ".wordprocessingml.comments+xml")
COMMENTS_RT = ("http://schemas.openxmlformats.org/officeDocument"
               "/2006/relationships/comments")


def para_text(p):
    """Visible text of a paragraph (w:t only; ignores deleted text).

    THE SAME READER THE EMITTERS USE, down to which descendants count. A local `.//w:t`
    join disagreed with docxtext for any paragraph hosting a text box — it read the box's
    words twice, once from `mc:Choice` and once from the legacy `mc:Fallback` — so an
    anchor's offset in this file and its `occurrence` in the emitter meant different
    things in exactly the documents where being wrong is hardest to notice.
    """
    return docxtext.paragraph_text(p)


# ------------------------------------------------------------------- paragraph atoms
# A PARAGRAPH IS NOT ITS TEXT. It is a sequence of runs, and a run can hold an inline
# figure, a footnote reference, a field, a symbol or a break as easily as words.
# Rebuilding an edited paragraph from `para_text()` (w:t only) deletes the figure or
# footnote reference beside the edit while every check still passes.
#
# So the paragraph is decomposed into ATOMS and reassembled from them:
#   text    editable words, carrying their run's formatting
#   frozen  a container that HOLDS text but must not be cut into -- a hyperlink, a smart
#           tag, a structured-document tag. Its text counts toward offsets so that
#           everything lines up, but an edit landing inside one is refused rather than
#           applied, because splitting the container would destroy the link.
#   opaque  a non-text run child: drawing, footnoteReference, fldChar, sym, br, tab.
#           Zero text, preserved exactly, in place.
#   other   a non-run child of the paragraph: pPr, bookmarkStart/End, proofErr.
#   `w:fldSimple` IS A TEXT HOLDER: its text counts toward `para_text`, so it must count
#   toward an atom, or the whole paragraph is refused. Reference managers and Word's own
#   cross-references write fldSimple.
TEXT_HOLDERS = ("hyperlink", "smartTag", "sdt", "fldSimple")


#: A RELATIONSHIP `Target` IS RESOLVED AS A URI BY WORD, NOT PRINTED AS TEXT. Anything
#: that is not an absolute http(s) address either points nowhere or points somewhere the
#: repair never named, and `validate_package` cannot tell the difference: every string is
#: well-formed XML. So the new address has to look like an address before it is minted.
_WEB_ADDRESS = re.compile(r"^https?://[^\s\"'<>]+$")


class LinkPart:
    """The hyperlink relationships of ONE part, readable by `r:id` and extendable.

    A `w:hyperlink` keeps its DISPLAY TEXT in the paragraph and its ADDRESS here, in
    `word/_rels/<part>.rels`. Every other emitter in this file can work from the paragraph
    alone; a URL repair cannot, because changing one without the other ships a copy that
    reads `https://doi.org/...` and opens the old proxy address, which no check would see.

    `dirty` is what tells the writer to serialise this root instead of copying the bytes
    through. It is set by `mint` and by nothing else.
    """

    def __init__(self, root):
        self.root = root
        self.dirty = False

    def target(self, rid):
        """The EXTERNAL hyperlink address `rid` names, or None.

        Internal links (`w:anchor`, a bookmark in the same document) and non-hyperlink
        relationships return None: they are not addresses this tool knows how to rewrite.
        """
        for x in self.root:
            if (x.get("Id") == rid and x.get("TargetMode") == "External"
                    and (x.get("Type") or "").endswith("/hyperlink")):
                return x.get("Target")
        return None

    def mint(self, url):
        """The id of a relationship pointing at `url`, reusing one if it already exists.

        REUSED RATHER THAN APPENDED, because the same article can be cited twice. Two
        `w:hyperlink` nodes sharing an `r:id` is ordinary OOXML.
        """
        for x in self.root:
            if (x.get("Target") == url and x.get("TargetMode") == "External"
                    and (x.get("Type") or "").endswith("/hyperlink")):
                return x.get("Id")
        used = {x.get("Id") for x in self.root}
        n = 1
        while f"rId{n}" in used:
            n += 1
        # The package-relationships namespace, NOT `REL_TYPE` — see the note beside the
        # two constants. Getting it wrong makes Word "recover" the part, which silently
        # drops every revision this run wrote into the document it wires up.
        rl = etree.SubElement(self.root, f"{{{PKG_REL}}}Relationship")
        rl.set("Id", f"rId{n}")
        rl.set("Type", f"{REL_TYPE}/hyperlink")
        rl.set("Target", url)
        rl.set("TargetMode", "External")
        self.dirty = True
        return f"rId{n}"


class ElementText(str):
    """One character that the file stores as an element (`w:br`, `w:tab`, `w:sym`, ...).

    It is a string to everything that counts or compares, and `_mk_run` writes the author's
    own element back, attributes and all: a page break stays a page break, and an alpha from
    the Symbol font is not retyped as a letter.
    """
    def __new__(cls, char, el):
        self = super().__new__(cls, char)
        self.el = el
        return self

    def __getitem__(self, key):
        got = super().__getitem__(key)
        return self if got and got == str(self) else got


def paragraph_atoms(p, inherited=0):
    """(atoms, reason_to_refuse). `reason` is None when the paragraph can be edited.

    `inherited` is how many complex fields are ALREADY in their result when this paragraph
    begins — see `field_carry`. A field's result can run across paragraphs, and counting
    `fldChar`s inside one paragraph alone cannot see a field that began in an earlier one.
    """
    atoms, field = [], inherited
    for child in list(p):
        tag = child.tag
        if tag in (q("ins"), q("del")):
            # Rewriting a paragraph that already carries revision markup would either
            # corrupt it or silently drop it. Refuse and say so; HYGIENE-TRACKCHANGES-01
            # is the finding, and accepting or rejecting is the author's decision.
            return None, "paragraph already contains tracked changes (w:ins/w:del)"
        if tag == q("r"):
            rPr = child.find(q("rPr"))
            for g in list(child):
                if g.tag == q("rPr"):
                    continue
                if g.tag == q("fldChar"):
                    # A COMPLEX FIELD'S RESULT IS NOT THE AUTHOR'S TEXT. Word regenerates everything
                    # between `separate` and `end` from the field instructions whenever the field
                    # updates, so a w:del/w:ins written into it is silently discarded then.
                    ct = g.get(q("fldCharType"))
                    if ct == "begin":
                        field += 1
                    elif ct == "end":
                        field = max(0, field - 1)
                    atoms.append({"k": "opaque", "el": g, "rPr": rPr})
                elif g.tag == q("t"):
                    atoms.append({"k": "text", "text": g.text or "", "rPr": rPr,
                                  "field": field > 0})
                elif g.tag in docxtext.CHAR_TAGS and g.tag not in docxtext.SEPARATORS:
                    # A SYMBOL OR A NON-BREAKING HYPHEN IS ONE LETTER OF THE TEXT, which an
                    # edit may span, strike or leave; `ElementText` puts the element back.
                    atoms.append({"k": "text", "text": ElementText(docxtext.char_of(g), g),
                                  "rPr": rPr, "field": field > 0})
                elif g.tag in docxtext.SEPARATORS:
                    # A LINE BREAK OR TAB IS A CHARACTER `para_text` COUNTS, so it has to occupy the
                    # same one character here or `flat != para_text(p)` and every paragraph carrying
                    # one is refused.
                    #
                    # `frozen` IS THE RIGHT KIND AND `opaque` IS NOT: text that counts toward offsets
                    # and may never be cut. `wrap_run` is set because a bare `w:br` is not valid
                    # directly under `w:p`; it is emitted back inside a run.
                    atoms.append({"k": "frozen", "el": g, "rPr": rPr, "wrap_run": True,
                                  "text": ElementText(docxtext.char_of(g), g)})
                else:
                    atoms.append({"k": "opaque", "el": g, "rPr": rPr})
        elif any(tag == q(h) for h in TEXT_HOLDERS):
            # THE SAME `w:del` EXCLUSION `para_text` MAKES. A deleted break inside a hyperlink
            # counted here and not there would make `flat != para_text(p)` and refuse every edit
            # in that paragraph.
            # `field` IS SET HERE TOO, because a container can sit inside a field's result.
            # Every table-of-contents entry is one: a `w:hyperlink` to a `_Toc` bookmark,
            # inside the `TOC` field that begins paragraphs earlier. The route that tells the
            # author WHY reads it (`frozen_kind`).
            atoms.append({"k": "frozen", "el": child, "field": field > 0,
                          "text": "".join(
                              t.text or "" if t.tag == q("t")
                              else docxtext.char_of(t)
                              for t in child.iter(q("t"), *docxtext.CHAR_TAGS)
                              if (t.tag == q("t") or t.getparent().tag == q("r"))
                              and not any(a.tag == q("del")
                                         for a in t.iterancestors()))})
        else:
            atoms.append({"k": "other", "el": child})
    flat = "".join(a.get("text", "") for a in atoms if a["k"] in ("text", "frozen"))
    if flat != para_text(p):
        # Belt and braces: if the decomposition does not reproduce the paragraph's text
        # exactly, every offset below is wrong. Refuse rather than corrupt.
        return None, "paragraph structure not understood (atom text != paragraph text)"
    return atoms, None


def _run_props(p):
    """Copy the formatting of the paragraph's first run, so edits inherit style."""
    r = p.find(f".//{q('r')}")
    if r is not None:
        rPr = r.find(q("rPr"))
        if rPr is not None:
            return copy.deepcopy(rPr)
    return None


# ------------------------------------------------- a FORMATTING change, tracked
# Some repairs change formatting only (an upright statistical symbol that should be
# italic). Word's own answer is `w:rPrChange`: the run carries its NEW properties, and a
# `w:rPrChange` child holds the properties it had BEFORE. Rejecting the revision restores
# them, which is what makes this a tracked change rather than a silent restyle; no text
# is added, removed or moved.
#
# THE ORDER OF `w:rPr`'s CHILDREN IS PART OF THE SCHEMA (CT_RPr is a sequence, not a
# choice). An out-of-order child makes Word offer to "recover" the file, which can
# silently drop the revision. So a property is inserted at its schema position, and
# `w:rPrChange` is always last.
RPR_ORDER = (
    "rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike",
    "outline", "shadow", "emboss", "imprint", "noProof", "snapToGrid", "vanish",
    "webHidden", "color", "spacing", "w", "kern", "position", "sz", "szCs", "highlight",
    "u", "effect", "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang",
    "eastAsianLayout", "specVanish", "oMath", "rPrChange")

#: : The formatting operations this tool will make. A closed vocabulary: an unknown `op`
#: : that silently did nothing would report as applied.
#: (the w:rPr child, the state the op WANTS). `upright` exists because APA 7 sets Greek
#: letters in standard type. `superscript` / `subscript` / `baseline` take a VALUE rather
#: than a toggle: `w:vertAlign` is `ST_VerticalAlignRun`, an enumeration of exactly those
#: three words, and absence means `baseline`. So the value ops read a `str` and the
#: toggles `True`/`False`, and `restyled` branches on `isinstance(want, str)` rather than
#: on the op's name.
FORMAT_OPS = {"italic": ("i", True), "bold": ("b", True), "upright": ("i", False),
              "superscript": ("vertAlign", "superscript"),
              "subscript": ("vertAlign", "subscript"),
              "baseline": ("vertAlign", "baseline")}

#: : FORMAT operations on the PARAGRAPH rather than on its runs. `style` sets `w:pStyle` to
#: : `format.value`, a style id the document itself defines. Kept apart from `FORMAT_OPS`
#: : because every reader of that table treats an op as a run property, and a paragraph
#: : style is not one. The tracked form is `w:pPrChange`.
PARA_OPS = {"style"}

#: `CT_PPrBase`'s children in schema order, then the three `CT_PPr` adds. `w:pStyle` is
#: first; `w:pPrChange` must be last.
PPR_ORDER = ("pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr",
             "widowControl", "numPr", "suppressLineNumbers", "pBdr", "shd", "tabs",
             "suppressAutoHyphens", "kinsoku", "wordWrap", "overflowPunct", "topLinePunct",
             "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd", "snapToGrid",
             "spacing", "ind", "contextualSpacing", "mirrorIndents", "suppressOverlap",
             "jc", "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl",
             "divId", "cnfStyle", "rPr", "sectPr", "pPrChange")


def restyle_paragraph(pPr, style_id, rev_id, author, stamp=None):
    """Set the paragraph's style to `style_id` as a TRACKED revision. Returns 1, or 0 when
    it already has that style (a revision that changes nothing is not written).

    `w:pPrChange` holds the paragraph's PREVIOUS base properties — everything but `rPr`,
    `sectPr` and any earlier change, which `CT_PPrBase` does not allow — so rejecting it
    restores the author's paragraph exactly. The paragraph MARK's `rPr` and a section
    break are never touched.
    """
    cur = pPr.find(q("pStyle"))
    if style_id is None or (cur is not None and cur.get(q("val")) == style_id):
        return 0
    # A PENDING REVISION IS SOMEONE'S RECORD, AND IT IS NOT OURS TO REPLACE. A paragraph
    # holds one `w:pPrChange`; replacing it would lose a co-author's un-reviewed style
    # change (a tool may only ADD), so ours is not written at all.
    if pPr.find(q("pPrChange")) is not None:
        return 0
    old = etree.Element(q("pPr"))
    for child in pPr:
        name = etree.QName(child).localname
        if name not in ("rPr", "sectPr", "pPrChange"):
            old.append(copy.deepcopy(child))
    if cur is None:
        cur = etree.Element(q("pStyle"))
        pPr.insert(0, cur)
    cur.set(q("val"), style_id)
    change = _el(q("pPrChange"), {q("id"): str(rev_id), q("author"): author,
                                  q("date"): stamp or STAMP})
    change.append(old)
    pPr.append(change)
    return 1


def _rpr_insert(rPr, child):
    """Put `child` at its schema position among `rPr`'s children."""
    name = etree.QName(child).localname
    rank = RPR_ORDER.index(name) if name in RPR_ORDER else len(RPR_ORDER)
    for n, existing in enumerate(rPr):
        other = etree.QName(existing).localname
        if (RPR_ORDER.index(other) if other in RPR_ORDER else len(RPR_ORDER)) > rank:
            rPr.insert(n, child)
            return
    rPr.append(child)


def _enum_value(el, absent):
    """The `w:val` of an ENUMERATION element, or `absent` when the element is not there.

    NOT `docxtext.on_off`, which asks "is this ST_OnOff element ON?". Every value of
    `w:vertAlign` reads TRUE through `on_off`, including `baseline`.

    `.lower()` because Word tolerates a capitalised member; without it
    `w:val="Superscript"` would collect a revision that changes nothing.

    LIMIT: this reads the run's DIRECT properties only. A run raised by its character style
    or by `w:docDefaults` reads as `absent`, so a `format baseline` repair finds "nothing to
    change" and the glyph stays raised.
    """
    if el is None:
        return absent
    return (el.get(q("val")) or absent).strip().lower()


def restyled(rPr, op, rev_id, author, stamp=None):
    """A run's NEW `w:rPr` for `op`, carrying a `w:rPrChange` with its previous one.

    `None` when the run already has the property: a tracked change that changes nothing is
    a revision the author has to read and reject for no reason, and it would make the
    applied count claim work that was not done. The caller reports it rather than emitting
    it — the same rule `provenance.py` applies to a replacement identical to its anchor.
    """
    tag, want = FORMAT_OPS[op]
    was = None if rPr is None else rPr.find(q(tag))
    # A VALUE OP READS THE VALUE, A TOGGLE OP READS ON/OFF. `docxtext.on_off` answers
    # "is this ST_OnOff element on?", and a `w:vertAlign` is not an ST_OnOff at all — put
    # through it, `<w:vertAlign w:val="superscript"/>` reads as ON and
    # `<w:vertAlign w:val="baseline"/>` reads as ON too, so a superscript request over
    # already-superscript text and over baseline text would give the same answer.
    if isinstance(want, str):
        now = _enum_value(was, "baseline")
    else:
        now = docxtext.on_off(was, default=False)
    if now == want:
        return None
    new = copy.deepcopy(rPr) if rPr is not None else etree.Element(q("rPr"))
    for stale in new.findall(q("rPrChange")):
        new.remove(stale)                      # one revision per run, the newest
    prev = etree.Element(q("rPr"))
    for child in list(new):
        prev.append(copy.deepcopy(child))
    existing = new.find(q(tag))
    if existing is not None:
        new.remove(existing)                   # an explicit `w:i w:val="false"`
    # TURNING A PROPERTY OFF IS AN EXPLICIT `w:val="0"`, NOT AN ABSENCE. Deleting the
    # `w:i` would leave the run inheriting its paragraph or character style, which is
    # often italic in a table cell or caption. It also has to be a real element for
    # `rejected_rpr` to have something to invert (reject restores the source).
    el = etree.Element(q(tag))
    if isinstance(want, str):
        # THE SAME RULE, AND FOR A VALUE IT IS NOT EVEN A CHOICE. `baseline` is a legal
        # member of `ST_VerticalAlignRun`, so returning to it is written out rather than
        # deleted — and it has to be a real element for `rejected_rpr` to invert.
        el.set(q("val"), want)
    elif not want:
        el.set(q("val"), "0")
    _rpr_insert(new, el)
    change = _el(q("rPrChange"), {q("id"): str(rev_id), q("author"): author,
                                  q("date"): stamp or STAMP})
    change.append(prev)
    new.append(change)                         # ALWAYS LAST — see RPR_ORDER
    return new


def rejected_rpr(rPr):
    """The properties a run would have if its formatting revision were REJECTED.

    This is the inverse `preservation` needs and the one a test can check without Word:
    a tracked formatting change is only tracked if rejecting it gives the source back.
    """
    if rPr is None:
        return None
    change = rPr.find(q("rPrChange"))
    if change is None:
        return copy.deepcopy(rPr)
    inner = change.find(q("rPr"))
    out = etree.Element(q("rPr"))
    for child in list(inner if inner is not None else []):
        out.append(copy.deepcopy(child))
    return out


#: : `paragraph_text` renders these elements as these characters, so a run built FROM that
#: : text has to render them back as elements. Word cannot store a line break inside a
#: : `w:t`, and `preservation.rejected_text` uses `\n` as its PARAGRAPH separator.
#: :
#: : WRITTEN OUT, NOT INVERTED. `w:br` and `w:cr` both render `"\n"`, so inverting
#: : `docxtext.SEPARATORS` would keep whichever comes last and turn `<w:br/>` into
#: : `<w:cr/>`. A `w:cr` that an edit spans is rebuilt as a `w:br`: the same line break to
#: : a reader and to `preservation.rejected_text`.
_UNSEP = {"\n": f"{docxtext.W}br", "\t": f"{docxtext.W}tab"}


def _mk_run(text, rPr, deleted=False):
    r"""One run for `text`, with `\n` and `\t` written back as `w:br` and `w:tab`.

    The translation lives here because every path that rebuilds text (`_slices`,
    `_italic_symbols`, `emit_format`) goes through this function and may be handed a
    separator; a literal newline inside `w:t` breaks the preservation check.

    A DELETED separator is written as an ordinary `w:delText` run holding nothing, because
    `w:br` has no `delText` equivalent; the element itself is never struck: `edit_regions`
    never puts a separator inside a changed region on any path that reaches here.
    """
    r = etree.Element(q("r"))
    if rPr is not None:
        r.append(copy.deepcopy(rPr))
    if isinstance(text, ElementText):
        r.append(copy.deepcopy(text.el))
        r[-1].tail = None
        return r
    if not deleted and any(c in text for c in _UNSEP):
        buf = ""
        for ch in text:
            if ch in _UNSEP:
                if buf:
                    t = etree.SubElement(r, q("t"))
                    t.text = buf
                    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                    buf = ""
                etree.SubElement(r, _UNSEP[ch])
            else:
                buf += ch
        if buf:
            t = etree.SubElement(r, q("t"))
            t.text = buf
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        return r
    t = etree.SubElement(r, q("delText") if deleted else q("t"))
    t.text = text
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return r


# ------------------------------------------------------- slicing a span back into runs
# A PARAGRAPH'S FORMATTING IS PART OF ITS MEANING. `M = 4.32` is an italic `M` and an
# upright remainder; `R²` is an `R` and a superscript `2`; `η²p` is three runs. Rebuilding
# a replaced span as ONE run in the FIRST run's formatting returns `R2`, which is a
# different quantity, and italicises `= 4.32`. preservation.py cannot see either: the text
# and the element counts are identical. So a span is sliced back into the runs it came
# from, and the replacement is ALIGNED to the anchor so the characters the two share keep
# the formatting of the characters they correspond to.
def _slices(atoms, s0, s1):
    """[(text, rPr)] covering [s0, s1) of the paragraph's flat text, run by run."""
    out, off = [], 0
    for a in atoms:
        if a["k"] not in ("text", "frozen"):
            continue
        n = len(a.get("text", ""))
        lo, hi, off = off, off + n, off + n
        if hi <= s0 or lo >= s1 or not n:
            continue
        cut = a["text"][max(s0, lo) - lo:min(s1, hi) - lo]
        if cut:
            out.append((cut, a.get("rPr")))
    return out


def _rpr_at(atoms, pos):
    """The formatting in force at flat offset `pos` (the last run's, past the end)."""
    off, last = 0, None
    for a in atoms:
        if a["k"] not in ("text", "frozen"):
            continue
        n = len(a.get("text", ""))
        if n and off <= pos < off + n:
            return a.get("rPr")
        if n:
            last = a.get("rPr")
        off += n
    return last


def _italic_symbols(text, rPr):
    """[(text, rPr)] for INSERTED text, with every APA statistical symbol in it italic.

    Inserted text otherwise takes the formatting in force where the change began, which is
    usually upright. `notation.symbol_operator` is the same rule the italics sweep uses, so
    the two cannot disagree about what a symbol is. Only the symbol is restyled; its
    operator and value keep `rPr`.
    """
    import notation                           # noqa: E402  (no cycle: it never imports us)
    out, cut = [], 0
    for m in notation.symbol_operator().finditer(text or ""):
        a, b = m.span(1)
        out.append((text[cut:a], rPr))
        on = copy.deepcopy(rPr) if rPr is not None else etree.Element(q("rPr"))
        for old in on.findall(q("i")):
            on.remove(old)
        _rpr_insert(on, etree.Element(q("i")))
        out.append((text[a:b], on))
        cut = b
    out.append((text[cut:], rPr))
    return [x for x in out if x[0]]


# A TOKEN, for the purpose of minimal tracked changes: a NUMBER or a WORD. Nothing else
# is snapped to, because nothing else is read as a unit.
#
# A pure character diff of `r(98) = .21` -> `r(91) = .24` gives minimal, unreadable digit
# fragments, and accepting one but not the other publishes a statistic that never existed.
# A number is checked and accepted as one value, so the smallest change to it is the whole
# literal. A word likewise: `consists` -> `consisted` as `consist[s->ed]` asks the reader
# to reassemble it.
_TOKEN = re.compile(r"[0-9]+(?:[.,:][0-9]+)*|[^\W\d_]+(?:['’‐-―-][^\W\d_]+)*",
                    re.UNICODE)

# An `equal` island BETWEEN two changes is context only if it is substantial NEXT TO what
# changed. A floor of three characters plus a scale-relative rule: an island shorter than
# the smaller of the two changes around it only splits one change into three. A fixed
# floor alone can keep a shared `, and` inside a rewritten sentence, which then shows as
# struck text identical to what is written back. A statistic keeps its islands
# (`, p < .05, 95%[` between two small changes), which must not merge, or the `p` would
# be swallowed again.
_MAX_ISLAND = 3


# A STATISTICAL CLAUSE IS A PROTECTED ISLAND, WHATEVER ITS LENGTH. `_island_ok` is
# otherwise length-only, so an unchanged `p < .001` between two longer changes would
# be struck and written straight back: one check RETYPING the text another check
# exists to raise.
#
# It is deliberately NARROW: prose is merged; a value someone could accept half of
# is not.
_STAT_ISLAND = re.compile(
    r"[pP]\s*[<>=≤≥]\s*[.0-9]"                      # p < .001, p = .034
    r"|\b\d{1,3}\s*%\s*(?:CI|confidence)"           # 95% CI
    r"|\bCI\s*[\[(]"                                # CI [.02, .31]
    r"|\bd[fz]?\s*=\s*[-.0-9]"                      # d = .42, df = 147, z = -3.13
    r"|[ηω]\s*2?\s*p?\s*=|\beta2p?\s*="             # eta squared, partial and not
    r"|\b[rtF]\s*\(\s*\d"                           # r(147), t(96), F(1, 282)
    r"|\b[rtFβbM]\s*=\s*[-.0-9]",                   # r = .16, F = 4.2, M = 3.51
    re.UNICODE)


def _island_ok(gap, before, after, text=""):
    """True when an unchanged stretch of `gap` characters is worth keeping as context.

    `text` is the island itself, and it is what makes the rule more than arithmetic: a
    stretch holding a statistic is kept however short it is. See `_STAT_ISLAND`.
    """
    if gap > 0 and _STAT_ISLAND.search(text):
        return True
    return gap > max(_MAX_ISLAND, min(before, after))


def _snap(s, lo, hi):
    """Widen [lo, hi) to cover any token of `s` it only partially overlaps."""
    for m in _TOKEN.finditer(s):
        a, b = m.span()
        # STRICT overlap. A region that merely ABUTS a token (an insertion point at its
        # edge) has not cut it, and widening there is how a pure insertion of `.` turns
        # back into a replacement of `al` — the first of the two screenshots.
        if a < hi and lo < b:
            lo, hi = min(lo, a), max(hi, b)
    return lo, hi


def edit_regions(find, replace):
    """The MINIMAL regions of `find` that must change, as [(f0, f1, inserted_text)].

    The point of minimal tracked changes is that a reader can see what changed without
    comparing two near-identical sentences: adding one full stop must not strike and
    re-insert the whole anchor.

    IT IS NOT ONLY A READABILITY RULE. A replacement spanning more than it changes RETYPES
    everything else inside its anchor, including a defect another check has flagged.
    Regions that stop at the changed numbers leave, say, a wrong `p` alone for the check
    whose job it is. `carry_forward` is the gate for what is left.

    Returns [] when nothing differs; the caller treats that as an edit that changes
    nothing, which is a defect elsewhere and not this function's to hide.
    """
    if find == replace:
        return []
    ops = difflib.SequenceMatcher(None, find, replace, autojunk=False).get_opcodes()
    ch = [k for k, o in enumerate(ops) if o[0] != "equal"]
    if not ch:
        return []
    # A GROUP IS A RANGE OF OPCODES, AND ITS SPAN IS READ BACK OFF THE OPCODES.
    #
    # Do not track region bounds by accumulated shifts: the two sides move equally only
    # while widening stays inside an `equal` run, and on a dense rewrite snapping crosses
    # it. The regions then overlap or run backwards, the rebuild check refuses them, and
    # the fallback strikes the whole anchor.
    #
    # A group's find span is `ops[first].i1 .. ops[last].i2` and its replace span is
    # `ops[first].j1 .. ops[last].j2`. Exact, from the matcher, with nothing accumulated.
    groups = [[k, k] for k in ch]

    def size(r):
        return max(r[1] - r[0], r[3] - r[2])

    def snapped(g):
        """A group's span, widened to whole tokens EQUALLY in both strings.

        The equal run on either side of a change has the SAME LENGTH in `find` and in
        `replace`, so extending a boundary by n characters is exactly `-n` on both sides.
        The extension is the larger of what the two strings need, and it repeats because
        widening one can expose a partial token in the other.
        """
        f0, f1 = ops[g[0]][1], ops[g[1]][2]
        r0, r1 = ops[g[0]][3], ops[g[1]][4]
        left = right = 0
        for _ in range(8):
            a, b = _snap(find, f0 - left, f1 + right)
            c, d = _snap(replace, r0 - left, r1 + right)
            nl = max((f0 - left) - a, (r0 - left) - c)
            nr = max(b - (f1 + right), d - (r1 + right))
            if nl <= 0 and nr <= 0:
                break
            left += max(0, nl)
            right += max(0, nr)
        return [f0 - left, f1 + right, r0 - left, r1 + right]

    # MERGE UNTIL NOTHING COLLIDES. Two adjacent groups merge when what separates them,
    # after snapping, is not an island worth keeping — which now covers BOTH the island
    # rule and the overlap the snapping itself creates, because an overlap is a negative
    # gap and no negative gap is ever `_island_ok`. Merging is monotone (one fewer group
    # each pass), so the loop is bounded by the opcode count.
    while True:
        out = [snapped(g) for g in groups]
        at = None
        for k in range(1, len(out)):
            if not (_island_ok(out[k][0] - out[k - 1][1], size(out[k - 1]), size(out[k]),
                               find[out[k - 1][1]:out[k][0]])
                    and _island_ok(out[k][2] - out[k - 1][3], size(out[k - 1]), size(out[k]),
                                   replace[out[k - 1][3]:out[k][2]])):
                at = k
                break
        if at is None:
            break
        groups[at - 1] = [groups[at - 1][0], groups[at][1]]
        del groups[at]
    def _trim(i1, i2, j1, j2):
        """The region with the affixes its two halves SHARE removed.

        Snapping widens every group to whole tokens, which can cross characters both strings
        share: an insertion before `)` becomes a region that strikes `)` and retypes it. Such
        regions rebuild the replacement exactly, so only `non_minimal` notices.

        Removing k shared characters from a region's front leaves them in the preceding
        `find[prev:i1]` run and removes them from the insertion, so the rebuilt string is
        unchanged; the same holds for the tail. The rebuild check below still runs.

        IT CUTS ONLY AT A TOKEN BOUNDARY IN BOTH STRINGS: `consists` -> `consisted` must stay
        a whole-word change, not `s` -> `ed`, and a number must not become a digit-by-digit
        edit. `_TOKEN` matches words and numbers only, so punctuation and whitespace are
        already boundaries: `')'`, `'and'` and a leading space trim, `'consist'` does not.
        """
        def edge(s, k):
            """True when no token of `s` STRICTLY spans position `k`."""
            return not any(a < k < b for a, b in
                           (m.span() for m in _TOKEN.finditer(s)))

        f, r = find[i1:i2], replace[j1:j2]
        n = 0
        while n < len(f) and n < len(r) and f[n] == r[n]:
            n += 1
        while n > 0 and not (edge(f, n) and edge(r, n)):
            n -= 1
        i1, j1 = i1 + n, j1 + n
        f, r = find[i1:i2], replace[j1:j2]
        m = 0
        while m < len(f) and m < len(r) and f[-1 - m] == r[-1 - m]:
            m += 1
        while m > 0 and not (edge(f, len(f) - m) and edge(r, len(r) - m)):
            m -= 1
        return i1, i2 - m, j1, j2 - m

    regions = [(i1, i2, replace[j1:j2])
               for i1, i2, j1, j2 in (_trim(*o) for o in out)
               if find[i1:i2] != replace[j1:j2]]
    # A REGION SET THAT DOES NOT REBUILD THE REPLACEMENT IS WRONG, AND SILENTLY SO.
    # Checked here, where it can still be acted on. Falling back to the whole span is
    # worse to read but never wrong.
    rebuilt, prev = [], 0
    for i1, i2, ins in regions:
        rebuilt.append(find[prev:i1]); rebuilt.append(ins); prev = i2
    rebuilt.append(find[prev:])
    if "".join(rebuilt) != replace:
        return [(0, len(find), replace)]
    return regions


def non_minimal(root, choice_dels=(), known=()):
    """[(struck, inserted, the part they SHARE)] for every revision that strikes more
    than it changes. The gate for minimal tracked changes.

    IT READS THE WRITTEN DOCUMENT, not the edit list: a rule enforced only inside the
    function that satisfies it is a function agreeing with itself.

    A DECLARED `choice` GROUP IS EXEMPT: Word's model for "here are two answers" is one
    deletion and N insertions, so that deletion has to be a span every answer can replace
    (the affixes they ALL share, never one answer's own regions).

    A WHOLE-NODE HYPERLINK REPLACEMENT IS OUTSIDE THIS GATE'S REACH, ON PURPOSE.
    `emit_swap` strikes a `w:hyperlink` entire and inserts a replacement, because a link's
    ADDRESS lives in `word/_rels/<part>.rels` and belongs to the NODE. Its `w:del` is alone
    inside one node and its `w:ins` inside the next, so the loop below never pairs them.
    Do not make it cross that boundary: a lone `w:del` in one hyperlink and a `w:ins` in the
    next can be unrelated revisions (e.g. an author's own tracked URL correction), and
    `main` treats any hit here as fatal. Instead `emit_swap` measures the cost where it
    holds both addresses, `main` prints it, and the `WHOLE LINK REPLACED` banner says it.

    `choice_dels` IS THE SET OF `w:id`s THE EMITTER WROTE FOR A DECLARED CHOICE. The gate
    is told, and does not infer it from the markup shape (a deletion followed by two
    insertions can also come from two unrelated edits).

    `known` IS THE SOURCE PART'S OWN REVISIONS (`preservation.revisions`). How broadly a
    co-author tracked a change is not this tool's doing, so a pair with a known half is left
    out. The identity is that set's whole key, never the author alone: a co-author may carry
    the name this tool writes under.

    AND IT DOES NOT TRUST `edit_regions` TO JUDGE ITS OWN OUTPUT: its fallback returns one
    whole-span region when it fails. The shared-affix test underneath is independent of it.
    """
    out = []
    choice_dels = {str(x) for x in (choice_dels or ())}
    for d in root.iter(q("del")):
        if d.get(q("id")) in choice_dels:
            continue  # a DECLARED `choice` group
        # ONLY AN IMMEDIATE SIBLING. Crossing out of a `w:hyperlink` to find an answer in the
        # next one pairs unrelated revisions. See the docstring.
        nxt = d.getnext()
        if nxt is None or nxt.tag != q("ins"):
            continue                      # a deletion with no answer beside it
        if known and any(preservation._revision_key(e) in known for e in (d, nxt)):
            continue                      # the source document already had it
        struck = "".join(t.text or "" for t in d.iter(q("delText")))
        # THE FIRST INSERTION ONLY. A later `w:ins` after it belongs to whatever edit
        # wrote it; this deletion's answer is the one immediately following.
        added = "".join(t.text or "" for t in nxt.iter(q("t")))
        if not struck or not added:
            continue                      # a pure deletion or a pure insertion is minimal
        regions = edit_regions(struck, added)
        if len(regions) == 1 and regions[0][0] == 0 and regions[0][1] == len(struck):
            # INDEPENDENT OF `edit_regions`, because this is the branch its fallback lands in:
            # a shared prefix and suffix are computable without any diff.
            #
            # SNAPPED, THOUGH, because the unit is a WORD or a NUMBER: striking `consists` whole
            # for `consisted` is correct. So the question is "does what differs, widened to whole
            # tokens, still fall short of the whole span?", asked IN BOTH STRINGS: `Table` ->
            # `Tables` shares all of `Table`, but `Tables` is ONE token.
            pre = len(os.path.commonprefix([struck, added]))
            suf, cap = 0, min(len(struck), len(added)) - pre
            while suf < cap and struck[-1 - suf] == added[-1 - suf]:
                suf += 1
            s_lo, s_hi = _snap(struck, pre, len(struck) - suf)
            a_lo, a_hi = _snap(added, pre, len(added) - suf)
            lo = min(s_lo, a_lo)
            hi = (len(struck) - suf) + max(s_hi - (len(struck) - suf),
                                           a_hi - (len(added) - suf))
            if (lo, hi) != (0, len(struck)):
                out.append((struck, added, struck[:lo] + struck[min(hi, len(struck)):]))
            continue
        kept = "".join(struck[a:b] for a, b in
                       [(0, regions[0][0])] + [(regions[i][1], regions[i + 1][0])
                                               for i in range(len(regions) - 1)]
                       + [(regions[-1][1], len(struck))]) if regions else struck
        if kept:
            out.append((struck, added, kept))
    return out


def common_affixes(find, replaces):
    """(prefix, suffix) lengths that EVERY replacement shares with `find`.

    A choice ships each alternative as its own `w:ins` after ONE shared `w:del`, so the
    deletion has to be a span every insertion can replace. That rules out per-alternative
    regions and leaves the affixes they all agree on; a choice is read as whole competing
    answers anyway, so the wider span helps.
    """
    # `is not None`, NOT TRUTHINESS. `replace: ""` is a proposed DELETION and one of the
    # answers: it shares no prefix or suffix with the anchor, and dropping it would return
    # affixes wider than the deletion can honour, so accepting it would apply it by half.
    reps = [r for r in replaces if r is not None]
    if not reps:
        return 0, 0
    pre = min(len(os.path.commonprefix([find, r])) for r in reps)
    suf = len(find)
    for r in reps:
        n, k = min(len(find), len(r)) - pre, 0
        while k < n and find[len(find) - 1 - k] == r[len(r) - 1 - k]:
            k += 1
        suf = min(suf, k)
    return pre, max(0, suf)


def _proposes_a_change(e):
    """Does this edit ASK for a revision on the characters it is anchored to?

    A named predicate because `apply_edits_to_paragraph` uses it twice:

      * it selects the edits that answer YES before those that answer NO, so a finding with
        nothing to propose cannot take a span from a correction that has one;
      * it refuses to file a NO in `layered`, the list of edits whose CHANGE was not made.

    A `withheld` edit answers YES deliberately: it proposed a real change and the
    provenance gate refused the VALUE, which is a different axis with its own banner.

    `bool` is not decoration: `format` is a dict in real edits and `replace` may be the
    empty string, a proposed DELETION that must answer YES, hence `is not None`.
    """
    return e.get("replace") is not None or bool(e.get("format"))


def apply_edits_to_paragraph(p, edits, counter, failures=None, layered=None,
                             new_cid=None, alternatives=None, emitted=None,
                             choice_dels=None, settled=None, links=None,
                             swapped=None, inherited=0, alt_of=None, styles=None):
    """Apply ALL edits belonging to paragraph `p` in ONE rebuild, preserving structure.

    Returns the list of edit ids actually applied. Anything refused is appended to
    `failures` as (id, reason) and never dropped silently.

    `alt_of` maps each `choice` alternative's key to the key of the member whose span it
    joined, the one `strike` charges the group's `w:del` to. It lets `main` ask whether the
    GROUP wrote anything before exempting an alternative from the NOT APPLIED banner.

    `layered` collects the edits that were ANCHORED but whose change was NOT made, as
    (id, route) where route is one of `overlap` (another layer already changes those
    characters), `overlap-neither` (it does, and could not write a revision either),
    `overlap-elsewhere` (it took the span but rewrites none of THESE characters, so only
    this tool's reservation kept them apart), `frozen` (the span sits inside a hyperlink, a
    field or across a line break the tool must not cut) or `withheld` (the provenance gate
    refused the value). The route lets `main` tell the author WHY, per comment.

    `swapped` collects `(edit key, old address, new address, unchanged characters struck)`
    for every hyperlink node swap, for the `WHOLE LINK REPLACED` banner and the run report.
    It is recorded by the emitter because `non_minimal` cannot see this cost.

    `links` is this part's `LinkPart` (its hyperlink relationships), or None when the part
    has none. It lets a URL repair inside a `w:hyperlink` ship as a tracked change: the
    container is replaced whole, address and all. See `_hyperlink_swap`.

    `settled` collects the collisions decided by the fixed ranking (text corrections over
    formatting repairs), as (loser id, winner id, the phrase the loser would have restyled,
    the winner's replacement text). `main` passes them to `summary_lines`, which names every
    one at the head of the review copy.
    """
    atoms, refuse = paragraph_atoms(p, inherited)
    if refuse is not None:
        # A PARAGRAPH THIS CANNOT REBUILD CAN STILL CARRY A COMMENT. A manuscript in revision
        # carries unaccepted tracked changes; a comment range needs no rewrite, it wraps the
        # paragraph's existing children untouched. Replacements stay refused, because rewriting
        # the runs would corrupt them.
        # AN EDIT WITH A `replace` IS ANCHORED TOO: its comment id is already allocated, and a
        # `w:comment` with no `commentRangeStart` is invisible in Word while still being counted
        # as delivered.
        rewriting = [(e, cid) for e, cid in edits if e.get("replace") is not None]
        commenting = [(e, cid) for e, cid in edits if cid is not None]
        if failures is not None:
            for e, cid in rewriting:
                failures.append((e["id"], f"{refuse} — a replacement would have to rewrite "
                                          + ("it; delivered as an attributed COMMENT "
                                             "stating the proposed change"
                                             if cid is not None else
                                             "it; delivered as nothing")))
        # AND IT IS `layered`, WHICH IS WHAT TELLS THE AUTHOR WHICH ROUTE IT TOOK. These
        # ids are returned as applied — they anchored a comment — but no `w:ins`/`w:del`
        # was emitted for them. That used to matter to the SELF-CHECK too, because the
        # expectation was derived from the edit list and a non-empty `replace` implied a
        # revision; the run reported a correct document as UNFIT the moment the comment was
        # anchored (rc 2 -> 1 on the sourced control). The expectation now comes from what
        # the emitter wrote, so this list no longer feeds any arithmetic — it is the
        # channel for "reached the author as a comment", which is what the run prints.
        if layered is not None:
            for e, cid in rewriting:
                if cid is not None:
                    # THE FOURTH ROUTE. `refuse` names a paragraph this tool will not rebuild (it holds
                    # unaccepted tracked changes), so the route is recorded here rather than inferred later.
                    layered.append((_key(e), _REFUSE_ROUTE.get(refuse, "unrebuildable")))
        if not commenting:
            return []
        # AFTER w:pPr, NOT AT INDEX 0. OOXML requires the paragraph properties to be the FIRST
        # child of a w:p; a commentRangeStart in front of them makes Word report "unreadable
        # content", and recovery can drop the comment anchors.
        first = 1 if (len(p) and p[0].tag == q("pPr")) else 0
        for e, cid in commenting:
            p.insert(first, _el(q("commentRangeStart"), {q("id"): str(cid)}))
        for e, cid in commenting:
            p.append(_el(q("commentRangeEnd"), {q("id"): str(cid)}))
            ref = etree.SubElement(p, q("r"))
            rp = etree.SubElement(ref, q("rPr"))
            etree.SubElement(rp, q("rStyle")).set(q("val"), "CommentReference")
            etree.SubElement(ref, q("commentReference")).set(q("id"), str(cid))
        return [e["id"] for e, _ in commenting]

    full = "".join(a.get("text", "") for a in atoms if a["k"] in ("text", "frozen"))

    # Where every frozen container sits, so an edit landing inside one can be refused.
    #
    # TWO KINDS OF FROZEN, AND THEY DOWNGRADE DIFFERENTLY. A CONTAINER (a hyperlink, or a run
    # inside a complex field's result) carries structure `_mk_run` cannot rebuild, so any edit
    # whose ANCHOR crosses it must become a comment: rebuilding the span from `_slices` writes
    # the container's text out as a plain run and the container is GONE. A SEPARATOR is frozen
    # only because it may not be CUT; `_mk_run` writes it back as its own element, so an edit
    # that spans one is safe as long as nothing it changes lands on it. Testing only the
    # changed regions against containers as well loses hyperlinks.
    frozen_spans, sep_spans, off = [], [], 0
    #: `(start, end, kind)` for every CONTAINER in `frozen_spans` — the same spans, with
    #: what each one is. `frozen_spans` stays a list of pairs because the refusal test only
    #: needs the extent; the KIND is only for the sentence the author reads.
    frozen_kinds = []
    for a in atoms:
        if a["k"] in ("text", "frozen"):
            # `a["field"]` is a text run sitting inside a complex field's RESULT. It reads
            # like ordinary text and Word will throw it away on the next field update, so
            # it is frozen for the same reason a hyperlink is: an edit there reaches the
            # author as a comment carrying the correction, not as a change that vanishes.
            if a["k"] == "frozen" or a.get("field"):
                span = (off, off + len(a["text"]))
                (sep_spans if a.get("wrap_run") else frozen_spans).append(span)
                if not a.get("wrap_run"):
                    frozen_kinds.append(span + (frozen_kind(a),))
            off += len(a["text"])

    located = []
    for e, cid in edits:
        if e["find"] not in full:
            continue
        if e.get("all"):
            start = 0
            for i in docxtext.whole_matches(full, e["find"]):
                # EVERY OCCURRENCE GETS ITS OWN COMMENT, otherwise a comment-only `all: true` edit
                # emits nothing for the others while the run reports them applied.
                #
                # AND ITS OWN DICT, so that a per-occurrence fact (the `NOT APPLIED` banner: one
                # occurrence clean, one inside a hyperlink) can be stored on it. `_uid` is what the
                # emitter counts under; `id` is unchanged. OCCURRENCE 0 KEEPS THE OBJECT `main`
                # ALREADY GAVE A COMMENT ID TO, because `comment_specs` holds that dict. `main` gives
                # every target paragraph its own copy, so mutating it here is confined to this one.
                if start == 0:
                    e_i, c_i = e, cid
                else:
                    e_i = dict(e)
                    c_i = new_cid(e_i) if new_cid else None
                # `_uid` must be unique across the whole run, not just this paragraph, so
                # its paragraph half comes from `main` (which knows the index) and only
                # the occurrence half is added here. A memory address would be unique and
                # would also make the delivery record differ between two runs of the same
                # inputs, which is the property that lets a record be compared at all.
                e_i["_uid"] = f"{e.get('_uid', e['id'])}-{len(located)}"
                located.append([i, e_i, c_i])
                start = i + len(e["find"])
        else:
            # `_at` is where main() resolved this edit's own match. Falling back to
            # `full.find` would put every edit sharing an anchor on the first instance,
            # which is the defect `occurrence` exists to prevent.
            located.append([e.get("_at", full.find(e["find"])), e, cid])
    located.sort(key=lambda t: t[0])
    if not located:
        return []

    # Reject overlapping anchors rather than producing corrupted markup, and reject any
    # anchor that reaches into a hyperlink or other frozen container.
    #
    # THE CHARACTERS BELONG TO THE EDIT THAT ASKS FOR A REVISION ON THEM. A greedy sweep in
    # start order lets a comment-only finding reserve a span, which downgrades the real
    # correction underneath with a sentence about a revision that does not exist. So
    # selection runs in passes over the start-ordered list: edits that propose a revision
    # first, then those that do not. Within a pass the order is unchanged, and members of a
    # `choice` group all sit in the first pass, adjacent, sharing their one `w:del`. The
    # overlap test is against every span already taken.
    #
    # AND THE FIRST PASS IS ITSELF TWO: text corrections rank above format-only repairs
    # (every number from evidence comes before APA and form). Word carries one text revision
    # over a span, and a correction rewrites the characters a restyle would restyle, so
    # text-before-form is the only order that produces a coherent document. Rank 0 means
    # *this edit rewrites characters* (or proposes to, as a comment), rank 1 *this edit only
    # restyles them*. A `band` field on an edit says what KIND of rule it serves and is
    # deliberately not read here. The losing restyle still reaches the author as an
    # attributed comment with the NOT APPLIED banner.
    #
    # KNOWN LIMIT: the span reserved for a text repair is `len(e["find"])` (the LOCATOR),
    # while the revision written covers only `edit_regions(find, replace)`. So some restyles
    # are demoted although Word could have carried both.
    chosen, applied_ids = [], []

    def _rank(e):
        if e.get("replace") is not None:
            return 0                                  # bands 1-4: it changes the TEXT
        if e.get("format"):
            return 1  # band 5: APA and form
        return 2                                      # proposes nothing at all

    def _para_op(e):
        spec = e.get("format") if isinstance(e.get("format"), dict) else {}
        return e.get("replace") is None and spec.get("op") in PARA_OPS

    def _restyle_span(e):
        """The STRING a format-only edit asks to restyle: its `format.span`.

        One function because the head summary prints it too. `_restyle_window` turns this into
        offsets; this is the text the author reads.
        """
        spec = e["format"] if isinstance(e.get("format"), dict) else {}
        return str(spec.get("span") or e["find"])

    def _restyle_window(at, e):
        """The characters a format-only edit RESTYLES — which is all it may reserve.

        `format: {op: italic, span: "η"}` on an anchor of `in suffering (η2 = .01`
        writes ONE `w:rPrChange`, over one character. Reserving the anchor reserved
        twenty-two. This computes exactly what `emit_format` goes on to restyle, so
        narrowing the reservation cannot change which characters end up restyled — and
        the end-to-end replay confirms it: accepted and rejected text byte-identical to
        the previous tree on both of the author's documents.

        The clamp to the anchor's end is not new behaviour: `emit_format` iterated
        `_slices(atoms, span["start"], span["end"])`, so a `span` longer than what
        remains of the anchor was already cut off by the iteration. The fallback to the
        whole anchor covers a `format` with an empty `span`, which addresses the anchor
        itself.
        """
        want = _restyle_span(e)
        k = e["find"].find(want)
        lo = at + (k if k >= 0 else 0)
        hi = min(lo + len(want), at + len(e["find"]))
        return (lo, hi) if hi > lo else (at, at + len(e["find"]))

    def _written(span):
        """The characters the span's own revision REWRITES, not the ones it searched on.

        `edit_regions` for an ordinary replacement (the same call `emit_edit` makes, so this
        cannot drift from what is emitted), and for a choice group the one shared deletion
        computed from `common_affixes`, which is wider than any single member's regions.
        """
        w = span["e"]
        s0, s1 = span["start"], span["end"]
        if span.get("alts"):
            answers = [w] + span["alts"]
            pre, suf = common_affixes(w["find"],
                                      [a.get("replace") or "" for a in answers])
            return [(s0 + pre, s1 - suf)]
        return [(s0 + f0, s0 + f1)
                for f0, f1, _ins in edit_regions(w["find"], w.get("replace") or "")]

    def _meets(lo, hi, intervals, points=True):
        """Does [lo, hi) touch any of these, counting a zero-width point as a POINT?

        A zero-width interval is an INSERTION POINT (characters added, none struck). One at
        either EDGE of the restyle is beside it, so only a point strictly within blocks.

        `points=False` DROPS the zero-width regions, and the two kinds of caller ask different
        questions:

          * `_can_nest` asks *"can `emit_plain` write this safely?"*: an insertion point inside
            the restyle splits it and the cursor cannot represent that. It keeps `points=True`.
          * everything that makes a CLAIM ABOUT THE AUTHOR'S DOCUMENT asks *"did the winner
            REWRITE these characters?"*: a pure insertion rewrites none, and Word would carry
            both revisions.
        """
        for a, b in intervals:
            if a == b:
                if points and lo < a < hi:
                    return True
            elif max(a, lo) < min(b, hi):
                return True
        return False

    def _can_nest(lo, hi, e, span):
        """May this restyle travel INSIDE the replacement that took the span?

        A replacement rebuilds its whole anchor but only STRIKES the regions that differ;
        everything between them it re-emits as the author's own runs. A restyle landing in
        one of those stretches can be carried by Word together with it.

        `comment_only` is excluded because such a span is never rebuilt: nesting into it
        would report a revision that is not in the file.

        A zero-width region is an INSERTION POINT; one exactly at either edge of the restyle
        is beside it, and only a point strictly within blocks.
        """
        if e.get("replace") is not None or not e.get("format"):
            return False
        if span["e"].get("replace") is None or span.get("comment_only"):
            return False
        # A SWAP WINNER REBUILDS A NODE, NOT A SPAN, AND NEVER READS `nested`: a restyle nested
        # into it would be silently lost. Refusing the nest sends it down the ordinary overlap
        # route, whose `overlap-elsewhere` sentence is true here.
        if span.get("swap") is not None:
            return False
        if not (span["start"] <= lo and hi <= span["end"]):
            return False
        if _meets(lo, hi, _written(span)):
            return False
        # AND THE RESTYLES ALREADY NESTED HERE ARE A SECOND DISJOINTNESS OBLIGATION.
        # `emit_plain` walks the cuts inside one run with a cursor that only moves forward, so
        # two overlapping nested windows would emit the shared characters TWICE and the
        # preservation check would reject the whole document. The refusal sends the second
        # restyle down the ordinary overlap route, where it becomes a comment.
        if _meets(lo, hi, [(l, h) for l, h, _e, _c in span.get("nested", ())]):
            return False
        return True

    def _overlap_route(e, span, lo, hi):
        """WHICH overlap this was, and whether the two revisions meet AT ALL.

        `overlap` tells the author *"Word cannot carry two tracked changes over one span"*.
        That is false in two cases:

          * the winner is `comment_only`, so there is no revision on the text at all
            (`overlap-neither`);
          * the loser is a restyle whose characters STRADDLE the winner's anchor edge. It
            cannot be chosen (a correction reserves the whole phrase it searched on) and cannot
            nest (nesting requires containment), but the winner rewrites characters this
            restyle never touches (`overlap-elsewhere`).

        It asks only of a winner that carries a `replace`: `_written` reads `edit_regions` in
        the winner's anchor coordinates, which is wrong for a format-only winner. It asks about
        REWRITES, not insertion points (`points=False`). And it asks about the winner's NESTED
        restyles too: a restyle refused because a sibling already restyles those characters
        does meet a revision, since one stretch of text carries one formatting revision.
        """
        if span.get("comment_only"):
            return "overlap-neither"
        if (e.get("replace") is None and e.get("format")
                and span["e"].get("replace") is not None
                and not _meets(lo, hi, _written(span), points=False)
                and not _meets(lo, hi, [(l, h) for l, h, _e, _c
                                        in span.get("nested", ())])):
            return "overlap-elsewhere"
        return "overlap"

    _ordered = [t for r in (0, 1, 2) for t in located if _rank(t[1]) == r]
    for start, e, cid in _ordered:
        stop = start + len(e["find"])
        # RESERVE WHAT YOU WRITE, NOT WHAT YOU SEARCHED WITH. A format-only edit's anchor is a
        # LOCATOR, deliberately wide, while its revision is the sub-span alone. Reserving the
        # anchor makes edits collide whenever their search strings overlap.
        if e.get("replace") is None and e.get("format"):
            start, stop = _restyle_window(start, e)
        taken = next((s for s in chosen if s["start"] < stop and start < s["end"]), None)
        # A PARAGRAPH STYLE TRAVELS WITH WHATEVER TOOK THE TEXT. Its revision is on the
        # paragraph MARK (`w:pPr`), which no run-level revision touches, so Word carries both.
        # It is applied when the winning span closes (`emit_close`), and its comment rides on
        # that span under its own author, as a nested restyle's does.
        if (taken is not None and _para_op(e) and not _para_op(taken["e"])
                and not taken.get("comment_only") and taken.get("swap") is None):
            taken.setdefault("para", []).append(e)
            if cid is not None:
                taken.setdefault("extra", []).append((e, cid))
                applied_ids.append(e["id"])
            continue
        # A RESTYLE THE WINNER NEVER REWRITES TRAVELS INSIDE IT. `chosen` has to stay
        # disjoint, because the rebuild below walks it, so a restyle inside a replacement's
        # anchor cannot be a span of its own. The replacement already re-emits those
        # characters untouched, and `emit_plain` gives them the new property on the way past.
        if taken is not None and _can_nest(start, stop, e, taken):
            taken.setdefault("nested", []).append((start, stop, e, cid))
            if cid is not None:
                # THE COMMENT TRAVELS AS IT ALWAYS DID, on the winner's span and under
                # this edit's own author name — but NOT through `layered`, so it carries
                # no `NOT APPLIED` banner. The banner is the false sentence this change
                # exists to stop writing.
                taken.setdefault("extra", []).append((e, cid))
                applied_ids.append(e["id"])
            continue
        if taken is not None:
            # OVERLAPPING ANCHORS ARE LAYERED, NOT DROPPED. Two w:ins/w:del pairs cannot cover
            # the same characters, so the losing edit becomes a COMMENT FROM ITS OWN STAGE on
            # the span that won: the author sees both proposals, attributed, and decides.
            #
            # A COLLISION THE RANKING SETTLES (restyle loses to text correction) IS ALSO NAMED
            # AT THE HEAD OF THE DOCUMENT. It is recorded here because the winner is known only
            # at this line. And it is asked of the FOOTPRINTS, not of the fact that a span was
            # lost: the line is written only when the restyle's characters really meet characters
            # the winner REWRITES. A `comment_only` winner writes no revision, and a straddling
            # restyle is demoted for this tool's containment requirement, not for the ranking.
            if (settled is not None and e.get("replace") is None and e.get("format")
                    and taken["e"].get("replace") is not None
                    and not taken.get("comment_only")
                    and _meets(start, stop, _written(taken), points=False)):
                # AND IT CARRIES THE PHRASE, NOT ONLY THE IDS, so the settlement is legible
                # without opening the comment pane.
                settled.append((_key(e), _key(taken["e"]),
                                _restyle_span(e), taken["e"].get("replace") or ""))
            if cid is not None:
                taken.setdefault("extra", []).append((e, cid))
                applied_ids.append(e["id"])
                # AN ALTERNATIVE IS NOT A DISAGREEMENT, AND IT IS NOT A COMMENT.
                #
                # Two members of one `choice` group over one span are the same finding offering two
                # answers. Word's revision model has the shape for this: ONE `w:del` over the source
                # text and N `w:ins` after it, each its own revision. Accept the deletion and exactly
                # one insertion and the sentence reads that way; reject everything and the author's
                # own text comes back character for character.
                if (e.get("choice") and e["choice"] == taken["e"].get("choice")
                        and start == taken["start"]
                        and stop == taken["end"]
                        and e.get("replace") is not None):
                    taken.setdefault("alts", []).append(e)
                    if alternatives is not None:
                        # COUNTED, BECAUSE THE SELF-CHECK COUNTS. An alternative emits a
                        # `w:ins` and SHARES the group's one `w:del`, so expecting a
                        # deletion per replacement makes the count 2/1 against an
                        # expected 2/2 and the run exits 1 — withholding a sound review
                        # copy over arithmetic. Neither `layered` (no revision at all) nor
                        # nothing (a del/ins pair) describes it.
                        alternatives.append(_key(e))
                    if alt_of is not None:
                        alt_of[_key(e)] = _key(taken["e"])
                elif layered is not None and _proposes_a_change(e):
                    # ONLY AN EDIT THAT HAD A CHANGE CAN HAVE BEEN DOWNGRADED: a comment-only finding
                    # was never going to be a tracked change.
                    #
                    # `overlap` presupposes that a revision is on the text. When the edit that TOOK the
                    # span is itself `comment_only` there is none. And whether the revisions meet, not
                    # merely whether a span was lost, decides the sentence.
                    layered.append((_key(e), _overlap_route(e, taken, start, stop)))
            continue
        # AN ANCHOR INSIDE A HYPERLINK OR OTHER FROZEN CONTAINER.
        # A COMMENT is fine: `commentRangeStart` ... `w:hyperlink` ... `commentRangeEnd` is legal
        # OOXML. Refusing would hide every link finding in a manuscript whose DOIs are real
        # hyperlinks. A REPLACEMENT would have to cut the container open, so it is DOWNGRADED to
        # a comment, whose body spells out `CHANGE: "..." -> "..."`.
        #
        # WHAT MATTERS IS WHETHER THE CHANGE TOUCHES THE CONTAINER, NOT WHETHER THE ANCHOR SPANS
        # IT: a correction whose quoted span runs across a line break but edits only one side of
        # it must still ship. `edit_regions` computes the characters that change, so the test is
        # on those; an `all: true` edit keeps the whole-anchor test. A CONTAINER refuses on the
        # whole anchor, a SEPARATOR only on what changes, and the two are told apart so that the
        # author-facing sentence names the right reason.
        frozen = any(fs < stop and start < fe for fs, fe in frozen_spans)
        sep_hit = False
        if not frozen and sep_spans:
            regions = (edit_regions(e["find"], e["replace"])
                       if e.get("replace") is not None and not e.get("all") else None)
            if regions:
                sep_hit = any(fs < start + f1 and start + f0 < fe
                              for f0, f1, _ins in regions
                              for fs, fe in sep_spans)
            else:
                # An `all: true` edit computes no regions, so it keeps the conservative whole-anchor
                # test against separators. For a format edit `start`/`stop` are rebound above to
                # `_restyle_window`, so it is tested on the characters it writes: a restyle whose
                # anchor crosses a hyperlink while its sub-span does not cuts no container and ships.
                sep_hit = any(fs < stop and start < fe for fs, fe in sep_spans)
            frozen = sep_hit
        # A FORMATTING revision splits runs too, so a frozen container is as unsafe for it as
        # for a replacement. `withheld` (the provenance gate refused the VALUE) is the second
        # reason a correction becomes a comment. THE ONE FROZEN CONTAINER THAT CAN STILL SHIP
        # A REVISION is a `w:hyperlink` whose display text IS its address: the whole node is
        # replaced and a relationship minted. `_hyperlink_swap` refuses unless the new address
        # can be READ from the new display text.
        swap = _hyperlink_swap(atoms, start, stop, e, links) if frozen else None
        # ONE SWAP PER NODE, DECIDED HERE AND NOT AFTERWARDS. Two disjoint anchors inside one
        # URL each validate their own regions, so both qualify; the emitter writes the first
        # and the second's correction would be in no revision and no `count`. And it has to be
        # decided BEFORE any loser is routed against this span, so that the `comment_only`
        # every later loser reads (and the ranking summary line) is the final one.
        if swap is not None and any(s.get("swap") is not None
                                    and s["swap"]["el"] is swap["el"] for s in chosen):
            # THE SENTENCE IS THE OVERLAP ONE, NOT THE CONTAINER ONE: the other proposal
            # replaced that link whole, took these characters first and holds the revision.
            swap = None
            if layered is not None and _proposes_a_change(e):
                layered.append((_key(e), "overlap"))
            chosen.append({"start": start, "end": stop, "e": e, "cid": cid,
                           "done": False, "extra": [], "comment_only": True,
                           "swap": None})
            continue
        comment_only = (frozen or bool(e.get("withheld"))) and (
            e.get("replace") is not None or e.get("format")) and swap is None
        # THE REASON TRAVELS WITH THE ID. `main` turns these into the `NOT APPLIED` banner;
        # otherwise the comment states `CHANGE: "x" -> "y"` with no revision in the Review
        # pane. `withheld` is named apart because it already has its own banner.
        if comment_only and layered is not None:
            layered.append((_key(e), _frozen_route(
                e, frozen, sep_hit,
                [k for fs, fe, k in frozen_kinds if fs < stop and start < fe])))
        chosen.append({"start": start, "end": stop, "e": e, "cid": cid,
                       "done": False, "extra": [], "comment_only": comment_only,
                       "swap": swap})
    if not chosen:
        return []
    # `chosen` IS NOT IN DOCUMENT ORDER, AND NOTHING BELOW NEEDS IT TO BE. The spans
    # are DISJOINT, so "which span covers this character" has one answer however the
    # list is ordered, and the emitter asks exactly that.

    for child in list(p):
        p.remove(child)

    applied = []

    def emit(el):
        p.append(el)

    def emit_text(s, rPr):
        if s:
            p.append(_mk_run(s, rPr))

    def _cids(span):
        return (([span["cid"]] if span["cid"] is not None else [])
                + [c for _, c in span.get("extra", [])])

    def emit_open(span):
        """Start a comment range and LEAVE THE TEXT ALONE.

        A COMMENT-ONLY EDIT MUST NOT REWRITE THE RUNS IT COMMENTS ON. Re-emitting the anchor
        as one run with the first atom's rPr changes formatting (APA italicises only the
        symbols in `M = 2.10, SD = 0.80`) and relocates inline elements. Neither is a tracked
        change, so there is nothing to reject, and preservation.py cannot see it.
        """
        for c in _cids(span):
            emit(_el(q("commentRangeStart"), {q("id"): str(c)}))
        applied.append(span["e"]["id"])

    def emit_close(span):
        for c in _cids(span):
            emit(_el(q("commentRangeEnd"), {q("id"): str(c)}))
            ref = etree.Element(q("r"))
            rp = etree.SubElement(ref, q("rPr"))
            etree.SubElement(rp, q("rStyle")).set(q("val"), "CommentReference")
            etree.SubElement(ref, q("commentReference")).set(q("id"), str(c))
            emit(ref)
        for ne in span.pop("para", ()):
            restyle_para(ne)

    def restyle_para(e):
        """A `PARA_OPS` edit: the paragraph's own `w:pPr` takes the change, with a
        `w:pPrChange` holding what it had, so rejecting it gives the paragraph back."""
        spec = e["format"] if isinstance(e.get("format"), dict) else {}
        ppr = p.find(q("pPr"))
        if ppr is None:
            ppr = etree.Element(q("pPr"))
            p.insert(0, ppr)
        val = spec.get("value")
        if styles is not None and (val not in styles or styles[val].get(q("type"))
                                   not in (None, "paragraph")):
            route, changed = "no-style", 0
        elif ppr.find(q("pPrChange")) is not None:
            route, changed = "style-pending", 0
        else:
            changed = restyle_paragraph(ppr, val, next(counter), author_of(e))
            route = None if changed else "style-present"
        count(_key(e), fmt=changed)
        if not changed:
            if failures is not None:
                failures.append((e["id"], NO_REVISION_SAYS[route]))
            if layered is not None:
                layered.append((_key(e), route))

    def count(eid, ins=0, dele=0, fmt=0):
        """Record what was ACTUALLY written, for the self-check to compare the file to.

        One edit may emit any number of revisions, so the count cannot be derived from
        the edit list. The emitter reports; the self-check compares the report against
        the FILE, which catches a silent drop between here and the zip.

        THE THIRD SLOT IS `w:rPrChange`, AND IT IS NOT IN THE SELF-CHECK ARITHMETIC
        (`want_ins`/`want_del` read slots 0 and 1). It is here so that "did this edit put
        ANYTHING in the document?" has one answer for every kind of edit.
        """
        if emitted is not None:
            cur = emitted.setdefault(eid, [0, 0, 0])
            while len(cur) < 3:                       # a map from an older caller
                cur.append(0)                         # pragma: no cover
            cur[0] += ins
            cur[1] += dele
            cur[2] += fmt

    def emit_edit(span, rPr=None):
        """A REPLACEMENT strikes ONLY WHAT IT CHANGES, and leaves the rest standing.

        `edit_regions` returns the spans that actually differ, snapped out to whole words and
        whole numbers; everything between them is emitted as the author's OWN runs, untouched,
        which keeps their formatting exactly. Rejecting still returns the source character for
        character.

        An EMPTY replacement is a proposed DELETION and emits the `w:del` alone;
        `edit_regions` returns one whole-span region for it.
        """
        e = span["e"]
        s0, s1 = span["start"], span["end"]
        alts = span.get("alts", [])
        # `nested` IS THE RESTYLES THIS REPLACEMENT CARRIES for characters it does not
        # rewrite — see `_can_nest`. Sorted so the cuts inside one run come out in
        # document order; keyed by `id()` because two restyles can be the same shape.
        nested = sorted(span.get("nested", []), key=lambda n: n[0])
        nested_hit = {id(n[2]): 0 for n in nested}
        emit_open(span)

        def emit_plain(a0, a1):
            """The author's own runs over [a0, a1), restyled where a nested edit asked.

            Every character is emitted exactly once and unchanged apart from its run
            properties; a `w:rPrChange` rides along inside a replacement's untouched stretch.
            """
            if not nested:
                for txt, rp in _slices(atoms, a0, a1):
                    emit_text(txt, rp)
                return
            off = a0
            for txt, rp in _slices(atoms, a0, a1):
                lo_t, hi_t = off, off + len(txt)
                off = hi_t
                cuts = [(max(lo_t, l), min(hi_t, h), ne)
                        for (l, h, ne, _c) in nested if l < hi_t and lo_t < h]
                if not cuts:
                    emit_text(txt, rp)
                    continue
                pos = lo_t
                for l, h, ne in cuts:
                    emit_text(txt[pos - lo_t:l - lo_t], rp)
                    spec = ne["format"] if isinstance(ne.get("format"), dict) else {}
                    new = restyled(rp, spec.get("op"), next(counter), author_of(ne))
                    if new is None:
                        # ALREADY CARRIES IT. Emitting the run untouched is the honest
                        # outcome and it is counted below, exactly as `emit_format` does.
                        emit_text(txt[l - lo_t:h - lo_t], rp)
                    else:
                        emit(_mk_run(txt[l - lo_t:h - lo_t], new))
                        nested_hit[id(ne)] += 1
                        count(_key(ne), fmt=1)
                    pos = h
                emit_text(txt[pos - lo_t:], rp)

        def strike(f0, f1, inserts):
            """One `w:del` over flat [f0, f1), then one `w:ins` per answer."""
            if f1 > f0:
                did = str(next(counter))
                # THE GATE IS TOLD WHICH DELETIONS ARE CHOICES rather than inferring it from the
                # markup shape. `alts` is the DECLARED `choice` group.
                if alts and choice_dels is not None:
                    choice_dels.add(did)
                d = _el(q("del"), {q("id"): did,
                                   q("author"): author_of(e), q("date"): STAMP})
                for txt, rp in (_slices(atoms, f0, f1)
                                or [(e["find"][f0 - s0:f1 - s0], rPr)]):
                    d.append(_mk_run(txt, rp, deleted=True))
                emit(d)
                count(_key(e), dele=1)
            for alt, new in inserts:
                if not new:
                    continue
                count(_key(alt), ins=1)
                i = _el(q("ins"), {q("id"): str(next(counter)),
                                   q("author"): author_of(alt), q("date"): STAMP})
                # The formatting in force where the change BEGINS, with any statistical
                # symbol the insertion writes set italic (`_italic_symbols`). The shared
                # head and tail are the author's own runs, still standing, and keep theirs.
                for _t, _rp in _italic_symbols(
                        new, _rpr_at(atoms, min(max(f0, s0), max(s0, s1 - 1)))):
                    i.append(_mk_run(_t, _rp))
                emit(i)

        if alts:
            # ONE DELETION, ONE INSERTION PER ANSWER. `alts` are the other members of this
            # finding's `choice` group on the same span. The deletion has to be a span every
            # answer can replace, the affixes they ALL share; a choice is read as whole
            # competing answers, so the wider span is readable here.
            answers = [e] + alts
            pre, suf = common_affixes(e["find"],
                                      [a.get("replace") or "" for a in answers])
            # THE HEAD AND TAIL STILL HAVE TO BE WRITTEN. They are the author's characters;
            # omitting them deletes text with no revision to reject.
            emit_plain(s0, s0 + pre)
            strike(s0 + pre, s1 - suf,
                   [(a, (a.get("replace") or "")[pre:len(a.get("replace") or "") - suf
                                                 if suf else None]) for a in answers])
            emit_plain(s1 - suf, s1)
        else:
            # AN EDIT WHOSE REPLACEMENT EQUALS ITS ANCHOR NEVER GETS HERE: `provenance`
            # withholds it upstream, so it arrives as `comment_only`.
            regions = edit_regions(e["find"], e.get("replace") or "")
            prev = 0
            for f0, f1, ins in regions:
                emit_plain(s0 + prev, s0 + f0)      # unchanged: the author's own run
                strike(s0 + f0, s0 + f1, [(e, ins)])
                prev = f1
            emit_plain(s0 + prev, s1)
        # A NESTED RESTYLE THAT CHANGED NOTHING REPORTS LIKE ANY OTHER ONE. `emit_format`
        # has said *"every run in the span already carries that formatting"* since the
        # `_no_revision` banner was written; a restyle that travels inside a replacement
        # must not become the one route by which that answer goes unsaid.
        for _l, _h, _ne, _c in nested:
            if not nested_hit[id(_ne)]:
                if failures is not None:
                    failures.append((_ne["id"], "every run in the span already carries "
                                                "that formatting, so the revision would "
                                                "change nothing"))
                if layered is not None:
                    layered.append((_key(_ne), "already"))
        emit_close(span)

    def emit_format(span):
        """A FORMATTING revision over the span's own runs, restyling one sub-span.

        `format: {op: italic, span: "p"}`: the anchor stays a distinctive string (`p <`,
        which addresses one instance) while the property is applied to the SYMBOL alone,
        because APA italicises `M` and not the value. Every run the anchor crosses is
        re-emitted with its own properties; only the characters inside the sub-span get the
        new `w:rPr`, each with a `w:rPrChange`. No text is added, removed or moved.
        """
        e = span["e"]
        spec = e["format"] if isinstance(e.get("format"), dict) else {}
        op = spec.get("op")
        if op in PARA_OPS:
            # A PARAGRAPH STYLE, NOT A RUN PROPERTY. The runs are emitted untouched and the
            # paragraph's own `w:pPr` takes the change, with a `w:pPrChange` holding what it
            # had, so rejecting it gives the author's paragraph back exactly.
            emit_open(span)
            for txt, rp in _slices(atoms, span["start"], span["end"]):
                emit_text(txt, rp)
            emit_close(span)
            restyle_para(e)
            return
        # THE SPAN IS ALREADY THE SUB-SPAN. `_restyle_window` resolved `format.span`
        # inside the anchor at selection time and STORED that, because reserving the
        # whole anchor is what made two revisions Word can carry look like a collision.
        # Re-resolving it here would offset it a second time.
        lo, hi = span["start"], span["end"]
        emit_open(span)
        off, changed = span["start"], 0
        for txt, rp in _slices(atoms, span["start"], span["end"]):
            a, b = off, off + len(txt)
            off = b
            s_lo, s_hi = max(a, lo), min(b, hi)
            if s_lo >= s_hi:
                emit_text(txt, rp)
                continue
            emit_text(txt[:s_lo - a], rp)
            new = restyled(rp, op, next(counter), author_of(e))
            if new is None:
                # ALREADY ITALIC. Emitting the run untouched is the honest outcome; the
                # caller counts it so a run of zero changes cannot report as applied.
                emit_text(txt[s_lo - a:s_hi - a], rp)
            else:
                emit(_mk_run(txt[s_lo - a:s_hi - a], new))
                changed += 1
            emit_text(txt[s_hi - a:], rp)
        emit_close(span)
        # REPORTED THE SAME WAY A REPLACEMENT REPORTS: without this `count`, `emitted`
        # would hold no entry for a format edit, and the `_no_revision` banner would claim a
        # sound formatting revision had not been made.
        count(_key(e), fmt=changed)
        if not changed:
            if failures is not None:
                failures.append((e["id"], "every run in the span already carries that "
                                          "formatting, so the revision would change "
                                          "nothing"))
            # AND THE ROUTE IS RECORDED HERE, not recognised downstream by matching words
            # in the sentence above. `main` needs to know WHY this comment has no
            # revision under it so it can tell the author; reading the reason back out of
            # the prose written FOR the author is the "transport state does not live in
            # English" defect this file has already paid for.
            if layered is not None:
                layered.append((_key(e), "already"))

    def emit_swap(span):
        """Replace a whole `w:hyperlink` (its text AND its address) as one revision.

        THE SHAPE, and it is the only nesting OOXML allows:

            <w:hyperlink r:id="OLD"><w:del><w:r><w:delText>old</w:delText></w:r></w:del></w:hyperlink>
            <w:hyperlink r:id="NEW"><w:ins><w:r><w:t>new</w:t></w:r></w:ins></w:hyperlink>

        `w:hyperlink` may hold `w:ins`/`w:del`; `<w:ins><w:hyperlink>` is NOT valid, so the
        revision has to sit inside the node. Accepting leaves the new link; rejecting gives
        the old one back, address included.

        BOTH NODES ARE BUILT FROM A COPY OF THE AUTHOR'S OWN RUN, so the link keeps its
        `rStyle Hyperlink`, colour, underline and `xml:space`.

        THE ADDRESS IS MINTED HERE AND NOT AT SELECTION TIME: an edit chosen and then
        dropped would leave a relationship that nothing points at.
        """
        sw = span["swap"]
        e = span["e"]
        old_el = sw["el"]

        def shell(rid):
            h = etree.Element(q("hyperlink"))
            for k, v in old_el.attrib.items():
                h.set(k, v)
            h.set(f"{{{REL_TYPE}}}id", rid)
            return h

        gone = shell(sw["el"].get(f"{{{REL_TYPE}}}id"))
        if swapped is not None:
            # WHAT THIS COST in unchanged characters struck, because `non_minimal` cannot see
            # this class.
            old, new = sw["old"], sw["new"]
            pre = len(os.path.commonprefix([old, new]))
            suf, cap = 0, min(len(old), len(new)) - pre
            while suf < cap and old[-1 - suf] == new[-1 - suf]:
                suf += 1
            swapped.append((_key(e), old, new, pre + suf))
        d = _el(q("del"), {q("id"): str(next(counter)),
                           q("author"): author_of(e), q("date"): STAMP})
        struck = copy.deepcopy(sw["run"])
        for t in struck.findall(q("t")):
            t.tag = q("delText")
        d.append(struck)
        gone.append(d)
        emit(gone)

        fresh = shell(links.mint(sw["new"]))
        i = _el(q("ins"), {q("id"): str(next(counter)),
                           q("author"): author_of(e), q("date"): STAMP})
        added = copy.deepcopy(sw["run"])
        added.find(q("t")).text = sw["new"]
        i.append(added)
        fresh.append(i)
        emit(fresh)
        count(_key(e), ins=1, dele=1)

    def emit_edit_flat(span, rPr):
        """The old comment-only behaviour, never called; kept so that a mutation test can
        reinstate the defect and watch its test fail.
        """
        emit_open(span)
        emit(_mk_run(span["e"]["find"], rPr))
        emit_close(span)
        span["closed"] = True

    def close_due(pos):
        """Close every open comment-only range whose span ends at or before `pos`."""
        for s in chosen:
            if s.get("open") and not s.get("closed") and s["end"] <= pos:
                emit_close(s); s["closed"] = True

    applied += applied_ids          # layered stages, applied as comments
    cursor = 0
    # Flat offset up to which a REPLACEMENT has already emitted the text. A replaced span
    # is written in one go by emit_edit, so every later run it covers must be SKIPPED, or
    # the tail of a multi-run anchor is emitted a second time as plain text while every
    # check passes.
    consumed = 0
    for a in atoms:
        if a["k"] == "other":
            emit(a["el"]); continue
        if a["k"] == "opaque":
            # NO cursor advance: an opaque atom carries no text, so it sits INSIDE
            # whatever comment range is open around it — which is where the author put it.
            # One inside a REPLACED span is emitted after the del/ins rather than dropped:
            # a footnote reference is the author's content and outlives the sentence.
            r = etree.Element(q("r"))
            if a["rPr"] is not None:
                r.append(copy.deepcopy(a["rPr"]))
            r.append(a["el"]); emit(r); continue
        if a["k"] == "frozen":
            fs, fe = cursor, cursor + len(a["text"])
            # A FROZEN ATOM AN EDIT HAS ALREADY REBUILT MUST NOT BE EMITTED TWICE. A separator
            # is a frozen atom an edit legitimately spans, and `_mk_run` writes it back out as
            # its element, so without the `consumed` check both paths fire and a tab is doubled.
            if fe <= consumed:
                cursor = fe
                continue
            close_due(cursor)
            # A comment-only span that STARTS inside the container is opened just before
            # it and closed just after: the container is never cut, and the comment is
            # anchored on the link the finding is about rather than emitted nowhere.
            for s in chosen:
                if not s["done"] and fs <= s["start"] < fe:
                    s["done"] = True
                    emit_open(s); s["open"] = True
            swapping = next((s for s in chosen
                             if s.get("swap") is not None
                             and s["swap"]["el"] is a["el"]), None)
            if a.get("wrap_run"):
                # A separator was taken OUT of its run to become an atom; it goes back
                # into one, carrying the run properties it had. Emitting a bare `w:br`
                # under `w:p` produces a file Word repairs on open, which is a silent
                # loss of every revision in it.
                r = etree.Element(q("r"))
                if a.get("rPr") is not None:
                    r.append(copy.deepcopy(a["rPr"]))
                r.append(a["el"])
                emit(r)
            elif swapping is not None:
                emit_swap(swapping)
            else:
                emit(a["el"])
            cursor = fe
            close_due(cursor); continue
        t, start = a["text"], cursor
        end = start + len(t)
        local = 0
        while local < len(t):
            here = start + local
            if here < consumed:
                local += min(consumed, end) - here
                continue
            close_due(here)
            span = next((s for s in chosen
                         if s["end"] > here and s["start"] <= here), None)
            if span is not None and not span["done"]:
                span["done"] = True
                # `comment_only` is the downgrade decided above for an anchor that touches a
                # frozen container; without this read, a replacement overlapping a hyperlink
                # would cut the container open.
                # A LINK SWAP IS NOT A SPAN REWRITE. Its revision is written by the frozen
                # branch below, on the container itself; characters of the anchor outside it are
                # unchanged, so this branch only opens the comment range. `emit_edit` here would
                # re-emit the link text as a plain run and the link would be gone.
                if (span["e"].get("replace") is not None
                        and not span.get("comment_only")
                        and span.get("swap") is None):
                    emit_edit(span)
                    consumed = span["end"]
                    continue
                # A FORMATTING REVISION IS A CHANGE, and it rebuilds its span for the same
                # reason a replacement does. No `swap` condition here on purpose:
                # `_hyperlink_swap` refuses any edit carrying `format`.
                if span["e"].get("format") and not span.get("comment_only"):
                    emit_format(span)
                    consumed = span["end"]
                    continue
                # Comment-only: open the range and fall through, so every run inside it
                # is emitted with its OWN formatting and its own inline elements.
                emit_open(span); span["open"] = True
            # Emit plain text up to the next boundary — the start of the next span or
            # the end of the current one, whichever comes first.
            nxt = min([s["start"] for s in chosen if s["start"] > here]
                      + [s["end"] for s in chosen if s["end"] > here] + [end])
            take = min(nxt, end) - here
            emit_text(t[local:local + take], a["rPr"])
            local += take
        cursor = end
    close_due(cursor)
    return applied


def _el(tag, attrs):
    e = etree.Element(tag)
    for k, v in attrs.items():
        e.set(k, v)
    return e


# ============================================================ BLOCK-LEVEL TRACKED CHANGES
# WHY THIS IS NOT A `find`/`replace`. Everything above edits text INSIDE one paragraph,
# which is the wrong unit for three things:
#
#   * a resolved reference entry, which is a new paragraph in the reference list
#     (delivering it in a comment would make the author retype it);
#   * a duplicated section, whose remedy is deleting a run of paragraphs;
#   * tables consolidated into fewer, which means deleting whole `w:tbl` elements and
#     inserting a merged one.
#
# Block operations may run over a document that already carries revisions. Two SIBLING
# revisions cannot cover the same characters, but nesting is fine:
# `<w:ins><w:del><w:r><w:delText>` is what Word writes when author B deletes what author A
# inserted. So paragraph edits run FIRST, block operations SECOND, and each block op wraps
# whatever it finds:
#
#   a plain run        -> `w:del` around it, `w:t` becomes `w:delText`
#   an existing w:ins  -> `w:del` INSIDE it, so both authors' revisions survive
#   an existing w:del  -> left alone; deleting deleted text is a no-op
#
# A tracked deletion removes nothing from the file, so `preservation.check` is unaffected.


def _mark_runs_deleted(container, counter, author, stamp=None):
    """Wrap every visible run under `container` in a `w:del`. Returns how many it made.

    Runs already inside a `w:del` are skipped — deleting deleted text changes nothing and
    would double-count in the self-check. Runs inside a `w:ins` get the `w:del` NESTED
    inside that insertion, which is the whole collision answer above.
    """
    made = 0
    for r in list(container.iter(q("r"))):
        if any(anc.tag == q("del") for anc in r.iterancestors()):
            continue
        parent = r.getparent()
        if parent is None:                                           # pragma: no cover
            continue
        d = _el(q("del"), {q("id"): str(next(counter)), q("author"): author,
                           q("date"): stamp or STAMP})
        parent.insert(list(parent).index(r), d)
        d.append(r)
        # `w:t` IS NOT VALID INSIDE A DELETION. Word shows nothing at all for a deleted run
        # whose text stayed a `w:t`, so the text vanishes from the review copy while the
        # revision bar says it was struck through — a silent content loss that every
        # counter in this file would call correct.
        for t in r.findall(q("t")):
            t.tag = q("delText")
        made += 1
    return made


def _mark_paragraph_deleted(p, counter, author):
    """A paragraph's runs AND its paragraph mark. Returns the number of `w:del` made.

    THE PARAGRAPH MARK IS PART OF THE DELETION. Striking the runs and leaving the mark
    leaves an empty paragraph behind when the author accepts — so a deleted section
    becomes a column of blank lines, and the author has to delete them by hand.
    """
    made = _mark_runs_deleted(p, counter, author)
    pPr = p.find(q("pPr"))
    if pPr is None:
        pPr = etree.Element(q("pPr"))
        p.insert(0, pPr)
    rPr = pPr.find(q("rPr"))
    if rPr is None:
        rPr = etree.SubElement(pPr, q("rPr"))
    if rPr.find(q("del")) is None:
        rPr.insert(0, _el(q("del"), {q("id"): str(next(counter)), q("author"): author,
                                     q("date"): STAMP}))
        made += 1
    return made


def _mark_table_deleted(tbl, counter, author):
    """A whole `w:tbl`, rows included. Returns the number of `w:del` made.

    A ROW IS DELETED BY `w:trPr/w:del`, not by striking its cells: without it Word keeps
    the empty row when the change is accepted, and a "merged" table arrives with the
    skeleton of the one it replaced still under it.
    """
    made = 0
    for tr in tbl.findall(f".//{q('tr')}"):
        trPr = tr.find(q("trPr"))
        if trPr is None:
            trPr = etree.Element(q("trPr"))
            tr.insert(0, trPr)
        if trPr.find(q("del")) is None:
            trPr.append(_el(q("del"), {q("id"): str(next(counter)),
                                       q("author"): author, q("date"): STAMP}))
            made += 1
    for p in tbl.findall(f".//{q('p')}"):
        made += _mark_paragraph_deleted(p, counter, author)
    return made


def _new_paragraph(text, rPr, counter, author, style=None):
    """A whole new paragraph, marked as an INSERTION including its paragraph mark."""
    p = etree.Element(q("p"))
    pPr = etree.SubElement(p, q("pPr"))
    if style:
        _s = etree.SubElement(pPr, q("pStyle"))
        _s.set(q("val"), style)
    mark = etree.SubElement(pPr, q("rPr"))
    mark.append(_el(q("ins"), {q("id"): str(next(counter)), q("author"): author,
                               q("date"): STAMP}))
    ins = _el(q("ins"), {q("id"): str(next(counter)), q("author"): author,
                         q("date"): STAMP})
    for _t, _rp in _italic_symbols(text, rPr) or [(text, rPr)]:
        ins.append(_mk_run(_t, _rp))
    p.append(ins)
    return p, 2


def _new_table(rows, rPr, counter, author):
    """A whole new `w:tbl`, every row and every run marked as an insertion.

    Borders are set explicitly: a table with no `tblBorders` renders as invisible gridlines
    in Word, so a merged table the author is being asked to accept would arrive looking
    like loose text in columns and read as a formatting mistake rather than a proposal.
    """
    tbl = etree.Element(q("tbl"))
    pr = etree.SubElement(tbl, q("tblPr"))
    st = etree.SubElement(pr, q("tblStyle"))
    st.set(q("val"), "TableGrid")
    tw = etree.SubElement(pr, q("tblW"))
    tw.set(q("w"), "0")
    tw.set(q("type"), "auto")
    borders = etree.SubElement(pr, q("tblBorders"))
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = etree.SubElement(borders, q(side))
        b.set(q("val"), "single")
        b.set(q("sz"), "4")
        b.set(q("color"), "auto")
    made = 0
    ncols = max((len(r) for r in rows), default=1)
    grid = etree.SubElement(tbl, q("tblGrid"))
    for _ in range(ncols):
        etree.SubElement(grid, q("gridCol")).set(q("w"), "2000")
    for row in rows:
        tr = etree.SubElement(tbl, q("tr"))
        trPr = etree.SubElement(tr, q("trPr"))
        trPr.append(_el(q("ins"), {q("id"): str(next(counter)), q("author"): author,
                                   q("date"): STAMP}))
        made += 1
        for c in range(ncols):
            tc = etree.SubElement(tr, q("tc"))
            tcPr = etree.SubElement(tc, q("tcPr"))
            w = etree.SubElement(tcPr, q("tcW"))
            w.set(q("w"), "0")
            w.set(q("type"), "auto")
            p, n = _new_paragraph(row[c] if c < len(row) else "", rPr, counter, author)
            made += n
            tc.append(p)
    return tbl, made


# THE PART'S CONTENT CONTAINER IS NOT ALWAYS `w:body`. `word/document.xml` has one;
# `footnotes.xml` holds `w:footnote`, endnotes `w:endnote`, a header `w:hdr` and a footer
# `w:ftr`. redline reads EVERY story — that is what `docxtext.part_names` is for — so a
# block edit can legitimately land in any of them.
CONTAINERS = {q("body"), q("footnote"), q("endnote"), q("hdr"), q("ftr")}


def _top_level(el):
    """The child of the part's content container that holds `el`: where a sibling goes.

    Looking for `w:body` alone would refuse every block edit outside the main story
    with "the part has no body".
    """
    cur = el
    while cur is not None:
        parent = cur.getparent()
        if parent is None:
            return None
        if parent.tag in CONTAINERS:
            return cur
        cur = parent
    return None


def _part_of(e, paras, texts=None):
    """Which story a block edit landed in, for the `parts written` line of the report.

    `texts` IS THE SNAPSHOT (as in `apply_block_edit`): this runs AFTER the edit it
    describes, and a deletion turns `w:t` into `w:delText`, which `para_text` does not
    read. It also counts `occurrence`, as `apply_block_edit` does, so it names the part
    of the occurrence actually edited.
    """
    spec = e.get("block") or {}
    anchor = spec.get("anchor") or spec.get("after") or ""
    if not anchor:
        return paras[0][0] if paras else "word/document.xml"
    view = texts if texts is not None else [para_text(p) for _n, p in paras]
    want, seen = spec.get("occurrence", 1), 0
    for (name, _p), t in zip(paras, view):
        hits = docxtext.matches(t, anchor)
        if seen + len(hits) >= want:
            return name
        seen += len(hits)
    return paras[0][0] if paras else "word/document.xml"


def _blank_str(v):
    """True when a required string field is absent or whitespace."""
    return not isinstance(v, str) or not v.strip()


def occurrence_problem(spec, key):
    """`occurrence` counts matches FROM ONE; anything below it would address paragraph zero.

    At `want <= 0` the search condition is true before any anchor has matched, so a block
    deletion with `occurrence: 0` and an absent anchor would strike paragraph zero.

    `bool` is excluded explicitly because `True == 1` in Python, and `occurrence: yes` in
    YAML is a spec defect rather than a request for the first match.
    """
    v = spec.get(key, 1)
    if isinstance(v, bool) or not isinstance(v, int) or v < 1:
        return (f"`block.{key}` is {v!r}; an `occurrence` counts matches from 1, and any "
                f"value below that resolved the anchor to the first paragraph in the "
                f"document whether or not it matched")
    return None


def block_spec_problem(spec):
    """Everything wrong with a `block:` spec that is knowable WITHOUT the document.

    ONE FUNCTION, CALLED BEFORE ANYTHING IS RESOLVED OR ANCHORED, so that a malformed
    spec (an empty table, a non-mapping content item, `occurrence: 0`) is refused before
    anything is spliced into the document or a comment is half written.

    Returns the reason as a sentence, or None when the spec is well formed. Whether the
    anchors RESOLVE needs the document and is the caller's next step.
    """
    if not isinstance(spec, dict):
        return (f"`block` is {type(spec).__name__}, not a mapping, so there is no "
                f"structural change to make or to describe")
    op = spec.get("op")
    if op not in ("delete", "insert"):
        return (f"`block.op` is {op!r}; it must be 'delete' or 'insert', so there is no "
                f"structural change to make or to describe")
    bad = occurrence_problem(spec, "occurrence")
    if bad:
        return bad
    if op == "delete":
        if _blank_str(spec.get("anchor")):
            return "a block deletion names no `anchor`, so nothing locates it"
        if "until" in spec and spec["until"] is not None:
            if _blank_str(spec.get("until")):
                return ("a block deletion names an empty `until`, so nothing says where "
                        "the span it deletes ends")
            bad = occurrence_problem(spec, "until_occurrence")
            if bad:
                return bad
        return None
    if _blank_str(spec.get("after")):
        return "a block insertion names no `after`, so nothing locates it"
    content = spec.get("content")
    if not isinstance(content, list) or not content:
        return "the block insertion carries no content"
    for i, item in enumerate(content):
        if not isinstance(item, dict):
            return (f"the block insertion's content item {i} is a "
                    f"{type(item).__name__}, not a mapping naming a `type` and its text")
        if item.get("type") == "table":
            rows = item.get("rows")
            if not isinstance(rows, list) or not rows:
                return (f"the block insertion's content item {i} is a table with no "
                        f"rows, which makes a `w:tbl` holding no paragraph for the "
                        f"comment to anchor to")
            if any(not isinstance(r, list) for r in rows):
                return (f"the block insertion's content item {i} has a row that is not "
                        f"a list of cell values")
            # AND EVERY CELL HAS TO BE A STRING: `t.text = 2` raises `TypeError` in lxml after
            # the whole edit list has been computed. Refused rather than coerced, because the
            # house-rule and provenance gates only ever saw the strings.
            bad = [(r, c) for r, row in enumerate(rows) for c, cell in enumerate(row)
                   if not isinstance(cell, str)]
            if bad:
                r, c = bad[0]
                return (f"the block insertion's content item {i} has a cell at row {r}, "
                        f"column {c} that is a "
                        f"{type(rows[r][c]).__name__} rather than text; every cell this "
                        f"tool writes has to be a string it could also check")
    return None


def _comment_over(first_p, last_p, cid):
    """Anchor one comment across a whole block, first paragraph to last.

    AFTER `w:pPr`, NOT AT INDEX 0: a `commentRangeStart` in front of the paragraph
    properties is schema-invalid, and Word's recovery can drop the anchors.
    """
    at = 1 if (len(first_p) and first_p[0].tag == q("pPr")) else 0
    first_p.insert(at, _el(q("commentRangeStart"), {q("id"): str(cid)}))
    last_p.append(_el(q("commentRangeEnd"), {q("id"): str(cid)}))
    r = etree.SubElement(last_p, q("r"))
    etree.SubElement(r, q("commentReference")).set(q("id"), str(cid))


def _withheld_block(e, p0, new_cid):
    """Anchor a withheld block edit's comment at the anchor it resolved, and change nothing.

    One function so the deletion and insertion branches share it. Returns True so the
    caller can return.
    """
    if not e.get("withheld"):
        return False
    _comment_over(p0, p0, new_cid(e))
    return True


def _unplaced(e, paras, new_cid, why):
    """A block edit that could not be applied still reaches the author, as a comment.

    A finding that fails a gate becomes a comment carrying the reason; it never silently
    disappears.

    Where the comment goes, from most to least specific:

      1. the paragraph the block's own `anchor`/`after` resolves to, at the first match
         (the requested `occurrence` is ignored: it is often the very reason for failure);
      2. the paragraph the edit's `source_ref` cites, when it is a `doc:para N` address;
      3. paragraph zero, only as the last resort, and the comment then says the finding
         "could not be placed".

    Returns True when a comment was anchored. Never raises: it runs on the failure path.
    """
    if not paras:                                                    # pragma: no cover
        return False
    spec = e.get("block") if isinstance(e.get("block"), dict) else {}
    anchor = spec.get("anchor") or spec.get("after") or ""
    idx = None
    if isinstance(anchor, str) and anchor.strip():
        for i, (_n, p) in enumerate(paras):
            if docxtext.matches(para_text(p), anchor):
                idx = i
                break
    if idx is None:
        # ONLY THIS DOCUMENT'S OWN PARAGRAPH NUMBER. `source_ref` names a FILE, so
        # `plan.md:para 12` or `companion:para 12` must not anchor on the manuscript's
        # paragraph 12. Only `source: document` means a paragraph of the file being edited.
        if str(e.get("source") or "").strip().lower() == "document":
            m = re.search(r"para\s+(\d+)", str(e.get("source_ref") or ""))
            if m and int(m.group(1)) < len(paras):
                idx = int(m.group(1))
    if idx is None and not spec and isinstance(e.get("find"), str) and e["find"].strip():
        idx = next((i for i, (_n, p) in enumerate(paras) if e["find"] in para_text(p)), None)
    e["_unplaced"] = (why, idx is None)
    _comment_over(paras[idx if idx is not None else 0][1],
                  paras[idx if idx is not None else 0][1], new_cid(e))
    return True


def _story(name, p):
    """The body, one note, one text box ... that a paragraph belongs to."""
    own = next((a for a in p.iterancestors() if a.tag in (q("footnote"), q("endnote"), q("comment"), q("txbxContent"))), None)
    return name, None if own is None else own.getroottree().getpath(own)


def apply_block_edit(e, paras, roots, counter, new_cid, texts=None):
    """One `block:` edit. Returns (n_ins, n_del, reason_it_failed).

    RUN AFTER EVERY PARAGRAPH EDIT, never before. A block deletion that ran first would
    strike runs the per-paragraph pass then tries to slice. Running second means the block
    op meets the other layers' revisions already in place and wraps them.

    `texts` IS A SNAPSHOT TAKEN BEFORE ANY BLOCK EDIT RAN, and it is load-bearing. A
    deletion turns every `w:t` under it into a `w:delText`, which `para_text` does not read,
    so every LATER anchor's `occurrence` would count fewer matches than the emitter counted.
    """
    # THE ORDER MATTERS: SHAPE, then RESOLVE, then WITHHOLD, then PERFORM.
    #
    # A MALFORMED SPEC IS A CONTROLLED REFUSAL, NOT AN EXCEPTION: `block: oops` or a delete
    # with no `anchor` must not cost the whole review copy. All shape checks live in
    # `block_spec_problem`.
    spec = e.get("block")
    problem = block_spec_problem(spec)
    if problem:
        return 0, 0, problem
    op = spec["op"]
    author = author_of(e)
    view = texts if texts is not None else [para_text(p) for _name, p in paras]

    # `paras` is [(part name, element)] in the SAME order every emitter numbered, so an
    # anchor resolves here exactly as `occurrence` promised it would.
    def find(anchor, occurrence=1):
        seen = 0
        for idx, t in enumerate(view):
            hits = docxtext.matches(t, anchor)
            if seen + len(hits) >= occurrence:
                return idx
            seen += len(hits)
        return None

    # A SHORT ANCHOR INSIDE A LONGER NUMBER NAMES ANOTHER PLACE: `Table 3` first matches the
    # caption of `Table 30`, and that table would be struck. At any length: an anchor cut off
    # inside a number has to be cut at a space.
    for key, occ in (("anchor" if op == "delete" else "after", "occurrence"),
                     *((("until", "until_occurrence"),) if op == "delete" else ())):
        a = spec.get(key)
        k = find(a, spec.get(occ, 1)) if a else None
        if k is not None and not docxtext.whole_matches(view[k], a):
            return 0, 0, (f"`block.{key}` {a!r} is only part of a longer number there "
                          f"({view[k][:60]!r}); quote more of the paragraph that is meant")

    if op == "delete":
        start = find(spec["anchor"], spec.get("occurrence", 1))
        if start is None:
            return 0, 0, f"block anchor not found: {spec['anchor'][:60]!r}"
        name, p0 = paras[start]
        # RESOLVED BEFORE THE WITHHOLDING IS DECIDED: a withheld deletion whose `until`
        # resolves nowhere, or whose `what: table` anchor sits outside any table, must be
        # refused, not reported as a sound proposal. Withholding a change may not make its
        # defects invisible.
        tbl = None
        if spec.get("what") == "table":
            tbl = next((a for a in p0.iterancestors() if a.tag == q("tbl")), None)
            if tbl is None:
                return 0, 0, ("the block names a table and its anchor is not inside "
                              "one — refusing rather than deleting the paragraph")
            if not tbl.findall(f".//{q('p')}"):
                return 0, 0, ("the block names a table that holds no paragraph, so the "
                              "comment stating the deletion has nothing to anchor to")
        end = start
        if spec.get("until"):
            end = find(spec["until"], spec.get("until_occurrence", 1))
            if end is None or end < start:
                return 0, 0, (f"block end anchor not found after the start: "
                              f"{spec['until'][:60]!r}")
            # A footnote comes after the whole body in this list, so an end found there would
            # take everything from the start to the end of the body with it.
            if _story(name, p0) != _story(*paras[end]):
                return 0, 0, (f"the block begins in one part of the document and ends in another "
                              f"(body, header, one footnote, one text box): {spec['until'][:60]!r} "
                              f"names a place elsewhere; quote more of the last paragraph, or give `until_occurrence`")
        # A WITHHELD BLOCK EDIT ANCHORS ITS COMMENT AND CHANGES NOTHING. The anchor is
        # resolved, so the finding sits exactly where the change would have gone, with the same
        # NOT APPLIED banner a withheld replacement carries. Refusing the whole document
        # instead would let one option of a mixed choice group take everything with it.
        if _withheld_block(e, p0, new_cid):
            return 0, 0, None
        # A DELETION NEEDS NO CONTAINER. This looked one up and refused the edit when it
        # found no `w:body` — and then never used it: every line below strikes runs, rows
        # and paragraph marks in place. So the only thing the lookup did was refuse every
        # block deletion in a footnote, endnote, header or footer, naming a reason ("the
        # part has no body") that describes those parts correctly and means nothing.
        if tbl is not None:
            n_del = _mark_table_deleted(tbl, counter, author)
            ps = tbl.findall(f".//{q('p')}")
            _comment_over(ps[0], ps[-1], new_cid(e))
            return 0, n_del, None
        n_del = 0
        targets = [p for nm, p in paras[start:end + 1] if nm == name]
        for p in targets:
            n_del += _mark_paragraph_deleted(p, counter, author)
        _comment_over(targets[0], targets[-1], new_cid(e))
        return 0, n_del, None

    if op == "insert":
        at = find(spec["after"], spec.get("occurrence", 1))
        if at is None:
            return 0, 0, f"block insertion point not found: {spec['after'][:60]!r}"
        name, p0 = paras[at]
        # RESOLVED BEFORE THE WITHHOLDING, same rule as the deletion branch above.
        host = _top_level(p0)
        if host is None:                                             # pragma: no cover
            return 0, 0, ("the insertion point is not inside any content container this "
                          "tool knows: " + ", ".join(sorted(CONTAINERS)))
        # Same rule as the deletion branch above: the insertion POINT is resolved, so the
        # withheld proposal anchors there and inserts nothing.
        if _withheld_block(e, p0, new_cid):
            return 0, 0, None
        rPr = _run_props(p0)
        made, new_els = 0, []
        for item in spec["content"]:
            if item.get("type") == "table":
                el, n = _new_table(item["rows"], rPr, counter, author)
            else:
                el, n = _new_paragraph(item.get("text", ""), rPr, counter, author,
                                       style=item.get("style"))
            made += n
            new_els.append(el)
        # NOTHING IS SPLICED INTO THE AUTHOR'S DOCUMENT UNTIL THE COMMENT HAS SOMEWHERE TO
        # GO. The three lines below used to run in the opposite order, so an insertion
        # whose elements held no paragraph — `content: [{type: table, rows: []}]`, which
        # `provenance` accepts because `content` is non-empty — raised `IndexError` on
        # `firsts[0]` with the new `w:tbl` already in the tree. rc=1, no review copy for any
        # row. `block_spec_problem` refuses that spec now; this ordering is what stops the
        # NEXT shape doing the same thing.
        firsts = [x for el in new_els for x in ([el] if el.tag == q("p")
                                                else el.findall(f".//{q('p')}"))]
        if not firsts:                                               # pragma: no cover
            return 0, 0, ("the block insertion builds no paragraph for the comment "
                          "stating it to anchor to")
        # `before`: a new FIRST reference entry has no entry to follow, so it goes in front
        # of the first one rather than after it.
        for k, el in enumerate(new_els):
            if k:
                new_els[k - 1].addnext(el)
            elif spec.get("before"):
                host.addprevious(el)
            else:
                host.addnext(el)
        _comment_over(firsts[0], firsts[-1], new_cid(e))
        return made, 0, None

    # NOT AN `assert`, AND NOT A RAISE. `block_spec_problem` admits only 'delete' and
    # 'insert', so this line is unreachable today — but the whole class of defect this
    # function was restructured for is "an uncaught exception here costs the review copy
    # for every other row", and a guard that reintroduces it to say a case is impossible
    # would be that defect written on purpose.
    return 0, 0, f"unknown block op {op!r}"                          # pragma: no cover


def _one_option(e):
    """`(A) [THIS ONE] cite Table 4 in the Results — “as shown below” → “as shown in Table 4”`

    The label alone is not enough: an author looking at one tracked change has to be able
    to see what accepting the OTHER one would put in their document, without going to find
    it. So each line carries the sibling's actual change as well as its name.
    """
    if e.get("replace") is not None:
        did = (f"“{e['find']}” → “{e['replace']}”" if e["replace"]
               else f"DELETE “{e['find']}”")
    elif e.get("block"):
        spec = e["block"] if isinstance(e["block"], dict) else {}
        did = (f"DELETE the block at “{str(spec.get('anchor', ''))[:40]}”"
               if spec.get("op") == "delete"
               else f"INSERT {'before' if spec.get('before') else 'after'} "
                    f"“{str(spec.get('after', ''))[:40]}”")
    else:
        did = "a formatting change on the symbol"
    return f"{e.get('option')} — {did}"


def choice_lines(e, siblings):
    """The text of a CHOOSE ONE OF N comment, as the author reads it.

    WHY THIS IS IN THE COMMENT AND NOT ONLY IN THE REPORT. Word shows a tracked change and
    the comment anchored on it; nothing else travels with the document. Two alternative
    corrections with no comment saying they ARE alternatives is worse than either alone:
    accept-all produces both.

    Raises rather than rendering a choice of one.
    """
    group = [s for s in (siblings or []) if s.get("choice") == e.get("choice")]
    if len(group) < 2:
        raise ValueError(
            f"{e.get('id')}: `choice` group {e.get('choice')!r} has {len(group)} member(s). "
            f"A choice of one is not a choice — it is a correction with a label on it.")
    # `_choice_sunk` IS WHICH OPTIONS ARE NOT IN THE DOCUMENT, set by `main` once it
    # knows, so that no tracked change is claimed for an option that was not written.
    # A caller that never set it gets the plain sentence.
    sunk = set(e.get("_choice_sunk") or ())
    absent = [s for s in group if s.get("id") in sunk]
    if len(absent) == len(group):
        lines = [f"CHOOSE ONE — this finding has {len(group)} possible repairs, and NONE "
                 f"of them is in the document as a tracked change (the NOT APPLIED line "
                 f"above says why):"]
    elif absent:
        lines = [f"CHOOSE ONE — this finding has {len(group)} possible repairs. The ones "
                 f"marked NOT IN THE DOCUMENT could not be made as a tracked change; every "
                 f"other one is proposed as a tracked change:"]
    else:
        lines = [f"CHOOSE ONE — this finding has {len(group)} possible repairs and every "
                 f"one of them is proposed as a tracked change:"]
    for n, s in enumerate(group):
        tag = "[THIS ONE] " if s.get("id") == e.get("id") else ""
        if s in absent:
            tag += "[NOT IN THE DOCUMENT] "
        lines.append(f"  ({chr(65 + n)}) {tag}{_one_option(s)}")
    if len(absent) == len(group):
        lines.append("  If you make one of them yourself, make exactly ONE. Doing nothing "
                     "leaves your text as it is.")
    elif absent:
        lines.append("  Take exactly ONE of them — accept its tracked change, or make it "
                     "yourself if it is marked NOT IN THE DOCUMENT — and REJECT the "
                     "other(s). Rejecting all of them leaves your text as it is.")
    else:
        lines.append("  Accept exactly ONE of them and REJECT the other(s). Rejecting all "
                     "of them leaves your text as it is.")
    return lines


#: : Band 5 of the severity bands: APA and form. `provenance` stamps bands; this module only
#: : reads them.
BAND_FORM = 5


def _trivial(e):
    """May this finding ship with a two-line comment?

    Trivial items (APA spacing and typography) should not arrive under a full
    `TIER / CHANGE / WHY / EVIDENCE / WHAT TO DO` block. They still ship as tracked
    changes.

    TERSE ONLY WHERE THE CHANGE IS ACTUALLY IN THE DOCUMENT. A withheld correction, a
    refused structural spec or a reading that lost its span reach the author as a comment
    and nothing else: shortening it would delete the finding rather than the noise, so
    those keep the full block whatever their band.
    """
    if e.get("band") != BAND_FORM:
        return False
    if e.get("withheld") or e.get("_unplaced") or e.get("block") is not None:
        return False
    # AND THE FOURTH ROUTE TO "THE COMMENT IS THE ENTIRE DELIVERY", which this list was
    # missing on the day it was written: an edit whose change was DOWNGRADED — anchored,
    # commented, and no revision emitted. The paragraph above says "terse only where the
    # change is actually in the document" and this is what makes the sentence true rather
    # than a description of three of the four cases. A two-line band-5 comment there
    # reads `FORMAT: italicise “r”` with nothing to accept and no room to say so.
    if e.get("_no_revision"):
        return False
    if not str(e.get("what") or "").strip():
        # AN UNEXPLAINED TRACKED CHANGE IS WORSE THAN A LONG COMMENT. The head line is the
        # only thing a terse comment carries besides the change itself; with no claim on
        # it the author would get a revision and a bare id.
        return False
    return e.get("replace") is not None or e.get("format") is not None


def _hyperlink_swap(atoms, s0, s1, e, links):
    """The one frozen container this tool MAY replace, as a WHOLE NODE.

    Typical case: a reference DOI shown as a hyperlink through a database or library-proxy
    address, where APA 7 (9.34) requires the plain `https://doi.org/` form.

    WHY A WHOLE NODE AND NOT A RELAXED FROZEN TEST. The address lives in
    `word/_rels/<part>.rels` and the display text lives in the paragraph. Cutting into the
    container would move the text and leave the address, and no check here could see it.
    The two have to move together, which makes the unit of change the node.

    EVERY CONDITION BELOW EXISTS SO THE NEW ADDRESS IS READ AND NEVER GUESSED:

      * ONE container, and it is a `w:hyperlink` with an external `r:id`. A `w:fldSimple` or
        a complex field's result is regenerated by Word from its instructions. Two links in
        one anchor are refused (stricter than strictly necessary).
      * EXACTLY ONE RUN, holding exactly one `w:t`, so the new node keeps the link's
        character formatting; rebuilding a multi-run link from the first `rPr` would flatten
        the rest.
      * EVERY CHANGED REGION INSIDE THE CONTAINER. An anchor quoting a whole reference entry
        qualifies as long as nothing outside the link changes.
      * THE LINK DISPLAYS ITS OWN TARGET, so the new address is the new display text and
        nothing is invented. This admits reference DOIs and refuses e.g. `mailto:` links
        whose display drops the scheme.
      * THE RESULT IS AN ABSOLUTE http(s) ADDRESS. A `Target` is a URI to Word, not text.
      * THE EDIT IS NOT IN A DECLARED `choice` GROUP: one node carries one answer.

    Returns None (leaving the edit on the comment-only route) whenever any is unmet.
    """
    if links is None or e.get("all") or e.get("format") is not None:
        return None
    if e.get("replace") is None or e.get("withheld"):
        return None
    if e.get("choice"):
        # A DECLARED `choice` GROUP is one deletion and N insertions, and a node swap writes
        # ONE node carrying one answer. Refused HERE, on the edit's own `choice` field, rather
        # than on the `alts` attached later: `alts` is only known after the losers overlapping
        # this span have been routed.
        return None
    hits, off = [], 0
    for a in atoms:
        if a["k"] not in ("text", "frozen"):
            continue
        n = len(a.get("text", ""))
        lo, hi, off = off, off + n, off + n
        if not (lo < s1 and s0 < hi):
            continue
        if a.get("field"):
            # A run inside a complex field's RESULT. Word regenerates it from the field
            # instructions on the next update and throws away anything written into it.
            return None
        if a["k"] == "frozen" and not a.get("wrap_run"):
            hits.append((a, lo, hi))
    if len(hits) != 1:
        return None
    a, lo, hi = hits[0]
    el = a["el"]
    # ONLY A `w:hyperlink` MAY BE REPLACED BY ONE, AND ONLY ONE THAT NAMES ITS ADDRESS.
    # This tool reads documents other software wrote: a `w:fldSimple` with a stray `r:id`
    # would be rebuilt as two hyperlinks, losing the field, and a link with no `r:id` would
    # make `emit_swap` raise and write no review copy.
    if el.tag != q("hyperlink"):
        return None
    rid = el.get(f"{{{REL_TYPE}}}id")
    if not rid:
        return None
    if el.get(q("tooltip")) is not None:
        # A `w:tooltip` IS HOVER TEXT, NOT THE DISPLAY TEXT, so nothing here can say whether
        # it is the old address or the author's own prose. Refuse.
        return None
    runs = list(el)
    if len(runs) != 1 or runs[0].tag != q("r"):
        return None
    texts = [c for c in runs[0] if c.tag != q("rPr")]
    if len(texts) != 1 or texts[0].tag != q("t"):
        return None
    regions = edit_regions(e["find"], e["replace"])
    if not regions:
        return None
    if any(not (lo <= s0 + f0 and s0 + f1 <= hi) for f0, f1, _ins in regions):
        return None
    old = a["text"]
    if links.target(rid) != old:
        return None
    new, prev = "", 0
    for f0, f1, ins in regions:
        new += old[prev:s0 + f0 - lo] + ins
        prev = s0 + f1 - lo
    new += old[prev:]
    if new == old or not _WEB_ADDRESS.match(new):
        return None
    return {"el": el, "run": runs[0], "old": old, "new": new}


def frozen_kind(a):
    """WHAT a frozen container atom is, in the terms the author's sentence needs.

      * `field`: text a complex field or a `w:fldSimple` produces. Checked FIRST: a link
        inside a field's result is regenerated with it, so the field is the reason.
      * `link`: a `w:hyperlink` with an external `r:id`, an address outside the file.
      * `anchor`: a `w:hyperlink` to a bookmark in the same document (table-of-contents
        entries are these).
      * `container`: a content control or a smart tag.
    """
    el = a.get("el")
    if a.get("field") or (el is not None and el.tag == q("fldSimple")):
        return "field"
    if el is not None and el.tag == q("hyperlink"):
        return "link" if el.get(f"{{{REL_TYPE}}}id") else "anchor"
    return "container"


#: The route each container kind is told under.
_KIND_ROUTE = {"link": "frozen", "anchor": "frozen-anchor", "field": "frozen-field",
               "container": "frozen-container"}


def _frozen_route(e, frozen, sep_hit, kinds=()):
    """Which downgrade this actually was, for the author-facing sentence.

    `withheld` first, because it carries its own banner. Then a TABLE-OF-CONTENTS
    entry, which `main` marks on the edit (`_toc`) because only `main` can see the field
    that makes it one (it began paragraphs earlier). Then the container kinds the anchor
    actually crossed.
    """
    if e.get("withheld"):
        return "withheld"
    toc = e.get("_toc")
    if toc is not None and not sep_hit:
        return "toc-follows" if toc.get("follows") else "toc"
    # `sep_hit` is only ever set on the branch that runs when NO container matched, so it
    # alone decides. `frozen` is in the signature because the caller has both and a reader
    # here should not have to go and check that invariant.
    assert not sep_hit or frozen, "a separator hit must have set `frozen`"
    kinds = [] if sep_hit else list(kinds)
    if "field" in kinds:
        # A FIELD WINS OVER WHATEVER ELSE IS HIT: its text is replaced on the next update
        # whatever else is true of it, so that is the fact that decides.
        return "frozen-field"
    if kinds:
        # Otherwise the FIRST container the anchor crosses, in document order. Each
        # sentence is true of the container it names, which a sentence naming two kinds
        # "or" each other was not.
        return _KIND_ROUTE[kinds[0]]
    return "separator" if sep_hit else "frozen"


def _excerpt(text, width=72):
    """A one-line, bounded quotation of a replacement, for the head summary.

    Whitespace is collapsed because a `replace` may carry a line break. It is TRUNCATED
    with an ellipsis, so that a partial quotation is visibly partial.
    """
    t = " ".join(str(text).split())
    return t if len(t) <= width else t[:width - 1] + "\u2026"


def _key(e):
    """What the emitter counts one INSTANCE of an edit under.

    An `all: true` edit has one id and many places in the document. Counting under the id
    makes those one number, and a per-occurrence fact — *did THIS one get a revision?* —
    then cannot be expressed at all. `_uid` is set by `main` (per target paragraph) and by
    `apply_edits_to_paragraph` (per occurrence within one); every other edit has none and
    is counted under its id exactly as before.
    """
    return e.get("_uid") or e["id"]


#: : `paragraph_atoms` refuses for TWO different reasons (unaccepted tracked changes, or a
#: : structure it cannot read), and they are not the same fact about the document. The
#: : route is taken from the reason, not from prose.
_REFUSE_ROUTE = {
    "paragraph already contains tracked changes (w:ins/w:del)": "unrebuildable",
    "paragraph structure not understood (atom text != paragraph text)": "unreadable",
}


#: : WHY A COMMENT'S `CHANGE:` LINE HAS NO TRACKED CHANGE UNDER IT, in the author's terms.
#: : Keyed on the route `apply_edits_to_paragraph` recorded in `layered`; `None` is the
#: : route it could not name, and it says exactly that rather than guessing.
#: : `withheld` is deliberately ABSENT: that path carries its own banner.
NO_REVISION_SAYS = {
    # THE SENTENCE MUST NOT PROMISE A REVISION THAT MAY NOT BE THERE (the winner may itself
    # be downgraded): say only that this proposal is not the change on this text. AND NAME
    # THE NEXT ACTION.
    "overlap":
        "another review layer proposed a change to these same characters first, and Word "
        "cannot carry two tracked changes over one span. Whatever revision is on this "
        "text belongs to that other reviewer, not to this comment — judge it on its own "
        "merits, and if you would rather have the change stated above, reject that one "
        "and make this one by hand.",
    # THE SAME COLLISION, WHERE THE WINNER COULD NOT WRITE EITHER. `overlap` says
    # "whatever revision is on this text belongs to that other reviewer, reject that
    # one", which presupposes a revision. When the edit that took the span is itself
    # `comment_only` there is none, so it gets its own sentence.
    "overlap-neither":
        "another review layer proposed a change to these same characters first, so this "
        "one could not also be written as a tracked change — and that other proposal "
        "could not be written either, for a reason of its own. There is no revision on "
        "this text at all. Both proposals are in comments here; make whichever you agree "
        "with by hand.",
    # THE COLLISION THAT IS NOT ONE. A restyle straddling the edge of a correction's
    # search anchor loses the span although the correction rewrites none of those
    # characters. Word could carry both; this tool's reservation could not, and the
    # sentence says so.
    "overlap-elsewhere":
        "another review layer proposed a change inside the same phrase — but NOT to "
        "these characters. The two revisions never meet, and Word could have carried "
        "both. What stopped this one is that a correction reserves the whole phrase it "
        "searched on, and this formatting change crosses the edge of that phrase: a "
        "limit of this tool, not of Word. There is no revision here to accept or "
        "reject; make this change by hand if you agree with it.",
    # A LINK TO A WEB ADDRESS, AND ONLY THAT: the other frozen containers have their
    # own sentences. (`frozen_kind`.)
    "frozen":
        "the text it changes sits inside something this tool must not cut open — a "
        "hyperlink to an address outside this document (a web page, an email address or "
        "a file). The address is stored apart from the text you see, and rewriting the "
        "runs would leave the link pointing where it did or destroy it, so the "
        "correction travels as this comment instead.",
    # SPLIT FROM `frozen`: a link to a place IN THIS DOCUMENT has no address to move.
    "frozen-anchor":
        "the text it changes is a link to another place in this same document, such as "
        "a bookmark or a cross-reference. Rewriting the runs would break the link, so "
        "the correction travels as this comment instead.",
    # SPLIT FROM `frozen`: a field's text is not broken by a rewrite, it is DISCARDED
    # by one. A reference manager's field (an `ADDIN` field) is refreshed by the
    # manager, not by Word.
    "frozen-field":
        "the text it changes is produced by a field — generated either by Word (a table "
        "of contents, a cross-reference, a page number) or by a reference manager such as "
        "Zotero or EndNote — and it is replaced whenever that field is refreshed, "
        "discarding any tracked change written into it. The correction travels as this "
        "comment instead.",
    "frozen-container":
        "the text it changes sits inside a content control or smart tag, which this "
        "tool must not cut open, so the correction travels as this comment instead.",
    # A TABLE-OF-CONTENTS ENTRY WHOSE HEADING CARRIES THE SAME CHANGE. Nothing is lost:
    # the revision is on the heading, and Word rebuilds this entry from it.
    "toc-follows":
        "this is an entry in the table of contents, which Word rebuilds from your "
        "headings whenever the table is updated — a tracked change written here would be "
        "discarded then. The same correction is a tracked change on the heading this "
        "entry comes from; accept it there, and this entry will match once you update "
        "the table (References > Update Table).",
    # A TABLE-OF-CONTENTS ENTRY WHOSE HEADING COULD NOT BE READ AS ITS SOURCE. `main`
    # moves the change to the heading whenever the entry's text IS the heading's text.
    # The sentence has to be true of every way an entry is not tied to its heading: a
    # page number, different wording, a bookmark on body text, two bookmarks, or a
    # heading that refused the revision.
    "toc":
        "this is an entry in the table of contents, which Word rebuilds from your "
        "headings and page numbers whenever the table is updated — a tracked change "
        "written here would be discarded then. This tool could not make the correction "
        "on the heading this entry is built from, so it travels as this comment instead; "
        "if it belongs in the heading, make it there and update the table (References > "
        "Update Table).",
    # SPLIT FROM `frozen`. A line break is not a container and there is no link to
    # destroy; saying there was told the author to look for one.
    "separator":
        "the characters it changes sit on either side of a line break or a tab, and this "
        "tool will not rewrite across one — the break is how your paragraph is laid out, "
        "and a revision that moved it would change the shape of the page. The correction "
        "travels as this comment instead.",
    # NOT "of your own": `paragraph_atoms` sees `w:ins`/`w:del` and cannot tell whose.
    "unrebuildable":
        "this paragraph already carries unaccepted tracked changes — yours, or a "
        "co-author's — and rewriting its runs to insert another would corrupt them. "
        "Accept or reject what is already there and this correction can be made on the "
        "next run; until then it has to be made by hand.",
    # SPLIT FROM `unrebuildable`: only one of the two refusal reasons is about
    # revisions in the document.
    "unreadable":
        "this tool could not read the structure of this paragraph well enough to rewrite "
        "it safely — the text it reconstructed did not match the text in the file. That "
        "is a limit of ours, not something wrong with your paragraph. The change stated "
        "above has to be made by hand, and it is worth telling us this comment appeared.",
    "already":
        "every run in the span it covers ALREADY carries that formatting, so there was "
        "nothing for the revision to change. If the character still looks wrong to you, "
        "the formatting is being applied by a style rather than by the run itself and "
        "this tool cannot see it — please tell us, because that is a defect on our side.",
    # A PARAGRAPH-STYLE CHANGE (`PARA_OPS`) that could not be made, for its two reasons.
    "style-present":
        "the paragraph already has that style, so there was nothing for the revision to "
        "change.",
    "style-pending":
        "the paragraph already carries a tracked formatting revision that is not yet "
        "accepted or rejected — yours, a co-author's, or another change in this review — "
        "and a paragraph holds only one. Writing this change would have erased that "
        "revision, so it was not written. That is a limit of ours.",
    "no-style":
        "your document does not define the paragraph style this change names, and this "
        "tool will not invent one — a style it made up would carry none of your template's "
        "formatting. That is a limit of ours; please tell us this comment appeared.",
    # Do not say "anchored" here: an edit whose comment id was allocated in `main` but
    # which was then skipped has no `commentRangeStart` at all.
    None:
        "this tool wrote no revision for this finding and cannot say which of its own "
        "refusals is responsible. Treat the change stated above as a proposal to make or "
        "reject by hand, and please tell us this comment appeared — the reason is a "
        "defect on our side, not a fact about your manuscript.",
}


#: What each `FORMAT_OPS` operation is called in a comment the author reads. A key missing
#: here renders as `set <op> on`, which is ugly and true; inventing a friendly name for an
#: operation this table does not know would describe a change the code may not be making.
FORMAT_SAYS = {"italic": "italicise", "upright": "set upright (not italic)",
               "bold": "bold", "superscript": "raise to superscript",
               "subscript": "lower to subscript", "baseline": "return to the baseline",
               "style": "apply the paragraph style"}


def _form_change_line(e):
    """The one line under a band-5 head: what changed, and nothing else."""
    if e.get("replace") is not None:
        return [f"CHANGE: “{e['find']}” → “{e['replace']}”" if e["replace"]
                else f"CHANGE: DELETE “{e['find']}”"]
    spec = e.get("format")
    spec = spec if isinstance(spec, dict) else {}
    op = str(spec.get("op", "")) or "format"
    # THE SPAN, NOT THE ANCHOR. `find` is the whole paragraph fragment the operation is
    # located by — on the supplementary it runs to 60 characters for a one-letter symbol —
    # and printing it here would make the terse comment the longest line in the document.
    span = spec.get("span")
    said = FORMAT_SAYS.get(op, f"set {op} on")
    if op in PARA_OPS:
        return [f"FORMAT: {said} “{spec.get('value')}” to the paragraph "
                f"“{span if span is not None else e.get('find')}”"]
    return [f"FORMAT: {said} “{span if span is not None else e.get('find')}”"]


#: What a comment says when its change was MOVED from a table-of-contents entry to the
#: heading the entry is built from (`toc_moves`). Without it the comment sits on a heading
#: while its own text may still name the contents entry's paragraph.
TOC_MOVED = ("PLACED ON THE HEADING: the finding quoted this text where it appears in the "
             "table of contents, which Word rebuilds from the headings whenever the table "
             "is updated — a tracked change there would be discarded. So this proposal is "
             "placed here, on the heading that entry is built from, and the entry will "
             "follow the heading once you update the table (References > Update Table).")


def comment_body(e, siblings=None):
    """The comment an author reads in Word.

    Ordered so it answers, in sequence: which layer proposed this and how severe it is,
    what changed, why it is wrong, WHAT SAYS SO — verbatim, with the file and the line —
    what else was considered, and what to do.

    TWO THINGS WERE DELETED HERE, both because they were lies about their own content.

    `VERIFY YOURSELF` instructed the author to redo the tool's work: *"Open the reference
    CSV named in the evidence, find the row it names, and compare it with the statistic
    this comment is anchored on."* The tool HAS the row. It now quotes it, and the field's
    real content — which was almost never verification and almost always the remedy
    ("Drop the leading zero", "Renumber all but one") — travels under `WHAT TO DO`, which
    is what it always said. Deleting the line and its content together would have been a
    removal that named no replacement, which is the defect this whole redesign is about.

    `HOW THIS WAS ESTABLISHED: {process}` was rendered from a field NO emitter has ever
    populated — a declared capability the code never performs. It is gone.
    """
    # THE HEAD SUMMARY IS NOT A FINDING AND HAS NO FINDING'S FIELDS. It carries its own
    # rendered lines: TIER, CHANGE, WHY and WHAT TO DO describe one defect in the
    # manuscript, and the summary describes the review copy.
    if e.get("summary_lines") is not None:
        return list(e["summary_lines"])
    if _trivial(e):
        # THE HEAD NAMES THE BAND RATHER THAN THE LAYER AND THE TIER. A typography repair
        # carrying `TIER 1` would read as urgent as a wrong number, although it changes no
        # value and no word.
        return ([f"[APA and form | {e['id']}] {e['what']}"] + _form_change_line(e)
                + ([TOC_MOVED] if e.get("_toc_from") else []))
    head = f"[{author_of(e)} | TIER {e['tier']} | {e['id']}]"
    lines = [f"{head} {e['what']}"]
    if e.get("_toc_from"):
        lines.append(TOC_MOVED)
    if e.get("applies_to"):
        lines.append(f"APPLIES TO: {e['applies_to']}")
    # `is not None`, NOT TRUTHINESS. `replace: ""` is a proposed DELETION, and this line
    # is the only place the comment states what the change is.
    if e.get("replace") is not None:
        lines.append(f"CHANGE: “{e['find']}” → “{e['replace']}”" if e["replace"]
                     else f"CHANGE: DELETE “{e['find']}”")
    # AND A FORMATTING REVISION STATES ITS CHANGE TOO, also in the full comment: the
    # comment always states the change in full.
    elif e.get("format"):
        lines += _form_change_line(e)
    # A BLOCK EDIT MUST STATE ITS CHANGE TOO. This function runs on specs that were
    # refused (withheld or unplaced), so every field it reads is untrusted: a comment
    # renderer that raises while the package is being written leaves a corrupt review
    # copy.
    elif e.get("block") is not None:
        spec = e["block"] if isinstance(e["block"], dict) else {}
        _s = lambda v, n: str(v)[:n] if v is not None else ""        # noqa: E731
        if spec.get("op") == "delete":
            lines.append(
                f"CHANGE: DELETE "
                + (f"the whole table at “{_s(spec.get('anchor'), 60)}”"
                   if spec.get("what") == "table" else
                   f"from “{_s(spec.get('anchor'), 50)}”"
                   + (f" through “{_s(spec.get('until'), 50)}”"
                      if spec.get("until") else "")))
        elif spec.get("op") == "insert":
            content = spec.get("content")
            kinds = [(i.get("type", "paragraph") if isinstance(i, dict) else "paragraph")
                     for i in (content if isinstance(content, list) else [])]
            lines.append(f"CHANGE: INSERT {len(kinds)} new "
                         f"{'/'.join(sorted(set(kinds))) or 'item'} "
                         f"{'before' if spec.get('before') else 'after'} "
                         f"“{_s(spec.get('after'), 50)}”")
    # THE WITHHOLDING IS NAMED WHERE THE AUTHOR READS THE FINDING, not only in a run
    # log. It is outside the `replace` branch so that withheld formatting and block
    # edits carry it too, placed after every branch that states a CHANGE and before
    # `WHY`. A block edit the tool could not perform says so with a DIFFERENT sentence:
    # withheld means "we could not show where the value came from", unplaced means "the
    # spec itself did not resolve against your document". See `_unplaced`.
    if e.get("_unplaced"):
        _why, _guessed = e["_unplaced"]
        lines.append("NOT APPLIED — this change could not be made: "
                     + str(_why)
                     + (". THE COMMENT COULD NOT BE PLACED where the finding belongs "
                        "either, so it is anchored at the start of the document rather "
                        "than at the text it is about." if _guessed else ""))
    # THE THIRD BANNER is a refusal about the DOCUMENT'S SHAPE: two revisions cannot
    # share a span, and a hyperlink cannot be cut. It sits directly under the CHANGE
    # line it negates.
    if e.get("_no_revision"):
        lines.append("NOT APPLIED — this change was NOT made to the document: "
                     + str(e["_no_revision"]))
    # THE ONE BANNER THAT SITS UNDER A CHANGE THAT *WAS* MADE. A `w:hyperlink` keeps its
    # address on the NODE, so a repair to the host of a URL has to strike the whole link
    # and retype it, including parts that did not change. A revision that is not minimal
    # must say so. `non_minimal` exempts these by declared id.
    if e.get("_link_swapped"):
        # NAMING BOTH ADDRESSES, because the CHANGE line above may quote a whole reference
        # entry.
        _was, _now = e["_link_swapped"]
        lines.append("WHOLE LINK REPLACED — the address of a hyperlink is stored outside "
                     "the text, on the link itself, so it cannot be changed one character "
                     "at a time. To make the link point where it now says, this tool had "
                     "to strike the whole address and retype it, including the part that "
                     f"did not change. It was “{_was}” and it is now “{_now}”; accepting "
                     "the revision leaves a working link.")
    if e.get("withheld"):
        lines.append("NOT APPLIED — this change was NOT made to the document. The tool "
                     "could not show where its value came from, so the finding reaches "
                     "you as this comment and the change stated above is a proposal for "
                     "you to make or reject: "
                     # EVERY reason: an edit can fail provenance more than one way, and
                     # the author reading this comment is the last person who can act on
                     # any of them.
                     + " ".join(str(w).split(": ", 1)[-1] for w in e["withheld"]))
    # BEFORE `WHY`, because it changes what the CHANGE line above means. An author reading
    # "CHANGE: “45” → “43”" needs to know on the same screen that a second tracked change
    # proposes "“4.51” → “4.29”" instead, and that accepting both is not what either says.
    if e.get("choice"):
        lines += choice_lines(e, siblings)
    if e.get("why"):
        lines.append(f"WHY: {e['why']}")
    # THE SOURCE IS QUOTED, NOT CITED. A path is something the author has to go and open;
    # the row itself is something they can read in the comment and disagree with on the
    # spot. `source_ref` stays beside it so they CAN open it — a quote with no address is
    # the mirror defect.
    if e.get("source_quote"):
        lines.append(f"EVIDENCE: {e.get('source_ref', '')}")
        lines.append(f"          “{e['source_quote']}”")
        lines.append(f"          — {e['evidence']}")
    else:
        lines.append(f"EVIDENCE: {e['evidence']}")
    if e.get("alternatives"):
        lines.append(f"ALTERNATIVES: {e['alternatives']}")
    if e.get("remedy"):
        # A REMEDY IS WRITTEN ASSUMING THE TRACKED CHANGE EXISTS. For a withheld or
        # downgraded edit it does not, and "Accept the change" would be impossible to follow
        # or would point at another reviewer's revision. Named local so the condition is
        # uniquely anchorable by a mutation test.
        held_back = e.get("withheld") or e.get("_no_revision")
        toc_follows = (not e.get("withheld")
                       and (e.get("_toc") or {}).get("follows"))
        if held_back:
            if toc_follows:
                # A CONTENTS ENTRY WHOSE HEADING CARRIES THE CHANGE. "Make the edit yourself" is
                # the one wrong instruction here: an edit typed into the entry is lost the next
                # time the table updates.
                lines.append("WHAT TO DO: nothing on this entry — accept the change on "
                             "the heading it comes from, then update the table of "
                             "contents (References > Update Table) and this entry will "
                             "read the same.")
            else:
                lines.append(f"WHAT TO DO: there is no tracked change to accept — make "
                             f"the edit yourself if you agree with it, or disregard this "
                             f"comment. The remedy this check proposed was: {e['remedy']}")
        else:
            lines.append(f"WHAT TO DO: {e['remedy']}")
    if e.get("note"):
        lines.append(f"NOTE: {e['note']}")
    return lines


def build_comments(specs, existing=None, first_id=1, siblings=None):
    """Append our comments to whatever the document already had.

    `siblings` is the WHOLE edit list, not `specs`: a `choice` group's other member may
    have anchored somewhere `specs` does not reach, and rendering the group from `specs`
    alone would print "choose one of 1".

    THE AUTHOR'S OWN COMMENTS ARE CONTENT. Rebuilding this part from scratch would
    delete every co-author note in the manuscript and collide with their anchors.
    """
    root = existing if existing is not None else etree.Element(q("comments"), nsmap={"w": W})
    # ONE COMMENT PER ANCHORED INSTANCE, allocated when a target was actually found.
    # One per EDIT would put an orphan comment in the file for every unfindable anchor,
    # which Word never displays.
    for i, e in enumerate(specs, start=first_id):
        c = etree.SubElement(root, q("comment"))
        c.set(q("id"), str(i)); c.set(q("author"), author_of(e))
        c.set(q("initials"), "".join(w[0] for w in author_of(e).split("-"))[:4].upper()
              or "MV")
        c.set(q("date"), STAMP)
        for line in comment_body(e, siblings=siblings if siblings is not None else specs):
            p = etree.SubElement(c, q("p"))
            r = etree.SubElement(p, q("r"))
            t = etree.SubElement(r, q("t")); t.text = line
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return root


def _max_id(roots, tags):
    """Highest numeric w:id already used by `tags` across every part.

    Revision and comment ids that collide with existing ones make Word attribute one
    change to another author's revision, or anchor a comment at the wrong place. Both
    start above whatever the document already uses.
    """
    hi = 0
    for root in roots:
        for tag in tags:
            for el in root.findall(f".//{q(tag)}"):
                try:
                    hi = max(hi, int(el.get(q("id"), 0)))
                except (TypeError, ValueError):
                    pass
    return hi


def validate_package(path, expected_comments):
    """Structural check of the written .docx. Returns a list of problems.

    Motivated by a real defect: the comments relationship was created in the
    officeDocument namespace instead of the package-relationships namespace. Word
    opened the file but warned "unreadable content ... do you want to recover", and
    `python-docx` loaded it WITHOUT complaint -- so "it opens" is not a validity test.
    These checks assert the things Word actually enforces.
    """
    problems = []
    z = zipfile.ZipFile(path)
    names = set(z.namelist())

    # 1. every .rels entry must be in the package-relationships namespace, with unique ids
    for rels in [n for n in names if n.endswith(".rels")]:
        root = docxtext.read_part(z, rels)
        ids = []
        for e in root:
            if not e.tag.startswith("{" + PKG_REL + "}"):
                problems.append(f"{rels}: <{e.tag}> is not in the package-relationships namespace")
            ids.append(e.get("Id"))
            tgt, mode = e.get("Target", ""), e.get("TargetMode")
            if mode != "External" and not tgt.startswith("#"):
                base = posixpath.dirname(posixpath.dirname(rels))  # strip /_rels
                resolved = posixpath.normpath(posixpath.join(base, tgt)).lstrip("/")
                if resolved not in names:
                    problems.append(f"{rels}: target '{tgt}' resolves to '{resolved}', not in package")
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            problems.append(f"{rels}: duplicate relationship Id(s) {sorted(dupes)}")

    # 2. every declared Override part must exist
    ct = docxtext.read_part(z, "[Content_Types].xml")
    for o in ct:
        pn = o.get("PartName")
        if pn and pn.lstrip("/") not in names:
            problems.append(f"[Content_Types].xml declares {pn}, which is not in the package")

    # 3. comments part must be declared, related, and hold the expected count
    if "word/comments.xml" in names:
        if not any(o.get("PartName") == "/word/comments.xml" for o in ct):
            problems.append("word/comments.xml exists but has no [Content_Types] Override")
        drels = docxtext.read_part(z, "word/_rels/document.xml.rels")
        if not any(e.get("Target") == "comments.xml" for e in drels):
            problems.append("word/comments.xml exists but document.xml.rels does not reference it")
        n = len(docxtext.read_part(z, "word/comments.xml").findall(q("comment")))
        if n != expected_comments:
            problems.append(f"comments.xml holds {n} comments, expected {expected_comments}")

    # 4. every XML part must parse
    for n in names:
        if n.endswith((".xml", ".rels")):
            try:
                docxtext.read_part(z, n)
            except Exception as exc:
                problems.append(f"{n}: not well-formed XML ({exc})")
    return problems


SUMMARY_LAYER = "0-summary"


def bridge_rows(path, docname):
    """The bridge report's rows for THIS document, or `[]` when there is no report.

    WHY THE SUMMARY NEEDS THIS: a finding whose quoted span does not resolve anywhere
    produces no edit at all, so `summary_lines`, which builds from the edit list, cannot
    see it. The report is the only artifact that holds them.

    A missing or unreadable report is `[]` and says so, never an exception: this runs
    after the document has been written.
    """
    if not path or not os.path.exists(path):
        return []
    try:
        rows = (json.load(open(path, encoding="utf-8")) or {}).get("findings") or []
    except (ValueError, OSError):                                   # pragma: no cover
        return []
    key = "supp" if "supp" in os.path.basename(docname).lower() else "main"
    return [r for r in rows if isinstance(r, dict) and r.get("doc") == key]


def _settled_row(eid, won, text, changed_ids, kind=None):
    """The rest of one head-summary line naming a settlement: what `eid` would have
    written, and what happened at that span, read off what this document carries.

    `won` is the edit list's claim about which reading carries the span. It was decided
    before this tool placed anything, and an anchor can still fail or a collision demote
    the carrier. So the claim is checked against `changed_ids` and never repeated on
    trust. (Its grain is the finding id, not the occurrence.)

    THE OUTCOME IS SAID HERE AND NOT IN GROUP HEADERS: how a disagreement was treated and
    what landed are separate axes, so each row states its own.

    Three shapes of row:
      * `eid == won`: the carrier's own record, `"<your text> -> <the rivals>"`;
      * `won == "(no change made)"` on an edit whose own change IS in the document: the
        carrier recording a region it left undecided;
      * anything else: a reading that did not ship, and where it went.
    """
    if won == "(no change made)":
        if eid in changed_ids:
            return (f"carries a change elsewhere in this span, but at the characters "
                    f"nothing decided it left your text as you wrote it. Your text there, "
                    f"then the readings that disagree: {text!r}.")
        return (f"would have written {text!r}; no reading was written in its place, so "
                f"your text is unchanged where it disagreed."
                + (" The model's decision is in its comment, to apply by hand if you "
                   "accept it." if kind == "adjudicated" else ""))
    if eid == won:
        head = (f"carries this span. As you wrote it, then the reading(s) that did not "
                f"ship: {text!r}")
        return (head + f". {won}'s own change is in the document." if won in changed_ids
                else head + f". But {won} did NOT reach this document as a tracked "
                            f"change, so the decision is not in your text; its comment "
                            f"carries it.")
    if won in changed_ids:
        if kind == "value":
            return (f"would have written {text!r}; {won} carries the parts of this span "
                    f"that were decided, and the characters nothing decided are left as "
                    f"you wrote them.")
        return f"would have written {text!r}; {won} shipped instead."
    return (f"would have written {text!r}; {won} was to carry this span but did NOT "
            f"reach this document as a tracked change, so neither this reading nor "
            f"{won}'s is written here.")


def summary_lines(all_edits, applied, failed, withheld=(), docname="", bridge=(),
                  collisions=(), merged=(), chosen=(), composed=(), no_revision=(),
                  span_settled=(), sunk_instances=None):
    """The head comment: what this review copy holds, counted from what it holds.

    EVERY NUMBER HERE IS COUNTED FROM `applied` AND `failed`, which are what the two
    passes actually did, never from `len(all_edits)`: an anchor can fail to resolve, a
    correction can be withheld, and a repair can be downgraded to a comment.

    `applied` HOLDS ONE ENTRY PER APPLIED INSTANCE, so an `all: true` edit contributes
    several. The change count is over instances and the finding count over unique ids,
    and the two are labelled differently.
    """
    by_id = {e["id"]: e for e in all_edits if isinstance(e, dict) and "id" in e}
    placed = [i for i in applied if i in by_id]
    # `no_revision` IS THE DIFFERENCE BETWEEN WHAT THE EDIT LIST PROPOSES AND WHAT THE
    # EMITTER WROTE: an edit downgraded to a comment is not a tracked change.
    no_revision = set(no_revision or ())
    changed_ids = {i for i in placed if i not in no_revision
                   and (by_id[i].get("replace") is not None
                        or by_id[i].get("block") is not None or by_id[i].get("format"))}
    comment_ids = {i for i in placed} - changed_ids - no_revision
    # AN OCCURRENCE THAT WROTE NOTHING IS NOT A TRACKED CHANGE, even when its finding
    # landed elsewhere. `sunk_instances` is how many instances of each id went without a
    # revision; that many of its `placed` entries are counted as comments instead. This is
    # still an OCCURRENCE count, not a count of `w:ins`/`w:del` nodes: one occurrence may
    # write several revisions and a choice group shares one deletion among its answers.
    _left = collections.Counter(sunk_instances or {})
    landed = []                         # one bool per `placed` entry: is it a revision?
    for i in placed:
        if i in changed_ids and _left[i] > 0:
            _left[i] -= 1
            landed.append(False)
        else:
            landed.append(i in changed_ids)
    n_changes = sum(landed)
    unplaced = [(i, why) for i, why in failed]

    tier_name = {1: "must", 2: "should", 3: "nice"}
    lines = [
        f"SUMMARY OF THIS REVIEW COPY{(' — ' + docname) if docname else ''}",
        "",
        f"{len(by_id)} finding(s) were raised against this document. Of those, "
        f"{len(changed_ids)} arrive as a TRACKED CHANGE you can accept or reject "
        f"({n_changes} tracked change(s) in all, counting every occurrence), "
        f"{len(comment_ids)} as a COMMENT with no change, "
        f"{len(no_revision & set(placed))} state a change this tool could NOT make "
        f"(each says so in its own comment), and {len(unplaced)} "
        f"could not be placed in the text at all.",
    ]
    if not by_id:
        lines.append("")
        lines.append("NO FINDINGS WERE RAISED against this document. That is a statement "
                     "about this run, not a clean bill of health: read the run's own "
                     "coverage report for what was and was not examined.")
        return lines

    # BY SEVERITY, because that is the order to work them.
    counts = collections.Counter(tier_name.get(by_id[i].get("tier"), "unrated")
                                 for i in placed)
    if counts:
        lines += ["", "By severity: " + ", ".join(
            f"{counts[k]} {k}" for k in ("must", "should", "nice", "unrated")
            if counts.get(k))]

    # BY LAYER, because the layer IS the Word revision author and the Review pane filters
    # by author. Without this the reader has a total and no way to work it.
    lines += ["", "By reviewer (this is the author name to filter on in Word's Review "
                  "pane):"]
    per = collections.defaultdict(lambda: [0, 0])
    for i, is_revision in zip(placed, landed):
        per[author_of(by_id[i])][0 if is_revision else 1] += 1
    for who in sorted(per):
        ch, co = per[who]
        lines.append(f"   {who}: {ch} tracked change(s), {co} comment(s)")

    # WHAT DID NOT BECOME A CHANGE, NAMED. Findings that never became an edit at all are
    # only in the bridge report; they are reported FIRST because the author is least likely
    # to learn about them any other way.
    never = [r for r in bridge if r.get("outcome") in ("unanchored", None)
             and not r.get("edits")]
    if never:
        lines += ["", f"{len(never)} finding(s) reached this document in no form at all — "
                      f"the span they quote is not in it, or the finding names no address "
                      f"that resolves here. They are listed in the run's own report; the "
                      f"first few:"]
        for r in never[:8]:
            lines.append(f"   {r.get('arm', '?')} {r.get('id', '?')}: "
                         f"{str(r.get('why') or '')[:150]}")
        if len(never) > 8:
            lines.append(f"   … and {len(never) - 8} more.")

    if comment_ids or unplaced or (no_revision & set(placed)):
        lines += ["", "The findings that are NOT a tracked change, and why:"]
    for i in sorted(comment_ids):
        why = str(by_id[i].get("remedy") or by_id[i].get("what") or "").strip()
        lines.append(f"   {i} — comment only. {why[:220]}")
    # NAMED, NOT COUNTED. These look most like a change the author can accept, because
    # their comment states one. No cap: a finding the reader cannot see is one they cannot
    # carry out by hand.
    for i in sorted(no_revision & set(placed)):
        lines.append(f"   {i} — states a change that is NOT in the document. "
                     f"Its own comment says why.")
    for i, why in sorted(unplaced):
        lines.append(f"   {i} — could not be placed: {str(why)[:160]}")
    # A COLLISION SETTLED BY THE RANKING IS SAID SO. The software resolves it and also
    # names every one it resolved, so one fewer change never goes unexplained.
    if collisions:
        lines += ["", f"{len({c[0] for c in collisions})} correction(s) were REFUSED "
                      f"because two of your own rules collided and the ranking settled it. "
                      f"The house rules about what the paper says outrank APA and "
                      f"form, so a repair that fixed style by writing the significance "
                      f"verdict back into the sentence did not ship. Each is below as a "
                      f"comment carrying the reason; the phrase is named so you can "
                      f"overrule it if you disagree:"]
        # EVERY ONE, WITH NO CAP. A collision the reader cannot see is one they cannot
        # overrule, and a count is not a substitute for the phrase. The other blocks cap
        # their lists because the reader has other routes to those findings.
        for eid, name, text in collisions:
            lines.append(f"   {eid} — would have written {text!r} ({name}).")
    # THE SECOND COLLISION THE RANKING SETTLES IS ABOUT THE SPAN. Word carries one
    # revision over a stretch of characters. When a formatting repair and a text
    # correction want the SAME characters, the correction wins (every number from
    # evidence ranks above APA and form), and it is named here rather than left as one
    # more comment-only row.
    if span_settled:
        lines += ["", f"{len({s[0] for s in span_settled})} formatting repair(s) did not "
                      f"ship as a tracked change because a correction to the SAME "
                      f"characters did. Word carries one revision over one span, and your "
                      f"ranking puts every number from evidence above APA and "
                      f"form, so the correction won. Each is below as a comment from its "
                      f"own reviewer; accept the correction first and the formatting is "
                      f"yours to make, or reject it and tell us to prefer the styling:"]
        for loser, winner, phrase, replacement in span_settled:
            # THE PHRASE IS THE POINT OF THE LINE: the reader must be able to overrule a
            # decision without opening the comment pane. `detail` is split out so the whole
            # sentence is one expression a mutation test can re-aim.
            detail = (f" would have restyled {phrase!r}; {winner} rewrote those "
                      f"characters, writing {_excerpt(replacement)!r}.")
            lines.append(f"   {loser} —{detail}")
    # THE OTHER SETTLEMENT MADE ON THE AUTHOR'S BEHALF. Where several review passes
    # repaired one span with the same words and numbers, ONE ships as the tracked change
    # and the rest travel as comments. Every one is named here with the phrasing that
    # did not ship, with no cap.
    if merged:
        lines += ["", f"{len({m[0] for m in merged})} alternative phrasing(s) were MERGED: "
                      f"several review arms repaired one span and said the same thing in "
                      f"different words — same wording, same numbers, differing only in "
                      f"punctuation, spacing, capitalisation or word order. One shipped as "
                      f"the tracked change (the one closest to your own text) and "
                      f"the others are comments on the same paragraph. Nothing here judged "
                      f"one wording better than another; they were judged EQUIVALENT:"]
        for eid, won, text in merged:
            lines.append(f"   {eid} — " + _settled_row(eid, won, text, changed_ids))
    # THE SETTLEMENTS THAT MUST NOT BE SKIMMED: the pipeline knew nothing and chose
    # anyway, because stacking every option at one span is unreadable. The rows that say
    # `value` are the ones to read: two passes disagreeing about a NUMBER.
    #
    # ONE SENTENCE PER WAY OF SETTLING, NEVER ONE FOR ALL OF THEM: a sentence such as
    # "the reading closest to your own text shipped" is false for a row decided by a model
    # or for one where nothing shipped. `value` comes first because those questions are
    # still open. Claims about what LANDED are in `_settled_row`, read off the document.
    if chosen:
        lines += ["", f"{len({c[0] for c in chosen})} competing reading(s) were SETTLED "
                      f"here rather than shown to you as a stack of alternatives, because "
                      f"one repair per span ships as a tracked change. Every "
                      f"reading that did not ship is a comment on the same paragraph "
                      f"carrying its full phrasing, so rejecting a change takes you back "
                      f"to your own words and the alternatives are still there. HOW each "
                      f"was settled differs, and each group below says which:"]
        # A HEADER SAYS HOW, NEVER WHAT LANDED (see `_settled_row`). Nor does it describe
        # the ranking or promise a source line.
        kinds = {
            "value": "disagree about a NUMBER that nothing in this pipeline decided, so "
                     "the characters in dispute are left exactly as you wrote them. These "
                     "are the questions still open to you; read them first:",
            "adjudicated": "were ADJUDICATED: the readings disagreed about a number and a "
                           "model decided it against your own evidence — the "
                           "decision, not closeness to your text. Each comment gives the "
                           "model's reason, with its source line where one was verified, "
                           "and each row says whether a change carrying it is in the "
                           "document:",
            "arbitrary": "were judged EQUALLY accurate: a model read them against your "
                         "own evidence and found no reason to prefer one, so the "
                         "one it named is a pick, not a finding that it is better:",
            "reading": "leave no number undecided between them: they differ in how they "
                       "word the repair, and one was picked by our ranking — a tie-break, "
                       "not evidence. The comment on the change that shipped gives the "
                       "reason it was picked:",
        }
        order = list(kinds) + sorted({c[3] for c in chosen} - set(kinds))
        for kind in order:
            rows = [c for c in chosen if c[3] == kind]
            if not rows:
                continue
            lines.append(f"   {len({c[0] for c in rows})} "
                         + kinds.get(kind, f"were settled as `{kind}`; each one's own "
                                           f"comment says how:"))
            for eid, won, text, _kind in rows:
                lines.append(f"   {eid} [{kind}] — " + _settled_row(eid, won, text,
                                                                     changed_ids, kind))
    # THE ONE SETTLEMENT THAT IS NOT A DISAGREEMENT: two passes changing two different
    # NUMBERS inside one sentence are composed into one tracked change, which would hide
    # that another pass had moved a value nearby. Only compositions whose parts state
    # different numbers are listed.
    if composed:
        lines += ["", f"{len({c[0] for c in composed})} span(s) carry repairs from MORE "
                      f"THAN ONE review arm that each changed a different NUMBER. They do "
                      f"not compete — every one of them is in the document — and Word shows "
                      f"them as separate revisions you can accept or reject one at a time. "
                      f"They are named here because two arms moving two values inside one "
                      f"sentence is worth knowing before you accept either:"]
        for eid, who, text in composed:
            lines.append(f"   {eid} — carries {who}'s reading {text!r}.")
    if withheld:
        lines += ["",
                  f"{len(set(withheld))} correction(s) were WITHHELD by the evidence gate: "
                  f"the repair could not quote a file and a line for a value it wanted to "
                  f"write, so the finding travels as a comment instead of as a change."]
    lines += ["",
              "HOW TO WORK THIS COPY. Open the Review pane, filter by the reviewer names "
              "above, and take one at a time. Every tracked change carries a comment "
              "saying what changed and where its value came from; accept it, or reject it "
              "and the text is exactly as you wrote it."]
    return lines


def field_carry(paras):
    """`{index: (depth, instruction)}` for every paragraph that BEGINS inside a field result.

    `paragraph_atoms` counts `fldChar`s inside ONE paragraph, so without this a field
    whose result runs across paragraphs (a table of contents) is invisible after its
    first one: text Word regenerates on the next update reads as the author's own.

    `depth` counts the fields already in their RESULT (past `separate`) when the paragraph
    begins: what `paragraph_atoms` must be told. `instruction` is the OUTERMOST field whose
    result covers any of the paragraph, which owns the text. A paragraph where a field's
    result STARTS is listed too, with depth 0 (the first table-of-contents entry shares its
    paragraph with the field's `begin`). Walked per story, because a field cannot cross
    from the body into a footnote.
    """
    out, stack, part = {}, [], None

    def unterminated():
        # A `begin` WITH NO `end` IN ITS STORY. Every later paragraph of the story is then
        # read as that field's generated text and frozen. It is a damaged file, so it is said
        # rather than guessed around.
        if stack:
            print(f"   ! a Word field that begins in paragraph {stack[0]['p']} "
                  f"({stack[0]['instr'].strip()[:40] or 'no instruction'}) never ends in "
                  f"{part}: every later paragraph there is treated as that field's "
                  f"generated text, and its edits reach the author as comments.")

    for idx, (name, p) in enumerate(paras):
        if name != part:
            unterminated()
            part, stack = name, []
        # EVERY OPEN FIELD, NOT ONLY THOSE IN THEIR RESULT: an inner field still in its
        # instruction when the paragraph ended must be counted, or its `end` takes the
        # counter to zero and the outer field's text reads as the author's.
        if stack:
            live = [f for f in stack if f["phase"] == "result"] or stack
            out[idx] = (len(stack), live[0]["instr"].strip())
        for el in p.iter(q("fldChar"), q("instrText")):
            # A DELETED FIELD CHARACTER is not in the text Word shows once revisions are
            # accepted, and `para_text` already skips `w:del`/`w:moveFrom`.
            if any(a.tag in (q("del"), q("moveFrom")) for a in el.iterancestors()):
                continue
            if el.tag == q("instrText"):
                if stack and stack[-1]["phase"] == "instr":
                    stack[-1]["instr"] += el.text or ""
                continue
            kind = el.get(q("fldCharType"))
            if kind == "begin":
                stack.append({"instr": "", "phase": "instr", "p": idx})
            elif kind == "separate" and stack:
                stack[-1]["phase"] = "result"
                if idx not in out:
                    first = next(f for f in stack if f["phase"] == "result")
                    out[idx] = (0, first["instr"].strip())
            elif kind == "end" and stack:
                stack.pop()
    unterminated()
    return out


def outline_level(p, styles):
    r"""The outline level Word gives paragraph `p` (0-8), or None when it is body text.

    A `TOC \o` field collects OUTLINE paragraphs, and a `_Toc` bookmark is only a
    navigation target: it can sit on a Normal paragraph that reads the same as an entry.
    Direct formatting wins over the style; the style's `basedOn` chain is walked
    (bounded) because a heading style may get its level from a parent.
    """
    ppr = p.find(q("pPr"))
    if ppr is not None:
        lvl = ppr.find(q("outlineLvl"))
        if lvl is not None:
            v = int(lvl.get(q("val")) or 9)
            return v if v < 9 else None
        sid = ppr.find(q("pStyle"))
        sid = sid.get(q("val")) if sid is not None else None
    else:
        sid = None
    for _hop in range(10):
        st = (styles or {}).get(sid)
        if st is None:
            return None
        lvl = st.find(f"{q('pPr')}/{q('outlineLvl')}")
        if lvl is not None:
            v = int(lvl.get(q("val")) or 9)
            return v if v < 9 else None
        base = st.find(q("basedOn"))
        sid = base.get(q("val")) if base is not None else None
    return None


def toc_moves(paras, by_para, carry, styles=None):
    """Move a change aimed at a TABLE-OF-CONTENTS entry to the heading the entry comes from.

    A TOC entry is a `w:hyperlink` to a `_Toc` bookmark, holding the heading's text, a tab
    and a page number, inside the `TOC` field. Word rebuilds every entry from its heading
    when the table is updated, so a revision on the entry would be DISCARDED. The heading
    is where the text lives.

    SO THE ADDRESS IS THE HEADING, and it is read, never guessed. An edit moves only when:

      * its paragraph is inside a field whose instruction is `TOC`;
      * the characters it changes lie inside one `w:hyperlink` whose `w:anchor` names a
        bookmark, and inside that link's TITLE (the text before its first tab);
      * that bookmark starts in exactly ONE paragraph of the same story;
      * that paragraph's text IS the title, character for character.

    Where the heading ALREADY receives the identical change (same `find`, `replace` and
    `format` at that offset), the entry's edit stays and is marked `follows`: it reaches
    the author as a comment instead of as a second, colliding revision. Every other case
    keeps the entry and is marked with `_toc`, so the sentence says TABLE OF CONTENTS.

    `all: true` edits carry no offset: they already reach every paragraph holding their
    anchor, so they are only marked, `follows` exactly when every entry the anchor occurs
    in maps to its heading.

    Returns the number of edits moved. Mutates `by_para` and the edit copies in it.
    """
    # Case-insensitive: Word reads `toc \o` as the same field.
    toc = {i for i, (_d, ins) in carry.items() if ins.upper().split()[:1] == ["TOC"]}
    if not toc & set(by_para):
        return 0
    marks = {}
    for i, (name, p) in enumerate(paras):
        for b in p.iter(q("bookmarkStart")):
            marks.setdefault((name, b.get(q("name"))), []).append(i)

    def entries(p):
        """`(title start, title end, heading index or None)` per `_Toc`-style link."""
        out, off = [], 0
        for child in p:
            text = para_text_of(child)
            if child.tag == q("hyperlink") and child.get(q("anchor")):
                title = text.split("\t", 1)[0]
                out.append((off, off + len(title), child.get(q("anchor")), title))
            off += len(text)
        return out

    moved = 0
    for idx in sorted(toc & set(by_para)):
        name, p = paras[idx]
        links = []
        for s, t_end, anchor, title in entries(p):
            home = marks.get((name, anchor), [])
            h = (home[0] if len(home) == 1
                 and para_text(paras[home[0]][1]) == title
                 and outline_level(paras[home[0]][1], styles) is not None else None)
            links.append((s, t_end, h))
        stay = []
        for e, cid in by_para[idx]:
            if e.get("all"):
                # `on` NAMES THE INSTANCES THAT MUST CARRY THE CHANGE, and `main` checks them after
                # the apply pass: an `all` copy reaching the heading can still be refused there.
                hit = [h for s, t_end, h in links
                       if e["find"] in para_text(p)[s:t_end]]
                ok = bool(hit) and all(h is not None for h in hit)
                e["_toc"] = {"follows": ok,
                             "on": [f"{e['id']}@p{h}" for h in hit] if ok else []}
                stay.append((e, cid))
                continue
            at = e.get("_at")
            span = next(((s, h) for s, t_end, h in links
                         if at is not None and s <= at and at + len(e["find"]) <= t_end),
                        None)
            if span is None or span[1] is None:
                e["_toc"] = {"follows": False}
                stay.append((e, cid))
                continue
            s, h = span
            at_h = at - s
            heading = para_text(paras[h][1])

            def same(o):
                if (o["find"] != e["find"] or o.get("replace") != e.get("replace")
                        or o.get("format") != e.get("format")):
                    return False
                # AN `all` COPY HAS NO `_at`: it covers every occurrence in the heading, so it
                # carries this one when the heading holds the anchor here.
                if o.get("all"):
                    return heading[at_h:at_h + len(e["find"])] == e["find"]
                return o.get("_at") == at_h

            twin = next((o for o, _c in by_para.get(h, ()) if same(o)), None)
            if twin is not None:
                e["_toc"] = {"follows": True, "on": [_key(twin)]}
                stay.append((e, cid))
                continue
            e["_at"] = at_h
            e["_toc_from"] = idx
            by_para.setdefault(h, []).append((e, cid))
            moved += 1
        if stay:
            by_para[idx] = stay
        else:
            del by_para[idx]
    return moved


def para_text_of(el):
    """The text one child of a paragraph contributes — `para_text`'s rule, for one child.

    `toc_moves` needs an offset per `w:hyperlink`, and wrapping the child in a scratch
    paragraph keeps the rule in ONE place (`para_text`) rather than copying it here.
    """
    if el.tag == q("pPr"):
        return ""
    shell = etree.Element(q("p"))
    shell.append(copy.deepcopy(el))
    return para_text(shell)


def file_digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for piece in iter(lambda: f.read(1 << 20), b""):
            h.update(piece)
    return h.hexdigest()


def output_problem(src, out, overwrite=False):
    """Why `out` may not be written, or None.

    A review copy is a file people open, accept changes in and comment on. Writing over it
    would lose that work without a word, so an existing file is replaced only when its
    content is still what the delivery record beside it says this tool wrote.
    """
    same = os.path.abspath(src) == os.path.abspath(out)
    try:
        same = same or os.path.samefile(src, out)            # a link to the source, too
    except OSError:
        pass
    if same:
        return "output must differ from source (never modify the original)."
    if overwrite or not os.path.exists(out):
        return None
    try:
        with open(out + ".delivery.json", encoding="utf-8") as fh:
            rec = json.load(fh)
        ours = {rec.get("sha256"), rec.get("finished_sha256")} - {None}
    except (OSError, ValueError, AttributeError):
        ours = set()
    if os.path.isfile(out) and file_digest(out) in ours:
        return None
    return (f"{out} exists and is not the file this tool last wrote there, so somebody may have "
            f"worked in it. Nothing was changed. Choose another output name, or add --overwrite.")


def main(src, edits_path, out, source_root=None, summary=False, bridge=None, overwrite=False):
    global STAMP
    STAMP = docxtext.revision_stamp()
    bad_out = output_problem(src, out, overwrite)
    if bad_out:
        sys.exit(f"REFUSED: {bad_out}")
    edits = yaml.safe_load(open(edits_path, encoding="utf-8")) or []
    if not isinstance(edits, list) or not all(isinstance(e, dict) for e in edits):
        sys.exit(f"REFUSED: {edits_path} must be a list of edits, each with its own fields.")
    for _e in edits:
        if _e.get("id") is not None:
            _e["id"] = str(_e["id"])                         # `id: 12` is a number to YAML
    # `withheld` IS THIS FUNCTION'S OWN STATE AND NEVER AN INPUT. It decides that a change
    # is NOT MADE, so a `withheld` key arriving in the yaml could silently suppress a sound
    # change. It is stripped here, the only place it can enter.
    for _e in edits:
        if isinstance(_e, dict):
            _e.pop("withheld", None)
    # THE PROVENANCE GATE, BEFORE ANYTHING IS WRITTEN. This is the only tool in the chain
    # that puts a number into an author's manuscript, so it is where "a value this tool
    # cannot source is a value it may not write" has to be enforced — and it has to refuse
    # before the output file exists, or a refused run still leaves a review copy behind.
    #
    # THE ROOT DEFAULTS TO THE EDITS FILE'S OWN DIRECTORY rather than being optional,
    # because an optional verification is one that never runs. A caller whose sources live
    # elsewhere says so with --source-root; nobody gets the quote check switched off.
    root = source_root or os.path.dirname(os.path.abspath(edits_path))
    # THE DOCUMENT IS ONE OF THE SOURCES A CORRECTION MAY CITE, and redline is the one
    # tool that has it (a typo fix takes its value from the manuscript's own dominant
    # spelling; a proxied DOI's real address is inside the proxied URL). READ ONCE.
    try:
        src_paras = docxtext.Doc(src).paras
    except docxtext.DocxRefused as exc:
        sys.exit(f"REFUSED: {exc}")
    refusals = (provenance.problems(edits)
                + provenance.unquoted(edits, root, paras=src_paras))
    # ONE ROW MAY NOT COST THE DOCUMENT. A correction the provenance gate refuses becomes
    # a comment carrying the reason it failed, and the other corrections still ship. The
    # unsourceable VALUE never reaches the manuscript. The run exits 2 (INCOMPLETE: the
    # file is sound and a finding did not reach it); exit 0 would let a mislabelled batch
    # ship as comments silently.
    withheld = {}
    if refusals:
        # ATTRIBUTED BY ASKING PER EDIT, NOT BY PARSING THE SENTENCE. Splitting the refusal on
        # `": "` to recover the id breaks on ids that contain a colon: the wrong row is withheld
        # and the unsourceable value is written. `problems` and `unquoted` have no cross-edit
        # state, so asking each edit on its own returns exactly its own refusals.
        orphans = []
        for e in edits:
            mine = [str(x) for x in
                    (provenance.problems([e])
                     + provenance.unquoted([e], root, paras=src_paras))]
            if not mine:
                continue
            eid = e.get("id")
            if eid:
                withheld.setdefault(eid, []).extend(mine)
            else:
                orphans += mine
        # AND THE TOTAL MUST RECONCILE. If asking per edit yields fewer refusals than asking
        # once, some refusal has no owner and would be silently dropped — the one outcome
        # worse than refusing the document. Fail closed on the difference rather than trust
        # that the two call shapes agree.
        n_owned = sum(len(v) for v in withheld.values()) + len(orphans)
        if n_owned != len(refusals):
            orphans.append(f"attribution lost {len(refusals) - n_owned} refusal(s): asking "
                           f"per edit yielded {n_owned} of {len(refusals)}. Refusing rather "
                           f"than shipping a document with an unaccounted refusal.")
        # A CHOICE GROUP GOES TOGETHER OR NOT AT ALL: a group that loses a member stops being
        # a choice, and its comment would name a sibling change that does not exist.
        hurt = {e.get("choice") for e in edits
                if e.get("id") in withheld and e.get("choice")}
        for e in edits:
            if e.get("choice") in hurt and e.get("id") not in withheld:
                withheld[e["id"]] = [f"{e['id']}: another option in choice group "
                                     f"{e['choice']!r} could not show where its value came "
                                     f"from, and a choice ships whole or not at all."]
        # A BLOCK EDIT IS WITHHELD LIKE ANY OTHER: `apply_block_edit` anchors its comment and
        # performs nothing.
        # WHAT STILL FAILS CLOSED: a refusal that belongs to no edit. `withheld` drives every
        # downgrade, so a refusal with no owner would be printed and then ignored.
        if orphans:
            print(f"REFUSED: {len(refusals)} correction(s) cannot show where their value "
                  f"came from, and {len(orphans)} of them belong to no edit this run can "
                  f"withhold in isolation. Refusing the document rather than shipping one "
                  f"whose refusals were printed and not acted on.")
            for r in orphans:
                print(f"   ! (unattributable) {r}")
            for r in refusals:
                print(f"   ! {r}")
            return 1
        for e in edits:
            if e.get("id") in withheld:
                e["withheld"] = withheld[e["id"]]
                # Withheld for not being text; the comment still has to be able to show it.
                for k in provenance.TEXT_FIELDS:
                    if e.get(k) is not None and not isinstance(e[k], str):
                        e[k] = str(e[k])
        print(f"WITHHELD: {len(withheld)} correction(s) cannot show where their value came "
              f"from and ship as attributed COMMENTS instead. The other "
              f"{len(edits) - len(withheld)} edit(s) are unaffected; a correction ships "
              f"only if it can quote its source, and a finding whose right answer is not "
              f"determinate stays a comment.")
        # EVERY REASON, NOT THE FIRST: one edit can fail more than one way. These `   - ` lines
        # are read as the shortfall reported to the author.
        for _i, why in sorted(withheld.items()):
            for w in why:
                print(f"   - {w}")
    n_corr = sum(1 for e in edits if e.get("replace") is not None)
    print(f"provenance: {n_corr} correction(s); apart from the withheld ones, every quote stands "
          f"verbatim in the file it cites (root: {root}), and every number and every reversed "
          f"direction is in the quote or explained in the derivation. NOT checked by code: "
          f"whether the quoted line is the right one, and any other changed word, name or unit.")
    # AN EMITTER THAT FORGOT AN `id` COSTS ITS OWN ROW, NOT THE DOCUMENT: the comprehension
    # below reads `e["id"]` unconditionally.
    #
    # AFTER THE ORPHAN RECONCILIATION ABOVE, DELIBERATELY: that branch fails closed for a
    # provenance refusal belonging to no edit, and giving every row an id first would make it
    # unreachable. The synthetic id is VISIBLE (printed, and in the comment head), so the
    # emitter defect is named. `edits` still holds every row here, block edits included.
    anon = [e for e in edits if not e.get("id")]
    if anon:
        print(f"EMITTER DEFECT: {len(anon)} finding(s) carry no `id`. An id keys the "
              f"comment, the applied/failed report and the self-check arithmetic, so each "
              f"is given a synthetic one and ships; the emitter that wrote them is what "
              f"needs fixing.")
        for _n, _e in enumerate(anon, start=1):
            _e["id"] = f"UNIDENTIFIED-{_n}"
            print(f"   ! {_e['id']}: {str(_e.get('what', ''))[:70]}")
    # Ids must be unique: they key the comment text, the applied/failed report, and the
    # self-check's expected-count arithmetic. A duplicate silently makes one edit's entry
    # resolve to the other's definition -- here a comment-only finding was counted as a
    # replacement, so 23 correct tracked changes were reported as "!= expected 24".
    dupes = sorted({e["id"] for e in edits if [x["id"] for x in edits].count(e["id"]) > 1})
    if dupes:
        sys.exit(f"REFUSED: duplicate edit id(s) in {edits_path}: {', '.join(dupes)}")
    zin = docxtext.open_docx(src)
    # EVERY STORY, NOT JUST THE BODY. A finding in a footnote, an endnote or a header
    # could previously never be delivered: this file parsed, enumerated and wrote back
    # word/document.xml alone. Order comes from docxtext, so document.xml is searched
    # first and `occurrence: N` keeps meaning exactly what it meant before.
    part_names = docxtext.part_names(zin)
    roots = {name: docxtext.read_part(zin, name) for name in part_names}
    # EVERY STORY'S RELATIONSHIPS, keyed BOTH ways: by the `.rels` part (for the writer)
    # and by the story it belongs to (for the emitter). A hyperlink's ADDRESS is here and
    # nowhere else, so a URL repair that cannot reach this dict can only move the text —
    # and a copy whose link text and link target disagree is worse than the URL it fixed.
    # A part with no `.rels` gets None, and `_hyperlink_swap` refuses on None.
    rels_roots, link_parts = {}, {}
    _in_zip = set(zin.namelist())
    for name in part_names:
        d, b = posixpath.split(name)
        rn = posixpath.join(d, "_rels", b + ".rels")
        if rn in _in_zip:
            rels_roots[rn] = docxtext.read_part(zin, rn)
            link_parts[name] = LinkPart(rels_roots[rn])
    # THE SAME PARAGRAPH ENUMERATION EVERY EMITTER USES. Raw `.//w:p` counts the legacy
    # `mc:Fallback` copy of text boxes and separator footnotes, which docxtext drops, so
    # `occurrence: N` would address different paragraphs in the tool that raises an edit
    # and the tool that applies it.
    paras = [(name, p) for name in part_names
             for p in docxtext.paragraph_elements(roots[name])]

    existing_comments = None
    if "word/comments.xml" in zin.namelist():
        existing_comments = docxtext.read_part(zin, "word/comments.xml")
    comment_roots = list(roots.values()) + ([existing_comments]
                                            if existing_comments is not None else [])
    # Start both id spaces above anything the document already uses.
    counter = iter(range(_max_id(roots.values(), ("ins", "del")) + 1000, 10 ** 7))
    first_cid = _max_id(comment_roots, ("comment", "commentReference")) + 1

    # Resolve each edit to its target paragraph FIRST, then apply per-paragraph in
    # one pass, so several edits in the same paragraph cannot clobber one another.
    by_para, failed, comment_specs = {}, [], []
    # THE `w:id` OF EVERY DELETION THE EMITTER WROTE FOR A DECLARED `choice` GROUP, which
    # `non_minimal` exempts.
    choice_dels = set()
    #: : `(edit key, old address, new address, unchanged characters struck)` for every
    #: : hyperlink replaced as a whole node, for the `WHOLE LINK REPLACED` banner and the run
    #: : report. The emitter's own record: see `non_minimal`'s docstring.
    swapped_links = []

    def new_cid(e):
        """Claim the next comment id FOR AN INSTANCE THAT WAS ACTUALLY ANCHORED."""
        comment_specs.append(e)
        return first_cid + len(comment_specs) - 1

    # BLOCK EDITS ARE HELD BACK AND APPLIED LAST; see `apply_block_edit`.
    # KEPT WHOLE FOR THE CHOICE GROUPS: a group may pair a block edit with a text edit.
    # `is not None`, NOT TRUTHINESS: ABSENT is `None` and PRESENT-BUT-EMPTY is `{}`;
    # under truthiness `block: {}` would sort into the TEXT edits and raise `KeyError`.
    all_edits = list(edits)
    block_edits = [e for e in edits if e.get("block") is not None]
    edits = [e for e in edits if e.get("block") is None]

    # ONE VIEW OF THE DOCUMENT FOR EVERY BLOCK EDIT, taken HERE, before the
    # per-paragraph pass has changed a character, because a block anchor quotes the
    # AUTHOR'S TEXT. Taken afterwards, the snapshot reads as the accept-all document and
    # an anchor that a paragraph edit touched is reported "not found". The READ moves;
    # block edits still APPLY last.
    block_view = [para_text(p) for _name, p in paras]

    for e in edits:
        cid = None
        if _blank_str(e.get("find")):
            failed.append((e["id"], "names no text to `find`, so nothing locates it"))
            _unplaced(e, paras, new_cid, "it names no text to find in the document")
            continue
        if e.get("all"):
            # Uniform edit: every paragraph that contains the anchor, every occurrence
            # within it, each with its own comment.
            #
            # SCOPE. Reading more parts silently widened what `all` means: an edit meant
            # for the body would also rewrite an identical string in a running header.
            # It stays body-scoped unless the edit opts in with `scope: all-parts`.
            scope = e.get("scope", "document")
            targets = [i for i, (name, p) in enumerate(paras)
                       if (scope == "all-parts" or name == "word/document.xml")
                       and docxtext.whole_matches(para_text(p), e["find"])]
            # `Table 3` STANDS INSIDE `Table 30`, and an edit of every `Table 3` must not
            # write `Table 20`. Said aloud, because the author asked for "all".
            inside = sum(len(docxtext.matches(para_text(p), e["find"]))
                         - len(docxtext.whole_matches(para_text(p), e["find"]))
                         for name, p in paras
                         if scope == "all-parts" or name == "word/document.xml")
            if inside:
                print(f"{e['id']}: {inside} place(s) left alone, where {e['find']!r} is only "
                      f"part of a longer number")
            if not targets:
                failed.append((e["id"], "anchor not found"))
            # ONE DICT PER TARGET PARAGRAPH, so per-occurrence facts (`_no_revision`) can be
            # recorded; `_uid` names the occurrence for the emitter's own accounting.
            for idx in targets:
                e_i = dict(e)
                e_i["_uid"] = f"{e['id']}@p{idx}"
                by_para.setdefault(idx, []).append((e_i, new_cid(e_i)))
            continue
        # `occurrence` COUNTS MATCHES, NOT PARAGRAPHS: a statistic printed twice in ONE
        # paragraph must stay two addressable instances. The same from-one rule as the
        # block pass applies (`want=0` would index an empty list).
        bad_occ = occurrence_problem(e, "occurrence")
        if bad_occ:
            failed.append((e["id"], bad_occ.replace("`block.", "`")))
            continue
        want, seen, target, at = e.get("occurrence", 1), 0, None, None
        for idx, (name, p) in enumerate(paras):
            hits = docxtext.matches(para_text(p), e["find"])
            if seen + len(hits) >= want:
                target, at = idx, hits[want - seen - 1]
                break
            seen += len(hits)
        if target is None:
            failed.append((e["id"], f"anchor not found"
                                    + (f" at occurrence {want} (the document has {seen})"
                                       if want > 1 else "")))
        elif (e.get("replace") is not None and not e.get("withheld")
              and docxtext.cuts_number(para_text(paras[target][1]), at, at + len(e["find"]))):
            # THE SAME TRAP FOR ONE PLACE: without this, `Table 3` -> `Table 2` whose first
            # match is `Table 30` writes `Table 20`.
            why = (f"the match of {e['find']!r} is only part of a longer number "
                   f"({para_text(paras[target][1])[max(0, at - 10):at + len(e['find']) + 10]!r}). "
                   f"Quote the whole number, or set `occurrence` to the place that is meant")
            failed.append((e["id"], why))
            _unplaced(e, paras, new_cid, why)
        else:
            # The offset travels on a COPY: `edits` is re-read later for the self-check
            # arithmetic, and adding a private key to the caller's dict would put it in
            # the emitted comment's provenance for no reason.
            e = dict(e)
            e["_at"] = at
            by_para.setdefault(target, []).append((e, new_cid(e)))

    # FIELDS THAT RUN ACROSS PARAGRAPHS, and the table-of-contents entries inside one.
    # Read once, from the author's text, before any paragraph is rewritten. See
    # `field_carry` and `toc_moves`.
    carry = field_carry(paras)
    styles = {}
    if "word/styles.xml" in zin.namelist():
        for st in docxtext.read_part(zin, "word/styles.xml").iter(q("style")):
            styles[st.get(q("styleId"))] = st
    toc_moved = toc_moves(paras, by_para, carry, styles)

    applied, touched, layered_ids, alt_ids = [], set(), [], []
    #: : Every collision the fixed ranking settled, as (loser, winner). Named at the head of
    #: : the review copy; see the note at the line that fills it.
    settled_pairs = []
    emitted = {}                      # {edit id: [w:ins written, w:del written]}
    alt_of = {}                       # {alternative key: key its group's w:del is charged to}
    for idx, group in by_para.items():
        name, p = paras[idx]
        got = apply_edits_to_paragraph(p, group, counter, failures=failed,
                                       layered=layered_ids, new_cid=new_cid,
                                       alternatives=alt_ids, emitted=emitted,
                                       choice_dels=choice_dels, settled=settled_pairs,
                                       links=link_parts.get(name),
                                       swapped=swapped_links,
                                       inherited=carry.get(idx, (0, ""))[0],
                                       alt_of=alt_of, styles=styles)
        applied.extend(got)
        if got:
            touched.add(name)
        for e, _ in group:
            if e["id"] not in got and not any(f[0] == e["id"] for f in failed):
                failed.append((e["id"], "overlapping anchor"))

    # ---------------------------------------------------------------- the block pass
    block_ins = block_del = 0
    block_emitted = {}     # {block edit id: [w:ins, w:del, 0]} — the delivery record only
    # `block_view` was taken BEFORE the per-paragraph pass — see the note beside it, and
    # `apply_block_edit`'s docstring for why one fixed view per batch is load-bearing.
    for e in block_edits:
        n_i, n_d, why = apply_block_edit(e, paras, roots, counter, new_cid, block_view)
        if why:
            # NEVER SILENTLY. A consolidation that could not find its table is a merged
            # table the author never sees, and this is the one line that says so.
            failed.append((e["id"], f"block: {why}"))
            # AND NEVER ONLY ON THE CONSOLE: several early returns inside `apply_block_edit`
            # fire before `_withheld_block`, so the comment is anchored here, at the one
            # caller, which a new early return cannot bypass.
            _unplaced(e, paras, new_cid, why)
            # RECORDED AS ZERO, NOT LEFT OUT: absence in this map means "no record covers it"
            # to a delivery check, which then credits the finding.
            block_emitted[e["id"]] = [0, 0, 0]
            continue
        block_ins += n_i
        block_del += n_d
        applied.append(e["id"])
        touched.add(_part_of(e, paras, block_view))
        # THE BLOCK PASS REPORTS WHAT IT WROTE, so the delivery record has an entry for
        # block edits. It is deliberately NOT in `emitted`: `want_ins`/`want_del` already
        # add `block_ins`/`block_del` separately, and both would double the expectation.
        block_emitted[e["id"]] = [n_i, n_d, 0]

    # ------------------------------------------- THE DOWNGRADE REACHES THE AUTHOR
    # An edit can be ANCHORED, get its comment stating `CHANGE: "x" -> "y"`, and make no
    # revision at all (another layer changes those characters, or the span must not be cut).
    # The comment has to say so.
    #
    # THE TEST IS ON WHAT THE EMITTER WROTE, NOT ON THE DOWNGRADE FLAG. `emitted` is the
    # per-INSTANCE record of revisions actually produced; the route only supplies the words.
    # PER INSTANCE, NOT PER ID: an `all: true` edit reaches many places under one id, and one
    # occurrence landing must not clear the banner for the others. `_key` is the instance;
    # `id` is still the finding.
    routes = dict(layered_ids)
    # A CONTENTS ENTRY MAY SAY ITS HEADING CARRIES THE CHANGE ONLY IF THE HEADING DOES:
    # `toc_moves` only saw that an identical edit was QUEUED; whether it was WRITTEN is
    # known here, from `emitted`.
    for _spec in comment_specs:
        _toc = _spec.get("_toc") if isinstance(_spec, dict) else None
        if not _toc:
            continue
        # IN A CONTENTS ENTRY THE TABLE OF CONTENTS IS THE REASON, whatever else collided
        # there, since no revision could exist on the entry.
        if routes.get(_key(_spec), "").startswith("overlap"):
            routes[_key(_spec)] = "toc-follows" if _toc.get("follows") else "toc"
        if not _toc.get("follows"):
            continue
        if not all(any(emitted.get(k) or ()) for k in _toc.get("on") or ()) \
                or not _toc.get("on"):
            _toc["follows"] = False
            if routes.get(_key(_spec)) == "toc-follows":
                routes[_key(_spec)] = "toc"
    # A CHOICE ALTERNATIVE SHARES THE GROUP'S `w:del`, AND THAT DELETION IS ITS
    # PROPOSAL. `strike` charges it to the primary member, so an alternative with an
    # empty insert has an all-zero triple although the group worked.
    alt_uids = set(alt_ids)
    # BUT ONLY WHEN THE GROUP WROTE SOMETHING. A group anchored inside a hyperlink
    # writes nothing, and its alternatives must carry the banner. "Wrote something" is
    # any slot of any member: a pure deletion writes no `w:ins`, pure insertions no
    # `w:del`.
    _members = collections.defaultdict(set)
    for _alt, _lead in alt_of.items():
        _members[_lead].update((_lead, _alt))
    unwritten_groups = {_lead: ms for _lead, ms in _members.items()
                        if not any(any(emitted.get(m) or ()) for m in ms)}
    unwritten_alts = {a for a, _lead in alt_of.items() if _lead in unwritten_groups}
    # THE BANNER FOR A CHANGE THAT WAS MADE, set before the `no_revision` loop because it
    # is the opposite case and must not be confused with one: a swapped link HAS a
    # revision, so it never enters `no_revision` at all.
    _swapped = {k: (old, new) for k, old, new, _n in swapped_links}
    for e in list(edits) + [x for x in comment_specs
                            if isinstance(x, dict) and "id" in x]:
        if _key(e) in _swapped:
            e["_link_swapped"] = _swapped[_key(e)]
    no_revision = {}

    def _why_not(key):
        # AN ALTERNATIVE HAS NO ROUTE OF ITS OWN (it joined a span another member took),
        # so the sentence is its group's.
        route = routes.get(key)
        if route is None and key in alt_of:
            route = routes.get(alt_of[key])
        return NO_REVISION_SAYS.get(route, NO_REVISION_SAYS[None])

    # EVERY INSTANCE IS DECIDED HERE, FROM `comment_specs`, one entry per comment the
    # author receives. (The original edit of an `all: true` group has the bare id, which
    # no instance is counted under.)
    # ALL THREE SLOTS: `w:ins`, `w:del` AND `w:rPrChange`; a restyle writes neither an
    # insertion nor a deletion.
    for spec in comment_specs:
        if not isinstance(spec, dict) or "id" not in spec:
            continue
        key = _key(spec)
        if (key in alt_uids and key not in unwritten_alts) or spec.get("withheld"):
            continue
        if spec.get("replace") is None and not spec.get("format"):
            continue
        if any(emitted.get(key) or ()):
            continue
        no_revision.setdefault(key, _why_not(key))
        spec["_no_revision"] = no_revision[key]

    # THE HEAD SUMMARY COUNTS FINDINGS, SO IT NEEDS IDS, NOT INSTANCES, and an id
    # belongs in it only when EVERY instance of it went without a revision.
    _live_ids = {str(k).split("@")[0] for k, v in emitted.items() if any(v)}
    sunk_ids = {str(k).split("@")[0] for k in no_revision} - _live_ids
    # AND EVERY `CHOOSE ONE` BLOCK IS TOLD WHICH OF ITS OPTIONS ARE NOT IN THE DOCUMENT.
    # DECIDED AT THIS OCCURRENCE, NOT PER FINDING: an `all: true` group may land in one
    # paragraph and be refused in another. Members sharing this span (`_members`, by
    # instance key) are judged by what was written HERE; for a member anchored elsewhere
    # the finding-level `sunk_ids` is the only honest answer.
    for spec in comment_specs:
        if isinstance(spec, dict) and spec.get("choice"):
            key = _key(spec)
            here = _members.get(alt_of.get(key, key)) or {key}
            here_ids = {str(m).split("@")[0] for m in here}
            spec["_choice_sunk"] = sorted(
                x["id"] for x in all_edits
                if isinstance(x, dict) and x.get("choice") == spec["choice"]
                and (any(m in no_revision for m in here
                         if str(m).split("@")[0] == x.get("id"))
                     if x.get("id") in here_ids else x.get("id") in sunk_ids))

    # THE SUMMARY GOES LAST, WHEN `applied` AND `failed` ARE FINAL. It is anchored on the
    # FIRST paragraph of `word/document.xml`, and claims a comment id through `new_cid`
    # like every other comment, so the package check counts it.
    if summary:
        body_paras = [p for name, p in paras if name == "word/document.xml"]
        if not body_paras:
            print("SUMMARY NOT WRITTEN: word/document.xml holds no paragraph to anchor "
                  "it on. The review copy is otherwise unaffected.")
        else:
            spec = {"id": "SUMMARY-01", "layer": SUMMARY_LAYER, "tier": 3,
                    "summary_lines": summary_lines(
                        all_edits, applied, failed, withheld=list(withheld),
                        docname=os.path.basename(src),
                        bridge=bridge_rows(bridge, src),
                        # ASKED OF THE EDIT LIST, NOT READ BACK OUT OF `withheld`'s
                        # sentences. The reasons in `withheld` are prose written for the
                        # author; recognising a house-rule refusal by matching words in
                        # them would put transport state into English, which this file has
                        # already paid for once.
                        collisions=provenance.house_rule_collisions(all_edits),
                        # The other head-summary duty, recorded rather than inferred:
                        # `apply_edits_to_paragraph` is the only place that knows WHICH edit took the span.
                        span_settled=settled_pairs,
                        merged=provenance.merged_wordings(all_edits),
                        chosen=provenance.chosen_readings(all_edits),
                        composed=provenance.composed_values(all_edits),
                        no_revision=sunk_ids,
                        sunk_instances=collections.Counter(
                            str(k).split("@")[0] for k in no_revision))}
            _comment_over(body_paras[0], body_paras[0], new_cid(spec))

    # Write the new package: replace document.xml, add comments part + wiring.
    #
    # A LOCKED OUTPUT IS A REFUSAL WITH A NAME, NOT A TRACEBACK (the review copy may be
    # open in Word). Choosing a versioned name is the CALLER's decision.
    try:
        shutil.copyfile(src, out)
    except PermissionError:
        sys.exit(f"REFUSED: {out} cannot be written — it is open in another program "
                 f"(Word holds a review copy open exclusively). Nothing was changed. "
                 f"Close it, or re-run with a version number on the end of the "
                 f"output name and work on that.")
    names = set(zin.namelist())
    with zipfile.ZipFile(src) as z0, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for item in z0.infolist():
            data = z0.read(item.filename)
            if item.filename in roots:
                data = etree.tostring(roots[item.filename], xml_declaration=True,
                                      encoding="UTF-8", standalone=True)
            elif item.filename == "word/comments.xml":
                continue                    # rewritten below, with its originals kept
            elif item.filename == "[Content_Types].xml":
                r = docxtext.parse_xml(data, item.filename)
                if not any(o.get("PartName") == "/word/comments.xml" for o in r):
                    ov = etree.SubElement(r, f"{{{CT}}}Override")
                    ov.set("PartName", "/word/comments.xml")
                    ov.set("ContentType", COMMENTS_CT)
                data = etree.tostring(r, xml_declaration=True, encoding="UTF-8", standalone=True)
            elif item.filename == "word/_rels/document.xml.rels":
                # THE IN-MEMORY ROOT WHEN THERE IS ONE. Re-parsing the ORIGINAL bytes here
                # would silently discard every relationship a link swap minted — the
                # `r:id` would be in the document and in nothing else, which is the one
                # way this feature can produce the "unreadable content, recover?" dialog
                # that drops the run's revisions.
                r = rels_roots.get(item.filename)
                if r is None:
                    r = docxtext.parse_xml(data, item.filename)
                if not any(x.get("Target") == "comments.xml" for x in r):
                    # The element MUST be in the package-relationships namespace (the same
                    # one the .rels root declares). Creating it in REL_TYPE instead emits
                    # <ns0:Relationship xmlns:ns0="...officeDocument..."> which Word rejects
                    # as unreadable content and then "recovers".
                    rl = etree.SubElement(r, f"{{{PKG_REL}}}Relationship")
                    # Do not hardcode an id: it must not collide with an existing rIdN.
                    used = {x.get("Id") for x in r}
                    n = 1
                    while f"rId{n}" in used:
                        n += 1
                    rl.set("Id", f"rId{n}")
                    rl.set("Type", COMMENTS_RT)
                    rl.set("Target", "comments.xml")
                data = etree.tostring(r, xml_declaration=True, encoding="UTF-8", standalone=True)
            elif item.filename in rels_roots and rels_roots[item.filename] is not None:
                # A footnote's or a header's relationships. `word/_rels/document.xml.rels`
                # is handled above because it also gets the comments wiring; this is every
                # other story, and it is serialised only when a swap actually changed it,
                # so an untouched package is byte-for-byte what it was.
                if any(lp.dirty and lp.root is rels_roots[item.filename]
                       for lp in link_parts.values()):
                    data = etree.tostring(rels_roots[item.filename], xml_declaration=True,
                                          encoding="UTF-8", standalone=True)
            zo.writestr(item, data)
        n_kept = (len(existing_comments.findall(q("comment")))
                  if existing_comments is not None else 0)
        zo.writestr("word/comments.xml",
                    etree.tostring(build_comments(comment_specs, existing_comments,
                                                  first_cid, siblings=all_edits),
                                   xml_declaration=True, encoding="UTF-8",
                                   standalone=True))

    # SELF-CHECK: re-open what we just wrote and count the markup actually present,
    # ACROSS EVERY STORY. THE AUTHOR'S OWN REVISIONS ARE NOT THE TOOL'S: baseline against
    # the SOURCE and count only the difference.
    zc = zipfile.ZipFile(out)
    zs = zipfile.ZipFile(src)
    src_names = set(zs.namelist())
    n_ins = n_del = 0
    for name in part_names:
        rc = docxtext.read_part(zc, name)
        n_ins += len(rc.findall(f".//{q('ins')}"))
        n_del += len(rc.findall(f".//{q('del')}"))
        if name in src_names:
            rs = docxtext.read_part(zs, name)
            n_ins -= len(rs.findall(f".//{q('ins')}"))
            n_del -= len(rs.findall(f".//{q('del')}"))
    n_com = len(docxtext.read_part(zc, "word/comments.xml").findall(f".//{q('comment')}"))
    # `applied` holds ONE entry per applied INSTANCE, so an `all: true` edit contributes
    # many. Counting unique edit ids here would under-count and fire a false self-check
    # failure (36 real tracked changes reported as "!= expected 11").
    # BLOCK EDITS ARE IN THE MAP AND CONTRIBUTE NOTHING TO THE PER-EDIT ARITHMETIC. They
    # are counted by what they actually WROTE (`block_ins` / `block_del`), because one
    # block op makes as many revisions as the block has runs and rows — a per-edit `1`
    # would fail the self-check on every consolidation, and a self-check that fails on
    # correct output is one somebody eventually switches off.
    by_id = {e["id"]: e for e in edits + block_edits}

    # WHAT THE EMITTER SAYS IT WROTE, not what the edit list implies it should have: one
    # edit emits one revision per differing REGION, and a pure insertion emits a `w:ins`
    # and no `w:del`, so no expression over the edit list can predict the count. The file
    # is opened again and counted, so a revision lost between the emitter and the zip
    # still fails.
    want_ins = sum(v[0] for v in emitted.values()) + block_ins
    want_del = sum(v[1] for v in emitted.values()) + block_del

    # NOTE: distinct name from the self-check's `problems` below; reusing it silently
    # discards these results. THE PRESERVATION GATE: everything above counts what was
    # ADDED; this is the only check that asks what is MISSING. The node-swap cost is
    # printed because `non_minimal` cannot see that class.
    if swapped_links:
        _extra = sum(n for _k, _o, _n2, n in swapped_links)
        _total = sum(len(o) for _k, o, _n2, _n in swapped_links)
        print(f"whole link replaced: {len(swapped_links)} — a link's address belongs to "
              f"the node, so each strike takes the whole address: {_extra} of {_total} "
              f"struck characters did not change. Every one carries the WHOLE LINK "
              f"REPLACED banner on its comment.")

    losses = preservation.check(src, out)
    if losses:
        print("PRESERVATION FAILED — rejecting every change does not give the "
              "author's own document back:")
        for x in losses:
            print(f"   ! {x}")
    else:
        print("preservation: OK (nothing the author put in the document was removed)")

    pkg_problems = validate_package(out, expected_comments=len(comment_specs) + n_kept)
    if pkg_problems:
        print("PACKAGE VALIDATION FAILED - Word would report unreadable content:")
        for pr in pkg_problems:
            print(f"   - {pr}")
    else:
        print("package validation: OK (rels namespaces, ids, targets, overrides, XML)")

    print(f"parts written: {', '.join(sorted(touched)) or '(none)'}")
    if n_kept:
        print(f"pre-existing comments preserved: {n_kept}")
    # THE SENTENCE USED TO END *"The comment states the proposed change in full."* — true,
    # and it was the whole problem: it read as reassurance while nothing in the .docx told
    # the author the change was absent. It now reports the route split, and says that each
    # one carries its banner, which is a claim about the file rather than about the list.
    if layered_ids:
        _by_route = collections.Counter(r for _i, r in layered_ids)
        print(f"applied: {len(applied)}  failed: {len(failed)}"
              f"  (of which {len(layered_ids)} reached the author as an attributed "
              f"COMMENT rather than a tracked change: "
              + ", ".join(f"{n} {r}" for r, n in sorted(_by_route.items()))
              + f". {len(no_revision)} comment(s) in this copy carry a NOT APPLIED "
                f"banner naming the reason — counted per OCCURRENCE, so an "
                f"`all: true` edit contributes one per place it landed. The "
                f"difference from the number above is choice alternatives sharing "
                f"the group's deletion, and withheld corrections, which have "
                f"carry their own banner"
                # AND THE ONE CLASS THAT MOVES IT THE OTHER WAY: an alternative in a group
                # that wrote nothing is bannered but was never in `layered`. Named with
                # its count, because a sentence that explains a number by the classes it
                # no longer contains is the run-report version of the defect.
                + (f"; {len(unwritten_alts)} banner(s) sit on choice alternatives "
                   f"whose whole group wrote no revision, and those are not in the "
                   f"number above" if unwritten_alts else "")
                + ".)")
        # `findings that proposed no change of their own` is deliberately not in that
        # list: such a finding is in neither count, so it is no part of the difference.
    else:
        print(f"applied: {len(applied)}  failed: {len(failed)}")
    if failed:
        print("UNAPPLIED — every one stated with its reason, never silently dropped:")
        for fid, reason in failed:
            print(f"   - {fid}: {reason}")
    want_com = len(comment_specs) + n_kept
    print(f"verify: w:ins={n_ins} w:del={n_del} comments={n_com} (expected "
          f"{want_ins}/{want_del}/{want_com})")

    problems = []
    # Minimal tracked changes, measured on the file that was just written. Reported per
    # revision so the fix is one emitter, not a hunt.
    wide = []
    for name in part_names:
        known = (preservation.revisions(docxtext.read_part(zs, name))
                 if name in src_names else ())
        wide += non_minimal(docxtext.read_part(zc, name), choice_dels, known)
    if wide:
        print(f"NOT MINIMAL — {len(wide)} revision(s) strike text they do not change:")
        for struck, added, kept in wide[:8]:
            print(f"   ! struck {struck[:60]!r} to write {added[:60]!r}; "
                  f"{kept[:40]!r} is identical in both")
        if len(wide) > 8:
            print(f"   ... and {len(wide) - 8} more")
        problems.append(f"{len(wide)} revision(s) strike text they do not change (P6)")
    if n_ins != want_ins or n_del != want_del:
        problems.append(f"tracked-change count {n_ins}/{n_del} != expected "
                        f"{want_ins}/{want_del}")
    if n_com != want_com:
        # The document's OWN comments count too — they are content, and the arithmetic
        # that used to expect exactly len(edits) is what made destroying them look correct.
        problems.append(f"comment count {n_com} != {len(comment_specs)} anchored "
                        f"instance(s) + {n_kept} kept")
    if problems:
        print("SELF-CHECK FAILED — the written file does not match what was applied:")
        for p_ in problems:
            print(f"   ! {p_}")
    # WHAT EACH EDIT ACTUALLY PUT IN THE FILE, written down where another check can read it:
    # an upstream report only says that an edit was written, and the compositor may
    # downgrade it.
    #
    # AGGREGATED BACK TO THE FINDING'S ID: a finding whose edit landed in one paragraph and
    # was downgraded in another HAS reached the author, so the counters are summed across
    # instances and `no_revision` is recorded only when EVERY instance carries it.
    #
    # THIS FILE IS NOT THE ARTIFACT. It is what the emitter reports. What ties it to the
    # .docx is the SELF-CHECK above, so `self_check` is recorded here too. LIMITS: that
    # reconciliation is over totals, not per id, and does not cover `w:rPrChange`.
    def _row():
        return {"ins": 0, "del": 0, "fmt": 0, "instances": 0, "no_revision": None,
                "sunk_instances": 0, "proposes_change": False}

    per_id = {}
    # EVERY ANCHORED EDIT, INCLUDING THOSE THAT PROPOSE NOTHING (the author gets a comment
    # on purpose). `proposes_change` lets a consumer tell that apart from a downgrade.
    for spec in comment_specs:
        if not isinstance(spec, dict) or "id" not in spec:
            continue
        cur = per_id.setdefault(spec["id"], _row())
        if spec.get("replace") is not None or spec.get("format"):
            cur["proposes_change"] = True
        # WHAT IT WROTE, so that a later check can look for the words and not only for the id.
        if isinstance(spec.get("replace"), str) and not spec.get("withheld") and not spec.get("_no_revision") and not spec.get("choice"):
            if spec["replace"] not in cur.setdefault("wrote", []):
                cur["wrote"].append(spec["replace"])
    # BLOCK EDITS ARE SET FROM THE BLOCK LIST, NOT FROM `comment_specs`. Reading
    # `spec.get("block")` above covered them too — and subsumed this loop, which the
    # mutation harness reported as a dead line rather than letting it ship as decoration
    # (`a-decorated-guard-means-you-made-a-line-dead`). It is not merely a tidier split: a
    # block edit that claimed no comment id at all — `_unplaced` returns False on an empty
    # document — reaches `block_emitted` and NOT `comment_specs`, and would have been
    # recorded as proposing nothing, which is the "comment on purpose" verdict. The
    # largest change this tool makes, filed as a deliberate silence.
    for e in block_edits:
        if isinstance(e, dict) and e.get("id"):
            per_id.setdefault(e["id"], _row())["proposes_change"] = True
    for key, v in list(emitted.items()) + list(block_emitted.items()):
        eid = str(key).split("@")[0]
        cur = per_id.setdefault(eid, _row())
        cur["ins"] += v[0]
        cur["del"] += v[1]
        cur["fmt"] += v[2] if len(v) > 2 else 0
        cur["instances"] += 1
    for key, why in no_revision.items():
        eid = str(key).split("@")[0]
        cur = per_id.setdefault(eid, _row())
        cur["instances"] = max(cur["instances"], 1)
        cur["sunk_instances"] += 1
        cur["no_revision"] = why
    # WHICH EDIT CARRIES A FOLDED REPAIR, so a consumer can tell "no change was made" apart
    # from "the change is over there".
    for e in all_edits:
        if isinstance(e, dict) and e.get("id") and e.get("layered_with"):
            per_id.setdefault(e["id"], _row())["layered_with"] = [
                str(x) for x in e["layered_with"]]
    # AND WHICH IDS NO LONGER EXIST BECAUSE THIS EDIT SWALLOWED THEM (`absorbed`):
    # `layered_with` is for two edits that both reach the document.
    for e in all_edits:
        if isinstance(e, dict) and e.get("id") and e.get("absorbed"):
            per_id.setdefault(e["id"], _row())["absorbed"] = [
                str(x) for x in e["absorbed"]]
    for eid, cur in per_id.items():
        if cur["ins"] or cur["del"] or cur["fmt"]:
            # AT LEAST ONE INSTANCE LANDED; the per-occurrence banner covers the rest.
            cur["no_revision"] = None
    try:
        with open(out + ".delivery.json", "w", encoding="utf-8") as fh:
            json.dump({"out": os.path.basename(out),
                       # What this run wrote, so a later run can tell its own file from one
                       # somebody has worked in. See `output_problem`.
                       "sha256": file_digest(out),
                       # THE SELF-CHECK IS THE WHOLE OF IT, including `losses` (preservation) and
                       # `pkg_problems`, so a destroyed copy never records `ok`.
                       "self_check": "failed" if (problems or pkg_problems or losses)
                                     else "ok",
                       "self_check_covers": ["w:ins", "w:del", "comment count", "P6",
                                             "preservation", "package validation"],
                       # NAMED, because a consumer trusting this record deserves to know
                       # what the tie to the artifact does NOT reach.
                       "self_check_excludes": ["w:rPrChange totals",
                                               "per-edit attribution of any revision"],
                       "edits": {k: per_id[k] for k in sorted(per_id)},
                       "failed": [i for i, _why in failed]}, fh, indent=1)
    except OSError as exc:                                           # pragma: no cover
        # NEVER AT THE COST OF THE REVIEW COPY. This is a sidecar for a later gate; a
        # read-only directory or a locked file must not turn a sound delivery into a
        # failure, and it must not be silent about not having been written either.
        print(f"delivery record NOT written ({exc}) — a delivery check cannot "
              f"be run against this copy.")
    print(f"wrote: {out}")
    # TWO DIFFERENT FAILURES, TWO DIFFERENT EXIT CODES.
    #   1 = UNFIT. Something was lost, the package does not validate, or the file does not
    #       match what was applied. This is not a deliverable at any price.
    #   2 = INCOMPLETE. The file is sound and some finding did not reach it.
    if problems or pkg_problems or losses:
        return 1
    # A WITHHELD CORRECTION IS EXACTLY `2`: the document is sound and a finding did not
    # reach it in the form the tool proposed.
    return 2 if (failed or withheld) else 0


if __name__ == "__main__":
    # Positional (src, edits, out) is kept — every caller in the project uses it — with one
    # optional flag pulled out by hand rather than converting to argparse, which would
    # change how three existing drivers are invoked for no gain.
    _args, _root = list(sys.argv[1:]), None
    if "--source-root" in _args:
        _i = _args.index("--source-root")
        _root = _args[_i + 1]
        del _args[_i:_i + 2]
    _summary = "--summary" in _args
    if _summary:
        _args.remove("--summary")
    _bridge = None
    if "--bridge" in _args:
        _i = _args.index("--bridge")
        _bridge = _args[_i + 1]
        del _args[_i:_i + 2]
    _over = "--overwrite" in _args
    if _over:
        _args.remove("--overwrite")
    sys.exit(main(*_args, source_root=_root, summary=_summary, bridge=_bridge, overwrite=_over))
