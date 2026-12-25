# Example: the house rules of one team

**These are not rules of this tool.** They show how one team in psychology writes, and what a set of house rules can look
like. Use them, change them or ignore them. They apply only when your configuration or your request says so.

**Two ways to use rules like these.**

1. In words: put the ones you want in a text file and name it in your request ("apply the house rules in my-rules.md").
2. As a program that refuses unwanted wording in corrections: a Python file, named as `house_rules:` in `config.yaml`
   (`docs/configuration.md`). It must define `REPAIR` and `introduced`. It runs on your computer, so use only a file that you wrote or trust.

```python
"""my_house_rules.py: no "significant" in a correction."""
import re

REPAIR = "write 'we found support for ...' or 'we failed to find support for ...'"
WORDS = re.compile(r"\b(?:non-?)?significan(?:t|tly|ce)\b", re.I)


def introduced(replace, find=None):
    """[(rule name, matched text)] for wording that the replacement brings in and the old text did not have."""
    old = {m.group(0).lower() for m in WORDS.finditer(find or "")}
    return [("significance wording", m.group(0)) for m in WORDS.finditer(replace or "") if m.group(0).lower() not in old]
```

## Wording of results (check `WRITE-SUPPORTLANG-01`)

**No "significant".** Reason: readers confuse statistical with practical significance.
- "the interaction was significant" → "we found support for the interaction"; "was not significant" → "we failed to find
  support for …".
- "significantly higher" → "higher".
- "a significant effect" → "support for an effect". Correct the article if the noun changes.
- "no significant difference" never becomes "no difference": that would claim an absence that the test does not show.
- "was supported" only for a hypothesis or prediction, not for an effect or a test.
- A test of an assumption says what it indicated: "Levene's test was significant, F(1, 118) = 5.10" → "Levene's test
  indicated unequal variances, F(1, 118) = 5.10".
- One tracked change per place, the other form named in its comment.
- Sentences that report another article's results keep that article's words.

## No statistics in the Discussion and the Conclusion (check `WRITE-DISCSTATS-01`)

Reason: the Results already carry them, and the Discussion is about what they mean.
- Delete test statistics and p values with the punctuation around them, and the whole parenthesis if nothing else is in it.
- An effect size with its interval may stay where the argument needs the magnitude.
- The comment names the paragraph of the Results that still holds the number, or says that none was found.

## A second and a third opinion

- Standard: one model besides the one that did the work. For Stage 2 reports and revision rounds: two, from different
  companies, on code and on documents.
- One theme per question: code; numbers; claims and decisions; text. A second round asks: "Did the fixes arrive, and did they break
  anything?"
- Only tools that run on an existing subscription, no paid programming interface.

## Form

- Captions of tables and figures use the style Heading 6, so that they show in Word's navigation pane.
- Main text and supplementary follow the team's own templates.
- Main analyses run in the R package jmv; figures use ggstatsplot at 300 dpi or more.
- Hypotheses of the replication are numbered R-H1, R-H2, those of an extension E-H1, E-H2.
- The old plots stay in the code when new ones are added.
