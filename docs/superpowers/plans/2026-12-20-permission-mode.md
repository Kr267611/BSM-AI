# Permission mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A chat Permission mode (Ask every time / Auto) where Auto skips the card for in-company writes, only for people an admin allows.

**Architecture:** A per-call `Tool.auto` predicate, an `auto` flag on `orchestrator.run` checked against the `auto_mode` access module before every call, and a + menu in the web chat that sends `permission`.

**Tech Stack:** FastAPI + Postgres (pytest), Next.js 16 / React 19 (node --test on pure .ts).

**Spec:** docs/superpowers/specs/2026-12-20-permission-mode-design.md

## Global Constraints

- Module key `auto_mode`, label "Auto mode in chat", levels `("view",)`; admins always have it.
- Request field `permission`, values `"ask"` (default) and `"auto"`; anything else is a 422.
- Event `{"type": "auto_approved", "tool": str, "summary": str, "card": dict | None}`.
- localStorage key `bsm:permission`.
- UI text plain English; no company data in tests (sample emails only).

## Review Focus

- A person whose `auto_mode` is taken away mid-answer: the next write shows a card.
- `permission: "auto"` from someone without `auto_mode`: every write shows a card.
- A Drive plan with Trash plus renames: card.
- `tool.auto` raising: card, not a crash.
- Office PC (shared) `run_task` and `open_url` on the own PC: card.

---

### Task 1: Server

**Files:** `apps/api/app/access.py`, `app/main.py`, `app/tools.py`, `app/drive_edit.py`, `app/office_pc.py`,
`app/orchestrator.py`; tests in `tests/test_permission_mode.py`.

**Interfaces — Produces:** `Tool.auto`, `drive_edit.without_trash(plan_id, email) -> bool`,
`orchestrator.run(..., auto: bool = False)`, `ChatIn.permission`.

- [ ] Write tests: Auto + allowed skips the card and yields `auto_approved` then the result; Ask shows the card;
  Auto without `auto_mode` shows the card; access taken away between two calls shows the card for the second;
  `tool.auto=None` (WhatsApp) asks in Auto; `tool.auto` raising asks; `without_trash` False with a trash action;
  sheet/drive/personal `run_task` tools have `auto`, `wa_send`/`open_url`/office `run_task`/screen don't;
  `/api/chat` rejects `permission: "maybe"` with 422 and passes `auto` through; `MODULE_LABELS` has `auto_mode`.
- [ ] Run: `cd apps/api && uv run pytest -q tests/test_permission_mode.py` — Expected: FAIL.
- [ ] Implement.
- [ ] Run the same — Expected: PASS; then the full API suite — Expected: all pass.
- [ ] Commit.

### Task 2: Web

**Files:** `apps/web/src/lib/permission.ts`, `src/lib/turns.ts`, `src/lib/api.ts`, `src/components/SheetPicker.tsx`,
`src/components/Chat.tsx`, `src/components/RunTrace.tsx`, `src/components/AccessForm.tsx`; tests in
`tests/permission.test.mjs`.

**Interfaces — Consumes:** the `auto_approved` event and `permission` field from Task 1.
**Produces:** `type PermissionMode = "ask" | "auto"`, `modeToSend(saved: string | null, allowed: boolean): PermissionMode`,
`modeNote(mode: PermissionMode): string`, `autoDone(turn: Turn): AutoStep[]`.

- [ ] Write tests: `modeToSend` gives "auto" only for saved "auto" and allowed; `modeNote` texts; `applyEvent` turns
  `auto_approved` into an `auto` step; `autoDone` lists them.
- [ ] Run: `cd apps/web && npm test` — Expected: FAIL.
- [ ] Implement, including the + menu and "Auto done" lines.
- [ ] Run `npm test`, `npx tsc --noEmit`, `npx eslint src`, `npm run build` — Expected: pass.
- [ ] Commit.

### Task 3: Docs and checks

- [ ] CLAUDE.md approval rule and ARCHITECTURE.md describe Auto.
- [ ] Browser check on a local server: + menu, mode switch, note, an Auto done line from a fake tool.
- [ ] All suites (API, web, extension, desktop, PC connector) pass. Commit and push the branch.
