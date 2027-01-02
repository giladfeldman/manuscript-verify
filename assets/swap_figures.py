"""Replace, delete or insert figures in a review copy as TRACKED changes, each with a comment that names the
change and its evidence.

  swap    the old picture becomes a tracked deletion, the new picture a tracked insertion right after it
  delete  the old picture becomes a tracked deletion (figures merged into another one, or moved elsewhere);
          a paragraph holding only that picture loses its paragraph mark too, so accepting leaves no blank line.
          A picture that redline.py already deleted (its caption-to-note block deletion covered it) is left as it
          is and only checked.
  insert  a new paragraph holding the new picture, inserted (paragraph mark included) right after the one
          paragraph whose text contains `after` (text that redline.py inserted counts, e.g. a new caption)

redline.py edits text only and cannot place a picture, so this runs after it.
Rejecting all changes gives back the old pictures; accepting all gives the new layout.

Usage:
  python swap_figures.py <review.docx> <spec.yaml> --source-root <dir>     edit <review.docx> in place
  python swap_figures.py --check <base.docx> <review.docx> <spec.yaml> [--source-root <dir>]   verify
Spec (YAML list), one entry per figure:
  - id: G-01
    action: swap                     # swap (default) | delete | insert
    old_media: image2.jpg            # swap, delete: file name under word/media/ of the old picture
    new_png: analysis/figures/fig1_interaction.png   swap, insert (relative to --source-root)
    after: "Figure S1"               # insert: text of the paragraph the picture goes after (must match one paragraph)
    width_in: 6.5                    # insert (required), swap (optional; default: the old picture's width):
                                     # picture width in inches (height from the PNG's aspect ratio)
    max_height_in: 8.2               # swap, insert, optional: cap the height (width shrinks to keep the aspect)
    note: "..."                      # swap, insert, optional: a figure note added as a tracked paragraph
                                     # ("Note." in italics + text) right after the picture's paragraph, for a
                                     # figure that had none (redline.py cannot anchor to a picture-only paragraph)
    alt: ...                         # optional alt text (default: first sentence of `what`)
    what: ...                        # why (comment text)
    evidence: ...                    # where the evidence is (comment text)
"""
import copy
import os
import re
import struct
import sys
import zipfile

import yaml
from lxml import etree
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "engine", "tools"))
import docxtext   # noqa: E402

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
IMG_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
V = "urn:schemas-microsoft-com:vml"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
q = lambda ns, t: f"{{{ns}}}{t}"
AUTHOR, INITIALS, DATE = "1-exhibits", "1E", docxtext.revision_stamp()   # the time of the run, as redline.py
EMU = 914400


def png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit("not a PNG")
    return struct.unpack(">II", data[16:24])


def media_by_rid(rels_root):
    return {r.get("Id"): r.get("Target") for r in rels_root.iter(q(REL, "Relationship")) if r.get("Type") == IMG_REL}


def who(el):
    return (el.tag, *(el.get(q(W, k)) for k in ("id", "author", "date")))


def embeds(doc_root, skip, theirs=()):
    """Media rIds of pictures, leaving out those inside a w:ins ('reject') or a w:del ('accept').
    `theirs`: the changes the base file already had. Undoing our changes leaves those as they are."""
    out = []
    for blip in doc_root.iter(q(A, "blip")):
        if in_tracked(blip, skip, theirs):
            continue
        out.append(blip.get(q(R, "embed")))
    return out


def action(e):
    a = e.get("action", "swap")
    if a not in ("swap", "delete", "insert"):
        raise SystemExit(f"{e['id']}: action {a!r} is not swap, delete or insert")
    return a


def media_name(e):
    """The new picture's file name, made from the id. Only letters, digits and _ are kept: an id holding `/` or `..` would
    otherwise put the file outside word/media/."""
    return "figure_" + re.sub(r"[^a-z0-9_]+", "_", str(e["id"]).lower().replace("-", "")) + ".png"


def check_names(spec, there):
    """Refuse two entries that would share a file name, and a name the document already uses."""
    names = [media_name(e) for e in spec if action(e) != "delete"]
    for n in names:
        if names.count(n) > 1:
            raise SystemExit(f"two ids of the figure list make the same file name {n}: give them different ids")
        if f"word/media/{n}" in there:
            raise SystemExit(f"the document already holds a picture {n}: give this entry another id (or this copy already has its new figures)")


