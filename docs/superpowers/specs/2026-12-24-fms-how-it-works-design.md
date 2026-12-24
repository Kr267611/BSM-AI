# FMS dashboard: how each system works

Date: 2026-12-24. Asked by the owner in chat, with the company's FMS playbook attached: see how an FMS is made, look at all our
systems, and show everything in the dashboard: what, who, how. The go-ahead to build came with the request; the rest is the
builder's call.

## What the playbook and the real sheets say

An FMS is one row per item (a lot, an order) and one block per stage. The rows above the headings say **What** is done, **Who**
does it, **How**, and **When** (how much time the stage gets): once for the whole system, before the first block, and once per
stage. The doer fills in only **Actual** and **Status**. A formula makes the next **Plan** date; the **Rules** tab says which stage a
status leads to, or that the item is CLOSED; **Final Status** says where an item stands.

The company's sheets follow this in parts. Fourteen of them, from seven departments, were read again for this:

- What / Who / How / When rows are in nearly all of them, but the row's name is not always in column A, and the When row
  sometimes has none.
- When is a number of days, a part of a day (one hour, or "by 11:15"), or words ("5th of month", "Daily").
- Only one has a Rules tab as a table, with "Stage Move To" for the next stage. Several have a Rules tab in plain words.
- Some Status columns have two fixed words, some hold 200 different remarks.
- Checklists have no stages: one row per task and day, with a name and a frequency.

The app read only the stage's name and doer from all this.

## What people get

On a system's page, under its score, **How this system works**:

- **What, Who, How, When** as the sheet's own rows say it, with the PC, HOD and owner from the company's system list, and what one row is.
- **The stages in order**: number, what is done, the doer (opens their page), how, the time it gets, where to fill in Actual and
  Status, where the Plan date comes from, every status with where it leads, and how many items wait there **now** and how many of
  those are overdue. Both numbers open their jobs.
- **Where the items stand**: how many rows there are, how many still have an open stage, and what the Final Status column says.
- For a checklist, instead of stages: **the tasks**, who does each, and how often.
- **Checked against the playbook**: which of its points the sheet has, and what is missing where ("Stages 3 and 4 have no Status
  column"). It is a list of what to add; the app writes nothing.
- **Rules in plain words**: the text of the Rules / HOW / How to use tabs, folded.

On a department's page each system's line also says what the system is for. On a doer's page each stage says how it is done and how much
time it gets.

## How

- `fms_method.py`, pure: `read` (one tab's grid and layout to its method), `plans` (where Plan dates come from, from the formulas of
  the first data rows), `notes` (a text tab's lines), `page` (all of it with the numbers of now, for the screen). The skill's draft uses the same
  `read`, so the chat knows the same.
- **No more reading than before for the first part**: `read` works on the grid that is read every 15 minutes anyway.
- The Rules tab, the text tabs and the formulas are other Google calls. They are read when a system is set up, and then for ten
  systems after each background sync, each at most once a day (`departments.learn_methods`). When Google says it is too
  much, the rest waits for the next sync. The system's skill for the chat is then drafted again if the rules changed.
- The When row and the Plan formula are compared only when the formula counts from another stage's date: "15 days after the entry"
  and "4 days after the stage before" can both be right.
- Kept in a table of its own, `dept_methods` (a line per system), so that lists of systems stay small. Not in `warehouse`: the
  chat's SQL cannot see it.
- `GET /api/fms/dashboard` sends it as `how` for one system; same access rule as the numbers. `GET /api/fms/jobs` gets `what=open` (all
  open jobs of a stage, also those not due yet) and `tab`, because two tabs of a system can have a stage of the same name.
- A time that is a part of a day is a duration under six hours ("1 hour"), else a time of day ("by 11:15").
- More than 12 different texts in a Status column are free text: the page says how many, not which.

## Left out

- Correcting a sheet from here: Ask FMS does it with an approval card.
- Guessing where a status leads when there is no Rules tab.
