"""Every part of a .docx that carries visible manuscript text — and a manifest saying so.

WHY THIS EXISTS
    All three Stage-2/3 tools read `word/document.xml` and nothing else. A statistic in a
    FOOTNOTE, an ENDNOTE, a HEADER, a FOOTER or a TEXT BOX was invisible to every check,
    and the run still printed "0 findings" and passed its gate. That is the exact failure
    this project exists to make impossible: not a wrong answer, an unasked question.
    A document's footnotes may be empty, so that nothing is lost and nobody notices, while
    a supplementary with thousands of paragraphs carries numbers that were never read.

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
import collections, datetime, os, re, zipfile
from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
MAIN = "word/document.xml"


# ------------------------------------------------------------------ opening a file safely
# A manuscript comes from somebody else, so it is untrusted input. The limits are far above
# a real manuscript: hundreds of MB of high-resolution figures are normal, while its XML
# parts are text and stay small. All sizes are UNCOMPRESSED, as the archive declares them;
# `zipfile` never reads more than the declared size of an entry.
MB = 1024 * 1024
MAX_ENTRIES = 20_000
MAX_XML = 256 * MB                 # one XML part
MAX_XML_TOTAL = 768 * MB
MAX_ENTRY = 2048 * MB              # one picture or embedded file
MAX_TOTAL = 8192 * MB
#: Word's repetitive markup compresses well (30:1 is ordinary), so the ratio is judged only
#: for XML parts big enough to hurt.
RATIO_FROM = 32 * MB
MAX_RATIO = 250


class DocxRefused(zipfile.BadZipFile, ValueError):
    """The file is not a Word document this tool will read. The message says why.

    A `BadZipFile`, so that a caller which already handles "this is no .docx" handles it.
    """


def _is_xml(name):
    return name.lower().endswith((".xml", ".rels", ".vml"))


def _check_package(z, path):
    infos = z.infolist()
    name = os.path.basename(str(path))
    if len(infos) > MAX_ENTRIES:
        raise DocxRefused(f"{name}: holds {len(infos)} files; a Word document holds far fewer "
                          f"(limit {MAX_ENTRIES}).")
    # OPC part names are case-insensitive, so two spellings of one name are one part twice.
    seen = collections.Counter(i.filename.lower() for i in infos)
    twice = sorted(n for n, k in seen.items() if k > 1)
    if twice:
        raise DocxRefused(f"{name}: the part {twice[0]!r} is in the file twice, and programs "
                          f"differ in which copy they show. Open it in Word, save it under a "
                          f"new name and use that file.")
    total = xml = 0
    for i in infos:
        total += i.file_size
        if i.file_size > MAX_ENTRY or total > MAX_TOTAL:
            raise DocxRefused(f"{name}: unpacks to more than this tool will read (at "
                              f"{i.filename!r}).")
        if not _is_xml(i.filename):
            continue
        xml += i.file_size
        ratio = i.file_size / max(1, i.compress_size)
        if i.file_size > MAX_XML or xml > MAX_XML_TOTAL or (
                i.file_size > RATIO_FROM and ratio > MAX_RATIO):
            raise DocxRefused(f"{name}: the part {i.filename!r} unpacks to "
                              f"{i.file_size // MB} MB ({ratio:.0f} times its packed size). "
                              f"That is no manuscript text; the file is refused.")
    if MAIN not in z.namelist():
        # Without this the reader returned the headers alone, and every check reported
        # "0 findings" on a file whose text it never saw.
        raise DocxRefused(f"{name}: has no {MAIN}, so there is no manuscript text to read. "
                          f"If Word opens it, save it there as a new .docx and use that file.")


def open_docx(path):
    """The .docx as an open `zipfile.ZipFile`, checked first; use it in a `with`.

    Raises `DocxRefused` for something that is no Word document, holds a part twice, or
    unpacks to an absurd size. Read its XML parts with `read_part`.
    """
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise DocxRefused(f"{os.path.basename(str(path))}: is not a .docx file (an old .doc and "
                          f"a password-protected file look like this too). Save it in Word as a "
                          f"plain .docx.") from None
    try:
        _check_package(z, path)
    except BaseException:
        z.close()
        raise
    return z


def parse_xml(data, name="part"):
    """The root element of one XML part, parsed without entities, network or huge nodes.

    A document type declaration is refused outright: the Word format forbids it, and with
    entities merely left unexpanded the text they stand for would vanish without a word.
    """
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False,
                             dtd_validation=False, huge_tree=False)
    root = etree.fromstring(data, parser)
    if root.getroottree().docinfo.internalDTD is not None:
        raise DocxRefused(f"{name}: declares a document type (DTD), which a Word document may "
                          f"not. The file is refused.")
    return root


def read_part(z, name):
    """One XML part of an open package, as a root element."""
    return parse_xml(z.read(name), name)


# ------------------------------------------------------------------ the date of a revision
def revision_stamp():
    """The `w:date` this tool writes on its tracked changes and comments: now.

    LOCAL TIME WITH A `Z`, because that is what Word writes and shows, so the tool's changes
    sort correctly among the authors' own. For byte-identical output set SOURCE_DATE_EPOCH
    (seconds since 1970, read as UTC), the usual variable for reproducible builds.
    """
    fixed = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    if fixed:
        try:
            when = datetime.datetime.fromtimestamp(int(fixed), datetime.timezone.utc)
        except (ValueError, OverflowError, OSError):
            raise SystemExit(f"SOURCE_DATE_EPOCH is {fixed!r}; it must be whole seconds since "
                             f"1970") from None
    else:
        when = datetime.datetime.now()
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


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


BOILERPLATE_NOTES = ("separator", "continuationSeparator", "continuationNotice")


def paragraph_elements(root):
    """The `w:p` ELEMENTS a reader of the accepted document sees, in document order.

    THREE THINGS THIS DELIBERATELY DROPS, each of which would otherwise corrupt a count:

    * `mc:Fallback` subtrees. A text box is stored twice -- a modern `mc:Choice` and a
      legacy `mc:Fallback` holding the SAME words -- so reading both counts every text
      box's content twice, which would inflate coverage and let a genuinely missing
      paragraph look present.
    * separator, continuationSeparator and continuationNotice notes: the rule above the
      footnotes and the "continued" line, which Word supplies and no author wrote.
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
                    and anc.get(f"{W}type") in BOILERPLATE_NOTES):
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

