# The list of checks and the programs

## The list of checks: `checks/registry.yaml`

Each entry says what a sound manuscript looks like, how to test it, and, in its `redline:` block, which edit follows: `emits: replacement |
comment | none`, with the place and the change. So you do not decide per finding whether it can be a tracked change. `emits: none` marks a rule
about how the checking is done. Entries with `optional: house-rule` are preferences of some teams: skip them unless the configuration
asks for them. `post_data_index` at the end holds further checks in one line each.

`checks/error-patterns.md` lists kinds of mistakes that came back in several manuscripts.

## The programs

**They are a useful but limited check and never stand alone** (`mv-principles.md`). They do not get tired, and each result comes with its
evidence. But they find only what somebody wrote a rule for, in text that they could read.

`item_list.py make` runs `coherence`, `notation`, `exhibits` and `links` and turns each result into an item to answer (`mv-item-list.md`). Do not run
them a second time. In `engine/tools/`:

| program | what it settles |
|---|---|
| `coherence.py` | p recomputed from the printed statistic, df against N, the level of an interval **and its bounds**, hypotheses, cross-references, abstract |
| `notation.py` | italics (read from the formatting), leading zeros, spacing, exact p values, one name per term |
| `exhibits.py` | duplicate numbers, a caption without a table, empty tables, notes that describe other columns |
| `links.py` | dead links, view-only links, links through a library proxy; what it cannot settle is UNCONFIRMED, not dead |
| `tablecells.py` | totals, impossible values, holes in the cells of a table; needs docpluck, and `make` does not run it: `tablecells.py --doc M.docx --json <file>` |
| `effectsize_ci.py` | the interval that an F should have carried |
| `redline.py` | the review copy: tracked changes with comments, one Word author per layer |
| `preservation.py` | nothing of the authors' was lost |

## Other open tools

Four more tools are used where they are installed. The first three are called by small programs in `engine/tools/`, each with the options
`--doc M.docx --json <file>`, once per document. If `O/items.yaml` already has their items, do not run them again.

| tool | needs | called by | what it checks |
|---|---|---|---|
| effectcheck | R | `stats_effectcheck.py` | p values, effect sizes and intervals, recomputed from what the manuscript prints |
| citelink | Node | `cites_citelink.py` | citations against the reference list, both ways |
| referencecheck | Node | `refs_referencecheck.py` | references that were retracted or carry an expression of concern |
| docpluck | Python | `tablecells.py` | reads the rows of tables for the check of their cells |

A tool that is missing or fails prints `NOT RUN` with the reason and ends with exit code 2. Report it as **NOT RUN**, never as "no findings". Real
findings enter `decisions.yaml` through `added`. They propose no change of their own: settle each at its source. How to switch one
off or name its folder: `docs/configuration.md`.

## Reading their results

1. **Look at how much was examined.** "0 findings" from a check that read 0 candidates means that it could not read anything, NOT that
   the document is clean.
2. **Give every document of the package.** A supplementary checked alone looks full of tables that nobody mentions; the main text
   mentions them.
3. **A result is a proposal.** Open the place and the source before you accept it. Where a program says that it could not settle something, that
   sentence belongs in your report.
