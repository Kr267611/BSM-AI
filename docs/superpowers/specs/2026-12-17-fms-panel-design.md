# FMS panel: every department system in one place, checked against the company's scoring sheets

Asked for by the user on 2026-12-17: "depertment wise ... fms ka pura kaam uski skill or deprtment wise system
wala kaam ... iska pannel alg karo taki hum saab accurate kar sakhe", then "abhi depertment or fms wala kaam
perfect kar dete hai" in answer to the proposed design (a separate "FMS" page in the sidebar). Builds on the
Department Scorecard (branch `department-scorecard`, 7ab896b) and its spec
`2026-12-17-department-scorecard-design.md`.

## Intent

The company runs ~121 systems (72 rolled out: 38 FMS, 16 checklists, 2 both, 10 others such as Looker), owned
department-wise. Each doer has a scoring sheet (for example a "Task Count" tab with From/To dates and one row per
system: Planned, Actual, Late, On time, Pending, SCORING). Today BSM AI's numbers can differ from those sheets
(a chat answer gave -29.88 where the sheet said -17.86, because it added up daily rows). The user wants one
panel where the team sets up every system department-wise, gives each its own written "kaam ka tareeka" (skill),
and checks, system by system and doer by doer, that BSM AI's numbers equal the sheet's. When they don't, the
panel must show where the difference is, so the team can fix the setup (or the sheet).

## Goals

1. A sidebar entry **FMS** (admins only) that holds everything; the Departments page becomes its **Score** tab,
   so there is one list of systems, not two. The account-menu "Departments" link goes.
2. **Import the system list** in one go: the admin pastes or uploads a CSV with Department, System, Format, Link,
   Status. Departments are created as needed; each system starts as "Setup baaki". Re-import updates by
   (department, system name) and never deletes.
3. **Status per system**, counted per department: Setup baaki / Juda / Sheet nahi khuli / Layout badla /
   Sirf link / Hold-Closed (from Status; not scored).
4. **Setup per system** as today (pick sheet and tab, confirm stages and doers), for FMS and checklists alike.
5. **A skill per system.** When setup is saved, BSM AI drafts a skill from the sheet: what the system is, its
   department, sheet and tab, each stage with its doer, the What/How/When text when the sheet has it, and the
   scoring rule. It is stored as an ordinary skill (`sys-<system id>`) so chat lists and reads it; the admin can
   edit it in the panel or on the Skills page. An edited skill is not overwritten by later drafts.
6. **Accuracy check.** The admin picks a doer's scoring sheet (sheet picker, tab default "Task Count") and the
   doer name as it appears in the FMS sheets. BSM AI reads the sheet's From/To and its per-system rows, computes
   the same five counts and the score for that doer, those systems and that date range, and shows them side by
   side. A row is "Match" only when Planned, Actual, Late, On time and Pending are all equal. A mismatch shows the
   differences and opens BSM AI's job list for that cell (sheet row numbers, Plan, Actual) to compare by hand.
   The last result per system is kept and shown on the list ("Sheet se match ✓ 17 Dec").
7. Scores for any date range (not only a week), with the company formula -(Pending + Late/2) / Planned x 100.

## Non-goals

- Writing to or fixing company sheets (the panel only points at problems such as `#REF!` or a system counted
  twice).
- Scoring non-sheet systems (Looker, AppSheet, Sites): they stay links.
- Scheduled or automatic accuracy checks, staff seeing their own score, WhatsApp reports.
- A new role for an "MIS team": admins only (call, see below).

## Anti-goals

- A "Match" that hides a different definition: all five counts must be equal, not just the score.
- Company sheet IDs, links or personal names committed to the repo (the repo is public): the list arrives at run
  time through the import.
- Non-admins reaching department data or system skills' sheet links through chat (the existing dept guard stays;
  system skills hold no score data).

## Approaches considered

1. **Grow the Departments page into the FMS panel, with import, per-system skills and the accuracy check
   (chosen).** Reuses detection, scoring, tables and refresh already built; the check is what makes "accurate"
   provable.
2. A separate FMS chat bot with per-system skills only. Rejected: answers might improve, but nobody can see
   where a number differs or fix it.
3. Treat the company scoring sheets as the only truth and just read them. Rejected as the main path: one sheet per
   doer, some with `#REF!` and double rows, and no way to drill into jobs; used instead as the check (goal 6).

## Design

### Data (apps/api)

- `dept_systems` gains `format` (FMS / Checklist / FMS+Checklist / Other), `status` (from import), `link`
  already exists. `kind` stays (`fms` = scored, `link` = not).
