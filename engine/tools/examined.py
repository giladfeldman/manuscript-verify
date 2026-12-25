"""WHICH PARAGRAPHS a run actually extracted a candidate from: the unit of coverage.

WHY THIS EXISTS
    A candidate count tells "found nothing" from "looked at nothing" only for a WHOLE
    CHECK. A check that examined a few dozen of a document's thousand paragraphs has a
    non-zero count and is therefore invisible to it; most of a manuscript may be table
    cells that nothing ever read. The missing unit is WHERE.

THE DEFINITION, AND WHY IT IS NOT "DID A LOOP TOUCH IT"
    Every deterministic checker already iterates every paragraph. Counting that as
    coverage would report 100% for any run, which is worse than reporting nothing. A `for`
    loop is not an examination.

    So a paragraph counts as EXAMINED when some check ANSWERED ABOUT IT, and for most
    checks the evidence of that is a CANDIDATE extracted from it: a statistic to test, a
    caption to match, a link to resolve, a cell to add up. That is the same event
    `Findings.ran()` counts; this module adds the paragraph it happened in.

    An emitter that cannot say which paragraph a candidate came from passes `None`, and
    the candidate is counted for the check and NOT for coverage: an honest under-count
    rather than a guess.

A PROSE CHECK ANSWERS WITHOUT EXTRACTING ANYTHING
    "Check C examined paragraph P and raised nothing" can be used to refute a finding
    from another source. For a check whose question is about the author's WORDS (`et al`,
    `&`, `was significant`, `leads to`, `no effect`), a paragraph it read and did not
    match is a paragraph it ANSWERED.

    `Findings.read(check, para)` is that event, and it deliberately does NOT touch the
    candidate counter: a check with zero candidates is reported as having examined
    nothing, and a fall to zero is how a regex that has stopped matching is seen at all.

    **THIS IS NOT "A FOR LOOP IS AN EXAMINATION".**

      - an OBJECT check, one that must first PARSE a quantity out of the paragraph,
        records only where it parsed one. A paragraph holding no statistic was never in
        its scope, and recording it manufactures a silence that blocks a real finding.
      - a PROSE check records the paragraph, EXCEPT where it declined to answer: where
        its own note hands the class to another check, or where a document-wide licence
        switched it off.
"""


def to_ranges(indices):
    """A set of paragraph indices as sorted inclusive [lo, hi] pairs.

    Ranges rather than a list because a 2 680-paragraph supplementary produces a JSON
    field nobody can read, and the thing a reader wants from it — WHERE the holes are —
    is exactly what a range list shows and a flat list hides.
    """
    out = []
    for i in sorted(set(int(x) for x in indices)):
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def from_ranges(ranges):
    """The inverse. A malformed entry is SKIPPED rather than crashing the gate — a stage
    whose JSON is unreadable must be reported as not declaring coverage, which is what the
    caller does with an empty result, not kill the run that would have said so."""
    out = set()
    for r in ranges or []:
        try:
            lo, hi = int(r[0]), int(r[1])
        except (TypeError, ValueError, IndexError):                  # pragma: no cover
            continue
        if hi >= lo:
            out.update(range(lo, hi + 1))
    return out


class Examined:
    """Per-check sets of paragraph indices, and the union.

    Held beside `Findings.checked` rather than inside it because the two answer different
    questions and one of them already has a meaning every baseline depends on: `checked`
    is HOW MANY candidates, this is WHERE. Merging them would change the candidate
    arithmetic every stage's regression baseline pins.
    """

    def __init__(self):
        self.by_check = {}
        # WHERE A CANDIDATE WAS ACTUALLY EXTRACTED: a strict subset of `by_check`, and the
        # one a coverage FLOOR is measured against.
        #
        # Once prose checks record every paragraph they read, together they drive the
        # union to about 100% of the document, so a floor measured on it would pass even if
        # a stage stopped examining tables entirely. Two facts, two sets: "did this check
        # ANSWER here" reads `by_check`; the floor wants "did anything actually PARSE this
        # paragraph" and reads this. Neither can be inflated into the other.
        self.extracted_by_check = {}
        # Candidates whose paragraph the emitter could not name. Counted, never guessed:
        # attributing one to paragraph 0 would credit coverage to a paragraph nothing read.
        self.unplaced = 0

    def saw(self, check, para, extracted=True):
        """Record that `check` answered about paragraph `para`.

        `extracted=False` is a PROSE check reporting that it read the paragraph and pulled
        nothing out of it — an answer, and not an extraction. See the module docstring.
        """
        if not isinstance(para, int) or isinstance(para, bool) or para < 0:
            if extracted:
                self.unplaced += 1
            return
        self.by_check.setdefault(check, set()).add(para)
        if extracted:
            self.extracted_by_check.setdefault(check, set()).add(para)

    def union(self):
        out = set()
        for s in self.by_check.values():
            out |= s
        return out

    def ranges(self, extracted_only=False):
        """`{check: [[lo, hi], ...]}` — the JSON shape of the coverage report."""
        src = self.extracted_by_check if extracted_only else self.by_check
        return {c: to_ranges(s) for c, s in sorted(src.items())}

    def payload(self):
        """The whole declaration, so a stage writes ONE key and cannot write half of it.

        `unplaced` travels with the ranges deliberately. Shipping the ranges alone would
        let a stage that could place none of its candidates report an empty coverage set
        that reads identically to a stage that examined nothing — and those are different
        facts, which is the distinction this whole module exists to keep.

        `extracted_by_check` travels for the same reason one level down: it is what the
        coverage FLOOR is measured against, and a stage that shipped only `by_check` would
        let a blanket prose sweep satisfy a floor about what was parsed.
        """
        return {"by_check": self.ranges(), "unplaced": self.unplaced,
                "extracted_by_check": self.ranges(extracted_only=True)}
