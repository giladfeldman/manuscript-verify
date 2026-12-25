"""The rule that makes "never guess" and "actually fix it" compatible.

WHY THIS EXISTS
    A checker can be right that it must not invent a value (a relabelled confidence
    interval IS a false sentence) and then stop at "so propose nothing" without asking
    where the right value comes from. The review copy then holds comments instead of
    tracked changes, and every test stays green.

THE RULE
    An edit that sets `replace` MUST carry `source`, `source_ref` and `source_quote`, or
    the run refuses. A correction ships only if it can quote where its value came from.
    A finding whose correct value is not determinate keeps `replace: None` and travels as
    a comment.

TWO GATES, BECAUSE DECLARING PROVENANCE IS NOT HAVING IT
    `problems()` is structural: the fields are there, non-empty, and shaped like a
    citation. It is cheap, it always runs, and on its own it is weak: an emitter that
    formats a plausible file name and a plausible row satisfies every line of it while
    writing an invented number into an author's manuscript.

    `unquoted()` is the one that means something: it OPENS the file the edit cites and
    requires the quote to be in it, on the line the citation names. A citation whose file
    cannot be read is REPORTED, never skipped: "the tool could not see it" is not
    evidence the value is right.
"""
import collections
import os
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

# The house rules' vocabulary. A LEAF MODULE: `housestyle` imports nothing from here, so
# both directions of one rule can share one definition without a cycle. See `house_rules`.
import housestyle

# Where a corrected value is allowed to have come from.
#   analysis  — a computed reference value (ref-*.csv, the knitted manuscript)
#   document  — the manuscript itself, elsewhere (a table cell the prose contradicts)
#   external  — a source outside the package (the target article, a reference entry)
#   judgement — the model's own reading. Layers 3-5 only, and it must name alternatives.
SOURCES = ("analysis", "document", "external", "judgement")

REQUIRED = ("source", "source_ref", "source_quote")

# THE LAYERS, AND THEREFORE THE WORD REVISION AUTHORS. Numerically prefixed so Word's
# alphabetical author filter presents them in the order the author should work them: the
# corrections they can accept in bulk first, the judgements they have to weigh last.
#
# A CLOSED VOCABULARY, because a layer name that does not exist does not fail — it silently
# mints another collaborator in the Review pane, and an author filtering by
# `1-numbers-certain` then accepts a set with a hole in it and never learns there was one.
#
# 1-2 are CODE: deterministic checkers with an external source.
# 3-5 are AUTHORED: the model's reading, fed through the same merge -> redline ->
#     preservation path. Same delivery, different epistemic status, and the layer name is
#     the only thing that keeps "the pipeline found it" and "Claude thinks this reads
#     better" from blurring into one claim.
LAYERS = (
    # `0-` SO WORD'S ALPHABETICAL AUTHOR FILTER PUTS IT FIRST: one comment at the head of
    # each document saying what the copy holds. It is the ONE layer no emitter may write:
    # `redline.summary_lines` composes it from what the file actually carries, because a
    # summary assembled upstream describes the edits that were SENT.
    "0-summary",               # the review copy's own contents; never a finding
    "1-numbers-certain",       # one determinate answer, from the analysis
    "1-numbers-adjudicate",    # real, and the correction is a CHOICE — every candidate
                               # ships and the comment asks which; only where no option can
                               # be written from evidence is it comment-only
    "1-coherence", "1-notation", "1-links", "1-prereg", "1-exhibits",
    # ---- each is a SEPARATE Word author because it is a separate decision the author
    # makes in bulk: a table-cell correction and a style correction are not weighed the
    # same way, and one filter has to be able to reach each of them.
    "1-tables",                # what a table's CELLS say — arithmetic, ranges, holes
    "1-apa7",                  # adherence to the submission's style guide
    "1-crosssection",          # abstract vs intro vs method vs results vs discussion
    "1-duplication",           # the same content twice, or in the wrong document
    "2-sources",               # the target article
    "2-references",            # a reference entry RESOLVED against Crossref/OpenAlex
    "3-overclaim", "4-argument", "4-tables", "5-prose",
    "6-consolidate",           # runs LAST, on top of every other layer
    # ---- layers for findings from a model review, which this machinery turns into
    # tracked changes. TWO AUTHORS AND NOT ONE: a value corrected against an analysis
    # output and a reading of the prose are not weighed the same way, and one layer would
    # make them indistinguishable in the Review pane.
    "7-model-correction",      # a value change with a line of a real file behind it
    "7-model-judgement",       # a reading; AUTHORED, so it owes its alternatives
)

# The AUTHORED layers: the model's reading, not a checker's finding. A correction here
# takes `source: judgement` and must name its alternatives; a correction anywhere else may
# not take `source: judgement` at all. Without that correspondence the layer name is a
# label anybody can put on anything, and an opinion arrives in `1-coherence` reading like
# something a rule decided.
#
# `6-consolidate` IS AUTHORED, and that is not a formality. Which of 28 tables merge into
# one, and which move to the supplementary, is a judgement about a journal's tolerance
# that no rule decides — so it owes the author the alternatives it rejected, exactly as
# `4-argument` does. The merged table's CONTENTS are copied from the author's own cells
# and are checkable; the DECISION is not, and the layer name has to say which is which.
AUTHORED = ("3-overclaim", "4-argument", "4-tables", "5-prose", "6-consolidate",
            # A MODEL ARM'S READING IS A READING WHOEVER PROMPTED IT. `7-model-judgement`
            # carries the prose and pre-registration findings of the review arms, so it
            # takes `source: judgement` and owes the author the reading it rejected — the
            # same contract `3-overclaim` has had since the layers existed. Its sibling
            # `7-model-correction` is NOT here: it may only ship a value with a file and a
            # line behind it, which is a checker's contract, not a reader's.
            "7-model-judgement")

