# Every FMS doer is a real employee

**Why:** a doer was a name as typed in a sheet. "RAMESHBHAI", "Ramesh Sir" and "PC - Ramesh" were three doers with three scores, and nothing said whether a name
is a person of the company at all. The owner has the company's employee list and wants no doer problem and no wrong score for a person.

**Goals**
- One person has one score in a department, however the sheets write the name.
- Every doer is tied to an employee of the list, or stands in a list of names nobody is known for.
- BSM AI never ties a name to the wrong employee. Where it is not sure it asks once, for all sheets.

**Anti-goals:** a guess shown as a fact; a sheet changed; birth dates or other data of the list kept that the app does not need; a locked week rewritten.

## Which employee a name is (`fms_employees.match`)

A name alone is never enough, also when only one employee has it: a doer can be missing in the list, and the only namesake can be somebody else, such as a
helper. It is sure when exactly one employee fits and one more thing says so:

| What else | Example |
|---|---|
| The employee's team or division is the department | "Asha" in Accounts, one Asha in the team ACCOUNT |
| Three or more names of the department can only be people of one team | the team then counts as the department's |
| Another department is written beside the name | "Asha (Accounts)" in MDO |
| "Master" in the name and in the designation | "Suresh Master" |
| The same name is sure in another department, and only one employee has it | |

Never sure: "Nitin2"; "Vijay" beside "Vijay Das" in one department; a role; two people in one cell.

## What is kept

- `fms_employees`: code, name, team, division, designation, phone. A new file replaces the list; a bad file changes nothing.
- `dept_doers`, a row per text in the sheets: `emp_id`, `emp_by` (`auto` = found by BSM AI and worked out again after each read, empty = a person said it, `nobody`,
  `apart`), `person` (the name that is shown instead). What a person said stays, also when a newer list no longer has the ID; that is then asked again.
- `warehouse.dept_stage_jobs.written`: the sheet's own text where the shown name differs, so joining can always be undone.

## Alternatives

- Ask for every name: over 200 names, most of them plain. No.
- Take the only employee with that first name: ties a doer who is missing in the list to a namesake. No.
- Correct the names in the sheets: changes the company's files and does not last. Offered as advice only, for roles and shared cells.
