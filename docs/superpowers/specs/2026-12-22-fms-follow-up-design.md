# FMS follow-up: locked weeks, doer list, reminders, Monday report, my score

Date: 2026-12-22. The owner approved the list of steps in chat; the details below marked "call" are the builder's.

## Why

The FMS panel shows scores, but nobody is told about late work, and a past week's score keeps changing: a job that was
pending at the end of the week (-100) and is done ten days later turns the same week into -50, and a row removed from
the sheet disappears from its week. Owners need the number as it stood, the right person's number to call, and a
summary every Monday without asking for it.

## What people get

1. **Locked weeks.** After a week ends, its scores are saved once and never change. The Score tab shows both: the score
   at week close and the score now.
2. **Doers.** A list per department of the doers found in the sheets, with WhatsApp number and login email, and the
   department's HOD. Can be filled one by one or pasted as a table.
3. **Reminders.** Every day, a ready message for each doer with late jobs, and one for the HOD with jobs late by 3 days
   or more. A person opens it in WhatsApp and presses Send there; the panel remembers who opened it and when.
4. **Monday report** (tab "Weekly report", as a week can start on another day). Saved by itself when the week is locked: department scores against the week before, weakest
   systems, weakest doers, late jobs. Can be copied or opened in WhatsApp.
5. **My score.** A signed-in person whose email is on the doer list sees only their own score and late jobs.

## Rules

- **When a week locks (call):** at the first full refresh after 10:00 on the first day of the next week, so Saturday's
  last entries can still be filled in, and only until the end of the second day. Only the last full week is locked; older weeks are never locked afterwards, as that
  would pass today's numbers off as old ones. The lock keeps how many systems could not be read at that moment.
- A department with no planned jobs that week is not locked.
- The locked rows are the week's rows of `dept_weekly_scores` (department, each system, each doer), kept for good.
- **A doer is a name inside one department (call),** compared case- and space-blind like the score. The same name in
  two departments may be two people, so numbers are not shared between departments.
- WhatsApp numbers: 10 digits get the country code 91; another country's number needs a plus and 11 to 15 digits. Anything else is refused.
- Numbers and emails are shown only to people with FMS edit, for their departments: the Doers and Reminders tabs are
  theirs only.
- **No message leaves by itself.** BSM AI prepares, a person sends. This keeps the repository's rule that messages need
  a person's approval, and needs no WhatsApp Business account. Automatic sending needs that account and is a later step.
- "Late" is the same as everywhere: not done and Plan date before today. Jobs without a doer name have no doer
  reminder; they count in the HOD's.
- The Monday report covers the whole company once; each person sees only their departments in it.
- My score needs only a login. It matches the person's own email and never takes a name from the request.

## Non-goals

- Sending through the WhatsApp Business API, email or on a timer.
- The general Reports & alerts page's scheduler.
- Writing anything to an FMS sheet.

## Approaches

1. **Lock by copying the computed rows after a refresh (chosen).** No second calculation, so a locked number is exactly
   what the panel showed.
2. Keep every version of every job: could rebuild any past day, but stores the sheets again every 15 minutes.
3. A separate cron service: one more thing to deploy; the refresh loop already runs every 15 minutes.

For reminders: a WhatsApp link per message (chosen, works today) / the sender's own phone through the Android app (only
people with the app) / Business API (needs a Meta account, approved templates and a price per message).

## Parts

| File | What it does |
|---|---|
| `fms_lock.py` | Table `dept_locked_scores`; `due_week(now, first_weekday)`, `lock(week)`, `locked(week)` |
| `fms_doers.py` | Tables `dept_doers`, `dept_heads`; list, save, paste, phone check, `my_score(email)` |
| `fms_remind.py` | Pure messages from late jobs; table `dept_reminders` for who opened what |
| `fms_report.py` | Table `dept_reports`; built right after the lock; read for a person's departments; text to share |
| `departments.py` | `refresh_all` calls the lock; `overview` / `department_detail` add `locked` |

Routes: `GET/PUT /api/fms/doers`, `POST /api/fms/doers/import`, `PUT /api/fms/heads`, `GET /api/fms/reminders`, `PUT /api/fms/reminders/text`,
`POST /api/fms/reminders/opened`, `GET /api/fms/reports` (FMS edit, except the reports: FMS view) and `GET /api/my-score`
(signed in).

Pages: tabs "Doers", "Reminders" and "Weekly report" in the FMS panel; page `/my-score`, shown in the rail only to people
on the doer list.