# AN AUTHORED LAYER SOME OTHER TOOL WRITES, outside the chunk-the-prose driver: a layer that
# merges tables and emits whole blocks, and one that re-anchors findings a model review
# already made. Every authored layer is still written by something.
AUTHORED_ELSEWHERE = {"6-consolidate": "an external table-consolidation step",
                      "7-model-judgement": "an external model-review bridge"}

# Fields a finding carries through to its edit when it sets them. Named once, here, so a
# new one cannot be added to a checker and silently dropped at the emitter, the
# "write-only data" defect where every unit is correct and the feature is dead.
# `choice` / `option`: a finding with more than one writable repair emits one edit PER
# repair, and these two tie them into a group the author is asked to choose from.
# `missing_input` must be carried too: a gate reads it from the emitted YAML.
CARRIED = REQUIRED + ("alternatives", "layer", "derivation", "format",
                      "choice", "option", "missing_input")

#: The formatting view's own notation. It is a RENDERING of the document, never a
#: substring of it, and `problems` refuses any edit whose `find` or `replace` carries one.
#: Defined here because this gate binds every producer and must not depend on one.
VIEW_MARK = re.compile(r"\{/?(?:i|b|sup|sub)\}")

# Every numeric token, including the leading-dot form APA uses and scientific notation.
NUMBER = re.compile(r"-?\d*\.\d+(?:[eE][-+]?\d+)?|-?\d+(?:[eE][-+]?\d+)?")

# WHAT WORD PUTS IN THE FILE IS NOT WHAT THE REGEX AUTHOR TYPED. Word autocorrects a
# hyphen before a number into a real MINUS SIGN (U+2212), and `docxtext` does no
# normalisation, so `−.35` would tokenise as `.35` and a replacement that DROPPED the sign
# would compare equal. The same map coherence.py uses, one character to one character so
# offsets are unaffected.
MINUS = str.maketrans({"−": "-", "–": "-", "—": "-", "‑": "-"})


def _num(s):
    try:
        return Decimal(str(s))
    except (InvalidOperation, ValueError, ArithmeticError):      # pragma: no cover
        return None


def _values(text):
    """[(Decimal, printed_string)] for every number in `text`."""
    out = []
    for tok in NUMBER.findall((text or "").translate(MINUS)):
        d = _num(tok)
        if d is not None:
            out.append((d, tok))
    return out


def _rounds_to(source, printed):
    """Does `source` (a Decimal) become `printed` at the precision `printed` was written to?

    THE SOURCE IS ROUNDED BEFORE IT IS PUBLISHED, so a literal substring test cannot relate
    a correction to its evidence: `ref-anovas.csv` records `0.2157` and the manuscript's own
    precision makes the correction `.22`. Compare the way `numfmt` writes, HALF-UP on the
    decimal, so the check and the formatter agree about the digit.
    """
    places = max(0, -printed.as_tuple().exponent)
    # NEVER MORE DECIMALS THAN THE SOURCE HAS. Quantizing to MORE places never changes the
    # value, so `0.94` "rounded to three places" would pass as `0.940`, publishing a third
    # decimal nobody computed.
    if places > max(0, -source.as_tuple().exponent):
        return False
    try:
        return source.quantize(Decimal(1).scaleb(-places),
                               rounding=ROUND_HALF_UP) == printed
    except (InvalidOperation, ArithmeticError):                  # pragma: no cover
        return False


def carry(edit, row):
    """Copy a finding's provenance onto the edit that ships it. Returns the edit."""
    for k in CARRIED:
        if row.get(k) is not None:
            edit[k] = row[k]
    return edit


def _blank(v):
    """A key that is present and empty satisfies `in e` and proves nothing."""
    return not isinstance(v, str) or not v.strip()


def split_ref(source_ref):
    """`'ref-reliabilities.csv:BIF'` -> `('ref-reliabilities.csv', 'BIF')`.

    `rsplit`, NOT `split`: a Windows path carries a drive colon, and splitting on the
    first one would cite the file `C` at location `/folder/...`.
    """
    path, _, loc = str(source_ref).rpartition(":")
    return path, loc


# ---------------------------------------------------------------- the target style
#: The style this submission targets (APA 7): exact p-values (no `p < .01` or `p < .05`)
#: and confidence intervals at two decimals. A correction that fixes a wrong number and
#: writes a style error has moved the defect rather than removed it.

#: A confidence interval, not a citation bracket or a table reference: two NUMBERS separated
#: by a comma inside brackets. `[1]` and `[Table 3]` are neither.
CI_PAIR = re.compile(r"\[\s*(-?(?:\d+)?\.?\d+)\s*,\s*(-?(?:\d+)?\.?\d+)\s*\]")

#: `p < .001` is APA 7's single conventional inequality. Every other p is reported exactly.
P_INEQUALITY = re.compile(r"(?<![A-Za-z])p\s*([<>])\s*(0?\.\d+)")

# A statistic bounded by 1 in absolute value cannot carry a leading zero (APA 7 §6.36).
# The pattern matches the CORRECT form as well as the defective one, so `notation.py` can
# count opportunities rather than hits.
#
# BETA IS NOT BOUNDED BY 1: a standardised regression coefficient can routinely exceed 1
# when predictors are correlated, so `β = 0.53` is correct APA.
#
# IT LIVES HERE because two rules read it and this is the module the other one imports.
#
# THE DEGREES OF FREEDOM SIT BETWEEN THE SYMBOL AND THE OPERATOR (`r(215) = 0.21` is the
# ordinary APA form). The bracket is non-capturing, so the three groups are unchanged.
BOUNDED_BY_ONE = re.compile(
    r"\b(p|r|R2|alpha|α|η2p?|η2|ω2|φ|phi|Cramer's V|V)\s*(?:\([^)]{1,12}\))?"
    r"\s*([<>=]{1,2})\s*(0?\.\d+)")

