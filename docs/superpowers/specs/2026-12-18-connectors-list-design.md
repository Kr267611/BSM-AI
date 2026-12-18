# Connectors page as a list (design)

Approved 2026-12-18. Small change: one web page, no server change.

## Why

The owner wants the Connectors page (`apps/web/src/app/plugins/page.tsx`) to look like Claude's own connector list: a
clean list where each connector is one row, instead of large panels and cards. Staff should see at a glance what is
connected.

## What people see

```
Connectors                                  [+ Add connector]
[Drive logo]   Google Drive (tick)                           ...
               Connected · Built in · 42 documents
[Sheets logo]  Google Sheets (tick)                          ...
               Connected · Built in · 3 sheets
[icon]         Drive edit (tick)                             ...
[Chrome logo]  Chrome control (tick)                         ...
               Turned off · Built in
[icon]         Computer control (tick)                       ...
[icon]         ERP data, Documents, WhatsApp Business, office PCs, custom connectors: one row each
Coming soon (faded rows): Company software, Tally and Excel exports, Other software, Gmail, n8n
```

- **Row:** logo, name, tick, one line under the name, a three-dot menu on the right. The whole row opens its details.
- **Logo:** the real coloured logos for Google Drive, Google Sheets, Chrome and WhatsApp (inline SVG, no new package).
  Our own connectors (ERP data, Documents, Drive edit, Computer, office PCs, custom ones) get their current icon on a
  coloured tile.
- **Tick:** built-in connectors only. A connector added by URL has no tick.
- **The line under the name:** state (Connected, Turned off, Sample data, Online, Offline, or "Not working" in red),
  then "Built in" or the custom connector's host, then one useful fact where there is one (documents, sheets, last
  seen). Never "By Google": BSM AI built these connectors on Google's API.
- **Three-dot menu:** only the actions that apply to that row: Turn on / Turn off, Sync now (Drive), Add a sheet
  (Sheets), Try again (not working), Remove (custom connectors and office PCs), Details.
- **Details:** a dialog (the existing `Dialog`) with what the page shows today for that connector: the Drive status and
  setup steps, the list of sheets BSM AI reads, Chrome and Computer panels (devices, connect buttons, screen control),
  an office PC's screen control. Nothing is removed, only moved.
- **Google Drive and Google Sheets** are two rows but one connector underneath (`mcp_gdrive`): the on/off switch is on
  the Drive row; the Sheets row has no switch and says it follows Drive when Drive is off.
- **Who sees what:** unchanged. Rows follow the same access checks as today (`connectors`, `chrome`, `computer`);
  actions need `connectors` edit as today.
- Header buttons stay: Add office PC, Add connector.

## Approaches

1. **List, details in a dialog (chosen).** Looks like Claude, keeps the page short, keeps every action one click away.
2. List, details expand under the row. Rejected: the page grows and jumps, and Claude does not do this.
3. Restyle the current panels and cards. Rejected: still large boxes, not the list the owner asked for.

## Non-goals

- No new connectors (Gmail, Calendar and others are separate work).
- No server or API change; the page uses `/api/plugins` and `/api/drive` as today.

## Left to the builder

Component split, exact colours and spacing within the app's existing tokens (`Page`, `btnGhost`, `bg-surface`,
`border-line`), keyboard and screen-reader support for the row and the menu (the menu closes on Escape and on an
outside click).
