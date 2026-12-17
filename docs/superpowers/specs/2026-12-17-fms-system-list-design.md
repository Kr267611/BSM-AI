# FMS panel from the company's own system list

Asked for on 2026-12-17: the FMS panel opened empty and needed a CSV import; the user wants every system to show
up department-wise on its own, as in the company's "System Creation FMS" sheet (tab "System Details"), and each
FMS to be understood the way the company playbook ("FMS kaise banta hai") builds it. Builds on
`2026-12-17-fms-panel-design.md`.

## What changes

1. **The system list is read from the company's sheet.** An admin connects it once on the Systems tab (link or
   sheet picker; tab default "System Details"). BSM AI reads it now and on every background sync (15 minutes):
   Department, Status, Format, PC, PS/HOD, Owner and **every link in the row** (sheet, Looker, AppSheet, Form,
   Site), which sit in the cells as hyperlinks or smart chips, so the grid is read with `includeGridData`.
   The sheet is only read. A system no longer listed is marked, never deleted. A system whose department changes
   in the list moves with its jobs. A blank department becomes "Department nahi likha" (listed last).
2. **Systems tab looks like the department report**: a summary table (Total, Roll out, Alignment/Creation/Planned,
   Hold, Closed per department, click to filter), filters (search, status, format, PC, BSM AI state, default Roll
   out) and one table per department (System, Status, Format, PC, HOD, Owner, Links, BSM AI state). CSV import
   stays as a small fallback.
3. **Stages found by BSM AI.** For every Roll-out FMS/Checklist with a sheet link, BSM AI opens the sheet
   (shared folder, else the admin's own Drive), picks the FMS tab (named "FMS" first, never Rules / How to use),
   finds the stage blocks and saves a proposal. The admin opens the system and presses **Theek hai, jodo**
   (or "Khud badlo" for the old form). Up to 10 new systems are looked at per background sync; the panel's
   "Sab FMS ke stages dhoondo" looks at all of them, with progress.
4. **Layout reading follows the playbook**: stage labels with an en dash ("S3 – CRR – CRM team"), and a "Doer"
   column (one before the blocks, or one inside a block) becomes the stage's doer column automatically; before
   this, such sheets scored every doer as 0.
5. **Skill drafts include the flow**: the Rules tab (Stage + Status → Next Stage) and what Final Status and
   CHECK STATUS mean.
6. **Sheet health** per joined system: CHECK STATUS cells, DUPLICATE rows, Plan/Actual cells that are not dates,
   and whether Rules and How to use tabs exist.

## Code

- `fms_master.py` (pure): find the header row, read systems and links, status groups, per-department summary,
  Google `rowData` → cells with links.
- `fms_layout.py`: en-dash labels, `DOER` column, `health()`.
- `fms_skill.py`: `read_rules()`, flow and Final Status sections.
- `departments.py`: `set_master`, `sync_master`, `_apply_master`, `propose`, `autodetect_all`, `accept`;
  new `dept_systems` columns `pc, hod, owner, links, from_master, in_master, proposal, health, tabs`.
- `mcp_servers/gdrive.py`: read-only tool `sheet_links`; sample "System Creation FMS (sample)" and a playbook-style
  sample FMS with How to use and Rules tabs. `mydrive._sheet_cells` for the admin's own Drive.
- API (admin only): `PUT /api/fms/master`, `POST /api/fms/master/sync`, `POST /api/fms/autodetect`,
  `POST /api/fms/systems/{id}/accept`; `GET /api/fms` adds `summary`, `master`, `autodetect` and the new fields.

## Not done

- Writing to the system list or to any FMS sheet.
- Names, sheet ids and links stay out of the repo (it is public): they arrive at run time from the sheet.
