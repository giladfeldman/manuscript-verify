# A small example

`coffee/` is a complete, invented package: a two-page manuscript, its analysis output and its preregistration. The study, the numbers, the people and the references do not exist. `python coffee/make_example.py` writes the three files again.

## Try it

Copy the folder somewhere outside this repository (the skill writes its report beside the manuscript), start Claude Code there and ask:

```
/manuscript-verify quick manuscript.docx
```

## The eleven planted errors

| # | Where | Error | Programs alone | Blind reads |
|---|---|---|---|---|
| 1 | Abstract | *d* is .30 higher than in the output and in the Results | found | found |
| 2 | Abstract | *N* = 126 is the number recruited; 120 were analysed | - | found |
| 3 | Abstract | "makes people smarter" goes beyond what was measured | - | found |
| 4 | Introduction | (Alder & Birch, 2015) is listed with the year 2014 | found | found |
| 5 | Introduction | (Cedar, 2018) is not in the reference list | found | found |
| 6 | Introduction | the preregistered second hypothesis is not mentioned | - | found |
| 7 | Method | 126 - 6 is given as 118; 118 is the degrees of freedom | - | found |
| 8 | Results | *p* = .018 for mood does not follow from its *t* and *df* | found | found |
| 9 | Table 1 | the two means for puzzles solved are swapped | - | found |
| 10 | Discussion | a non-significant test is read as proof of no difference | - | found |
| 11 | References | Dogwood (2012) is never cited | found | found |

What the two columns show: in our run on 26 December 2026 the programs found 5 of the 11, and each of two blind reads (Claude Opus 5.6 and Claude Sonnet 5.6) found all 11. That is why the skill never relies on the programs alone. It is also an easy test: the paper is two pages long and the errors are plain. In real manuscripts one read misses some, which is why several reads by different models are used.

The reads also reported problems we had not planted, such as a missing statement of how people were assigned to conditions. They were right: the example leaves that out.