def holds(text, words):
    """`Figure S1` is not in `Figure S10`."""
    return docxtext.quote_at(text, words) >= 0


def para_text(p):
    """Visible text of a paragraph, inserted text included, deleted text left out."""
    return "".join(t.text or "" for t in p.iter(q(W, "t")))


def in_tracked(el, tag, theirs=()):
    return any(a.tag == q(W, tag) and who(a) not in theirs for a in el.iterancestors())


def mark_para(p, tag, rev_id):
    """Mark a paragraph's mark as inserted or deleted (w:pPr/w:rPr/w:ins|w:del)."""
    pPr = p.find(q(W, "pPr"))
    if pPr is None:
        pPr = etree.Element(q(W, "pPr")); p.insert(0, pPr)
    rPr = pPr.find(q(W, "rPr"))
    if rPr is None:
        rPr = etree.SubElement(pPr, q(W, "rPr"))
    if rPr.find(q(W, tag)) is None:
        m = etree.Element(q(W, tag)); rPr.insert(0, m)
        m.set(q(W, "id"), str(rev_id)); m.set(q(W, "author"), AUTHOR); m.set(q(W, "date"), DATE)


def inline_run(rid, cx, cy, doc_pr_id, name, descr):
    """A run holding one inline picture (no crop, rotation or flip)."""
    r = etree.Element(q(W, "r"))
    inl = etree.SubElement(etree.SubElement(r, q(W, "drawing")), q(WP, "inline"))
    for k in ("distT", "distB", "distL", "distR"):
        inl.set(k, "0")
    etree.SubElement(inl, q(WP, "extent"), cx=str(cx), cy=str(cy))
    etree.SubElement(inl, q(WP, "effectExtent"), l="0", t="0", r="0", b="0")
    etree.SubElement(inl, q(WP, "docPr"), id=str(doc_pr_id), name=name, descr=descr)
    lk = etree.SubElement(etree.SubElement(inl, q(WP, "cNvGraphicFramePr")), q(A, "graphicFrameLocks"))
    lk.set("noChangeAspect", "1")
    gd = etree.SubElement(etree.SubElement(inl, q(A, "graphic")), q(A, "graphicData"))
    gd.set("uri", PIC)
    pic = etree.SubElement(gd, q(PIC, "pic"))
    nv = etree.SubElement(pic, q(PIC, "nvPicPr"))
    etree.SubElement(nv, q(PIC, "cNvPr"), id="0", name=name)
    etree.SubElement(nv, q(PIC, "cNvPicPr"))
    bf = etree.SubElement(pic, q(PIC, "blipFill"))
    etree.SubElement(bf, q(A, "blip")).set(q(R, "embed"), rid)
    etree.SubElement(etree.SubElement(bf, q(A, "stretch")), q(A, "fillRect"))
    sp = etree.SubElement(pic, q(PIC, "spPr"))
    xf = etree.SubElement(sp, q(A, "xfrm"))
    etree.SubElement(xf, q(A, "off"), x="0", y="0")
    etree.SubElement(xf, q(A, "ext"), cx=str(cx), cy=str(cy))
    etree.SubElement(etree.SubElement(sp, q(A, "prstGeom"), prst="rect"), q(A, "avLst"))
    return r


def fit(cx, wpx, hpx, e):
    """Width cx (EMU) and the height from the PNG's aspect; if `max_height_in` is set and the picture would be taller,
    the width shrinks so the height equals it (a figure taller than the text area overflows the page in Word)."""
    cy = int(round(cx * hpx / wpx))
    if e.get("max_height_in") and cy > float(e["max_height_in"]) * EMU:
        cy = int(round(float(e["max_height_in"]) * EMU)); cx = int(round(cy * wpx / hpx))
        cy = int(round(cx * hpx / wpx))
    return cx, cy