- New `dept_checks (id, system_id, doer, sheet_id, tab, date_from, date_to, sheet JSON, ours JSON, match, checked_by,
  checked_at)`; the list shows the latest per system.
- New `dept_doer_alias (department_id, alias, doer)`: the name in a scoring sheet ↔ the name in FMS sheets,
  remembered after the first check (match by `normal_doer`).
- `dept_score.score_range(jobs, start, end)` (inclusive end, like the sheet's From/To); `score(jobs, week)`
  becomes `score_range(jobs, week, week + 6 days)`.

### Import

`POST /api/fms/import {rows: [{department, system, format, link, status}]}` (admin). Formats with FMS or
Checklist become `kind=fms` with `spreadsheet_id` from the link when it is a Google Sheet; others `kind=link`.
Only Status "Roll out" systems are scored and refreshed; Hold, Closed and Planned/Creation ones are listed
greyed out until their status changes (call). Returns counts (new, updated, skipped with reason). The page accepts pasted CSV/TSV or a .csv file; a template
row is shown. I will hand the admin a ready file from the report's roll-out list (without people's names).

### Skill draft

`fms_skill.draft(system, layout, header_rows) -> str` builds markdown from the confirmed layout: stage names and
doers, What/How/When rows (layout B) or label rows (layout A), Plan/Actual/Status columns, the scoring formula
and the rule "never add up daily rows". Saved through the existing skills store with `bots: all`, description
"<System> (<Department>): stages, doers aur score kaise nikle". Removed with the system.

### Accuracy check

`POST /api/fms/check {sheet_id, source, tab, doer}` (admin):
1. Read the tab; find the From/To cells (the first two dates near "From"/"To" labels in the top rows) and the
   header row containing Planned/Actual/Late/On time/Pending/Scoring (labels matched loosely, as in the sample
   sheet: "Total TODAY Activities (Planned)", "TOTAL Activities done (Actual)", "Activities Late Done",
   "Activities done -On time", "PENDING ACTIVITES", "SCORING").
2. Each data row's first column is a system name; match it to a panel system by normalised name (saved mapping
   wins). Rows with `#REF!` or a name seen twice are flagged, not compared.
3. For each matched system compute ours for that doer (alias-resolved) and the range; store and return both.

### Page (apps/web, `/fms`)

```
FMS                                   [Import list] [Abhi update karo]
Tabs: Systems | Score | Accuracy check
Systems
  Production (10)   7 juda · 2 setup baaki · 1 sirf link      ✓ 5 match  ✗ 1
    Grey to Program FMS   Juda · ✓ match 17 Dec · Skill        [Setup] [Skill]
    Stenter FMS           Layout badla                          [Setup]
    PMS Printing Looker   Sirf link ↗
```

- **Systems:** department groups with counts; each system row opens a drawer: Setup (today's add-system form),
  Skill (editable text, "Dobara draft karo"), Last check.
- **Score:** today's Departments page unchanged (department cards, doer table, late jobs).
- **Accuracy check:** pick scoring sheet + doer → table per system: Sheet vs BSM AI for the five counts and the
  score, Match/Mismatch, flags, and "Kaam dekho" for our jobs in that cell.

### Chat

System skills appear in the skills list like any skill; `skills/fms.md` gains one line: "Kisi system ka sawaal ho
to pehle uski apni skill (sys-...) padho." The dept SQL guard is unchanged.

## Checks

- Import: new/updated/skipped counts; Google Sheet link → spreadsheet id; Looker → link; re-import updates.
- Range score: inclusive From/To; the Task Count example (140/130/30/100/10 → -17.86) as a fixture.
- Check: a fixture tab shaped like the sample screenshot (From/To, labels as listed, a `#REF!` row, a duplicated
  system) → matched rows compared, flagged rows not; alias remembered.
- Skill draft: layout A and B fixtures produce stage and doer lines; edited skill survives a redraft.
- Admin-only on every new route; non-admin 403.
- Web: types, lint, build; browser check with the sample sheets.

## Calls made in this doc (the user can change them)

- Admins only (no MIS-team role).
- The list arrives by CSV import, not committed to the repo.
- "Match" means all five counts equal.
- Work continues on branch `department-scorecard` (not merged yet).

## Unknown until a real sheet is checked

How the company sheets count Planned for a range (Task Count sums a column of "Performance-daily" between From
and To). If the first real checks show a steady difference (for example pending jobs counted again on later days),
the formula or the counting rule is changed to match, and that is recorded here. Finding this out is the point of
the accuracy check.
