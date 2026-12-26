# What leaves your computer

| What | Where it goes | When |
|---|---|---|
| The text of the package: manuscript, supplementary, letter, analysis output, pre-registration, original article; the figures as images | Anthropic, through your own Claude account (or Amazon Bedrock or Google Vertex AI, if you set Claude Code up that way) | in every run |
| Web addresses and DOIs printed in your Word files | the sites they point to, and doi.org | when links are checked; `skip: [links]` in the settings, or `item_list.py make --no-fetch` for one run, turns it off. Addresses on your own computer or a private network are never opened, also not when a public site sends the check there. Behind a proxy only the address itself can be judged, not where its name leads |
| A look-up of the names one.one.one.one, dns.google and example.com | your normal name server (DNS) | with the link check, to tell a dead link from a dead connection; nothing of your paper is in it |
| DOIs of your reference list | Crossref, PubMed, Europe PMC, Retraction Watch data and similar registries, through referencecheck | when referencecheck is installed; `skip: [referencecheck]` or `--no-fetch` turns it off |

While it settles a finding, Claude itself can also look something up, for example a reference at Crossref or OpenAlex, a project page at osf.io, or an open copy of the original article. Claude Code asks you first, unless your own settings allow it.

Only if you ask for it: a second opinion from a model of another company sends the passages in question to that company, and redrawing a figure with an image model sends that figure to its provider.

Nothing is sent to the authors of this skill. There is no telemetry and no update check.

What Anthropic does with the text depends on your account and its settings: <https://privacy.anthropic.com>.

## Participant data

Do not put raw data files in the package. The blind reads need the *output* of the analysis, not the data. Remove names, e-mail addresses and platform identifiers such as Prolific IDs from everything you pass on. The skill does not search for them.

## On your computer

- The blind reads work in a private copy of the text, in `%LOCALAPPDATA%\manuscript-verify` on Windows and `~/.cache/manuscript-verify` elsewhere. It is removed when the delivery check succeeds. If a run stops early, `open_read.py clean --out FOLDER` removes it.
- The blind reads are not saved in the session history of Claude Code. The session in which you use the skill is saved there, as always.
- View-only keys, tokens and passwords inside an address are replaced by `***` where the link check describes it. The words of the manuscript that a finding quotes stay as they are.
- The report, the lists of the blind reads and the corrected copies stay in your project, in `Revision/`.
- A blind read may open only its own copy of the package. Claude Code refuses anything outside it; in addition the folders `~/.claude`, `~/.codex` and those you list under `private_folders` are named as forbidden, the Word file itself (with its deleted passages) stays out of its folder, and a read whose log shows that it opened something else is thrown away.
