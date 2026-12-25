# P7 — Pre-registration adherence & deviations

Goal: every departure from the registered plan is either absent or transparently documented. (Confirmatory
claims rest on this.)

## Inputs
The pre-registration (OSF doc / Stage-1 RR / frozen packet). For RR/RRR the Stage-1 manuscript IS the
prereg; for pre-registered replications it's the OSF prereg doc.

## Checks
- **Deviations table present & complete** (PREREG-DEV-01): there is an explicit deviations table; every
  real deviation you find is in it, with rationale (and, ideally, the results with and without it). A deviation you find that is NOT in the table → Must-fix.
- **Method/design** matches the plan: conditions, IVs/DVs, manipulations, randomization, comprehension/
  attention checks. Diff the registered design vs the manuscript Method.
- **Analysis plan** matches: the pre-registered tests are the ones reported; any added test is labeled
  exploratory (CONFEXP-LABEL-01); confirmatory vs exploratory cleanly split (CONFEXP-SPLIT-01).
- **Exclusion criteria** match the registered rules; the exclusion waterfall reflects them (STRUCT-EXCLUSION-01).
- **Sequence** statement: data collected after prereg / before analysis (PREREG-SEQUENCE-01).
- **Sample-size rule** matches the registered power/small-telescopes plan (POWER-*).

## Method
Build a two-column diff (registered → reported) for design, analyses, exclusions, N rule. Output →
`deviations.md` listing matched items, documented deviations, and (critically) UNDOCUMENTED deviations.

## Registered Reports and pre-registered replications
- **Which pre-registration:** the version that received in-principle acceptance (IPA; read the acceptance letter for the registered
  URL and the version number), not an earlier draft the thesis was written against. Date every file.
- **Conditional analyses** ("if H fails, we will…"): evaluate each trigger on the real results and
  require the result for every triggered one (PREREG-CONDITIONAL-01). Report as COMPLETED.
- **Alpha / decision rules changed after data:** conclusions stay on the registered rule; the new
  rule is a deviation reported alongside with its rationale and timing.
- **Primary sample** = the registered exclusion/completion rule (PREREG-SAMPLE-SWITCH-01).
- **Unregistered interaction** when only main effects were registered: add it as a disclosed,
  not-pre-registered hypothesis (one major deviation), never silently.
- **Stage 1 misread the original:** correct as a disclosed deviation; explain in the reply letter.
- **Three labels** + key paragraph: Pre-Registered Confirmatory Test / Pre-Registered,
  Non-Confirmatory / Exploratory, Not Pre-Registered (CONFEXP-LABEL-01).
- **"Planned for Stage 2" promises** in the Stage 1 text (e.g. reviewer-requested discussion
  points): each is a checklist item for the Stage 2 Discussion.
- Full Stage 2 procedure: `stage2-and-thesis-prep.md`.
