# Your task — find everything wrong with this submission

This package is about to be submitted. Read it the way the most careful, most sceptical
reviewer you can imagine would read it — one who actually opens the analysis output and the
original article instead of taking the manuscript's word for anything.

**Find the errors, the inconsistencies and the mistakes.** All of them, wherever they are,
of whatever kind. Nobody has told you what to look for and nobody has given you a checklist,
because a checklist finds the things somebody already thought of. Go deep. Go wide. Follow
what the documents themselves suggest is worth pulling on.

Some of what follows is a warning about how to think, not a list of what to check.

**The manuscript is a set of claims, not a source of truth.** Every number in it came from
somewhere. Find where, and check it. A number that is consistent everywhere in the manuscript
can still be wrong, because the manuscript could be consistently reporting the wrong thing.

**Read the documents against each other.** This package contains {{PACKAGE_DOCUMENTS}} that are supposed to describe one piece
of research. Wherever two of them say something about the same quantity, that is a place
where the truth is checkable.

**A replication has obligations an ordinary paper does not.** It committed in advance to
something. It reports on somebody else's finding. Both of those are checkable against
documents you have.

**Be as sceptical about what is missing as about what is present.** An analysis nobody
reports, a hypothesis that appears once and never again, a table with no reference to it in
the text, a claim in the discussion that no result supports — absence is harder to see than
error and is often more serious.

**Do not stop at the first layer.** Statistics have internal relationships that can be
checked without the data at all. Tables have arithmetic. Sample sizes have to reconcile.
Effect-size intervals belong to a particular confidence level. Reliability coefficients come
from particular items. Every one of those is a place a mistake can hide and still look fine.

**Judgement is welcome where you can support it** — an overclaim, an argument the results do
not carry, a framing that will mislead a reader. Mark it and say what makes you think so.
Judgement is not welcome as a substitute for checking.

## The one hard rule

**Everything you report must be backed by something in the package.** Quote the problem;
quote the evidence; name the file the evidence is in. If you cannot support it, either mark
its confidence `low` and say what would settle it, or leave it out. A confident wrong finding
costs the authors more than a missed one.

And where you can determine the correction, give it — `before -> after`. Do not tell the
authors to go and look something up that is sitting in the files you were given.

## Coverage

You will not check everything. Say plainly what you did check, what you did not, and what
stopped you. A reviewer who examined nothing must not read like a reviewer who found nothing.

# The package, the rules, and the output format

Everything below is identical for every reviewer of this package. Read it before the task
section that follows it.

## The package

Your workspace holds one academic submission and the materials it is supposed to agree with.
All files are UTF-8. **Everything you need is in the workspace. Do not read any file outside
it** — if something you want is missing, say so in the coverage section rather than looking
elsewhere or assuming what it contains.

```
{{WORKSPACE_TREE}}
```

**The `.txt` extractions carry `[para N]` locators.** `N` is the paragraph index in the
`.docx`, counting every paragraph including table cells. **Address every finding by that
index** — it is how your findings will be matched against other readings of the same
document.

## What counts as evidence

This is a scientific submission. A finding that cannot be checked is worse than no finding,
because someone will act on it.

- **Never assert a value that is not in one of these files.** If you believe a reported
  number is wrong, the correct value must be quoted from the analysis output, the raw data,
  the target article, or the pre-registration — with the file it came from.
- **Quote, do not paraphrase.** `quote` must be text copied out of the document, exactly.
- **A disagreement between two places in the package is a finding even when you cannot tell
  which side is right.** Say that you cannot tell, and give both.
- **If you cannot establish something, say so in `confidence` and in the coverage section.**
  An honest "not checked" is worth more than a guess.

## Rules for the repairs you write

- **Never rewrite a sentence whose value is credited to another work**, except to make it match that work. A
  replication describes the original in the original's words.
- **A pre-registered analysis is COMPLETED, never withdrawn.** Where one is missing or unlabelled, the repair is to
  report it, not to remove the hypothesis. Where a fact you would need is absent from the package, ask for that one fact.
- **A non-significant test is not evidence of no effect.** No repair may claim more than its evidence shows.
- **Every result needs a place in the Discussion or Conclusion.** Report one only where nothing about it appears there.
{{HOUSE_RULES}}
## Output — one YAML document, and nothing else after it

Write your findings to the file `FINDINGS.yaml` in your output directory if you can write
files; otherwise print the whole YAML as your final message. Use exactly these fields.

```yaml
findings:
  - id: F-001
    class: number          # number | cross-section | prereg | table | citation | apa | prose
    severity: must         # must | should | nice
    doc: main              # main | supplementary | both
    where: "para 559"      # paragraph index, plus a table/section name if it helps
    quote: "..."           # VERBATIM from the document
    claim: "..."           # one sentence: what is wrong
    evidence: "..."        # the value/text that establishes it, AND which file it is in
    fix: "..."             # the concrete correction: before -> after; or the question to ask
    confidence: high       # high | medium | low
coverage:
  examined: ["..."]        # which files you actually opened and worked through
  not_examined: ["..."]    # what you did not check, and why
  limits: "..."            # anything that stopped you
files_opened: ["..."]      # every path you read, verbatim
```

### The classes

| class | what belongs in it |
|---|---|
| `number` | a reported statistic disagrees with the analysis output, the data, or arithmetic |
| `cross-section` | two places in the package contradict each other (text vs table, main vs supplementary, abstract vs results) |
| `prereg` | a departure from the pre-registration, or a pre-registered analysis not reported |
| `table` | a table's structure, cells, notes, numbering, or cross-references |
| `citation` | in-text citation vs reference list, years, DOIs, links, attribution |
| `apa` | APA 7 form: notation, italics, decimals, p-value reporting, voice |
| `prose` | a claim the results do not support, an ambiguity, or a passage that misleads |

### Severity

`must` — the submission is wrong or self-contradictory and a reader would be misled.
`should` — a real defect that does not change a conclusion.
`nice` — form and polish.

**Do not pad and do not withhold.** Report every issue you can support, and no issue you
cannot. There is no target number.

### One repair per finding — the best one

`fix` carries **one** substitution, the one you judge best. Where a second repair is worth the authors' attention, put it
in `claim` as a sentence beginning *"Alternatively:"*; it reaches them as a comment, not as a second tracked change.
**Offer two repairs as equal only when you cannot tell which is better**, and say so in that sentence.
