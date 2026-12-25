# Three gates: one complete pass, no lost content, no quieter checker

### [HARD GATE] One complete pass

A check that the authors have to read three times, because each pass covered another part, wastes the one thing that matters: their
attention. Do everything in one round.

1. **Build a COMPLETE set of reference values before you match anything.** Every group × measure, every ANOVA, every correlation in every
   group, whether the manuscript reports it or not. Include the condition itself as a correlate, and age. A variable that you leave
   out makes correct values look wrong.
2. **Give EVERY extracted claim a verdict, and let code add up the counts:** `extracted == matched + each kind of failure`. A claim that
   was dropped silently looks exactly like a claim that passed.
3. **Write down what you did NOT check**: kinds of statistics that your extraction cannot read, documents not opened, steps not
   run. "No issues found" and "never looked" must never look alike.
4. **Never name a source you cannot identify.** If several unrelated results share a rounded value, say so and give the number of
   candidates. A correlation of .52 can "match" an unrelated pair by chance.
5. **Compare rounding by tolerance, never by rounding again.** Programs round differently (`round(2.105, 2)` gives `2.1` in Python, where
   the manuscript prints `2.11`). Test `|computed − printed| <= 0.5 × 10^−decimals`.

### [HARD GATE] A rebuilt document must not lose content

A rebuilt manuscript once passed every check of its numbers and citations, although it had lost its front matter, several tables and the
table of hypotheses to which its own Results referred. **Every check had looked at statistics.** A document can reach zero errors by losing
the sections that held them.

So whenever a document REPLACES another one (a rebuilt manuscript, a new supplementary, a converted report), compare them **before** you
report any other gate as passed:

```bash
python <skill>/assets/stage_compare.py OLD.docx NEW.docx compare.html
```

1. Read every removed passage. A paragraph that was split, or moved into a table, has lost nothing although it looks different: ask
   whether its content words still occur anywhere in the new document.
2. Give every source paragraph a verdict. "Nothing was dropped" must never follow from "not checked".
3. Decide on every missing or partly missing passage one by one, and write the decision down.
4. Map the tables and figures by hand, `source Table N → new Table M`, and let `engine/tools/exhibits.py --doc NEW.docx --source OLD.docx --inventory map.yaml`
   check the map (one line per table: `tables: [{source: Table 1, rebuild: Table 2}, {source: Table 3, rebuild: dropped, reason: "..."}]`).
   Similar captions are not enough. A source table that is not in the map is a failure.
5. A number that a person was meant to fill in ("[412] women") becomes a computed value. Typing it again brings back the
   error that the rebuild should remove.

### [HARD GATE] After changing a checker, run it again on the previous document

This is for people who change the programs. **A checker that gets quieter is not obviously getting better.** A filter that was added to
suppress false alarms once withdrew a real wrong-year citation, because the surname occurred in one entry of the list and the year in
another.

1. Run the changed checker on the **previous** document and compare with the **previous** findings.
2. **A finding that disappeared is a defect until the opposite is shown.**
3. A filter that withdraws a finding must be at least as strict as the finding.
4. **Never extend a list of exceptions to silence a symptom.** Repair the reading of the text instead.
5. Show that the check can fail: put the real error back, see it reported, then remove it. A gate that never failed proves nothing.
