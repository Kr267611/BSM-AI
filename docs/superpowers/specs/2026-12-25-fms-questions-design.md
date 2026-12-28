# Questions about every connected sheet

BSM AI guesses a sheet's stages, Plan and Actual columns and doers from its headings. Where the guess is wrong, the score is wrong and nobody
is told. So it asks, for every connected FMS, checklist and task list, and keeps the answers.

**Changed again on 2026-12-28: only what the score needs and the sheet does not say is asked.** Even the 72 questions left after the change below
were no use to anybody. "Asked and not asked" is the first version of that day; `2026-12-28-fms-by-itself-design.md` says what holds now.

**Changed on 2026-12-28: only what the sheet leaves unclear is asked.** Asking everything gave 10 to 140 questions per sheet, and in a count
over 14 sheets nine of ten were guesses with nothing against them or an employee ID, which no score needs. Now a question is open only when
BSM AI has a reason to doubt ("Why"). See "Asked and not asked" below.

## What is asked

| About | Questions |
|---|---|
| The sheet | FMS, checklist or task list? Do the stages get their Actual dates one by one, or all together when the whole work is done? |
| Each stage | Plan column, Actual column, doer (one name, or a column), another doer on a condition, what the Plan date is counted from |
| Each doer without an employee ID | Which person is it: name, and employee ID if known. A doer is a person; "HOD" or "PC" is a role |
| What the sheet leaves open | Where a status leads that the Rules tab does not have; how one sees that a stage without Actual is done |

Every question starts with BSM AI's guess, so agreeing is one press per stage. "Why" names a doubt; systems with the most doubts come first.

## Asked and not asked

- Open (counted, on top of the page, asked in the chat): a question with a "why" that nobody answered.
- Not asked: every guess without a doubt. BSM AI goes by it, as it did before. The page keeps these folded under "What BSM AI goes by", the
  chat lists them with `show=sure`; a person can correct each. Unchanged guesses are never saved as if someone had said them.
- A stage that names two doers is one question, "who does it when", shown with the stage's doer; the same two names are not asked about again as
  a person. A role is cleared up with a name alone. A doer with a plain name and no employee ID is not asked about: IDs belong on the Doers tab.
- The risk is a guess that is wrong without a sign of it. The daily check against the sheet's own score (`fms_match.py`) shows wrong columns
  and stages left out, for sheets that have such a tab.

## What an answer changes

- Columns, doers and conditions go into the system's layout, so the jobs, the score and the lists of doers follow. The sheet is read again.
- A person's name takes the place of the role in that system's jobs; the employee ID is kept once per department, on the Doers tab.
- Every answer goes into the section "Questions answered by people" of the system's skill, also when an admin edited the rest.
- Nothing is written to the Google Sheet. Weeks that are locked keep their score.

## Decisions

- An answer names a stage by tab and stage name, and a column by place and heading. A column that moved is found by its heading when only one
  has it. Otherwise the answer is dropped and asked again: a wrong column would be worse than an open question.
- "All together" does not change the score: like the company's own formula, every planned stage without an Actual date is pending.
- Systems that are not connected yet have no stages to ask about; the panel says how many wait.
- In the chat the answers always need the card, also in Permission mode Auto.