def note_para(text, run_props_from=None):
    """A new paragraph 'Note. <text>' (Note. in italics), runs inside one w:ins; the mark is set by the caller."""
    p = etree.Element(q(W, "p")); etree.SubElement(p, q(W, "pPr"))
    ins = etree.SubElement(p, q(W, "ins"))
    for txt, italic in (("Note.", True), (" " + text, False)):
        r = etree.SubElement(ins, q(W, "r"))
        if italic:
            etree.SubElement(etree.SubElement(r, q(W, "rPr")), q(W, "i"))
        t = etree.SubElement(r, q(W, "t")); t.text = txt; t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return p, ins


def swap(review, spec, source_root):
    with docxtext.open_docx(review) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    check_names(spec, {n.lower() for n in parts})
    parse = lambda n: docxtext.parse_xml(parts[n], n)
    doc = parse("word/document.xml")
    rels = parse("word/_rels/document.xml.rels")
    ct = parse("[Content_Types].xml")
    if "word/comments.xml" not in parts:   # the first comment of this document
        parts["word/comments.xml"] = f'<w:comments xmlns:w="{W}"/>'.encode()
        etree.SubElement(ct, q(CT, "Override"), PartName="/word/comments.xml", ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml")
        used = {r.get("Id") for r in rels}
        etree.SubElement(rels, q(REL, "Relationship"), Id=next(f"rId{n}" for n in range(1, len(used) + 2) if f"rId{n}" not in used), Type=IMG_REL.replace("/image", "/comments"), Target="comments.xml")
    comments = parse("word/comments.xml")
    by_rid = media_by_rid(rels)
    rids_of = {}                           # one picture file can have several relationship ids, used or not
    for rid, t in by_rid.items():
        rids_of.setdefault(os.path.basename(t), set()).add(rid)
    ids = [int(x) for x in re.findall(rb'w:id="(\d+)"', parts["word/document.xml"])]
    ids += [int(x) for x in re.findall(rb'w:id="(\d+)"', parts["word/comments.xml"])]
    next_id = max(ids, default=0) + 1
    next_cid = max([int(c.get(q(W, "id"))) for c in comments.iter(q(W, "comment"))] + [-1]) + 1
    story_ids = [int(x.get("id")) for n, b in parts.items() if re.match(r"word/(header|footer)\d*\.xml$", n)
                 for x in docxtext.parse_xml(b, n).iter(q(WP, "docPr"))]        # namespace-aware, any prefix
    next_doc_pr = max([int(x.get("id")) for x in doc.iter(q(WP, "docPr"))] + story_ids + [0]) + 1
    rid_nums = [int(r.get("Id")[3:]) for r in rels if r.get("Id", "").startswith("rId") and r.get("Id")[3:].isdigit()]
    next_rid = max(rid_nums, default=0) + 1
    if not any(d.get("Extension") == "png" for d in ct.iter(q(CT, "Default"))):
        etree.SubElement(ct, q(CT, "Default"), Extension="png", ContentType="image/png")

    def comment(lines):
        nonlocal next_cid
        c = etree.SubElement(comments, q(W, "comment"))
        c.set(q(W, "id"), str(next_cid)); c.set(q(W, "author"), AUTHOR); c.set(q(W, "initials"), INITIALS); c.set(q(W, "date"), DATE)
        for line in lines:
            t = etree.SubElement(etree.SubElement(etree.SubElement(c, q(W, "p")), q(W, "r")), q(W, "t"))
            t.text = line; t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        next_cid += 1
        return next_cid - 1

    def anchored(parent, pos, cid, middle):
        """Insert [range start, *middle, range end, reference run] at parent[pos]."""
        crs = etree.Element(q(W, "commentRangeStart")); crs.set(q(W, "id"), str(cid))
        cre = etree.Element(q(W, "commentRangeEnd")); cre.set(q(W, "id"), str(cid))
        ref_run = etree.Element(q(W, "r")); etree.SubElement(ref_run, q(W, "commentReference")).set(q(W, "id"), str(cid))
        for k, el in enumerate([crs, *middle, cre, ref_run]):
            parent.insert(pos + k, el)

    def tracked(tag):
        nonlocal next_id
        el = etree.Element(q(W, tag)); el.set(q(W, "id"), str(next_id)); el.set(q(W, "author"), AUTHOR); el.set(q(W, "date"), DATE)
        next_id += 1
        return el

    def add_note(pic_p, e):
        nonlocal next_id
        p, ins = note_para(e["note"])
        ins.set(q(W, "id"), str(next_id)); ins.set(q(W, "author"), AUTHOR); ins.set(q(W, "date"), DATE); next_id += 1
        mark_para(p, "ins", next_id); next_id += 1
        pic_p.addnext(p)

    def add_png(e):
        nonlocal next_rid
        data = open(os.path.join(source_root, e["new_png"]), "rb").read()
        name = media_name(e)
        parts[f"word/media/{name}"] = data
        rid = f"rId{next_rid}"; next_rid += 1
        etree.SubElement(rels, q(REL, "Relationship"), Id=rid, Type=IMG_REL, Target=f"media/{name}")
        return rid, name, png_size(data)

    def old_picture_of(e):
        """The run and the blip of the one place that shows this file, under whichever of its relationship ids. An older
        kind of picture (v:imagedata) counts as a place too, unless it is the second drawing Word keeps for old programs."""
        rids = rids_of.get(e["old_media"])
        if not rids:
            raise SystemExit(f"{e['id']}: no picture {e['old_media']} in {review}")
        blips = [b for b in doc.iter(q(A, "blip")) if b.get(q(R, "embed")) in rids]
        old_kind = [v for v in doc.iter(q(V, "imagedata")) if v.get(q(R, "id")) in rids and not any(a.tag == q(MC, "Fallback") for a in v.iterancestors())]
        if len(blips) != 1 or old_kind:
            raise SystemExit(f"{e['id']}: {e['old_media']} is used {len(blips) + len(old_kind)} times; expected once, as a picture this program can change")
        return next(a for a in blips[0].iterancestors() if a.tag == q(W, "r")), blips[0]

    def alone(run, blip, e):
        """The run with the picture and nothing else: text, tabs, notes and other pictures of the same run move into runs beside it, with its format."""
        child = next(a for a in blip.iterancestors() if a.getparent() is run)
        if any((t.text or "").strip() for t in child.iter(q(W, "t"))) or len(list(child.iter(q(A, "blip")))) > 1:
            raise SystemExit(f"{e['id']}: {e['old_media']} is grouped with text or with another picture; change it by hand in Word")
        rest = [c for c in run if c is not child and c.tag != q(W, "rPr")]
        if not rest:
            return run
        props, at = run.find(q(W, "rPr")), list(run).index(child)
        for side, place in (([c for c in run if c in rest and list(run).index(c) < at], run.addprevious), ([c for c in run if c in rest and list(run).index(c) > at], run.addnext)):
            if side:
                r = etree.Element(q(W, "r"))
                if props is not None:
                    r.append(copy.deepcopy(props))
                r.extend(side)
                place(r)
        return run

    for e in spec:
        act = action(e)
        if act == "swap":
            old_run, blip = old_picture_of(e)
            if in_tracked(old_run, "ins") or in_tracked(old_run, "del"):
                raise SystemExit(f"{e['id']}: picture is already inside a tracked change")
            old_run = alone(old_run, blip, e)
            new_rid, name, (wpx, hpx) = add_png(e)
            # new run: same picture frame, new image; width kept, height from the new aspect ratio
            new_run = copy.deepcopy(old_run)
            ext = new_run.find(f".//{{{WP}}}extent")
            cx = int(round(float(e["width_in"]) * EMU)) if e.get("width_in") else int(ext.get("cx"))   # default: old width
            cx, cy = fit(cx, wpx, hpx, e)
            ext.set("cx", str(cx)); ext.set("cy", str(cy))
            for x in new_run.findall(f".//{{{A}}}xfrm/{{{A}}}ext"):      # only the picture transform's extent
                x.set("cx", str(cx)); x.set("cy", str(cy))
            for sr in new_run.findall(f".//{{{A}}}srcRect"):            # no crop carried over from the old picture
                for k in list(sr.attrib):
                    del sr.attrib[k]
            for xf in new_run.findall(f".//{{{A}}}xfrm"):                # nor rotation or flip
                for k in ("rot", "flipH", "flipV"):
                    xf.attrib.pop(k, None)
            dp = new_run.find(f".//{{{WP}}}docPr"); dp.set("id", str(next_doc_pr)); dp.set("name", name); next_doc_pr += 1
            dp.set("descr", e.get("alt", e["what"].split(".")[0]))      # alt text of the new picture
            new_run.find(f".//{{{PIC}}}cNvPr").set("name", name)
            new_run.find(f".//{{{A}}}blip").set(q(R, "embed"), new_rid)
            parent = old_run.getparent(); pos = parent.index(old_run)
            dl = tracked("del"); ins = tracked("ins")
            parent.remove(old_run); dl.append(old_run); ins.append(new_run)
            cid = comment([f"[{AUTHOR} | TIER 2 | {e['id']}] {e['what']}", f"CHANGE: figure {e['old_media']} → {e['new_png']}",
                           f"EVIDENCE: {e['evidence']}"])
            anchored(parent, pos, cid, [dl, ins])
            if e.get("note"):
                add_note(next(a for a in ins.iterancestors() if a.tag == q(W, "p")), e)
            print(f"   {e['id']}: {e['old_media']} -> {name} ({wpx}x{hpx} px, {cx / EMU:.2f} x {cy / EMU:.2f} in)")
        elif act == "delete":
            old_run, blip = old_picture_of(e)
            if in_tracked(old_run, "ins"):
                raise SystemExit(f"{e['id']}: picture to delete sits inside a tracked insertion")
            if in_tracked(old_run, "del"):                              # redline's block deletion already covers it
                print(f"   {e['id']}: {e['old_media']} already deleted with its caption and note (redline block)")
                continue
            old_run = alone(old_run, blip, e)
            parent = old_run.getparent(); pos = parent.index(old_run)
            dl = tracked("del"); parent.remove(old_run); dl.append(old_run)
            cid = comment([f"[{AUTHOR} | TIER 2 | {e['id']}] {e['what']}", f"CHANGE: figure {e['old_media']} deleted",
                           f"EVIDENCE: {e['evidence']}"])
            anchored(parent, pos, cid, [dl])
            p = next(a for a in dl.iterancestors() if a.tag == q(W, "p"))
            if not para_text(p).strip():                                # only the picture: the mark goes too
                mark_para(p, "del", next_id); next_id += 1
            print(f"   {e['id']}: {e['old_media']} deleted")
        else:                                                           # insert
            hits = [p for p in doc.iter(q(W, "p")) if holds(para_text(p), e["after"])]
            if len(hits) != 1:
                raise SystemExit(f"{e['id']}: 'after' text {e['after']!r} is in {len(hits)} paragraphs; expected one")
            new_rid, name, (wpx, hpx) = add_png(e)
            cx, cy = fit(int(round(float(e["width_in"]) * EMU)), wpx, hpx, e)
            run = inline_run(new_rid, cx, cy, next_doc_pr, name, e.get("alt", e["what"].split(".")[0])); next_doc_pr += 1
            p = etree.Element(q(W, "p"))
            pPr = etree.SubElement(p, q(W, "pPr")); etree.SubElement(pPr, q(W, "keepNext"))
            etree.SubElement(pPr, q(W, "jc")).set(q(W, "val"), "center")
            mark_para(p, "ins", next_id); next_id += 1
            ins = tracked("ins"); ins.append(run)
            cid = comment([f"[{AUTHOR} | TIER 2 | {e['id']}] {e['what']}", f"CHANGE: figure {e['new_png']} inserted",
                           f"EVIDENCE: {e['evidence']}"])
            anchored(p, 1, cid, [ins])
            hits[0].addnext(p)
            if e.get("note"):
                add_note(p, e)
            print(f"   {e['id']}: {name} inserted after '{e['after'][:40]}' ({wpx}x{hpx} px, {cx / EMU:.2f} x {cy / EMU:.2f} in)")
    parts["word/document.xml"] = etree.tostring(doc, xml_declaration=True, encoding="UTF-8", standalone=True)
    parts["word/_rels/document.xml.rels"] = etree.tostring(rels, xml_declaration=True, encoding="UTF-8", standalone=True)
    parts["[Content_Types].xml"] = etree.tostring(ct, xml_declaration=True, encoding="UTF-8", standalone=True)
    parts["word/comments.xml"] = etree.tostring(comments, xml_declaration=True, encoding="UTF-8", standalone=True)
    tmp = review + ".tmp"
    with zipfile.ZipFile(review) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        order = zin.namelist() + [n for n in parts if n not in zin.namelist()]
        for n in order:
            zout.writestr(n, parts[n])
    os.replace(tmp, review)
    n = {a: sum(action(e) == a for e in spec) for a in ("swap", "delete", "insert")}
    print(f"swap_figures: {n['swap']} replaced, {n['delete']} deleted, {n['insert']} inserted, as tracked changes")


def check(base, review, spec, source_root="."):
    """Open changes that the base file already had are the authors' and stay open here: "reject-all" undoes ours only.
    reject-all keeps the base pictures in order (byte-identical); accept-all has the new ones in their place, the
    deleted ones gone and the inserted ones present once each (byte-identical to the spec's PNGs); every picture
    relationship resolves to a part; PNG has a content type; docPr ids are unique across the document, headers and
    footers; every comment id has exactly one range start, one range end and one reference; each swap sits as
    [range start, w:del old, w:ins new, range end, reference] under one comment id; each deleted picture is inside a
    w:del; each inserted picture is inside a w:ins in a paragraph whose mark is inserted, right after the paragraph
    holding its `after` text; each new picture's two extents equal each other and the PNG's aspect ratio, with no
    crop, rotation or flip, at the size the spec asks for (width_in or the old width, capped by max_height_in); and
    reject-all gives back every original picture frame (extents, crop, rotation, flip) unchanged.
    Not checked here: that each new picture is the right figure for its caption (the spec pairs them) and how
    Word paginates (render the pages)."""
    def load(p):
        with docxtext.open_docx(p) as z:
            return docxtext.read_part(z, "word/document.xml"), media_by_rid(docxtext.read_part(z, "word/_rels/document.xml.rels"))
    bd, bm = load(base); rd, rm = load(review)
    theirs = {who(e) for e in bd.iter(q(W, "ins"), q(W, "del"))}
    b = [os.path.basename(bm[r]) for r in embeds(bd, "none")]
    b_acc = [os.path.basename(bm[r]) for r in embeds(bd, "del")]                      # without what the authors deleted
    rej = [os.path.basename(rm[r]) for r in embeds(rd, "ins", theirs)]
    acc = [os.path.basename(rm[r]) for r in embeds(rd, "del")]
    swaps = [e for e in spec if action(e) == "swap"]; dels = [e for e in spec if action(e) == "delete"]
    inss = [e for e in spec if action(e) == "insert"]
    swap_map = {e["old_media"]: media_name(e) for e in swaps}
    deleted = {e["old_media"] for e in dels}; inserted = [media_name(e) for e in inss]
    new_entries = swaps + inss
    if not spec or not b and not inss:                                               # never pass on nothing
        print(f"pictures: nothing to check (spec {len(spec)}, base pictures {len(b)})"); return 1
    ok1 = rej == b
    ok2 = [x for x in acc if x not in inserted] == [swap_map.get(x, x) for x in b_acc if x not in deleted] and \
        all(acc.count(x) == 1 for x in inserted)
    with zipfile.ZipFile(base) as zb, zipfile.ZipFile(review) as zr:
        names = set(zr.namelist())
        ok3 = all(("word/" + t) in names for t in rm.values())                      # relationships resolve
        ok4 = all(zr.read("word/media/" + x) == zb.read("word/media/" + x) for x in set(b))   # old bytes kept
        new_bytes = {e["id"]: open(os.path.join(source_root, e["new_png"]), "rb").read() for e in new_entries}
        ok5 = all(("word/media/" + media_name(e)) in names and                       # missing part = False, not a crash
                  zr.read("word/media/" + media_name(e)) == new_bytes[e["id"]] for e in new_entries)
        ct = docxtext.read_part(zr, "[Content_Types].xml")
        png_default = any(d.get("Extension", "").lower() == "png" and d.get("ContentType") == "image/png" for d in ct.iter(q(CT, "Default")))
        overrides = {o.get("PartName"): o.get("ContentType") for o in ct.iter(q(CT, "Override"))}
        ok8 = all(overrides.get("/word/media/" + media_name(e), "image/png" if png_default else None) == "image/png" for e in new_entries)
        stories = [rd] + [docxtext.read_part(zr, n) for n in names if re.match(r"word/(header|footer)\d*\.xml$", n)]
    ids = [x.get("id") for st in stories for x in st.iter(q(WP, "docPr"))]
    ok6 = len(ids) == len(set(ids))
    from collections import Counter
    cnt = [Counter(x.get(q(W, "id")) for x in rd.iter(q(W, t))) for t in ("commentRangeStart", "commentRangeEnd", "commentReference")]
    all_ids = set().union(*cnt)
    ok7 = all(c[i] == 1 for c in cnt for i in all_ids)                              # one start, end, reference per id
    # A picture goes alone: a struck run with words, tabs or notes in it takes the authors' text along.
    ours = deleted | set(swap_map)
    kept = ("rPr", "drawing", "pict", "object", "lastRenderedPageBreak")
    mixed = [r for d in rd.iter(q(W, "del")) if d.get(q(W, "author")) == AUTHOR and who(d) not in theirs for r in d.iter(q(W, "r"))
             if any(os.path.basename(rm.get(b.get(q(R, "embed")), "")) in ours for b in r.iter(q(A, "blip"))) and any(c.tag not in {q(W, k) for k in kept} and not str(c.tag).endswith("}AlternateContent") for c in r)]
    if mixed:
        print(f"pictures: {len(mixed)} deleted picture(s) take text or another part of the same run with them"); return 1
    shows = lambda name: [x for x in rd.iter(q(A, "blip")) if os.path.basename(rm.get(x.get(q(R, "embed"))) or "") == name]   # under any relationship id
    ok9 = ok10 = ok12 = ok13 = True
    for e in new_entries:
        blips = shows(media_name(e))
        if len(blips) != 1:
            ok9 = ok10 = False; continue
        ins = next((a for a in blips[0].iterancestors() if a.tag == q(W, "ins")), None)
        if ins is None:
            ok9 = ok10 = False; continue
        parent = ins.getparent(); sib = list(parent); k = sib.index(ins)
        if action(e) == "swap":
            seq = sib[k - 2:k + 3] if k >= 2 else []
            tags = [x.tag for x in seq]
            want = [q(W, "commentRangeStart"), q(W, "del"), q(W, "ins"), q(W, "commentRangeEnd"), q(W, "r")]
            cref = seq[4].find(q(W, "commentReference")) if len(seq) == 5 else None
            old_blip = seq[1].find(f".//{{{A}}}blip") if len(seq) == 5 else None
            ok9 = ok9 and tags == want and cref is not None and \
                seq[0].get(q(W, "id")) == seq[3].get(q(W, "id")) == cref.get(q(W, "id")) and \
                old_blip is not None and os.path.basename(rm.get(old_blip.get(q(R, "embed")), "")) == e["old_media"]
            old_ext = seq[1].find(f".//{{{WP}}}extent") if len(seq) == 5 else None
            base_cx = int(round(float(e["width_in"]) * EMU)) if e.get("width_in") else \
                (int(old_ext.get("cx")) if old_ext is not None else None)
        else:                                                   # insert: own paragraph, mark inserted, after its anchor
            p = parent if parent.tag == q(W, "p") else next(a for a in parent.iterancestors() if a.tag == q(W, "p"))
            mark = p.find(f"{{{W}}}pPr/{{{W}}}rPr/{{{W}}}ins")
            prev = p.getprevious()
            ok9 = ok9 and mark is not None and prev is not None and holds(para_text(prev), e["after"])
            base_cx = int(round(float(e["width_in"]) * EMU))
        if e.get("note"):                                       # the note paragraph follows, inserted
            pp = ins if ins.tag == q(W, "p") else next(a for a in ins.iterancestors() if a.tag == q(W, "p"))
            nxt = pp.getnext()
            ok12 = ok12 and nxt is not None and para_text(nxt) == "Note. " + e["note"] and \
                nxt.find(f"{{{W}}}pPr/{{{W}}}rPr/{{{W}}}ins") is not None
        wpx, hpx = png_size(new_bytes[e["id"]])
        ext = ins.find(f".//{{{WP}}}extent"); xf = ins.findall(f".//{{{A}}}xfrm/{{{A}}}ext")
        cx, cy = int(ext.get("cx")), int(ext.get("cy"))
        ok10 = ok10 and abs(cy - cx * hpx / wpx) <= 1 and len(xf) >= 1 and \
            all((int(x.get("cx")), int(x.get("cy"))) == (cx, cy) for x in xf)
        # no crop, rotation or flip carried over from the old frame (a new figure that keeps the old
        # picture's side crop shows cut off and stretched in Word)
        crop = [v for sr in ins.findall(f".//{{{A}}}srcRect") for v in sr.attrib.values() if v not in ("0", "")]
        turned = [x for x in ins.findall(f".//{{{A}}}xfrm") if x.get("rot", "0") != "0" or x.get("flipH") == "1" or x.get("flipV") == "1"]
        ok10 = ok10 and not crop and not turned
        # the printed size is the one the spec asks for (aspect alone passes a picture drawn at
        # twice the size): width_in, or the old frame's width, shrunk to max_height_in if taller
        ok13 = ok13 and base_cx is not None and (cx, cy) == fit(base_cx, wpx, hpx, e)
    # reject-all restores every original picture FRAME, not only its bytes and order: each base
    # drawing's extents, crop, rotation, flip and inner offset/size equal the same picture's drawing in the review file
    def frames(root, skip, media):
        out = []
        for blip in root.iter(q(A, "blip")):
            if in_tracked(blip, skip, theirs):
                continue
            dr = next((a for a in blip.iterancestors() if a.tag == q(W, "drawing")), None)
            if dr is None:
                continue
            ext = dr.find(f".//{{{WP}}}extent"); xf = dr.find(f".//{{{A}}}xfrm")
            sr = dr.find(f".//{{{A}}}srcRect")
            out.append((os.path.basename(media.get(blip.get(q(R, "embed")), "")),
                        (ext.get("cx"), ext.get("cy")) if ext is not None else None,
                        dict(sr.attrib) if sr is not None else {},
                        {k: xf.get(k) for k in ("rot", "flipH", "flipV")} if xf is not None else {},
                        # the picture's own offset and size inside the frame (a:xfrm/a:off, a:ext)
                        [(c.tag.split("}")[1], dict(c.attrib)) for c in xf] if xf is not None else []))
        return out
    ok14 = frames(rd, "ins", rm) == frames(bd, "none", bm)
    ok11 = True                                                 # every picture to delete is inside a w:del
    for e in dels:
        blips = shows(e["old_media"])
        ok11 = ok11 and len(blips) == 1 and in_tracked(blips[0], "del")
    print(f"pictures: reject-all == base: {ok1} ({len(rej)}); accept-all == base with {len(swaps)} swapped, "
          f"{len(dels)} deleted, {len(inss)} inserted: {ok2} ({len(acc)}); "
          f"rels resolve: {ok3}; old bytes kept: {ok4}; new bytes = PNGs: {ok5}; png content type: {ok8}; "
          f"docPr unique (document, headers, footers): {ok6}; comment ids one start/end/reference: {ok7}; "
          f"swap/insert anchors: {ok9}; extents = PNG aspect, no crop/turn: {ok10}; deleted pictures tracked: {ok11}; notes inserted: {ok12}; "
          f"size = spec: {ok13}; reject-all frames = base frames: {ok14}")
    return 0 if all((ok1, ok2, ok3, ok4, ok5, ok6, ok7, ok8, ok9, ok10, ok11, ok12, ok13, ok14)) else 1


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "--check":
        root = a[a.index("--source-root") + 1] if "--source-root" in a else "."
        sys.exit(check(a[1], a[2], yaml.safe_load(open(a[3], encoding="utf-8")), root))
    root = a[a.index("--source-root") + 1] if "--source-root" in a else "."
    swap(a[0], yaml.safe_load(open(a[1], encoding="utf-8")), root)