#: The same rule inside an interval, where the statistic's name is not beside the number.
CI_LEADING_ZERO = re.compile(r"^-?0\.\d+$")


def _dp(tok):
    return len(tok.split(".")[1]) if "." in tok else 0


def apa_style(replace, find=None):
    """Every APA-7 violation a proposed replacement INTRODUCES, as human-readable strings.

    Empty means the correction conforms. Called from `problems`, which runs on EVERY edit,
    so this binds the authored layers too.

    INTRODUCES, NOT CONTAINS. Evidence outranks style: an authored prose edit rewriting a
    sentence that already prints `[0, .22]` must carry that interval through UNCHANGED,
    because an authored layer may not touch a number. So a pair already present in the
    text being replaced is the DOCUMENT's style defect, corrected by the style layer.
    """
    out = []
    carried = set(CI_PAIR.findall(find or ""))
    for lo, hi in CI_PAIR.findall(replace or ""):
        if (lo, hi) in carried:
            continue
        if _dp(lo) != 2 or _dp(hi) != 2:
            out.append(f"writes the interval [{lo}, {hi}], which is not two decimal places "
                       f"on both bounds. A confidence interval is one pair at one "
                       f"precision, and APA 7 for this submission is two decimals.")
    carried_p = set(P_INEQUALITY.findall(find or ""))
    for op, val in P_INEQUALITY.findall(replace or ""):
        if (op, val) in carried_p:
            continue
        if not (op == "<" and float(val) == 0.001):
            out.append(f"writes `p {op} {val}`. APA 7 reports EXACT p values; `p < .001` is "
                       f"the only conventional inequality. A correction that fixes a wrong "
                       f"number by writing a style error has moved the defect.")
    # THE THIRD RULE: no leading zero on a quantity bounded by 1.
    # `notation.check_leading_zero` finds the zeros ALREADY in the document; this refuses a
    # correction that writes one.
    carried_z = {m.group(0) for m in BOUNDED_BY_ONE.finditer(find or "")}
    for m in BOUNDED_BY_ONE.finditer(replace or ""):
        if m.group(0) in carried_z or not m.group(3).startswith("0"):
            continue
        out.append(f"writes `{m.group(0)}`. APA 7 §6.36 drops the leading zero on a "
                   f"quantity that cannot exceed 1, and `{m.group(1)}` is one.")
    carried_ci = set(CI_PAIR.findall(find or ""))
    for lo, hi in CI_PAIR.findall(replace or ""):
        if (lo, hi) in carried_ci:
            continue
        for tok in (lo, hi):
            if CI_LEADING_ZERO.match(tok):
                out.append(f"writes the interval bound `{tok}` with a leading zero. An "
                           f"interval printed to two decimals is bounded by 1 in every "
                           f"case this pipeline computes one for.")
    return out


def house_rules(replace, find=None):
    """Every significance construction a proposed replacement INTRODUCES, as strings.

    THE SIBLING OF `apa_style`, ONE BAND ABOVE IT. House rules outrank APA adherence:
    avoid significance language and write "[found/failed to find] support" instead. So a
    correction that fixes an APA decimal must not write "significant" back in.

    INTRODUCES, NOT CONTAINS, as `apa_style`: a construction the struck text already
    carried is the DOCUMENT's, owned by the check that finds it, and refusing it would
    discard a sound correction to punish a phrase the edit did not introduce.
    """
    return [f"writes {text!r} — {name}. the house rules rank above APA: the "
            f"manuscript avoids the significance verdict and says "
            f"{housestyle.REPAIR}. A correction that repairs style by writing the "
            f"construction back in has traded a smaller defect for a larger one."
            for name, text in housestyle.introduced(replace, find)]


# The key a producer records a settled house-rule collision under when it strips the
# `replace` that caused it. Named once, here, so the writer and the reader cannot disagree
# about its spelling.
COLLISION_KEY = "house_rule_collision"

#: The key a producer records a WORDING MERGE under when it strips the `replace` of an
#: option that said the same thing as the one that shipped. Separate from `COLLISION_KEY`,
#: which names a collision between two of the author's rules; folding them into one summary
#: block would describe every merged wording as a refused repair.
MERGED_KEY = "wording_only_merge"

#: The key a producer records a BEST-JUDGEMENT CHOICE under: options that said DIFFERENT
#: things where nothing decided, settled anyway because a stack of competing tracked
#: changes never ships. Distinct from both keys above: folding it into either would
#: describe a real disagreement as an equivalence.
CHOSEN_KEY = "best_judgement_choice"

#: The key a producer records a COMPOSITION under when the repairs it folded into one edit
#: do not state the same numbers. It names no disagreement (every repair ships), but the
#: head of the document must say it, or the author reads one revision and never learns
#: that a number a few words away was changed too.
COMPOSED_KEY = "composed_values"


def inserted_text(spec):
    """Every string a block INSERT puts into the document: paragraphs and table cells.

    ONE READER FOR BOTH DIRECTIONS. `problems` refuses an insert that breaks a house rule
    and `house_rule_collisions` names it in the head summary, so both must agree about
    what an insert contains, including table rows and bare string items.
    """
    if not isinstance(spec, dict) or spec.get("op") != "insert":
        return []
    out = []
    for blk in (spec.get("content") or []):
        if isinstance(blk, str):
            out.append(blk)
        elif isinstance(blk, dict):
            # DISPATCH BY `type`, EXACTLY AS `redline` RENDERS: judging a table item by a
            # `text` field that is never rendered would refuse a valid table.
            if blk.get("type") == "table":
                for row in (blk.get("rows") or []):
                    if isinstance(row, (list, tuple)):
                        out += [c for c in row if isinstance(c, str)]
            elif isinstance(blk.get("text"), str):
                out.append(blk["text"])
    return out


