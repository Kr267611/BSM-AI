# FMS: read every tab of a system's sheet

Date: 2026-12-24. Asked by the owner in chat: BSM AI should read the whole sheet, every tab, without anyone typing a tab
name, and the bot inside FMS (Ask FMS) should answer when asked about one particular tab. Details marked "call" are the
builder's.

## Today

- The setup form reads only the first tab when "Tab" is empty. A sheet that starts with a "How to use" tab then says
  "No stage blocks found".
- "Find stages for all FMS" opens at most four tabs, and leaves some out by their name.
- When it finds nothing, the reason shown is that of the last tab tried, and the list says "no stages found" even when
  the sheet did not open.
- Ask FMS reads rows of one tab only (the one the system was set up with), and nothing of a system not set up yet.

## What people get

1. **Setup without a tab name.** With the tab left empty BSM AI looks in every tab, takes the one with the stages, says
   which one it took, and lists the other tabs that have stages too. The form then shows the tabs as a list to pick from.
2. **The real reason.** Nothing found: one text that says how many tabs were read, which tab came close ("'Orders': stage
   'S2' has no Actual column") and which have no Plan heading. Sheet not opened: "sheet won't open" in the list.
3. **Ask FMS knows every tab.** "Which tabs are in Order FMS?", "What is in the Cheques tab?", "Show party X in the
   Payments tab", "Total amount per party in the Payments tab", "Which formula is in column H of the Rules tab?". Works
   for systems still waiting for setup, if their sheet opens.

## How

- **Tops of all tabs in one go.** `departments.HEADS` reads the first 40 rows of every tab with batch requests (25 tabs
  each), so a sheet with 30 tabs costs a few Google calls, not 60. Only the chosen tab is read in full. Chart tabs are
  left out: they have no cells.
- **Choosing the tab (call).** `departments.stage_tabs` ranks tabs that have stage blocks: a copy / old / backup tab comes
  last; then tabs with real Plan dates before those without; then the tab named "FMS", names with "fms", others, and last
  the ones named rules / data / dashboard / score; then more stages first. A tab whose Plan cells are filled but hold
  no date is not taken: those are counts in a score or summary tab. An empty new FMS tab is.
- **Headings.** Also understood: "Plan Dt", "Planned Time", "PLANNED DATE & TIME", and the same for Actual; the heading row
  may be in the first 30 rows. A "Planned Time" column right after "Planned Date" belongs to the same stage. "Target" and
  "Due" are not taken as Plan (call): those are often ordinary columns, and a wrong stage gives a wrong score.
- **A stage without an Actual column** no longer stops the whole tab: it is left out and named on the review. A tab where
  no stage has one is still refused.
- **Whose login.** A link pasted in the form is tried in the shared folder and in the person's own Drive. A sheet from a
  person's own Drive is read later with the login of the person who set it up, not of whoever added the system first.
- **Tool `fms_sheet_tab`** (view level, own departments only, writes nothing):
  - no tab: the tabs with their headings;
  - with a tab: headings, how many filled rows, and up to 40 rows (first or last), `find` any text, or one column's value;
  - `sum_columns` / `group_by`: exact totals worked out by the server, never by the model.
  Rows holding only a serial number, FALSE, 0, "-" or an error were filled down in advance and do not count (call).
  An answer is cut at about 9,000 characters and says so.
- `fms_sheet_rows` takes a `tab` too (formulas of any tab).
- `fms_systems` finds a system by the name of one of its tabs (as last seen; no Google call).
- **Old answers.** A sheet given up by the four-tab search is looked at once more by the background sync, by itself.

## Access

The same as the rest of Ask FMS: only systems of departments the person may see. New: a person with FMS view can ask about
every tab of those sheets, not only the FMS tab. BSM AI reads them with the shared folder's account or the login of the
admin who connected the sheet, so a tab that must stay private should not be in an FMS sheet.

## Not in this step

Writing to other tabs; saving copies of tabs in the database; answering from several sheets at once.