#: The Symbol font's own encoding. `w:sym` names a font and a code in it, and Insert >
#: Symbol writes Greek letters and operators this way, so `alpha` or a minus sign would
#: otherwise be missing from the text.
_SYMBOL = dict(zip(range(0x41, 0x5B), "ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ"))
_SYMBOL.update(zip(range(0x61, 0x7B), "αβχδεφγηιϕκλμνοπθρστυϖωξψζ"))
_SYMBOL.update({0x2D: "−", 0xA2: "′", 0xA3: "≤", 0xA5: "∞", 0xAC: "←", 0xAE: "→", 0xB0: "°",
                0xB1: "±", 0xB2: "″", 0xB3: "≥", 0xB4: "×", 0xB7: "•", 0xB8: "÷", 0xB9: "≠",
                0xBA: "≡", 0xBB: "≈", 0xBC: "…", 0xC5: "⊕", 0xD6: "√", 0xD7: "⋅", 0xE5: "∑"})
_SYMBOL.update({c: chr(c) for c in range(0x20, 0x40) if c not in (0x22, 0x24, 0x27, 0x2A, 0x2D)})
#: A symbol of another font (Wingdings) is on the page and has no letter: one placeholder.
UNKNOWN_SYMBOL = "\ufffd"


def symbol_char(el):
    """The ONE character a `w:sym` shows."""
    try:
        code = int(el.get(f"{W}char") or "", 16)
    except ValueError:
        return UNKNOWN_SYMBOL
    low = code - 0xF000 if 0xF000 <= code <= 0xF0FF else code
    if (el.get(f"{W}font") or "").strip().lower() == "symbol" and low < 0x100:
        return _SYMBOL.get(low, UNKNOWN_SYMBOL)
    if 0xE000 <= code <= 0xF8FF or code < 0x20 or 0xD800 <= code <= 0xDFFF or code > 0x10FFFF:
        return UNKNOWN_SYMBOL
    return chr(code)


#: Elements inside a run, other than `w:t`, that each show one character.
CHAR_TAGS = (*SEPARATORS, f"{W}noBreakHyphen", f"{W}sym")