def house_rule_collisions(edits):
    """[(edit id, construction name, the phrase)] for every edit `house_rules` refuses.

    A collision between two house rules is settled by their ranking AND flagged: it is
    named at the head of the document, with the phrase that caused it.

    STRUCTURED, NOT PARSED BACK OUT OF THE REFUSAL SENTENCE. This asks `housestyle` the
    same question `problems` asked; nothing about an id's spelling or a message's wording
    can misdirect it.
    """
    # THE RECORDED ROWS ARE DEDUPED ON (id, construction, phrase); the live ones are not.
    # One finding can have several repairs refused for the SAME construction — the rung
    # offers more than one substitution — and the first shipped run listed
    # `MODEL-OPEN-FRESH-F-054 — would have written 'non-significant'` twice in the head
    # summary. A banner that repeats itself reads like two defects and makes the author look
    # for a second one that is not there. That is an accumulation artefact and it is
    # DIFFERENT from two occurrences inside one replacement, which are two real defects and
    # are left alone below.
    out, seen = [], set()
    for e in edits:
        if not isinstance(e, dict):
            continue
        if isinstance(e.get("replace"), str):
            # NOT DEDUPED HERE. `introduced` already suppresses one SPAN matched by two
            # patterns; two matches that survive it are two places and two defects.
            for name, text in housestyle.introduced(e["replace"], e.get("find")):
                out.append((e.get("id", "<no id>"), name, text))
            continue
        # A BLOCK INSERT IS A CHANGE THE AUTHOR READS LIKE ANY OTHER. It has no `replace`,
        # and nothing to carry through (an inserted paragraph replaces nothing), so the
        # text is judged absolutely, with no `find`.
        for txt in inserted_text(e.get("block")):
            for name, text in housestyle.introduced(txt):
                got = (e.get("id", "<no id>"), name, text)
                if got not in seen:
                    seen.add(got)
                    out.append(got)
        # THE COLLISION SURVIVES THE DOWNGRADE THAT REMOVES ITS EVIDENCE: a producer that
        # refuses an edit strips `replace` before writing, so it records the collision
        # under this key and this reads it back.
        for row in (e.get(COLLISION_KEY) or []):
            if isinstance(row, (list, tuple)) and len(row) == 2:
                got = (e.get("id", "<no id>"), str(row[0]), str(row[1]))
                if got not in seen:
                    seen.add(got)
                    out.append(got)
    return out



def _layer_and_source_agree(eid, e):
    """THE LAYER AND THE SOURCE MUST AGREE, IN BOTH DIRECTIONS, for a comment too.

    A tool finding and a model's reading must never blur into one claim, and the layer
    name only tells them apart if something enforces the pairing.

    ONE COPY, CALLED FROM BOTH PATHS, so that comment-only findings are checked as well.
    """
    out = []
    layers = [x for x in str(e.get("layer") or "").split("+") if x]
    authored = [x for x in layers if x in AUTHORED]
    src = e.get("source")
    if src == "judgement" and layers and not authored:
        out.append(f"{eid}: `source: judgement` in layer {e.get('layer')!r}. A reading is "
                   f"only allowed to ship in an authored layer "
                   f"({', '.join(AUTHORED)}), where the layer name says what it is.")
    # `not _blank(src)`: many comments declare no source at all, and requiring one would refuse every document. The rule is about what a
    # finding CLAIMS, not about forcing it to claim something.
    if authored and not _blank(src) and src != "judgement":
        out.append(f"{eid}: layer {e.get('layer')!r} is authored, so its findings take "
                   f"`source: judgement` and must name their alternatives. "
                   f"{src!r} would arrive reading like a computed correction.")
    # SCOPED TO A DECLARED JUDGEMENT, not to the layer. An authored layer may also just
    # RAISE A QUESTION — nothing is asserted, nothing is changed, and there is no rejected
    # reading to name. But once a finding declares `source: judgement` it is claiming a
    # reading the author has to WEIGH, and it owes them the readings it rejected whether or
    # not it proposes replacement text. The first version of this guard required
    # alternatives from every authored finding and two existing tests refused it: they were
    # right, and the distinction they were protecting is question versus claim.
    if authored and src == "judgement" and _blank(e.get("alternatives")):
        out.append(f"{eid}: layer {e.get('layer')!r} declares `source: judgement` and "
                   f"names no `alternatives`. A reading the author has to weigh owes them "
                   f"the readings it rejected, whether or not it proposes replacement "
                   f"text — without them there is nothing to push back on.")
    return out


def _choice_problems(eid, e):
    """The shape of one alternative repair.

    A finding with more than one candidate repair ships EVERY one of them as its own
    tracked change. The members of one such set carry the same `choice` (the group id) and
    each its own `option` (what THIS one does, in one line), and the comment on each names
    the whole set and asks the author to accept exactly one.

    THE THIRD RULE IS THE ONE THAT MATTERS. An "option" carrying no `replace`, no `block`
    and no `format` is a bare comment wearing the word that says it is not one, and it
    costs an emitter nothing to label a comment an alternative.
    """
    choice, option = e.get("choice"), e.get("option")
    if _blank(choice) and _blank(option):
        return []
    if _blank(choice):
        return [f"{eid}: names an `option` ({option!r}) and no `choice` group. An "
                f"alternative with nothing to be an alternative TO would reach the author "
                f"as a comment asking them to choose between one thing."]
    if _blank(option):
        return [f"{eid}: is in `choice` group {choice!r} and names no `option`. Two "
                f"tracked changes over one finding, neither saying which is which, is "
                f"worse than one: the author cannot tell what they are choosing between."]
    if e.get("replace") is None and not e.get("block") and not e.get("format"):
        return [f"{eid}: is an option in {choice!r} and proposes no change. An option "
                f"that changes nothing is a bare instruction under the word "
                f"that says it is not one — if no repair can be written for this "
                f"candidate, it is not an option and does not travel as one."]
    # A `format` OPTION IS NOT DELIVERABLE AS A CHOICE. A choice is written as a single
    # `w:del` over the shared text and one `w:ins` per answer; a formatting operation
    # writes a `w:rPrChange` and has no insertion to contribute, so it would be downgraded
    # while the comment says every option is proposed. There is no markup for two competing
    # restyles of one span, so it is refused here.
    if e.get("replace") is None and not e.get("block") and e.get("format"):
        return [f"{eid}: is an option in {choice!r} and proposes only a `format` change. "
                f"A choice ships as ONE deletion with one insertion per answer, "
                f"and a formatting revision has no insertion to offer — the second "
                f"member would reach the author as a comment under a note promising it "
                f"is a tracked change. Ship the formatting repair on its own instead."]
    return []


