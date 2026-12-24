# FMS: read, understand and correct every company sheet

**Why:** the stage finder was written from a few sheets. Run on all of the company's rolled-out sheets, it understood half of
them without a question. The others had other headings, checklists, headings deleted by mistake, or several tabs. And when the
FMS Bot saw a mistyped date, it could not correct it: its sheet tools reach only the shared folder and need unique headings in row 1.

**Goals**
- Every sheet style in use is read: which columns are Plan and Actual, which stage, which doer.
- The tabs that count are the ones the company itself counts.
- The bot can say what is wrong in a sheet, cell by cell, and correct it after an approval card.

**Anti-goals:** a guessed date; a sheet written with somebody else's login; a score that changes without anybody noticing.

## Reading (`fms_layout.py`)

- Pairs of Plan and Actual are found from the headings, in all their spellings, and checked against the dates below them.
- An empty heading above a column of dates next to its partner is accepted and named (`no_heading`).
- A checklist has one pair and one row per task; the doer is in a column.
- Words such as "Not Required" are no unread dates. An Actual that can't be read counts only when its Plan is a date.

## Which tabs count (`fms_feeder.py`, `fms_tabs.judge`)

The company's score tab ("Data Feeder") copies the jobs with formulas such as `QUERY(FMS!A8:BF, "SELECT H, I ...")`. The tabs
they name count, and no others. Without such formulas the rules of the many-tabs design apply.
The headings win over the formulas for the columns: some score formulas are one column off.

## What is wrong (`fms_faults.py`, tool `fms_problems`)

| Fault | What it does |
|---|---|
| Mistyped date (12/004/2026), a number that is no date, `#REF!` | in Plan: the job is not counted; in Actual: it counts as pending |
| A word in Actual ("Yes") | the job counts as pending |
| Actual in the future, or more than 300 days before its Plan | the job counts as done (on time) |
| Plan more than three years ahead | nobody will be asked for it (checklists are planned some years ahead) |
| Empty heading, stage without Actual | formulas may miss it; the stage is not scored |
| The company's score reads other columns, or leaves out a stage or tab | the two scores differ |

## Correcting (`fms_fix_preview`, `fms_fix_apply`)

- The bot names rows by number and columns by letter or heading. It gives a value, or `same_as_row`: the formula of a row where it
  works, with its row references moved.
- The card shows each cell before and after, and warns: a formula replaced by a value, a date in the future, a word where a date
  belongs, a Status not used in that column, a heading changed.
- Refused: rows above the headings, empty rows, a column that one formula fills (typing into it breaks all of it), more than 50 cells.
- Dates are written year first. After writing, a date that the sheet kept as text is reported.
- Shared-folder sheets need the same rights as every change there (Company data). For sheets read with an admin's login, the person
  who asks needs Drive changes (edit) and their own Google login with edit rights on that sheet.
- In Auto the card may be skipped, as for other sheet writes.

## Approaches

1. **Own tools for FMS sheets, on the existing card and Undo (chosen).** Headings repeat in every stage block and stand in row 6 or
   7, so an address has to come from the sheet's own row number and the stage.
2. Teach `sheet_edit_preview` stages and header rows: one tool for all, but it would need the FMS departments' access rules and
   both logins inside a tool that is made for simple tables.
3. Correct obvious typing mistakes without asking: rejected. "0112/2026" is probably 1 December, but only the doer knows.

## Not done

- A system that has no Plan and Actual at all, only a final date and a status with revisions, is not scored: which status counts as
  done or late is the company's decision.
- Mistakes in the company's own score formulas are listed, never changed by the bot on its own.
