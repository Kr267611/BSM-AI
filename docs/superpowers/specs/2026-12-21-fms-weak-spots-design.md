# FMS Weak spots — design

## Why

The owners want one place in the FMS panel that tells them where to act: which FMS systems run badly, which doer is
weak inside each system, and which doers are weak in each department. Today the Score tab shows a department's score,
each doer's score across the whole department and each system's score, but not "this doer in this system", not which
stage of a system holds it back, and not a company-wide list of the weakest.

## What the person sees

A new tab **Weak spots** in the FMS panel (`/fms?tab=weak`), next to Score. A switch picks the period:
**Last week / 4 weeks / 8 weeks** (default 4 weeks). The period ends with the last full week.

1. **Weakest systems**: every scored system, lowest score first: department, score, planned, late now, and its weakest
   stage (the stage with the lowest score).
2. **Weakest doers in each system**: one row per doer × system, lowest first.
3. **By department**: pick a department; its doers lowest first, each with their score in every system they work in.

Every count opens the jobs behind it (the existing jobs panel), with row numbers and the sheet link.

## Rules

- Same score as everywhere: `-(Pending + Late/2) / Planned x 100`, pooled over the period (never averaged weeks), same
  colours (settings: yellow / red).
- A doer with fewer than 5 planned jobs in the period is left out of the doer lists (one late job would put them at
  -50); the page says how many were left out. Systems and stages need at least 1 planned job; the weakest stage needs 5.
- Jobs without a doer name count in the system score but not in doer lists. Doer names match case- and space-blind,
  as in the score today.
- "Late now" = jobs not done whose Plan date is before today, whatever the period.
- Who sees it: anyone with FMS view; only their departments (same as the Score tab).

## Non-goals

- No new data from the sheets: it is computed from `warehouse.dept_stage_jobs`, which already holds doer, stage,
  Plan and Actual for every stage-job.
- Chat questions about weak doers: later.

## Approaches

1. **Compute on request from stage-jobs (chosen).** A pure function groups the stage-jobs of the period; any period
   works and nothing new is stored. The jobs table is small (a few thousand rows per department).
2. Store doer × system and stage rows in `dept_weekly_scores` on every refresh: faster reads, but more rows, a
   schema change, and a 4-week number would still have to be summed from weeks.
3. Ask the AI to write the analysis in chat: not a dashboard, and numbers could vary between answers.

## Builder's calls

- Pure maths in `apps/api/app/fms_weak.py`; DB and names in `departments.weak_spots`; route
  `GET /api/fms/weak-spots?weeks=4&week=` (covered by the existing `/api/fms*` fms:view rule).
- The jobs route gets `weeks` and `stage` filters so a click shows the whole period.
- Web: `apps/web/src/components/WeakSpots.tsx`, reusing `JobsPanel` from the Score tab.
