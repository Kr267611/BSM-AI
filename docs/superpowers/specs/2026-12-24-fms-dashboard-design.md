# FMS dashboard: everything that is and is not happening, on one page

Date: 2026-12-24. Asked by the owner in chat: a dashboard inside the FMS module from which they know everything that is
happening in the systems and everything that is not. After seeing the first version they asked for the departments on top, and
to go from a department to its systems, from a system to its doers, and to one doer's summary, with the same numbers on every
step: planned, actual, on time, delayed, score, overdue and pending, the ten tasks stuck longest, the most delayed ones, and
the weak performers. The rest of the layout is the builder's call.

## Today

The numbers are spread over ten tabs: scores by department, system and doer, weak spots, the state of each sheet. Nobody sees
at a glance how the company did, what is stuck now, and which systems nobody fills in. Every tab but Score shows full weeks
only, so today's work is nowhere.

## What people get

A new first tab, **Dashboard**, that `/fms` opens on. The ten other tabs stay as they are. One row of filters on top (last
week / 4 weeks / 8 weeks, and the department) counts for the whole page. There are four steps:

| Step | On top | Then |
|---|---|---|
| All departments | A line per department with all numbers, and a total | Tasks, weak and strong performers, score by week, today, stuck work, are the systems running |
| A department | Its score card, all its systems | Tasks, its doers (weakest first), today, stuck work, are its systems running |
| A system | Its sheet and what is wrong with it, its score card, its doers | Tasks, its stages, today |
| A doer (of one department) | Their score card, the systems they work in | Tasks, their stages, today |

- **The numbers**, in the company's words: Planned, Actual (done), On time, Delayed, Pending, Overdue, and the score with its
  change against the weeks before. A table is sorted by pressing a column; on a phone each line is a card. Every number opens its jobs.
- **Tasks to look at first**: ten open tasks stuck longest after their Plan date, and ten tasks of the period that were done
  the most days late. The system and the doer in them can be pressed too.
- **Weak performers**: doers and systems with the lowest score among those with at least 5 planned jobs, and the best doers.
- **Score week by week**: the last 8 weeks as a line, of whatever is open.
- **Right now**: due today and still open, marked done today, this week so far, and overdue split by how long (1 to 7 days, 8 to
  30, over 30).
- **Ask**: one question box. The answer opens in the Ask FMS tab. Only for people with Chat.
- **Where work is stuck**: the systems, stages and doers with the most overdue jobs.
- **Are the systems running**: how many rolled-out systems are connected, wait for setup, do not open or are not scored; which
  ones need a person, and why; and connected systems in which **nothing was marked done for 14 days**. That is the "what
  is not happening" that no other tab shows.
- **The way back**: a path on top (All departments > Sales > Order FMS), and the browser's Back, because every step has its own
  address. A person with one department starts in it.

## How

- `GET /api/fms/dashboard?weeks=1|4|8&department=&system=&doer=`, FMS view, own departments only (`fms_dashboard.build`). One request
  for the page, so all numbers are from the same moment.
- **Same numbers as the other tabs**: the period's jobs and the open old ones from `departments._stage_pairs`, scored by
  `fms_weak.side`; doers by `fms_weak.by_doer` (at least 5 planned jobs to be ranked). Pooled, never averaged.
- **Trend and change** need up to 16 weeks. They are counted in the database per system and week and put into the same
  formula (`dept_score.company_score`), so no job is loaded for them. The change is in points against the same number of
  weeks before. Scores are live, as on the Score tab: older weeks had more time to finish their late jobs, and the page says so.
- **One doer** is a name inside one department, typed in several ways ("Asha", "asha "); their page covers all their systems in it.
  Jobs without a name are a line of their own that opens nobody.
- **Overdue** (the other tabs say "Late now") = open jobs planned before today, any week (`fms_weak.waiting`). Jobs without a doer name cannot be in the
  doer list, so their number is written under it.
- **Nothing done for 14 days**: connected systems without an Actual date in the last 14 days. An Actual date after today is a
  typing mistake and does not count as work. A new index on `actual_date` keeps this and "done today" quick.
- **Jobs behind a count**: `GET /api/fms/jobs?what=` with the same filters and `stage`: `planned|done|on_time|delayed|pending` of the
  period, `late|late_week|late_month|late_old|due_today|done_today` of any week. Most days first, at most 300; the list says when
  there are more.
- **Question box**: the question goes to the chat inside the page, never through the address, so a link cannot make the bot do
  something.
- **Look**: the light look, no new package. The line is one series in the accent colour with a readout per week and a table for
  screen readers; bars of late jobs use the red of "late", always beside their number. While other filters load, the last
  numbers stay, dimmed.
- The page asks again every 5 minutes while it is open; sheets are read every 15 minutes, and it says when that was.

## Left out

- Money, parties and quantities: FMS sheets have no common column for them.
- Sending reminders from here: the Reminders tab does it, and the page links to it for people with FMS edit.

## Added on 2026-12-25: boxes that open in place, and dates picked by hand

Asked in chat: no going to another page to see a department's systems and a system's doers, and a date filter.

- A department's line opens a box right below it with its systems, and a system's line a box with its doers stage by stage: name,
  score, planned, actual, on time, delayed, pending, overdue. Several can be open at once, and they stay open when the dates change.
  Stages come in the order of the sheet; at each stage the weakest doer is first.
- The boxes ask the same `GET /api/fms/dashboard` as the pages, so the numbers are the same. In one system each line of
  `tables.stages` also has `no` (its place in the sheet) and `doers`.
- The pages of a department, a system and a doer stay; each box links to its page.
- From and To: any days up to today, at most 366, sent as `start` and `end` in place of `weeks`, also for the jobs behind a count.
  The change is against as many days before. Overdue counts open jobs of any date, whatever is picked.

Asked next, the same day: the same doer by doer, with one score, the systems a doer has tasks in, and where how many tasks were
"minus".

- The first page also lists the doers of all departments, weakest first, with a search by name. A doer is a name inside one
  department, so a name in two departments is two lines, each with its department.
- A doer's line opens their systems, each with **Minus tasks** (planned in the period and pending, or done late) and **Minus
  points**: its part of the doer's score. A pending task costs a full minus and a late one half, as in the score, so the points of
  all systems together are the score (but for rounding). A system opens the doer's stages in it.
- `tables.doers` also comes for all departments; every line has `minus`, and a doer's systems `minus_points`. `what=minus` lists the jobs.
