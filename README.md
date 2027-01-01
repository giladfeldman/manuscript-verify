# manuscript-verify

A skill for [Claude Code](https://code.claude.com/docs) that looks for real mistakes in a nearly final research paper. It compares the manuscript, the supplementary, the reply letter, the analysis output, the pre-registration and the original article with each other, and returns a report plus a copy of each Word file in which every correction is a tracked change with its evidence in a comment.

It never edits your own files. You accept or reject every change in Word.

**It does not replace reading your paper.** It finds many errors, not all, and it can be wrong. Every finding names its source so that you can check it.

## How it works

Programs alone are not enough, and neither is one AI model. Every run therefore combines four steps:

1. **Blind reads.** Fresh AI sessions (three by default), from at least two different models, each read the whole package and list everything they think is wrong. They do not see each other's lists, this skill's checklists, or your notes.
2. **Programs.** Small programs recompute or compare what a program can: numbers against the analysis output, *p* values, partial eta-squared intervals, tables and figures against the text, statistical notation, links, citations against the reference list, retractions.
3. **Settling.** Every reported problem is opened in its source and confirmed, merged, changed, refuted or left open. A second, different model then checks what was set aside or corrected differently.
4. **Delivery with proof.** Corrections go into copies of your Word files as tracked changes, and a program counts that every one arrived.

A run without usable blind reads cannot pass: its verdict is INCONCLUSIVE. Whatever was not checked is listed at the top of the report.

In our own test on two papers with a fixed list of known must-fix errors, one blind read found 81–89% of them, two found 89–93% and three found 92–94%. Both papers also helped to shape the skill, so expect less on yours. The instructions tested then also held our own wording rules, which this public version leaves out. On a third paper we compared the two versions against 50 serious errors: two reads found 48.0 of them on average with the old instructions and 48.3 with the public ones. Those 50 errors came from earlier reads of the same paper, so that comparison shows that the two versions are about equally good, not how many errors a paper really has.

## Install

You need Claude Code with a signed-in account, Python 3.9 or newer, and, to read PDF files, `pdftotext` (part of Poppler).

```
git clone https://github.com/giladfeldman/manuscript-verify
cd manuscript-verify
python -m pip install -r requirements.txt
python install.py --tools
```

The last line copies the skill to `~/.claude/skills/manuscript-verify`, installs the two optional Node programs and lists what is still missing. Details, updating and removing: [INSTALL.md](INSTALL.md).

## Use

Restart Claude Code in the folder of your paper and ask, for example:

```
check this manuscript for mistakes before I submit it
/manuscript-verify quick
/manuscript-verify deep
```

| Depth | Blind reads | For |
|---|---|---|
| `quick` | 2 | a first look |
| `standard` (default) | 3 | before you submit |
| `deep` | 4, plus all checklists by hand | an important or complicated paper |
| `prepare` | as `deep` | turning a thesis or Stage 1 report into a submission |

For a replication, every depth adds one read that compares your statements about the original article with the article itself.

The blind reads take about 10 to 20 minutes and count against your Claude allowance. The rest depends on the length of the paper and the number of findings.

You get a folder `Revision/<date>-manuscript-verify/` with `ISSUES.md` (every finding with its place, evidence and correction) and an `-AI` copy of each Word file. A small invented example is in [examples](examples/README.md).

## Other tools it uses

Each is optional. One that is missing is reported as NOT RUN, never as passed.

| Tool | What it adds |
|---|---|
| [effectcheck](https://github.com/giladfeldman/escicheck) (R) | recomputes *p* values, effect sizes and intervals from the printed statistics |
| [citelink](https://github.com/giladfeldman/citelink) (Node) | matches every citation with an entry in the reference list, in both directions |
| [referencecheck](https://github.com/giladfeldman/referencecheck) (Node) | looks up retractions and expressions of concern |

## Settings

Everything works without settings. You can choose the models, add your own wording rules, switch a tool off and name folders the blind reads may never open: [docs/configuration.md](docs/configuration.md).

## Privacy

The text of your package goes to Anthropic through your own Claude account, as with anything you do in Claude Code. The programs open the links and DOIs in your paper, and look the DOIs of your reference list up at Crossref, PubMed and similar registries; both can be switched off. Nothing is sent to the authors of this skill. Before you use it on confidential or participant data, read [PRIVACY.md](PRIVACY.md).

## Known limits

- Tracked changes work for Word files (.docx). Corrections to a PDF or LaTeX paper are listed in the report only, and most of the programs read Word files only.
- Without analysis output there is nothing to compare the numbers with: the verdict on them is INCONCLUSIVE.
- The programs know the statistics common in psychology (*t*, *F*, χ², *r*, *d*, η²ₚ). Other fields rely more on the blind reads.
- Tested on Windows. The programs are plain Python and should run on macOS and Linux, but we have not tested them there.

## Contributing

Bug reports and corrections are welcome: [CONTRIBUTING.md](CONTRIBUTING.md). Security problems: [SECURITY.md](SECURITY.md).

<!-- license-citation:start -->
## License and citation

Copyright (C) 2026-2027 Gilad Feldman.

This software is licensed under the [GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0-only). You may use, study, modify and share it, including for commercial purposes, provided that the complete source code of any modified version is published under the same licence - including when the modified version is offered as a hosted online service.

**Commercial licences** without these conditions are available from the author: Gilad Feldman (https://orcid.org/0000-0003-2812-6599).

**How to cite.** If you use this software in research, please cite it. GitHub's *Cite this repository* button (from [CITATION.cff](CITATION.cff)) gives APA and BibTeX. In APA style:

> Feldman, G. (2027). *manuscript-verify* [Computer software]. https://github.com/giladfeldman/manuscript-verify

<!-- license-citation:end -->
