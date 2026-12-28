# FMS panel: one system, several tabs

**Changed on 2026-12-28:** BSM AI decides about the tabs, asks nothing about them, and adds them to connected systems by itself. The table below
and "Nothing is added to a connected system by itself" are the first version; see `2026-12-28-fms-by-itself-design.md`.

**Why:** in some sheets one system's work is spread over several tabs (a hiring system: shortlisting in one tab, joining in
the next). BSM AI counted one tab per system, so the score covered only a part of the work, and every such system waited for
a person: "stages are also in the tab ...". Three more systems waited only because of the tab "Data Feeder", which is the
company's own score tab.

**Goals**
- All work tabs of a system count together: one score, each job counted once, each job still shows its tab and row.
- "Data Feeder" is left out by itself and is never a reason to ask.
- BSM AI reads the tabs and says what each one is; a person only decides what it can't.

**Anti-goals:** a job counted twice without anybody noticing; a tab counted on a guess; a tab left out without a word.

## Which tabs count (`fms_tabs.py`, pure)

The best tab is chosen as before and always counts. Each further tab with stages gets one answer:

| What BSM AI sees | Counted | Asks |
|---|---|---|
| Named "Data Feeder" (company score tab), or a copy / old / backup by its name | no | no |
| At least 9 of 10 of its jobs are also in the counted tabs | no | no |
| Some of the jobs (2 of 10 or more, seen from either tab) are in both | no | yes |
| The same stages, other jobs: last year's list, or one list per month | no | yes |
| Its rows have nothing to compare them by | no | yes |
| Not read in full (more than 8 tabs with stages) | no | yes |
| Other stages and other jobs | **yes** | no |
| No dated job yet, other stages | **yes** | no |

"The same job": the rows share a word or number that few rows have (a name, a lot; not a serial number or a date), the Plan
date is the same, and the stage or the Actual date is the same too.

A system is connected by itself only when nothing is left to ask. Two systems of the list with the same sheet always ask when
more than one tab would count, because BSM AI can't know which tab belongs to which system.

## How it is kept

- The first tab stays in `dept_systems.tab` / `layout`; further ones are in the layout as `more: [{tab, layout}]`. The check
  that nothing is saved from an old read (`_READ_FROM`) therefore covers them.
- `warehouse.dept_stage_jobs` gets a column `tab`.
- A read takes all counted tabs or nothing: if one has another layout or is gone, the last numbers stay and the panel names
  the tab.
- A stage name that two tabs use for different work gets the tab's name added. Tabs with the same list of stages are one
  process in several lists: their stages count together.

## What people see

- **Setup pending:** every tab with stages, its number of stages and jobs, their dates, and why it is ticked or not. The
  ticks can be changed before connecting. The setup form has the same ticks, with each ticked tab's stages below.
  A tab that already counts in another system is not ticked there.
- **Connected:** the counted tabs. For a system connected before this change the panel names the tabs that are not counted
  yet; a person adds them with "Choose tabs". Nothing is added to a connected system by itself, because its score would
  change without anybody having asked for it.
- **Ask FMS** knows all counted tabs and says the tab with a row number.
- Sheets looked at before this change that have more than one tab with stages are looked at once more in the background.

## Approaches

1. **Further tabs inside the system's layout (chosen).** Small change; old rows, the old page and the old server keep working.
2. A table with one row per system and tab: cleaner on paper, but every read, guard and report would need a join for the few
   systems that have more than one tab.
3. One system per tab: no change in the code, but the company's list has one system, and the scores would be split.
