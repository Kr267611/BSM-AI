# FMS dashboard: everything that is and is not happening, on one page

Date: 2026-12-24. Asked by the owner in chat: a dashboard inside the FMS module from which he knows everything that is
happening in the systems and everything that is not. He left the layout to the builder, so every choice here is the
builder's call.

## Today

The numbers are spread over ten tabs: scores by department, system and doer, weak spots, the state of each sheet. Nobody sees
at a glance how the company did, what is stuck now, and which systems nobody fills in. Every tab but Score shows full weeks
only, so today's work is nowhere.

## What people get

A new first tab, **Dashboard**, that `/fms` opens on. The ten other tabs stay as they are. One row of filters on top (last
week / 4 weeks / 8 weeks, one department or all) counts for the whole page. Top to bottom:

1. **Score**: the company score of the period, its grade, the change against the weeks before, and what it is made of
   (planned, done, on time, late, pending, average delay), beside the score of the last 8 weeks as a line.
2. **Right now**: due today and still open, marked done today, this week so far, and late now split by how long
   (1 to 7 days, 8 to 30, over 30). Counts open their jobs.
3. **Ask**: one question box. The answer opens in the Ask FMS tab. Only for people with Chat.
4. **Where work is stuck**: the systems, stages and doers with the most late jobs now, and the jobs waiting longest.
5. **Departments**: score, change, planned, done, late, pending, late now. Pressing one shows the page for it, and then the
   table lists its systems.
6. **Who is doing well and who is not**: lowest systems, lowest doers, best doers of the period.
7. **Are the systems running**: how many rolled-out systems are connected, wait for setup, do not open or are not scored; which
   ones need a person, and why; and connected systems in which **nothing was marked done for 14 days**. That is the "what
   is not happening" that no other tab shows.

## How

- `GET /api/fms/dashboard?weeks=1|4|8&department=`, FMS view, own departments only (`fms_dashboard.build`). One request
  for the page, so all numbers are from the same moment.
- **Same numbers as the other tabs**: the period's jobs and the open old ones from `departments._stage_pairs`, scored by
  `fms_weak.side`; doers by `fms_weak.by_doer` (at least 5 planned jobs to be ranked). Pooled, never averaged.
- **Trend and change** need up to 16 weeks. They are counted in the database per system and week and put into the same
  formula (`dept_score.company_score`), so no job is loaded for them. The change is in points against the same number of
  weeks before. Scores are live, as on the Score tab: older weeks had more time to finish their late jobs, and the page says so.
- **Late now** = open jobs planned before today, any week (`fms_weak.waiting`). Jobs without a doer name cannot be in the
  doer list, so their number is written under it.
- **Nothing done for 14 days**: connected systems without an Actual date in the last 14 days. An Actual date after today is a
  typing mistake and does not count as work. A new index on `actual_date` keeps this and "done today" quick.
- **Jobs behind a count**: `GET /api/fms/jobs?what=late|late_week|late_month|late_old|due_today|done_today&department=`, over all
  departments the person sees, longest waiting first, at most 300; the list says when there are more.
- **Question box**: the question goes to the chat inside the page, never through the address, so a link cannot make the bot do
  something.
- **Look**: the light look, no new package. The line is one series in the accent colour with a readout per week and a table for
  screen readers; bars of late jobs use the red of "late", always beside their number. While other filters load, the last
  numbers stay, dimmed.
- The page asks again every 5 minutes while it is open; sheets are read every 15 minutes, and it says when that was.

## Left out

- Money, parties and quantities: FMS sheets have no common column for them.
- Sending reminders from here: the Reminders tab does it, and the page links to it for people with FMS edit.