def close_broken_choices(edits):
    """A `choice` group that lost a member stops being a choice, together. Returns the
    names of the groups it closed, so the run can say so.

    WHY AN EMITTER MUST CALL THIS. Between building the rows and writing the edits, two
    things can take a member out of a group:

      * the anchor cannot be found at all, and the row is reported REPORT-ONLY;
      * `docxtext.Anchors._relocate` re-anchors it and, correctly, strips its `replace`
        and its `block`, because the span the repair was computed against is not there.

    Either way the survivor's comment would tell the author to choose between two things,
    one of which is nowhere in their file. The surviving member KEEPS ITS REPAIR (it is
    valid on its own) and loses only the group framing, with a sentence saying the
    alternative could not be placed.
    """
    live = collections.Counter(
        e.get("choice") for e in edits
        if e.get("choice") and (e.get("replace") is not None or e.get("block")
                                or e.get("format")))
    seen = {e.get("choice") for e in edits if e.get("choice")}
    broken = sorted(g for g in seen if live[g] < 2)
    for e in edits:
        if e.get("choice") in broken:
            e.pop("choice", None)
            lost = e.pop("option", None)
            e["remedy"] = (
                f"{e.get('remedy', '')} [The other repair(s) this finding could offer "
                f"could not be placed in this document, so this one travels alone rather "
                f"than as a choice"
                + (f"; this one is: {lost}" if lost else "") + ".]").strip()
    return broken