def char_of(el):
    """The one character this run child shows, or None when it is no such element.

    A non-breaking hyphen is how Word stores Ctrl+Shift+Hyphen, which authors also use for a
    minus sign: dropped, `-.35` would read `.35`.
    """
    if el.tag in SEPARATORS:
        return SEPARATORS[el.tag]
    if el.tag == f"{W}noBreakHyphen":
        return "\u2011"
    if el.tag == f"{W}sym":
        return symbol_char(el)
    return None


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
    for t in p.iter(f"{W}t", *CHAR_TAGS):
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
            out.append(t.text or "" if t.tag == f"{W}t" else char_of(t))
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
        text = "".join(c.text or "" if c.tag == f"{W}t" else char_of(c)
                       for c in r if c.tag in CHAR_TAGS or c.tag == f"{W}t")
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

    An empty `find` is nowhere; searching for it would never advance.
    """
    out, at = [], 0
    if not find:
        return out
    while True:
        j = text.find(find, at)
        if j < 0:
            return out
        out.append(j)
        at = j + len(find)


#: Everything that is printed as a minus sign.
MINUS_CHARS = "−–—‑-"
_GROUP_LEFT = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3})*,$")
_GROUP_RIGHT = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3})*$")


_THIN = re.compile(r"(?<=\d)[\u00a0\u2009\u202f](?=\d{3}(?!\d))")
_SPACED = re.compile(r"(?<=[=<>≤≥])\s*[−–—‑-]?\d{1,3}(?: \d{3})+(?![\d.]*\d)")


def grouped(text):
    """`text` with a comma where a space groups the thousands, every character in its place: `10\u202f000` anywhere, and
    `10 000` behind a sign such as `=` (elsewhere two numbers may stand side by side)."""
    text = _THIN.sub(",", text)
    return _SPACED.sub(lambda m: re.sub(r"(?<=\d) (?=\d)", ",", m[0]), text)


def cuts_number(text, start, end):
    """Does `text[start:end]` begin or end INSIDE a number, or leave its minus sign behind?

    `N = 10` is inside `N = 100`, `.30` inside `-.30`, `1` inside `1,000`, `3` inside `3.5`:
    each is a different value. A dash between two numbers (`299-308`) is a range, not a sign.
    A comma counts as grouping only in a number written that way, so `BIF,25` is still a
    whole piece of the CSV row `BIF,25,940`.
    """
    if start >= end:
        return False
    text = grouped(text)
    first, last, before = text[start], text[end - 1], text[:start]
    if first.isdigit() or (first == "." and text[start + 1:start + 2].isdigit()):
        if before[-1:].isdigit() or before[-1:] == "." and first.isdigit() and (
                re.search(r"(?:^|[^\w.])\.$|\d\.$", before)):
            return True
        if before[-1:] and before[-1] in MINUS_CHARS and not re.search(
                r"[\w)\].%]$", before[:-1]):
            return True
        if re.search(rf"[=<>≤≥(\[,;:]\s*[{MINUS_CHARS}]\s$", before):      # "r = - .30"
            return True
        if re.match(r"\d{3}(?!\d)", text[start:]) and _GROUP_LEFT.search(before):
            return True
    if last.isdigit():
        after = text[end:]
        if re.match(r"\d|\.\d|[eE][-+]?\d|\s*[×x*·⋅]\s*10\s*[-^−⁻⁺⁰¹²³⁴-⁹]", after):
            return True
        if re.search(r"\d\s*[×x*·⋅]\s*10$", text[:end]) and re.match(r"\s*[-^−⁻⁺⁰¹²³⁴-⁹]", after):
            return True
        if re.match(r",\d{3}(?!\d)", after) and _GROUP_RIGHT.search(text[:end]):
            return True
    return False


def whole_matches(text, find):
    """`matches`, without those that begin or end inside a number (`Table 3` in `Table 30`)."""
    return [j for j in matches(text, find) if not cuts_number(text, j, j + len(find))]


def quote_at(text, quote, start=0):
    """Where `quote` stands in `text` at or after `start`, or -1: verbatim, and never as part
    of another number. The one test for "does the source say this"."""
    at = start
    while quote:
        j = text.find(quote, at)
        if j < 0:
            break
        if not cuts_number(text, j, j + len(quote)):
            return j
        at = j + 1
    return -1


def cut_at_word(text, limit=200):
    """The beginning of `text`, cut at a space. For quotes: one that ends inside a number
    (`N = 1` of `N = 128`) is not found again by `quote_at`, which is right to refuse it."""
    if len(text) <= limit:
        return text
    head = text[:limit + 1]
    return head.rsplit(None, 1)[0] if re.search(r"\s", head.strip()) else text[:limit]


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
    if not find or occurrence < 1:
        return None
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
        place nobody chose. These, and any `format`, are dropped and `what` says the finding was moved, what
        it was looking for, and why, so an author reading the comment can tell a located
        finding from a relocated one. A comment adds nothing to the text.
        """
        j = self._placeable(row.get("para"))
        if j is None:
            return None
        anchor = self._span(self.paras[j])
        # Not offset 0: a paragraph may open with spaces or a tab, and the anchor does not.
        f = anchor_fields(self.paras, {"para": j, "find": anchor,
                                       "at": self.paras[j].find(anchor)})
        if f is None:
            return None
        wanted, asked = row.get("find"), row.get("para")
        row["find"] = anchor
        row["replace"] = None
        row["block"] = None
        row["format"] = None                  # else the whole paragraph would be formatted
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


