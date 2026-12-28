# FMS: connect every sheet, and see every system side by side

Date: 2026-12-24. Asked by the owner in chat: all sheets should be connected, and for each system he wants to see what was
planned, what was actually done, the score, the delay, and what is delayed the most. Details marked "call" are the
builder's.

## Today

- The company list has many systems. BSM AI looks for their stages by itself, but a person must open each one and press
  "Looks right, connect". Until then the system has no numbers.
- A system whose Format is not FMS or Checklist says "This system is not a Google Sheet", even when the list links Google
  Sheets for it, and the FMS Bot cannot read those sheets.
- Weak spots lists the weakest systems, without the done count, without days of delay, and without the systems that have
  no numbers. Nothing says that they are missing.

## What people get

1. **Connect all sheets** (Systems tab, people who edit every department). One button: BSM AI looks in every sheet that
   needs setup, and connects those where nothing is left to check. The others stay in the list with their reason.
2. **System-wise tab.** One row per connected system: Planned, Actual (done), Late, Pending, Score, Late now, Average
   delay, Most delayed job. For the last week, 4 weeks or 8 weeks, for all departments or one, with a total row. Every
   column sorts. Counts open their jobs.
3. **No numbers yet.** Under the table: every rolled-out system that is not in it, and why.
4. **Ask FMS** knows the same table, and can read the Google Sheets linked to a system that is not scored.

## How

- **Changed on 2026-12-28:** the reasons below are fewer now, and the background connects too: see `2026-12-28-fms-by-itself-design.md`.
- **When nothing is left to check (call).** `departments.to_check(systems)` gives the reasons a person should look first:
  - no job with a date was found;
  - more than 1 in 100 Plan / Actual cells per job found is not a date (their jobs would be missing from the score);
  - a stage has no Actual column;
  - another tab has stages too (copy / old / backup tabs do not count);
  - the same tab is already counted for another system (it would count twice).
  No reason: `connect_sure` connects it, as "Looks right" does. `connect_all` first looks again in every sheet, so the
  decision is never made on an old look. Both use the progress shown for "Find stages". Nothing is written to a sheet.
- **Delay (call).** Days between the Plan date and the Actual date, or today while the job is open. Average delay: over the
  period's jobs that are behind their plan (done late, or open after the Plan date); jobs on time are not in it. Most
  delayed job: the open job waiting longest, whatever its week, because a job stuck since long is the one to ask about.
- **Numbers**: `fms_weak.side`, pure, the same `dept_score.score_range` as everywhere; totals pool all jobs.
  `GET /api/fms/by-system?weeks=1|4|8`, FMS view, own departments only.
- **Not scored on purpose.** A system with Format "Other" is not connected by the button: the company list says it is no
  FMS, and a score file read as an FMS would count twice. Its panel says so, and a person can still press "Score it too".
- **Bot**: `fms_scores` gets `show="systems"`. `fms_sheet_tab` and `fms_sheet_rows` get `sheet`: which of the linked sheets,
  numbered as in the Links column. A linked sheet that belongs to another department's system stays closed. A sheet that
  is only linked is read from the shared folder; with the login of the admin who connected the list only for people who
  see every department (call): a link in the list does not mean that the sheet was shared with everyone there.
- **Google's limit** (about 60 reads a minute): when it is reached, BSM AI waits 20 seconds and tries that system again,
  up to four times; it is never shown as "does not open".
- **Button**: `POST /api/fms/connect-all` replaces "Find stages for all FMS" (it finds, then connects). New systems are
  still looked at by the background sync, which never connects anything by itself.