def problems(edits):
    """Structural refusals, one human-readable line each. Empty means nothing is missing.

    Runs against EVERY edit list, in redline (which writes the tracked change) and in
    the merge step (which is earlier and therefore cheaper to fail in).
    """
    out = []
    for e in edits:
        eid = e.get("id", "<no id>")
        out += _choice_problems(eid, e)
        # A FORMATTING-VIEW MARK MAY NEVER REACH THE MANUSCRIPT. The formatting view renders
        # an italic run as `{i}η{/i}` and a superscript as `{sup}2{/sup}` so a reviewer
        # can see formatting. Those tokens are NOT in the author's document, and a
        # replacement carrying one writes them in as literal characters. The check belongs
        # HERE, at the gate every producer goes through.
        for field in ("replace", "find"):
            v = e.get(field)
            if isinstance(v, str) and VIEW_MARK.search(v):
                out.append(
                    f"{eid}: `{field}` carries a formatting-view mark "
                    f"({VIEW_MARK.search(v).group(0)!r}). That notation belongs to "
                    f"the formatting view's rendering of the document and is not IN the "
                    f"document — writing it into the manuscript inserts literal braces, "
                    f"and matching on it anchors nowhere.")
        # THE LAYER IS CHECKED WHETHER OR NOT THE EDIT PROPOSES A CHANGE. An unfilterable
        # comment is exactly as lost to the author as an unfilterable correction, and
        # both arrive through the same author-name column in Word.
        if _blank(e.get("layer")):
            # AN ABSENT LAYER IS NOT A SAFER STATE THAN A WRONG ONE: an edit without one
            # ships under a fallback Word author that no accept plan lists, so accepting
            # layer by layer would silently leave it behind.
            out.append(f"{eid}: names no `layer`. The layer is the Word revision author "
                       f"and the row an accept plan lists it under; an edit without one "
                       f"reaches the document and not the page the author works from. "
                       f"One of: {', '.join(LAYERS)}.")
        else:
            # `+` is the merge step joining two agreeing layers — the corroboration case,
            # and the one most worth keeping visible. It is not a typo.
            unknown = [x for x in str(e["layer"]).split("+") if x not in LAYERS]
            if unknown:
                out.append(f"{eid}: `layer` names {', '.join(repr(u) for u in unknown)}, "
                           f"which is not a layer. Known: {', '.join(LAYERS)}.")
        # A BLOCK EDIT IS A CHANGE TO THE MANUSCRIPT AND IS SOURCED LIKE ONE. It deletes or
        # inserts whole paragraphs or tables. It also gets its own shape check: a spec
        # naming no operation, or an insertion carrying nothing, silently does nothing.
        # `is not None`, NOT TRUTHINESS: every row carries `block: None`, so ABSENT is
        # `None` and PRESENT-BUT-EMPTY is `{}`, which must not fall through to the text
        # edit path.
        if e.get("block") is not None:
            spec = e["block"] if isinstance(e["block"], dict) else None
            if spec is None:
                out.append(f"{eid}: `block` must be a mapping with an `op`, not "
                           f"{type(e['block']).__name__}.")
            elif spec.get("op") not in ("delete", "insert"):
                out.append(f"{eid}: `block.op` is {spec.get('op')!r}; it must be "
                           f"'delete' or 'insert'.")
            elif spec["op"] == "delete" and not str(spec.get("anchor", "")).strip():
                out.append(f"{eid}: a block deletion names no `anchor`, so there is "
                           f"nothing for redline to find and the edit would silently "
                           f"do nothing.")
            elif spec["op"] == "insert" and not spec.get("content"):
                out.append(f"{eid}: a block insertion carries no `content`. An edit that "
                           f"inserts nothing is a comment that claims to be a change.")
            # AND THE HOUSE RULES BIND THE LARGEST CHANGE THIS TOOL MAKES, TOO: a block
            # insert is styled like the smallest one. There is nothing to carry through,
            # so the text is checked absolutely, with no `find`.
            for txt in inserted_text(spec):
                for bad in house_rules(txt):
                    out.append(f"{eid}: the text it inserts {bad}")
            for k in REQUIRED:
                if _blank(e.get(k)):
                    out.append(f"{eid}: is a `block` edit and its `{k}` is missing or "
                               f"empty. Deleting or inserting whole paragraphs is the "
                               f"largest change this tool makes; it is sourced like the "
                               f"smallest one.")
            # AND SOURCED LIKE ONE ALL THE WAY DOWN: a block edit meets the same rules as a
            # text correction (layer/source pairing, a located `source_ref`, a known
            # `source`). A READING filed under a rule's layer would otherwise reach the
            # author looking like a checker's verdict.
            if not _blank(e.get("source")) and e["source"] not in SOURCES:
                out.append(f"{eid}: `source` is {e['source']!r}, which is not one of "
                           f"{', '.join(SOURCES)}.")
            if not _blank(e.get("source_ref")):
                _p, _loc = split_ref(e["source_ref"])
                if not _p.strip() or not _loc.strip():
                    out.append(f"{eid}: `source_ref` is {e['source_ref']!r}; it must be "
                               f"FILE:LOCATION (`ref-anovas.csv:14`, `p547.txt:3`) so the "
                               f"author can follow it to one place rather than search a "
                               f"whole file.")
            out += _layer_and_source_agree(eid, e)
            continue
        # `is not None`, NOT truthiness. `replace: ""` is a proposed DELETION — a change
        # to the author's manuscript like any other, and therefore sourced like any other.
        # Every seam in this project that tested `replace` for truthiness has shipped a
        # defect; this is that seam in the newest gate.
        if e.get("replace") is None:
            # A COMMENT IS CHECKED TOO.
            out += _layer_and_source_agree(eid, e)
            continue
        # BOTH A REPLACEMENT AND A RESTYLE IN ONE EDIT IS REFUSED, BECAUSE THE COMPOSITOR
        # PERFORMS ONLY THE FIRST: `format` would be silently dropped while the accept
        # plan promised it.
        if e.get("format"):
            out.append(f"{eid}: carries both a `replace` and a `format` operation. The "
                       f"compositor performs the replacement and drops the restyle, so "
                       f"one of the two would reach the author as a promise the document "
                       f"does not keep. Emit them as two findings.")
        for k in REQUIRED:
            if _blank(e.get(k)):
                out.append(f"{eid}: sets `replace` but its `{k}` is missing or empty. "
                           f"A value this tool cannot source is a value it may not write "
                           f"into an author's manuscript.")
        if any(_blank(e.get(k)) for k in REQUIRED):
            continue
        if e["source"] not in SOURCES:
            out.append(f"{eid}: `source` is {e['source']!r}, which is not one of "
                       f"{', '.join(SOURCES)}.")
        path, loc = split_ref(e["source_ref"])
        if not path.strip() or not loc.strip():
            # A bare filename is not a citation. Telling the author the value came from a
            # 400-row CSV and leaving them to search it is the `VERIFY YOURSELF` homework
            # defect returning under a new field name.
            out.append(f"{eid}: `source_ref` is {e['source_ref']!r}; it must be "
                       f"FILE:LOCATION (`ref-anovas.csv:14`, `p547.txt:3`) so the author "
                       f"can follow it to one place rather than search a whole file.")
        # THE LAYER AND THE SOURCE MUST AGREE, IN BOTH DIRECTIONS. Spec §3: "'The pipeline
        # found it' and 'Claude thinks this reads better' must never blur into one claim",
        # and the layer name only tells them apart if something enforces the pairing. A
        # judgement filed under `1-coherence` reaches the author looking like a rule's
        # verdict; an `analysis`-sourced correction filed under `3-overclaim` escapes the
        # ALTERNATIVES requirement that lets them push back on a reading.
        out += _layer_and_source_agree(eid, e)
        # A CHANGE THAT CHANGES NOTHING. `find == replace` is a tracked change the author
        # has to weigh and accept to arrive back where they started, and is always an
        # emitter defect.
        if e["replace"] == e.get("find"):
            out.append(f"{eid}: proposes to replace {e['find']!r} with itself. A tracked "
                       f"change that changes nothing is an emitter defect, not a finding.")
        # THE TARGET STYLE, ON EVERY CORRECTION, IN EVERY LAYER. `problems` runs in
        # `the merge step` and again in `redline`, so binding the style here is what makes it cover
        # the AUTHORED layers — which is where `[.0003, .39]` came from. A correction that
        # removes a wrong number and writes a style error has moved the defect, not fixed
        # it, and it does so inside a layer the accept plan calls safe to take as a block.
        for bad in apa_style(e["replace"], e.get("find")):
            out.append(f"{eid}: {bad}")
        # AND THE HOUSE RULES, WHICH OUTRANK THE STYLE ABOVE. The call sits immediately
        # after `apa_style` so a reader can see which one wins: an APA correction that
        # writes `significant` back into the sentence is refused here.
        for bad in house_rules(e["replace"], e.get("find")):
            out.append(f"{eid}: {bad}")
        # DOES THE CORRECTION FOLLOW FROM THE THING IT QUOTES? `unquoted` confirms the
        # quote is really in the cited file and stops there, so an edit could cite a
        # genuine line and write a number that line does not support — the citation is
        # real, the correction is not, and every gate passes. Every value the replacement
        # INTRODUCES must therefore either appear in the quote (at the precision the
        # correction prints it, because the source is rounded before it is published) or
        # the edit must say in one sentence how it was DERIVED. Computing a value is a
        # legitimate provenance; leaving it unexplained is not.
        if not _blank(e.get("source_quote")):
            have = [d for d, _ in _values(e["source_quote"])]
            had = {d for d, _ in _values(e.get("find") or "")}
            unsupported = [tok for d, tok in _values(e["replace"])
                           if d not in had and not any(_rounds_to(h, d) for h in have)]
            # THE `derivation` COVERS THE WHOLE REPLACEMENT OR IT COVERS NOTHING, so every
            # unsupported token is collected, AND THE DERIVATION MUST NAME EVERY VALUE IT
            # COVERS: free text explaining one number cannot license the rest of the
            # string.
            derivation = e.get("derivation") or ""
            unnamed = [t for t in unsupported
                       if not _found(t, derivation.translate(MINUS))]
            if unnamed:
                out.append(
                    f"{eid}: writes {', '.join(repr(t) for t in unnamed)}, which is "
                    f"neither in the text it replaces, nor in the source it quotes "
                    f"({e['source_quote'][:70]!r}), nor named in its `derivation`. A "
                    f"correction whose value cannot be found in its own evidence must say "
                    f"how it was computed, and say it about THAT value.")
    return out


