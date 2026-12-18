# Design: a light, calm look for the whole app

Date: 2026-12-18. Status: approved in conversation, pending review of this document.

## Why

The owner showed a screenshot of another business tool and asked for "the whole app's UI/UX like this". That
tool is light and quiet: warm off-white and white surfaces, thin lines, plenty of space, a serif page title, small
grey helper text, status shown as small rounded labels, a slim icon rail with a second panel beside it, and one dark
green accent. BSM AI today is dark only (`<html data-theme="dark">`), with a midnight sidebar, cobalt blue actions
and an animated ship scene behind the chat.

The aim is that staff in the office find BSM AI calm, readable and plain, not dark and technical. Success: every
screen of the web app (and the screens that show it: the desktop app and the Chrome side panel) looks like one
light product in that style, and nothing anyone does today works differently.

Three mockups were shown and accepted as the direction (session files, not in the repo):
`/tmp/claude-0/s/914603569446/scratchpad/mock-light/light-chat.png`, `light-connectors.png`, `light-fms.png`
(the HTML that made them: `mock-light/build.js`). The FMS mockup's new "order page" was rejected (see Non-goals).

## Decisions the owner made

- **Light only.** Remove the dark theme; no light/dark switch.
- **Navigation like the mockup:** a slim icon rail always on the left, with a second panel beside it where a
  page has a sub-list (see Navigation).
- **Remove the ship scene** from the chat home (and its glow). The home keeps the greeting, the input box and the
  starter buttons it has today.
- **FMS stays as it is.** Its tabs, tables, drawers and behaviour do not change; it only takes the new colours,
  fonts and page header like every other page.

## Goals

1. One light palette for the whole web app, set in one place (`apps/web/src/app/globals.css` tokens).
2. Page titles in a serif font; body text stays Schibsted Grotesk.
3. The accent (buttons, links, focus ring, selected states) becomes a deep green instead of cobalt blue.
4. The two-level navigation (rail + panel) on desktop; the phone drawer restyled light.
5. A shared page header like the mockup: serif title, one grey line under it, actions on the right, a thin line
   below the header.
6. Status as small rounded labels ("pills") on the Connectors list, as in the mockup, plus a one-line summary
   above the list ("2 need a look" and a sentence naming them, or "All working").
7. Every screen that has its own hard-coded dark colours is redone light: sidebar, chat home, chat messages,
   voice mode, login, dialogs and menus, and the desktop app's start page (`apps/desktop/start.html`).
8. The logo keeps its shape (the orb with a silk thread) and is recoloured to the new green, in the sidebar, on
   the home screen, in the favicon (`apps/web/src/app/icon.svg`) and in the desktop app's icon
   (`apps/desktop/bsm.ico`).
9. The Chrome extension's side panel page (`apps/chrome_extension/panel.html`: its own header, status dot, Stop,
   reload and settings buttons, and settings strip, above the chat frame) is restyled light, so no dark band sits
   over the light chat.

## Non-goals

- No new features or flows. In particular **no FMS "order page"** (the step-by-step order view in the third
  mockup) and no new suggestion chips: the chat home keeps exactly the four starter buttons it has today
  (`Starters` in `Chat.tsx`), restyled as rounded chips like the second mockup.
- No change to any page's content, order of sections, tables or behaviour beyond what Goals 5 and 6 name.
- No change to the API, the database or access rules. The Chrome extension changes only in how `panel.html`
  looks (Goal 9).
- No desktop release in this work. `start.html` and `bsm.ico` change in the repo; they reach installed apps with
  the next desktop release (version bump in `apps/desktop/main.py` and `apps/api/app/pc_link.py`, `desktop-v*`
  tag), which the owner approves separately. Do not bump those versions here: the API bump makes installed apps
  offer a download before the new installer exists.
- No dark mode, no theme switch, no "follow the system" setting.

## Anti-goals (would be a failure even if it looks right)

- Grey text staff cannot read on a bright office screen. Every text colour must reach a contrast of at least
  4.5:1 on both `surface` and `paper`; status colours (ok, attn, bad) the same on their soft backgrounds.
- A page or button someone could open before is now missing, or one they could not open now shows. The rail and
  panels must use the same `canOpen` / `can` checks the sidebar uses today.
- The phone becomes harder to use: the drawer, the bottom-of-screen chat input and touch targets (at least 36px)
  stay as they are today.
- FMS behaves or reads differently in any way other than colour, font and header.
- Leftover dark pieces: a dark box, white-on-white text, or a blue element left from the old theme.

## Constraints

