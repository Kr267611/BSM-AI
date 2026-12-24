# FMS: every doer in one list, best to weakest

Date: 2026-12-24. Asked by the owner in chat after reading the PRD of the company's older scoring dashboard, which has such
a list. Details marked "call" are the builder's.

## Today

Weak spots lists doers one department at a time, lowest first. Nobody can see all doers together, or who does best.

## What people get

**Doer-wise tab**, next to System-wise, with the same columns: Planned, Actual (done), Late, Pending, Score, Late now, Average
delay, Most delayed job. One row per doer, best score first; every column sorts; one department or all; a search box; last
week, 4 weeks (first shown) or 8 weeks. Under a name: the doer's systems with the score in each. Counts open their jobs.

## Rules

- **Who is ranked.** Doers with at least 5 planned jobs in the period (`fms_weak.MIN_JOBS`, the rule of Weak spots). One job
  done on time would otherwise be the best score of the company, and one late job the worst; the older dashboard has people
  without any work at the top. The others are listed under the table with their counts and without a score. A doer with no
  job in the period but an old one still open is in that list too, so nothing late disappears.
- **Same score**: more planned jobs first (call). 0.00 over 60 jobs says more than 0.00 over 5.
- **Who is one doer**: a name inside one department, compared case- and space-blind, as everywhere in the panel. The same name
  in two departments may be two people, so it is two rows.
- **Jobs without a doer name** count for their system only; the tab says how many there are.
- **Numbers**: `fms_weak.by_doer`, pure, on top of `fms_weak.side`. `GET /api/fms/by-doer?weeks=1|4|8`, FMS view, own
  departments only.
- **Bot**: `fms_scores` gets `show="doers"`: the same list, shortened to the best 20 and the weakest 20 (call: every row costs
  money in each answer).

## Not in it

Ranking by month or year (jobs older than 8 weeks are not kept for this), and login emails or phone numbers (Doers tab).
