"""Which tracked insertions are ours? The authors may have open tracked insertions of their own in the base file; a pass that restyles
"inserted" text must leave those as they are."""
import zipfile
from lxml import etree

INS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ins"
who = lambda e: tuple(e.get(INS[:-3] + k) for k in ("author", "date", "id"))   # redline gives every run the same date and takes ids above those of the base


def ours(base=None):
    """A test for a w:ins element: True when the base file does not hold this very insertion."""
    if not base:
        return lambda e: e is not None
    with zipfile.ZipFile(base) as z:
        theirs = {who(e) for e in etree.fromstring(z.read("word/document.xml")).iter(INS)}
    return lambda e: e is not None and who(e) not in theirs