def elements(path):
    """[(part name, `w:p` element)] for every paragraph of the document, in THE numbering.

    The position in this list is the paragraph number every tool uses: `Doc(path).paras[i]`
    is the text of `elements(path)[i][1]`. The body comes first, then footnotes, endnotes,
    headers and footers.
    """
    with open_docx(path) as z:
        return [(name, p) for name in part_names(z)
                for p in paragraph_elements(read_part(z, name))]


#: Parts that can hold words a reader sees and this tool does not read, and what they are.
_UNREAD = (
    (re.compile(r"^word/comments\.xml$"), "comments"),
    (re.compile(r"^word/charts/chart[^/]*\.xml$"), "a chart's labels and values"),
    (re.compile(r"^word/diagrams/data[^/]*\.xml$"), "a SmartArt drawing's text"),
    (re.compile(r"^word/afchunk[^/]*$|^word/[^/]*\.(?:html?|mht|rtf|txt)$", re.I),
     "an imported file shown in the text"),
    (re.compile(r"^word/glossary/document\.xml$"), "building blocks (not shown in the text)"),
)


def _unread_parts(z):
    """[(part, what it is, text pieces)] for the parts with text in them that nobody reads."""
    out = []
    for name in sorted(z.namelist()):
        what = next((w for rx, w in _UNREAD if rx.match(name)), None)
        if what is None:
            continue
        n = 1
        if _is_xml(name):
            try:
                n = sum(1 for t in read_part(z, name).iter(
                    f"{W}t", f"{A}t", "{http://schemas.openxmlformats.org/drawingml/2006/chart}v")
                    if (t.text or "").strip())
            except etree.XMLSyntaxError:
                what += ", not readable"
        if n:
            out.append((name, what, n))
    return out


class Doc:
    """paras / parts / part_index run parallel; manifest explains how they were built."""

    def __init__(self, path):
        self.path = path
        self.paras, self.parts, self.part_index = [], [], []
        self.manifest, self.ins, self.dele = [], 0, 0
        #: [(part, what it is, text pieces)]: in the file, NOT in `paras`.
        self.unread, self.equations = [], 0
        with open_docx(path) as z:
            for name in part_names(z):
                root = read_part(z, name)
                n_ins, n_del = tracked_changes(root)
                self.ins += n_ins
                self.dele += n_del
                self.equations += sum(1 for m in root.iter(f"{M}oMath")
                                      if any((t.text or "").strip() for t in m.iter(f"{M}t")))
                texts = _visible_paragraphs(root)
                for k, t in enumerate(texts):
                    self.paras.append(t)
                    self.parts.append(name)
                    self.part_index.append(k)
                self.manifest.append({"part": name, "paragraphs": len(texts),
                                      "non_empty": sum(1 for t in texts if t.strip()),
                                      "insertions": n_ins, "deletions": n_del})
            self.unread = _unread_parts(z)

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
        for name, what, n in self.unread:
            out.append(f"  {name:<24} NOT READ: {what} ({n} piece(s) of text)")
        if self.equations:
            out.append(f"  NOT READ: the content of {self.equations} equation(s) made with "
                       f"Word's equation editor")
        if self.ins or self.dele:
            out.append(f"  UNACCEPTED TRACKED CHANGES: {self.ins} insertion(s), "
                       f"{self.dele} deletion(s) — the text checked is the ACCEPTED "
                       f"version (HYGIENE-TRACKCHANGES-01)")
        return out


def paragraphs(path):
    """Flat paragraph list. Same contract the three tools already had, wider coverage."""
    return Doc(path).paras
