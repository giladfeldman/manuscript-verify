# P4 — Reference and citation integrity

Two open tools do the first pass, where they are installed: `python <skill>/engine/tools/cites_citelink.py --doc M.docx --json <file>`
(**citelink**) matches citations and reference entries, `refs_referencecheck.py` with the same options (**referencecheck**) looks for retractions and
expressions of concern. A tool that is not installed is reported as NOT RUN: then do that part by hand, or list it under "What was NOT checked". Their findings are proposals. Open the place before you
accept one.

## Cited ↔ listed, in both directions (CITE-XREF-01)
- **Missing**: cited in the text, no entry in the list → Must-fix. Add the complete entry, built from the record of the work at Crossref or
  the publisher. Make sure that it is the same work: the co-authors have to agree, not only the first surname and the year.
- **Orphan**: in the list, never cited → flag it. A common cause: the text moved to the supplementary, and the entry belongs in
  that list. Look there, and in figures and notes, before you suggest a deletion.

**By hand:** (1) take the citations as first author's surname + year and leave out the co-authors; (2) take the entries of the list in
the same way; (3) ignore captions, declarations and ORCID lines; (4) compare the two sets; (5) **confirm each remaining case in the
document** before you report it.

## Two entries with one DOI (CITE-DUP-01)
List all DOIs and report any that occurs in two entries: at least one of them is wrong, often copied from its neighbour or from another
paper by the same author. Check each against the work itself. The first part of a DOI often shows the publisher.

## Do the DOIs work, and is a work retracted? (CITE-DOI-01)
- Links and DOIs: `item_list.py make` fetches every link in the document (`engine/tools/links.py`). A server that refuses a program (401, 403,
  429) does not make a link dead; open it in a browser.
- Retractions and expressions of concern: referencecheck. Without it, look the most important references up at Crossref or in the Retraction
  Watch database, and say how many you checked.

## Does the cited work support the claim? (CITE-SUPPORT-01) — spot check
For the citations that carry an argument, confirm that the work says what the sentence claims. Get the PDF from the user, from an open
repository, or with the `article-finder` skill if it is installed. Say how many you checked: this is a sample, unless the user asks for all.