- Next.js 16 (read `apps/web/AGENTS.md` and `node_modules/next/dist/docs/` before writing web code), React 19,
  Tailwind 4, lucide-react. No new npm packages. The serif comes from `next/font/google` (Newsreader, weights 400
  and 500 are enough), like Schibsted Grotesk today.
- The repository is public: mockups, tests and screenshots use sample data only.
- Work on the branch; pushing to `main` deploys to production. Run the web checks (`npm test`, `npx tsc --noEmit`,
  `npx eslint src`, `npm run build`), the API suite and the desktop tests (`apps/desktop/tests`) before pushing.
- UI text stays plain English.

## Approaches considered

1. **Colours and fonts only:** swap the tokens to light, keep the sidebar exactly as it is (one panel with New
   chat, links, Recents, account menu). Least work and nothing for staff to relearn, but it misses the rail and
   panel that make the screenshot look the way it does.
2. **Mockup-like (picked):** the light tokens and fonts, plus the slim rail with a context panel, the new page
   header and Connectors pills. Closest to what the owner showed; navigation changes a little, so the rail must
   carry every page the sidebar carries today.
3. **Page-by-page redesign:** give every page new UX (status lines, step-by-step views, new layouts). Dropped:
   far larger, changes how pages work, and conflicts with "FMS stays as it is".

The owner handed the "how" to the builder; approach 2 was chosen because the owner reviewed the mockups built that
way and objected only to the FMS order page.

## The look

Starting values (from the mockups; the builder may tune them to pass the contrast rule):

| Token | Use | Start value |
|---|---|---|
| `paper` | app background, rail, hover | `#f7f6f3` (warm off-white) |
| `surface` | cards, panels, main area, dialogs | `#ffffff` |
| `ink` / `ink-2` / `ink-3` | text, strong to faint | `#1c1f1d` / `#545a56` / darken `#8b908c` until it passes 4.5:1 |
| `line` / `line-strong` | borders | `#e8e6e1` / `#d9d6cf` |
| accent (today `indigo`, `indigo-soft`, `indigo-deep`) | buttons, links, focus, selected | `#1f4a3a` / `#e9f1ec` / a darker green for hover |
| `ok`, `attn`, `bad` (+ `-soft`) | status | green `#2f7a55`, amber `#a8691a`, red `#b4432f`, with light soft backgrounds |

- `night` / `night-2` (the midnight sidebar colours) are no longer needed once nothing uses them.
- Shadows become soft and light (no `rgba(0,0,0,0.5)`); dialog backdrops become a light veil (about 25-30%
  black) instead of 60%.
- `themeColor` in the viewport becomes the light paper colour.
- Pills: 24px high, fully rounded, 1px `line` border, white background, 12px text in the status colour, with a 6px
  dot (or a check for "Connected"). "Turned off" and other neutral states use `ink-2` with no dot.
- The user's own chat messages become a light bubble (paper background, ink text) instead of solid blue; BSM AI's
  answers stay plain text on the page.

## Navigation

**Desktop (the `md` breakpoint and up):**

- **Rail**, about 60px wide, `paper` background, a line on its right. Top: the logo (goes to a new chat). Then one
  icon per main area, with the page name as a tooltip and `aria-label`: Chat (`/`), Connectors, Skills, Drive
  changes, Saved reports, FMS. Each shows only if the person may open it, as today. Bottom: a Settings icon (shown
  if the person may open at least one settings page) and the account avatar (menu with the company name, the
  signed-in email and Log out, as the account menu has today). The current area's icon is marked (white tile,
  thin border) and has `aria-current="page"`.
- **Panel**, about 248px wide, white, a line on its right, beside the rail:
  - On chat pages (`/` and a conversation): New chat, Search chats (the inline search the sidebar has today) and
    Recents (the conversation list, rename/delete as today).
  - On settings pages (Access, Reports & alerts, Memory, Models & routing, Usage & budget, Run logs & evals): the
    list of those pages the person may open. The Settings rail icon opens the first of them.
  - On every other page: no panel; the page uses the full width.
  - The panel can be hidden with a button and stays hidden as chosen (today's `bsm:sidebar-collapsed`
    behaviour); the rail never hides on desktop.

**Phone:** no rail. The menu button in each page header opens the drawer as today; the drawer is restyled light
and lists New chat, Search, the main pages, Recents and the account row with the settings pages, like today.

**Unchanged:** the sidebar stays hidden on the sign-in page and inside the Chrome extension's side panel
(`?panel=1`), as today.

## Page header (shared `Page` component)

