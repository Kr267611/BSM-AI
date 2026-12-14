# Sunrise Home Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An animated mountain sunrise behind the greeting on the empty New chat page.

**Architecture:** One SVG component (`Sunrise`) drawn in code, animated with CSS keyframes in `globals.css`;
`Chat.tsx` renders it instead of `SilkThreads` when the chat is empty.

**Tech Stack:** Next.js 16 / React 19 / Tailwind v4, plain SVG + CSS. No new libraries.

**Spec:** docs/superpowers/specs/2026-12-14-sunrise-home-design.md

## Global Constraints

- Only on the empty New chat page; gone once a conversation starts.
- Sunrise plays once (~6 s); afterwards only the sun glow and the mist move.
- `prefers-reduced-motion: reduce` shows the finished sunrise with no animation.
- Greeting and question box stay readable on phone (375 px) and desktop.
- No new dependencies; no image files.

## Review Focus

- Reduced motion: final frame shown, nothing moving (check with emulated reduced motion).
- Phone width 375 px: mountain fills the width, greeting not covered by the bright sun.
- Text contrast: greeting over the brightest sky area still readable.
- Starting a chat removes the drawing (no sunrise behind answers).
- Unique SVG ids so nothing clashes with other SVGs (`bsm-sun-*` prefix).

---

### Task 1: Sunrise background

**Files:**
- Create: `apps/web/src/components/Sunrise.tsx` — `export function Sunrise(): JSX.Element` (aria-hidden SVG,
  absolutely positioned, `pointer-events-none`, `-z-10`, fills the empty-chat area)
- Modify: `apps/web/src/app/globals.css` — keyframes `bsm-sun-rise`, `bsm-sky-dawn`, `bsm-stars-fade`,
  `bsm-peak-glow`, `bsm-mist-drift`, `bsm-sun-pulse`, all disabled under `prefers-reduced-motion: reduce`
  with the end state shown.
- Modify: `apps/web/src/components/Chat.tsx` — render `<Sunrise />` in place of `<SilkThreads />` in the empty
  branch; delete `SilkThreads` and `THREADS` if nothing else uses them.

- [ ] **Step 1:** Build `Sunrise` and the keyframes per the spec (sky layers cross-fade night → dawn; sun
  translates up from behind the peak; stars fade; snow cap gets a gold overlay; mist paths drift).
- [ ] **Step 2:** `cd apps/web && npx tsc --noEmit && npm run lint` → no errors.
- [ ] **Step 3:** Browser check (web + api preview): screenshots at ~0.5 s and ~7 s on desktop; one at
  375×812; one with reduced motion emulated (via the `bsm-reduce` check in JS: computed `animation-name` is
  `none`); send a message and confirm the drawing is gone.
- [ ] **Step 4:** `npm run build` → succeeds. No commit until the owner asks.
