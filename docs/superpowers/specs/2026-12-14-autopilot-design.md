# Autopilot: rules approved once, run on their own — design

## Why

The owner wants the agent to do recurring work by itself: send FMS reminders, fill sheets, make the month-end
Excel, raise alerts — without anyone pressing a button each time. Today reports and watches are saved with a
schedule but never run on their own (no scheduler), every write needs a live approval click, and the free Render
server sleeps after 15 minutes, so nothing inside it can keep time.

## Decision from the owner

Option (b): **the owner approves a rule once; after that it runs on its own every time.** Anything outside the
approved rule still asks for approval.

## Goals

- An **Autopilot** page: one line per rule — what it does in plain words, when it runs, last run, what it did,
  On/Off. Replaces the Reports page (existing reports become rules that only read and report).
- Rules can be made from chat in plain language ("roz 10 baje FMS ke late doers ko reminder bhejo"). The agent
  turns it into a rule, does a **trial run that changes nothing**, and shows the owner exactly what it would have
  done (messages and recipients, sheet cells before → after, files). The owner approves the rule from that card.
- Scheduled runs act without a click **only inside the rule's approval**:
  - only the action tools the rule lists (e.g. `wa_send`, `sheet_edit`);
  - within its limits: max actions per run, max messages per day, and for sheets only the approved
    sheet/tab/columns;
  - anything else (another tool, over a limit, a different sheet) is not done; it goes to the owner as a
    pending approval and the run says what was skipped.
- Every run is logged (Logs page, source "autopilot"); a failed run or a skipped action notifies the owner.
- Schedules: daily at a time, chosen weekdays, a date each month, or every N hours (India time).
- Watches (alerts) are checked by the same timer.

## Non-goals (this round)

- Real WhatsApp delivery: `wa_send` today only writes to the outbox ("demo mode"). Autopilot will queue
  messages exactly as chat does; connecting a real WhatsApp provider is a separate piece of work.
- Rules triggered by events (a new row in a sheet) — time-based only for now.

## Anti-goals

- No action outside what the owner saw and approved in the trial run's scope.
- A rule must never run twice for the same slot (two timers waking at once).
- Changing a rule's wording, tools, limits or sheet needs a fresh approval.

## Approaches (how the timer runs)

1. **Timer in the app, woken by a free GitHub Actions schedule (chosen).** The app checks due rules every
   minute while awake; a GitHub workflow calls `POST /api/autopilot/tick` (protected by `AUTOPILOT_SECRET`)
   every 15 minutes so the free server is awake to do it. Free; runs can start up to ~15 minutes late, plus
   GitHub's own delays.
2. **Render Starter plan, timer in the app only.** Exact times, simplest, about $7/month. Same code as 1 —
   switching later just means the GitHub schedule stops mattering.
3. **Render's separate cron service.** Paid, a second service to maintain. Rejected.

## How it works

- Table `autopilot_rules`: id, name, instruction (plain words), schedule, bot, allowed_tools, limits (JSON),
  approved_by, approved_at, approved_hash (hash of everything that needs approval), enabled, last_run, next_run,
  last_status. Table `autopilot_runs`: rule, slot, started, finished, status, actions done/skipped, run id.
- Tick: pick due rules with a row lock and a unique (rule, slot) row so a slot runs once; run each through
  `orchestrator.run` with source `autopilot` and the rule's scope.
- Orchestrator approval step: in an autopilot run, an action inside the scope is approved automatically and
  counted; outside it, the call returns "needs owner approval" to the model, the action is saved as pending
  for the owner, and the run continues.
- Trial run: same path with every action tool replaced by a recorder; the card lists what was recorded.
- Approval of a rule stores `approved_hash`; a rule whose hash no longer matches is paused until re-approved.

## Left to the builder

Page styling, exact wording of the trial card, retry policy for a failed run (default: no retry, notify owner),
how many runs are kept in history.
