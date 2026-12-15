# Drive edit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The AI renames, moves, trashes, restores Drive files and edits own Google Sheets / Docs, each after an approval card, with a log and Undo.

**Architecture:** New `app/drive_edit.py` (Drive/Docs REST with the user's token, plan -> card -> apply -> log -> undo, same shape as `sheet_edit`). Own-Drive sheet cells reuse `sheet_edit` with a `UserSheetIO`; `sheet_plans.source` says which IO a plan belongs to.

**Tech Stack:** FastAPI, Postgres, requests, Next.js.

**Spec:** docs/superpowers/specs/2026-12-15-drive-edit-design.md

## Global Constraints
- Never call Drive `files.delete` or any permission/sharing endpoint.
- Scope `https://www.googleapis.com/auth/drive`; missing scope message contains "dobara Google se login".
- Max 20 actions per plan; plan expires after 15 minutes; Hinglish user-facing text.
- Tests never call Google: they replace `drive_edit._http`.

## Review Focus
1. A plan made by one user applied/undone by another -> refused / 404.
2. The file changed between card and approve -> nothing written ("stale").
3. Google 403 (no rights) at apply -> clear message, nothing logged as done.
4. A shared-folder sheet plan passed to the own-Drive apply tool (or the reverse) -> refused.
5. Double approve (two clicks) -> applied once.

---

### Task 1: drive_edit core
**Files:** Create `apps/api/app/drive_edit.py`, `apps/api/tests/test_drive_edit.py`; Modify `google_login.py` (EDIT_SCOPE, `can_edit_drive`), `store.py` (drive_plans, drive_changes, sheet_plans.source).
**Produces:** `preview(args, email) -> dict`, `card(plan_id)`, `reject(plan_id)`, `apply(args, email)`, `undo(plan_id, email)`, `can_edit(email) -> str|None`, `UserSheetIO(email)`.
- [ ] Tests: rename+undo; trash never DELETE; missing scope; stale; ambiguous name; doc replace with requiredRevisionId (+ stale, + not found); move+undo; 403; double apply; other user's plan.
- [ ] Run, see them fail; implement; run, pass.

### Task 2: tools + endpoints
**Files:** Modify `tools.py` (DRIVE_EDIT_TOOLS, plugin `drive_edit`), `store.py` (plugin row), `sheet_edit.py` (`source` on preview/apply), `main.py` (`GET /api/drive-changes`, `POST /api/drive-changes/{plan_id}/undo`, sheet undo picks IO by source), `orchestrator.py` (summary).
- [ ] Tests (`test_drive_edit_api.py`): tools offered only with Google + plugin on; apply tool needs approval with card; mismatched source refused; endpoints own-only, undo by another user 404.

### Task 3: web
**Files:** `ApprovalCard.tsx` (Drive card), `lib/api.ts` (DriveCard type), `app/sheet-changes/page.tsx` ("Drive changes", file changes + Undo / Version history link), `Sidebar.tsx` label.
- [ ] tsc, eslint, build, browser check of the page.

### Task 4: docs + checks
- [ ] DEPLOY.md: drive scope + Google Docs API; full API, connector, web checks; self-review.
