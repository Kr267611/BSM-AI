# The whole sheet, read and understood

**Why:** the owner wants BSM AI to read every sheet completely: all tabs, columns and rows, the doers and the logic. Until now it read the tabs that
count for the score in full, the Rules tab, and the formulas of the Plan dates. Everything else (on 14 sheets, about 120 of 163 tabs) was opened only
when somebody asked about it in the chat, and forgotten again.

**Goals**
- Once a day BSM AI reads every tab of every rolled-out system's sheets to the end and keeps what it understood.
- For each tab: what it is for, how many rows, where its data comes from and which tabs use it. For each column: what it holds, how full it is, and
  how it is worked out, in words and with the formula's cell addresses replaced by the headings.
- The chat answers from it at once, over all sheets: "where is the column Party Code", "how does Next Stage work", "what happens if I change Master".
- People see the same in the panel, so that a wrong understanding is noticed.

**Anti-goals:** a copy of all company data in BSM AI's database; anything written to a sheet; a slower score because of the extra reading.

## What is kept (`fms_book.py` pure, `fms_shelf.py` reads and keeps)

One book per Google Sheet (`dept_books`), not per system: two systems may share a sheet. Rows are not kept, only what describes them: counts, the few
words a column repeats ("Done", "Pending"), the formula, and errors. Emails and numbers are never kept as examples. A formula's link to another Google Sheet
is kept as its id and shown as the system's name, or as "another Google Sheet" to someone who may not see that system.

What a tab is: a tab that counts (FMS or checklist), the company's score, rules, a copy, a form's answers, a report (most columns are formulas), a list of
people, a list with doers, holidays, a list, notes, empty. Doers' emails found in a sheet are never put into the Doers tab: an email decides whose tasks a
login sees, so a person enters it.

Tried on copies of 14 real sheets (163 tabs): every tab got a kind, and a book is 15 to 42 KB.

## Reading

- All tabs' first 40 rows with their formulas come in one request. Then every tab is read to its last row, one after the other with a pause of 5
  seconds, and the last rows' formulas of the long tabs come in one more request, because old rows are often pasted as plain values. The newest
  formula of a column counts, but not the one of a total row.
- 4 sheets after each background sync, during its pause, so the scores never wait for it; the ones not read for longest first. When Google says it is
  too much the rest waits. A sheet that does not open keeps its last book and is tried again after 3 hours.
- The chat reads a sheet at once when it has no book yet; people who may edit have "Read again now".

## Who sees it

The same people who may open the sheet in Ask FMS: `departments.sheet_closed_to`, and a sheet that only opens with the admin's own login is shown to people with all
departments.

## Approaches

1. **A description of each tab, refreshed daily (chosen).** Small, fast to answer from, no second copy of the data; exact rows are still read live.
2. Copy every sheet into the database: any question by SQL, but a second copy of everything, always some hours old, and many times the storage.
3. Read live for every question (as before): always fresh, but one sheet at a time, slow, and the AI never knows where to look.

## Where it shows

- Ask FMS: `fms_sheet_map` (all tabs; one tab with its columns and logic; `find` through all sheets), and a line in the FMS Bot's instructions.
- FMS panel, a system's box: "Every tab of this sheet", with a search.
