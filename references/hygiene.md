# P1 — Submission hygiene

A "final" file must carry nothing that belongs to drafting. Checks (all → Must-fix):

- **Unaccepted tracked changes** (HYGIENE-TRACKCHANGES-01):
  `pandoc f.docx --track-changes=all -t markdown | grep -nE '\{\.(insertion|deletion)'`
  List each with context; recommend Accept-All before submission.
- **Leftover comments** (HYGIENE-COMMENTS-01):
  `unzip -p f.docx word/comments.xml | tr '>' '>\n' | grep -iE "w:t|w:author"` — quote each comment.
- **Placeholders / TODO / blank links** (HYGIENE-PLACEHOLDER-01): grep the markdown for lines ending in
  a colon with nothing after, `TODO|TBD|XXX|FIXME`, "can be found on:", "provided with the file:",
  "draftable", "INSERT", "<link>".
- **Figure/Table numbering & cross-refs** (HYGIENE-XREF-01): enumerate `Figure N`/`Table N` headings;
  enumerate every in-text "Figure N"/"Table N"/"Figures a–b"/"Tables a–c" mention; flag any reference to
  a number/range that exceeds what exists, any gap in the heading sequence, and any table whose in-text
  label disagrees with its caption label (e.g. body says "Table 1" for a caption "Table S1").

Report the exact text and location for each; these are fast and unambiguous.
- **Identifiers in shared data** (DATA-PRIVACY-01): list columns of every shared .sav/.csv; IP,
  location, platform IDs, emails, names → must be removed from the shared copy.
- **Thesis leftovers** (FRONT-THESIS-01): student number, course code, supervisor line, thesis
  acknowledgements, reply appendices, "awaiting in-principle acceptance" notes, Stage 1 bracketed reminders.