A header band across the main area: the serif title (about 21-22px), today's `intro` in grey under it, word for
word and wrapping to as many lines as it needs (no rewriting, no cutting off: some intros carry facts such as the
budget rule on Usage), actions on the right, a thin `line` under the band. The page content follows below with the
same widths as today. On a phone the header keeps the menu button at the left and wraps actions under the title.
This applies to every page that uses `Page`, FMS included. `Section` headings stay in the body font.

## Screen by screen

- **Chat home:** remove `HomeScene` (the ship) and the `.bsm-glow` light, and their CSS and animations. Keep the
  greeting with the person's name, now in the serif font, the logo above it (recoloured), the input box (white,
  `line-strong` border, soft shadow; the send button is the green accent; no blue focus glow) and today's starter
  buttons as rounded chips with a thin border. Phone layout stays: greeting in the
  middle, input at the bottom.
- **Chat conversation:** light background, light user bubbles, everything else through tokens. The approval
  card, run trace, tables and charts in answers keep working through tokens; check each for hard-coded colours.
- **Voice mode:** a light full-screen layer (paper, slightly translucent) instead of near-black; the orb in greens
  instead of blues; text in `ink` shades instead of white.
- **Login:** light through tokens; the Google button stays as Google requires.
- **Connectors:** each row's state moves from coloured text in the line to a pill on the right of the row, before
  the ⋯ menu; the line under the name keeps the source and the fact ("Built in · 42 documents"). Above the list, a
  bold "Your connectors" with a pill counting rows that need a look, and one grey sentence naming them; when none
  need a look, "All working" and no sentence. Only "Not working" and "Offline" rows need a look; "Sample data",
  "Turned off", "Not connected" and "Checking" do not (as in the accepted mockup: "2 need a look" with WhatsApp on
  sample data), so a normal day reads "All working". The row model
  (`lib/connectors.ts`) already has each row's tone; the summary should be a pure function there with tests.
- **Dialogs and row menus:** white panels, light backdrop, soft shadow.
- **Desktop start page** (`apps/desktop/start.html`, its own HTML, no web fonts: use a system serif such as
  Georgia for the title): the same palette; the button in the green accent instead of yellow.
- **Chrome extension side panel** (`apps/chrome_extension/panel.html`): the same palette for its header and settings
  strip; rebuild `apps/web/public/bsm-ai-chrome.zip` as its tests require. Staff get it when they reload the
  extension from the new zip.
- **Every other page** (Skills, Drive changes, Saved reports, FMS, Access, Reports, Memory, Models, Usage, Logs,
  Bots, Link): only the tokens, the header and any hard-coded colour found in it.

Today the hard-coded colours are concentrated in `Sidebar.tsx`, `HomeScene.tsx`, `VoiceMode.tsx`, `Chat.tsx`,
`login/page.tsx`, `Dialog.tsx`, `RowMenu.tsx`, `logs/page.tsx` and a few one-off places (search
`text-white`, `bg-night`, `bg-black/`, `#` colours and `rgba(` in `apps/web/src`).

## How it is checked

- A unit test (Node test runner, like `tests/connectors.test.mjs`) reads the tokens from `globals.css` and fails if
  any text token is below 4.5:1 on `surface` or `paper`, or a status colour is below 4.5:1 on its soft background.
- Unit tests for the Connectors summary function.
- A browser check (Playwright, sample data) that opens every page at desktop (1280x900) and phone (375x812):
  no page errors, no element with a near-black background, the rail shows exactly the pages the sample admin may
  open, the panel appears on chat and settings pages only, and screenshots of each page for the owner.
- The web checks, the API suite, the desktop tests and the Chrome extension tests pass.

## Settled after the builder review

These were open questions in a review of this document; they were settled as follows, by the designer, from the
accepted mockups and the rule that nothing works differently:

1. The Connectors summary counts only "Not working" and "Offline" rows.
2. The chat home keeps today's four starter buttons, restyled; nothing is added.
3. The Chrome extension's side panel page is restyled too, and its zip rebuilt.
4. Page intros stay word for word and may wrap; the header grows to fit them.
5. The desktop start page and app icon change in the repo only; releasing the desktop app is a separate step.

## Left to the builder

- Exact colour values within the contrast rule, spacing and sizes.
- Whether to rename the `indigo*` tokens to `accent*` (a mechanical rename) or keep the names with green values.
- How the rail and panel are split into components, and how the panel state is stored.
- The icon for each rail item (today's sidebar icons are fine).
- Whether the logo's "draw" animation on the home screen stays.