# Formats whose BYTES are not their text. A .docx is a zip; a .pdf holds its sentences in
# compressed content streams. Both can decode as UTF-8 by accident — `%PDF-1.4` is ASCII —
# and then a search for a sentence they really do print comes back empty. Reporting that as
# "the source does not say it" is the circular check independent checking forbids: the tool's
# inability to see something is not evidence the thing is absent. Decide by FORMAT, so the
# refusal names the reason it is actually true.
BINARY_MAGIC = (b"%PDF", b"PK\x03\x04", b"\xd0\xcf\x11\xe0")


def _read(path):
    """The file's lines, or None when this tool cannot read it as text.

    Returning None rather than raising matters: the caller must be able to tell "the
    quote is absent" from "I could not look", and report them as different facts.
    """
    try:
        with open(path, "rb") as f:
            head = f.read(8)
        if any(head.startswith(m) for m in BINARY_MAGIC) or b"\0" in head:
            return None
        with open(path, encoding="utf-8") as f:
            # `split("\n")`, NOT `splitlines()`. A CITATION IS WRITTEN BY ONE MODULE AND
            # CHECKED BY THIS ONE, so "line 64" has to mean the same thing: `csv.reader`
            # counts \r \n \r\n only, while `splitlines()` also breaks on vertical tab,
            # form feed and others. Universal newlines have already turned \r\n and \r
            # into \n by here.
            text = f.read()
            lines = text.split("\n")
            if lines and lines[-1] == "":
                lines.pop()
            return lines
    except (OSError, UnicodeDecodeError):
        return None


# `main.docx:para 42` — the paragraph index every emitter already carries in its `para`
# field, so a citation the tool writes and a citation a human reads are the same thing.
PARA_LOC = re.compile(r"^\s*(?:p|para|paragraph)\s*(\d+)\s*$", re.I)


def _document_problem(eid, ref, loc, quote, paras):
    """Verify a correction whose source is THE MANUSCRIPT ITSELF.

    Not every correction takes its value from an external file: a misspelled platform name
    comes from the document's own dominant spelling, and a proxied DOI's real address is
    inside the proxied URL. Those are real provenance, checkable against the very document
    being edited.
    """
    if paras is None:
        return (f"{eid}: `source: document` cites {ref!r}, but no document was supplied "
                f"to check it against. Never-verified must not read as verified.")
    m = PARA_LOC.match(loc)
    if m:
        i = int(m.group(1))
        # `_found`, NOT `in`: a bare numeric quote is a substring of a longer number
        # (`"0.94"` inside `"0.9412"`), for document-sourced citations too.
        if not (0 <= i < len(paras)) or not _found(quote, paras[i]):
            return (f"{eid}: {quote!r} is not in para {i} of {ref!r}"
                    + ("" if 0 <= i < len(paras) else " (past the end of the document)")
                    + ". A citation the author cannot follow to one place is the homework "
                      "the comment format exists to delete.")
        return None
    if not any(_found(quote, p) for p in paras):
        return (f"{eid}: {quote!r} is not in {ref!r}. The correction claims the manuscript "
                f"says something it does not.")
    return None


