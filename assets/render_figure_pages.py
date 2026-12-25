"""Render the pages of a Word manuscript that hold pictures, as they will look in Word, for a visual check.

Why: figures were only checked as PNG files; in Word one came out cropped and stretched because the picture frame
carried an old crop. This looks at what readers see.

Usage: python render_figure_pages.py <review.docx> <out_dir> [--markup] [--dpi 110]
  Exports a PDF with hidden Word (all tracked changes accepted in a temporary copy, or shown with --markup),
  then writes one PNG per page that contains an image: <out_dir>/page-NNN.png, and <out_dir>/pages.txt listing
  each page with the caption-like lines on it ("Figure N", "Table N"). Never opens a visible window.
"""
import os
import re
import subprocess
import sys

import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))


def main(a):
    docx, out = a[0], a[1]
    markup = "--markup" in a
    dpi = int(a[a.index("--dpi") + 1]) if "--dpi" in a else 110
    os.makedirs(out, exist_ok=True)
    pdf = os.path.join(out, "render-markup.pdf" if markup else "render-accepted.pdf")
    cmd = ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass",
           "-File", os.path.join(HERE, "docx_to_pdf.ps1"), "-In", docx, "-Out", pdf] + (["-Markup"] if markup else [])
    r = subprocess.run(cmd, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode or not os.path.exists(pdf):
        sys.exit(f"Word export failed: {r.stdout}\n{r.stderr}")
    doc = pymupdf.open(pdf)
    lines, n = [], 0
    for i, page in enumerate(doc, 1):
        if not page.get_images(full=True):
            continue
        n += 1
        page.get_pixmap(dpi=dpi).save(os.path.join(out, f"page-{i:03d}.png"))
        caps = [l.strip() for l in page.get_text().splitlines() if re.match(r"^(Figure|Table)\s*S?\d", l.strip())]
        lines.append(f"page {i}: {'; '.join(caps)[:200]}")
    # A caption stranded at the foot of the page BEFORE its picture (a picture about 8.2 in tall leaves no room for a
    # 3-line caption, so Word moves the caption back a page). Flag a picture page that holds
    # no caption when the previous page ends with one.
    stranded = []
    for i, page in enumerate(doc, 1):
        if i == 1 or not page.get_images(full=True):
            continue
        if any(re.match(r"^(Figure|Table)\s*S?\d", l.strip()) for l in page.get_text().splitlines()):
            continue
        tail = [l.strip() for l in doc[i - 2].get_text().splitlines() if l.strip()][-6:]
        cap = [l for l in tail if re.match(r"^Figure\s*S?\d", l)]
        if cap:
            stranded.append(f"page {i}: its caption '{cap[-1][:40]}' is at the foot of page {i - 1}")
    lines += [f"STRANDED CAPTION {x}" for x in stranded]
    open(os.path.join(out, "pages.txt"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"{n} page(s) with pictures rendered to {out} (from {len(doc)} pages)")
    for x in stranded:
        print(f"STRANDED CAPTION {x}: lower the picture's max_height_in")
    if n == 0:
        sys.exit("no picture pages found: nothing checked")      # never pass on nothing
    if stranded:
        sys.exit(2)


if __name__ == "__main__":
    main(sys.argv[1:])
