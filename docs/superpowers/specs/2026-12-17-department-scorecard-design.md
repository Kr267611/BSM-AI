# Department Scorecard

Asked for by the user on 2026-12-16/17. The boss wants to see, department by department, which systems (FMS)
run in each department and how well they are running, "sourcing se lekar everything". The user asked for an
idea that needs no score-sheet link, agreed to the design below ("Haan, doc likho").

## Intent

BSM runs every department on FMS sheets (Rahul Jain method: one row per job, one column block per stage, Plan /
Actual dates). The company already scores people weekly (MIS score) and has a department-wise Looker
dashboard, but those numbers live in separate sheets that only show a count, not which work is stuck, and the
boss cannot ask questions of them.

BSM AI will compute the score itself, straight from the FMS sheets, using the same MIS formula the company
already uses (in `apps/api/skills/fms.md`):

| KPI | Formula (0 = perfect, negative = bad) |
|---|---|
| % work not done | -(Planned - Done) / Planned x 100 |
| % work not done on time | -(Done - Done on time) / Done x 100 |

## Goals

- A **Departments** page: one card per department with its weekly score (both KPIs), a colour, a 4-week trend
  arrow, and how many jobs are late right now.
- Opening a card shows: each doer's score, each system (FMS) with its late count, and **+ System jodo**.
- **+ System jodo** uses the same sheet picker as chat (own Drive + shared folder) or a pasted link, then shows
  what BSM AI found in the sheet (stages, doer per stage) so the admin can confirm or correct it once.
- Scores recompute by themselves after every Drive sync (every 15 min today) and on a **Abhi update karo** click.
- Chat can answer "Production ka is hafte score kya hai?", "Marketing ka score kyun gira?", "Kiska kaam
  sabse late hai?" with the late jobs listed.
- A "Is hafte ka haal" box on top of the page: 3 worst departments, the most-stuck jobs, biggest score drop.

## Non-goals (this version)

- Sending the Monday summary by WhatsApp/email: BSM AI has no scheduler or send channel for reports yet
  (reports run only on click). The summary box on the page covers it for now.
- Each staff member seeing their own score: needs a doer-name to login-email mapping. Later.
- Comparing with the company's own score sheet / Looker numbers. Later, once that sheet is shared.
- Non-sheet systems (AppSheet apps, Looker reports, Google Sites) as scored systems. They can be listed on a
  card as links but give no score.
- Writing anything into FMS sheets. This feature only reads.

## Anti-goals

- A score that looks exact but is wrong because a stage block was misread. When BSM AI is unsure of a sheet's
  layout it must ask the admin, not guess silently; every number must be traceable to the jobs it came from.
- Staff seeing other people's scores. In this version only admins see the page and the per-doer numbers.
- Changing or overriding the company's scoring rules without the boss saying so.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | Compute scores in BSM AI from the FMS sheets themselves | Works without any extra sheet; can show *which* jobs made the score bad; needs reliable reading of two FMS layouts |
| B | Read the company's existing score sheet ("Data Feeder") | Same numbers as today's Looker, little parsing; but the user could not share it, and it cannot explain the score |
| C | Embed the Looker dashboard in BSM AI | Least work; adds nothing the boss doesn't already have, no chat, no drill-down |

The user picked A ("link ke bina koi idea bata", then "Haan, doc likho").

## Design

### Who sees what

- The Departments page and its API are **admin-only** (`auth.is_admin`, i.e. `ADMIN_EMAILS`). Other users
  don't see the menu item and get 403 from the API.
- In chat, department/doer scores are answered only for admins. For a non-admin the tool says it is admin-only.

### Data model (app schema, `store.py`)

- `departments(id, name, position)`: created, renamed, reordered, deleted by admins.
- `dept_systems(id, department_id, name, spreadsheet_id, tab, layout_json, kind, link, added_by, added_at,
  last_read_at, last_error)`: `kind` = `fms` (scored) or `link` (AppSheet/Looker/Site, shown only).
  `layout_json` holds the confirmed reading of the sheet: header rows, where data starts, and per stage its
  name, doer, Plan column and Actual column (and Status column if any).
- Normalised jobs, rebuilt on every read, in the **warehouse** schema so chat SQL can use it:
  `warehouse.dept_stage_jobs(system_id, department, system, row_no, row_key, stage, doer, plan_date,
  actual_date)`: one row per (sheet row x stage) where Plan is filled.
- `warehouse.dept_weekly_scores(week_start, department, system, doer, planned, done, done_on_time,
  not_done_pct, not_on_time_pct)`, kept for the last 8 weeks so the trend can be drawn.

### Reading an FMS sheet

1. Read the tab's raw values (first ~10 rows for detection, the whole tab for scoring), the same way
   `attached_sheets` / `drive_sync` already read sheets through the shared-folder service account.
2. **Detect stage blocks** for both layouts in `fms.md`:
   - Layout A: a label row above blocks like "S3 - CRR - CRM team" (stage, name, doer) and a header row with
     Plan | Actual | Status | Next Stage | Delay.
   - Layout B: merged rows "STEP n" / What / Who / How / When above each block, then Plan(ned) / Actual columns.
   A block is found by a header containing "Plan"/"Planned" followed, within the block, by "Actual".
3. Show the result to the admin as a preview table: Stage | Doer | Plan column | Actual column | sample rows.
   The admin can fix a doer name, drop a stage, or mark the sheet as "link only". Where one stage is done by
   different people row by row, the admin can instead pick a column of the sheet as that stage's doer.
   Saving stores `layout_json`.
