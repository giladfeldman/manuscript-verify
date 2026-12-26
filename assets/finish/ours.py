"""Which tracked insertions are ours? The authors may have open tracked insertions of their own in the base file; a pass that restyles
"inserted" text must leave those as they are.
It also gives the scripts of this folder the engine's reader (`docxtext`), which refuses a damaged or hostile file."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "engine", "tools"))
import docxtext   # noqa: E402

INS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ins"
who = lambda e: tuple(e.get(INS[:-3] + k) for k in ("author", "date", "id"))   # redline gives every run the same date and takes ids above those of the base


def ours(base=None):
    """A test for a w:ins element: True when the base file does not hold this very insertion."""
    if not base:
        return lambda e: e is not None
    with docxtext.open_docx(base) as z:
        theirs = {who(e) for e in docxtext.read_part(z, "word/document.xml").iter(INS)}
    return lambda e: e is not None and who(e) not in theirs
