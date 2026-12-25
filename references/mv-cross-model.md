# A second model on risky changes

Contents: What is checked by whom; Where the second opinion comes from; When to ask; The evidence pack; Deciding.

## What is checked by whom

1. **The findings of the reads** are checked by `python R second` (`mv-plain-reads.md`): another model opens the source files and
   judges every must-fix that you refute, downgrade or correct differently. This is part of every run.
2. **Everything else that is risky** is checked as described here: values you recomputed, analyses you wrote or recreated,
   paragraphs and tables you added, decisions in preparation mode.

You are one voice among others. The model that proposed a change does not get to confirm it.

## Where the second opinion comes from

- **Default: another Claude model through the `claude` command** (the setting `second_model`), or a fresh subagent of another
  model.
- **Optional: a model of another company**, through a command-line program that the user has installed and is logged in to. Ask
  first: the evidence pack then goes to another provider.
- Preparation mode deserves two rounds. The second asks: "Did the fixes arrive, and did they break anything?"

A call that gives the model nothing but the pack:

```bash
claude -p --model sonnet --tools "" --strict-mcp-config --no-session-persistence \
  --system-prompt "You are an independent checker of statistics and facts. Use ONLY the evidence given. Answer in the exact required format." \
  < "$OUT/evidence-packs/<id>.md" > "$OUT/consultations/<id>-sonnet.txt"
```

**An answer can be empty while the program reports success.** Look at the size of the file and read its first lines before you
report what a model found. Put a random code word into the pack and ask for it back: a model that could not read the material may
still write something plausible. A model that did not answer is reported as not run, never as agreement.

## When to ask

Ask about: (a) any correction that changes a reported statistic, effect size, interval, p value or N; (b) any finding you hold for
plausible but not confirmed; (c) any finding that contradicts the reply letter; (d) any analysis that you recreated or wrote and that
carries a claim of the manuscript, such as a power analysis first run in a web tool.

Do not ask about mechanical findings (leftover placeholders, broken cross-references, duplicate DOIs): anybody can see them.

Ask AFTER the full list of issues is drafted and BEFORE you write any fix.

## The evidence pack

One file per finding, complete in itself, without file paths and without tools: the claim word for word with its place → 10 to 20
lines of the source → one narrow question → the form of the answer:

```
VERDICT: AGREE | DISAGREE
REASON: <1-3 sentences, citing only the excerpts given>
CONFIDENCE: high | medium | low
```

AGREE means that the finding or correction is right as stated. **Ask for the risk, not for a review:** "Can this produce a WRONG
value?" Related findings can share a pack, with one `VERDICT-<id>:` line each; check that every line came back. Keep all packs and
answers in the run folder (`evidence-packs/`, `consultations/`).

## Deciding

- **Every model that was asked AGREES** → the finding stands. Record who checked it, for example `[primary, sonnet:AGREE]`.
- **Any model DISAGREES** → do not silently keep or drop the finding, and do not hand the authors several versions to compare.
  Read the source again for the disputed point and decide on the source, not on who proposed it. Do not settle it by vote, and do not
  decide in your own favour by default. Ship the reading that the evidence best supports as the tracked change (outside a Discussion owned by a co-author, where a disputed rewrite goes to the Discussion review file). Its
  comment gives every position in its own words and the resolution, marked `⚖ disputed`, and the summary lists it. Two readings
  equally supported: implement one, the comment names the other.
- **Where the question is not one evidence can settle** — a choice only the authors can make, such as which composite to report,
  or a framing — the comment names it as the authors' decision, in those words, not only as a disagreement of models. A provisional
  best change still ships, and the item is listed under Authors' decisions.
- **Nobody answered** → the finding has no second opinion, and the report says so.
- Every finding of another model is a HYPOTHESIS until you have reproduced it. Reproduce it before you fix it and before you
  dismiss it.
