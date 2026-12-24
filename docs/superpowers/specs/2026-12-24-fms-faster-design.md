# FMS panel: opens fast, also while the sheets are read

**Why:** the owner opened the Doer-wise tab 37 seconds after a server restart and looked at an empty page for a long time.

## What was measured (made-up jobs, a fast PC; the live server has a fraction of its power)

| Where the time goes | Before |
|---|---|
| Reading 24 sheets again (72,000 jobs, nothing changed) | 6.4 s, and for all 6.4 s the server answers nobody |
| Doer-wise / System-wise with 100,000 jobs in the database | 0.75 / 0.83 s, most of it for jobs the tab does not use |

The server reads every sheet at its start and every 15 minutes. That work ran on the one line that also answers every
request (chat, pages, sign-in), and it wrote every job again even when its sheet had not changed.

## Design

1. **The sheets are read beside the requests.** Turning a sheet into jobs, saving them and working out the weekly scores
   run in a worker thread; only waiting for Google stays on the main line. The same for the company's system list and for
   looking for stages ("Connect all sheets").
2. **An unchanged sheet is not written again.** The new jobs are compared with the saved ones, not with a remembered
   mark, so a wrong or missing row is always put right by the next read.
3. **A department's weekly scores are worked out once**, after its last sheet, from the jobs of the kept weeks only.
4. **A tab loads the jobs it needs:** those planned in its period and the open ones planned before today. Two indexes.
5. **The page never stays empty.** A placeholder in the shape of the table while the first answer is on its way; opened
   again, a tab shows its last numbers at once and replaces them when the new ones arrive. Kept in memory only, per
   signed-in person, gone on reload.

**Because work now runs side by side:** one writer per system (its row is locked while its jobs are saved) and one per
department score. A system that was closed, removed, moved or set up again while its sheet was being read gets nothing
written from the old read.

## Measured after (96,000 made-up jobs in 24 sheets, same PC, real server and database)

| | Before | After |
|---|---|---|
| Doer-wise / System-wise / Weak spots, quiet server | 785 / 1048 / 1039 ms | 77 / 45 / 92 ms |
| Doer-wise while the sheets are read, worst case | 2145 ms | 255 ms |
| Reading 24 unchanged sheets | 17.7 s | 4.4 s |

## Not chosen

- **Keeping finished answers in the server's memory:** every place that changes jobs would have to clear it, and a missed
  one shows wrong scores. Not needed with 4.
- **A second server for reading sheets:** costs every month; 1 to 3 are enough at this size.

No number may change: every tab gives the same scores as before, tested against all jobs.