4. If no block is found, or a block has Plan but no Actual, the system is saved with a clear error on its card
   ("Stage blocks nahi mile, layout check karo") and gives no score. Never a silent zero.
5. On later reads, if the header cells at the saved positions no longer match (someone inserted a column),
   mark the system "Layout badal gaya, dobara confirm karo" and keep last week's numbers greyed, not new ones.
6. Where the sheet is read from: a sheet in the shared BSM AI folder is read with the folder's service account
   (`gdrive` `sheet_read`, raw); a sheet from the admin's own Drive (picker source `mine`) is read with that
   admin's Google login (`mydrive`), so it keeps working while that admin stays signed up. If neither can open
   it, the card says so plainly: put the sheet in the shared BSM AI folder, or add it again from an account
   that can open it.

Dates: cells may be real dates, serial numbers or text; reuse the existing date parsing (`gsheets._as_date`,
`drive_sync` serial handling). A Plan/Actual cell that isn't a date is ignored and counted in a per-system
"samajh nahi aaye" number shown on the card.

### Scoring (pure functions, fully unit-tested)

- Week = Monday to Sunday (Sunday is a holiday in Plan formulas, so it rarely has Plan dates). Week start is a
  setting in case the company's Data Feeder uses another start day.
- For a week W and a set of stage-jobs:
  - **Planned** = stage-jobs with `plan_date` in W.
  - **Done** = of those, `actual_date` is filled (any date).
  - **Done on time** = of Done, `actual_date <= plan_date`.
  - `not_done_pct = -(Planned - Done) / Planned * 100`; `not_on_time_pct = -(Done - Done on time) / Done * 100`;
    either is "—" when its denominator is 0. Rounded to 2 decimals, like the store FMS example
    (Planned 150, Done 97 → -35.33; on time 0 → -100).
- Doer score: over that doer's stage-jobs. System score: over the system's. **Department score: over all its
  systems' stage-jobs added together** (bigger workloads count more), not an average of averages.
- The current week is shown as "chal raha hafta" and the last full week is the headline number.
- **Late now** (separate from the score): stage-jobs with Plan < today and no Actual, from the `fms.md` rule.

### Colour and trend

- Colour uses the worse of the two KPIs: 0 to -10 green, below -10 to -25 yellow, below -25 red. Thresholds are
  admin settings (proposal; the boss can change them).
- Trend arrow compares the headline week with the week before: up if better by more than 2 points, down if
  worse by more than 2, else flat. A sparkline of the last 4 weeks sits beside it.
- Colour is never the only signal: the number and the word (Theek / Dhyan do / Kharab) are always shown.

### Page (`apps/web/src/app/departments/page.tsx`)

- Top: "Is hafte ka haal" summary box, week picker, **Abhi update karo**.
- Grid of department cards: name, two KPI numbers, colour word, trend, late-now count, system count. A
  department with no scored system says "koi FMS nahi joda".
- Department view: doer table (Kaam, Hua, Time pe, both scores) sorted worst first; system list with late
  count, last read time, errors; **+ System jodo** (picker / paste link → preview → save); remove system.
- Click a doer or system number → the list of jobs behind it (row, stage, Plan, Actual, delay) with a link to
  the sheet row, so every number can be checked.
- Admin settings on the page: add/rename/reorder departments, week start, colour thresholds.

### Chat

- Add the two warehouse tables to the agent's schema notes (`orchestrator.py` prompt) and a short section to
  `skills/fms.md` saying department scores come from `warehouse.dept_weekly_scores` and the jobs behind them
  from `warehouse.dept_stage_jobs`, so answers cite the same numbers as the page.
- Non-admins asking for these get the admin-only answer (enforced in code where warehouse SQL runs: a query
  touching `dept_` tables from a non-admin user is refused, not only discouraged in the prompt).

### Refresh

- After each Drive sync cycle (`drive_sync.loop`) and on **Abhi update karo**: re-read every `fms` system,
  rebuild its stage-jobs, recompute the last 8 weeks. One failing sheet doesn't stop the others; its error is
  stored on its card.

## Acceptance checks

1. Layout A sample sheet → preview finds every stage with the right doer, Plan and Actual columns.
2. Layout B sample sheet (STEP/What/Who/How/When) → same.
3. Store FMS example numbers → Planned 150, Done 97 gives -35.33; Done 97, on time 0 gives -100.
4. Department with two systems of 100 and 10 planned jobs → department score equals the pooled formula, not
   the average of the two.
5. Week with 0 planned jobs → "—", not 0 or a crash.
6. Column inserted in a sheet after confirmation → system shows "Layout badal gaya", no new score.
7. Sheet that can't be opened → card says where to put it; other systems still update.
8. Non-admin → no menu item, 403 on the API, admin-only answer in chat.
9. Clicking a score shows exactly the jobs it was computed from (counts match).

## Calls made in this doc (not decided by the user; easy to change)

- Week runs Monday to Sunday (a setting).
- "Done" counts an Actual whatever date it was filled, so a job finished late still counts as done, only not
  on time. The company's own sheet may count differently; numbers can differ from Looker until compared.
- Department score pools all jobs (bigger workloads weigh more) instead of averaging doers.
- Colour by the worse KPI, thresholds -10 / -25, trend threshold 2 points.
- Admin-only in this version; staff own-score view later.

## Left to the builder

- Exact detection heuristics and the preview UI layout, as long as checks 1, 2 and 6 pass.
- Whether stage-jobs are rebuilt by full replace or diff.
- Visual design of the cards, following the existing web app style.