def unquoted(edits, root, paras=None):
    """Every cited quote this tool could not confirm is verbatim in the source it names.

    `root` is the directory `source_ref` paths are relative to; `paras` is the edited
    document's paragraph text, which is what a `source: document` citation resolves
    against. An entry in the returned list is a refusal, INCLUDING the "could not read it"
    case: a PDF's bytes do not contain its sentences, so a correction sourced from the
    target article must cite the extracted page text the pipeline keeps beside it — which
    the author can open too. Treating unreadable as clean is the exact circular check the
    rule on sources forbids.
    """
    out = []
    for e in edits:
        # A BLOCK EDIT IS CHECKED HERE TOO. It has no `replace`, so the original condition
        # skipped it — and the quote-is-really-in-the-file half is the one that means
        # something: a merged table or a fetched reference entry is content this tool is
        # putting into a manuscript, and "declaring provenance is not having it" applies
        # with more force there than to a two-character statistic, not less.
        if ((e.get("replace") is None and not e.get("block"))
                or any(_blank(e.get(k)) for k in REQUIRED)):
            continue          # `problems()` owns those; do not report one fault twice
        ref, loc = split_ref(e["source_ref"])
        eid, quote = e.get("id", "<no id>"), e["source_quote"]
        # THE DOCUMENT IS RESOLVED AS THE DOCUMENT, NEVER AS A PATH UNDER `root`. Falling
        # through to the file branch would let a manuscript-sourced quote be "confirmed"
        # by any file that happened to share the name, and — worse — a value could source
        # itself from the very sentence it is correcting if that sentence were on disk.
        if e["source"] in ("document", "judgement"):
            bad = _document_problem(eid, ref, loc, quote, paras)
            if bad:
                out.append(bad)
            continue
        # THE ROOT IS A BOUNDARY. `--source-root` is the scope every citation is resolved
        # against, so an absolute path or a `..` must not walk out of it: resolve, then
        # require the result to be inside.
        path = os.path.abspath(ref if os.path.isabs(ref) else os.path.join(root, ref))
        base = os.path.abspath(root)
        if os.path.commonpath([base, path]) != base:
            out.append(f"{eid}: cites {ref!r}, which resolves outside the source root "
                       f"{root!r}. A citation the package does not contain is one nobody "
                       f"reviewing the package can follow.")
            continue
        if not os.path.isfile(path):
            out.append(f"{eid}: cites {ref!r}, which does not exist under {root!r}. "
                       f"An unfollowable citation is not provenance.")
            continue
        lines = _read(path)
        if lines is None:
            out.append(f"{eid}: could not read {ref!r} as text, so its quote was NOT "
                       f"checked. Cite the extracted text this pipeline keeps beside the "
                       f"source, not the binary — an unreadable citation must never pass "
                       f"as a verified one.")
            continue
        if loc.strip().isdigit():
            n = int(loc)
            # A numeric locator is a PROMISE ABOUT THAT LINE. A quote that is somewhere in
            # a 400-row file is exactly the homework the format change exists to delete.
            if not (1 <= n <= len(lines)) or not _found(quote, lines[n - 1]):
                out.append(f"{eid}: {quote!r} is not on line {n} of {ref!r} "
                           f"({'past the end of the file' if n > len(lines) else 'that line reads ' + repr(lines[n - 1][:80])}).")
            continue
        # A NON-NUMERIC LOCATOR IS STILL A LOCATOR. `file.csv:NAME` names a row, so when the
        # locator occurs in the file the quote must be on a line that carries it, or a
        # citation to the WRONG ROW would verify against the right one.
        marked = [ln for ln in lines if loc.strip() and loc.strip() in ln]
        if marked and not any(_found(quote, ln) for ln in marked):
            out.append(f"{eid}: {quote!r} is not in any line of {ref!r} carrying "
                       f"{loc.strip()!r} — the location the citation names. It occurs "
                       f"elsewhere in the file, which is not what the citation says.")
            continue
        if not any(_found(quote, ln) for ln in lines):
            out.append(f"{eid}: {quote!r} is not in {ref!r}. The correction claims a "
                       f"source that does not say it.")
    return out


def _found(quote, line):
    """Is `quote` in `line` as its own token, when the quote is a bare number?

    A NUMBER IS A SUBSTRING OF A LONGER NUMBER: `"0.94"` occurs inside `"0.9412"`. Only
    bare numeric quotes need the boundary; a quoted sentence or CSV row is unambiguous,
    and demanding boundaries there would refuse a legitimate mid-field quote.
    """
    q = quote.strip()
    if not NUMBER.fullmatch(q):
        return quote in line
    for m in re.finditer(re.escape(q), line):
        before = line[m.start() - 1] if m.start() else " "
        after = line[m.end()] if m.end() < len(line) else " "
        if not (before.isdigit() or before == "." or after.isdigit() or after == "."):
            return True
    return False


def merged_wordings(edits):
    """[(edit id, the option that shipped, the phrasing that did not)] for every option a
    producer folded away as saying the same thing.

    A wording merge IS a settlement made on the author's behalf, so it is named at the
    head of the document with the phrasing that was dropped, or they cannot overrule it.

    STRUCTURED AND READ BACK, never recomputed: the merge strips `replace` when it
    decides, so nothing downstream could reconstruct it.
    """
    out, seen = [], set()
    for e in edits:
        if not isinstance(e, dict):
            continue
        for row in (e.get(MERGED_KEY) or []):
            if isinstance(row, (list, tuple)) and len(row) == 2:
                got = (e.get("id", "<no id>"), str(row[0]), str(row[1]))
                if got not in seen:
                    seen.add(got)
                    out.append(got)
    return out


def chosen_readings(edits):
    """[(edit id, the reading that shipped, the reading that did not, "value"/"reading")].

    The tracked change carries the best solution on judgement; where there is uncertainty
    the other options are shown to the author.

    THE FOURTH FIELD MATTERS. A merge folds readings that AGREE; this folds readings that
    DISAGREE, and where they disagree about a NUMBER the pipeline has settled something it
    cannot know, which must not be reported in the same words as a spacing merge.

    STRUCTURED AND READ BACK, never recomputed.
    """
    out, seen = [], set()
    for e in edits:
        if not isinstance(e, dict):
            continue
        for row in (e.get(CHOSEN_KEY) or []):
            if isinstance(row, (list, tuple)) and len(row) == 3:
                got = (e.get("id", "<no id>"), str(row[0]), str(row[1]), str(row[2]))
                if got not in seen:
                    seen.add(got)
                    out.append(got)
    return out


def composed_values(edits):
    """[(carrier id, folded id, the reading it contributed)] for every composition that
    moved MORE THAN ONE distinct set of numbers into one tracked change.

    Two repairs changing two different values inside one sentence compose into a
    replacement neither of them wrote, and the head of the document must say so.

    NOT EVERY COMPOSITION, on purpose: two form fixes folded together would be noise, so
    the filter is that the folded repairs state DIFFERENT NUMBERS.
    """
    out, seen = [], set()
    for e in edits:
        if not isinstance(e, dict):
            continue
        for row in (e.get(COMPOSED_KEY) or []):
            if isinstance(row, (list, tuple)) and len(row) == 2:
                got = (e.get("id", "<no id>"), str(row[0]), str(row[1]))
                if got not in seen:
                    seen.add(got)
                    out.append(got)
    return out
