# P5 — Reply-letter ↔ manuscript reconciliation

A response-to-reviewers letter makes promises ("we added…", "we clarified…", "we changed X to Y",
"we fixed the typo"). Each promise is a checkable claim against the CURRENT manuscript.

## REPLY-CLAIM-01 (must) — every claimed change is actually present
1. Extract each action the reply asserts. Look in the "summary of changes" table AND each point-by-point
   response ("Thank you. We revised to…", "We added…", "We changed the heading to…").
2. For each, locate the corresponding text/heading/table/section in the manuscript and confirm it exists
   as described. Specifically verify **headings** the reply says it renamed, **sections** it says it
   added, **values** it says it corrected, and **typos** it says it fixed (grep the old form is gone).
3. Any claim with no manuscript support → Must-fix (either apply the change or amend the reply).

## REPLY-QUOTE-01 (should) — quoted "revised text" matches the manuscript
The reply often pastes the revised passage. Sequential edits can leave these quotes stale. Diff each
quoted block against the manuscript; report drift (usually fix the reply to match the final text).

## Also
- Verify any statistic/number the reply cites (e.g. "we now report χ²=…") matches the manuscript and the
  analysis output.
- If the reply claims a track-changes file / comparison link is attached, confirm the link/filename is
  actually present (ties to HYGIENE-PLACEHOLDER-01).
Output → `reply-reconciliation.md` + Must-fix rows in ISSUES.md.
