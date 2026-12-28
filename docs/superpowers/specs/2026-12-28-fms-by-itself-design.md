# The FMS module understands the sheets by itself

**Why:** the owner wants no questions from the FMS module that nobody needs. It has to see by itself whether a sheet is an FMS or a checklist, read all
its tabs, and ask only what is really important. Until now it asked about every doubt, waited for a person before it counted a second tab, and never
connected a sheet by itself.

**Goals**
- A sheet in the company list is connected without a button, with all tabs that hold its work.
- A question is asked only when the score needs the answer and the sheet does not say it.
- What BSM AI took by itself is always shown with the reason, and a person can change it. Their word stays.

**Anti-goals:** a job counted twice; a tab left out without a word; a person's choice of tabs changed by itself.

## Questions

| | |
|---|---|
| Asked | A stage's Plan or Actual column has no heading and holds no dates; a stage whose doer nobody can tell |
| Not asked, said in grey beside the guess | Two names for one stage (counted as written), a role instead of a name, a status the Rules tab does not have, a stage without an Actual column, FMS or checklist |

Before asking, the reader looks once more: a column without a heading is fine when it holds dates, a doer may stand at the start of the row, and "Asha MASTER" is
a person. On 14 sheets of a company 72 questions became none. The list shows what each system is: "FMS, 8 stages, 3 tabs", "Checklist".

## Which tabs count (`fms_tabs.judge`)

| What BSM AI sees | Counted |
|---|---|
| The sheet's own score formulas name tabs with stages | those tabs, no others |
| The company's score tab, or a copy / old / backup by its name | no |
| The same stages as a newer tab, and its last job was planned over 8 weeks before the newer one's | no, an older list |
| At least 9 of 10 of its jobs are also in the counted tabs (by a rare word of the row, else by stage and dates) | no |
| Some of its jobs are also in a counted tab | yes, and those jobs count once |
| The same stages with other jobs, both in use; other stages; no dated job yet | yes |
| More than 20 tabs with stages | not read, not counted |

8 weeks is how far back the score looks: an older list has nothing to add to it.

**A job in two tabs** (`count_once`, at every read): the same rare word in the row, the same Plan date, and the same stage name; or, for a stage that has another
name there, the same Actual date in at least half of its jobs. The done copy stays, else the one in the first tab.

## Connected by itself

- The background sync looks through 10 sheets each time and connects those with nothing against them. Reasons to wait: nothing is planned yet, more than 1 in 5
  cells is not a date, only the company's score tab has stages, or another system already counts the tab.
- A sheet without stages or jobs is looked at again every day.
- A connected system whose tabs nobody has decided about gets them decided the same way (`settle_tabs`). Tabs that count stay the measure for the others.
- A tab that came in after a system was connected is looked at. Only that tab can be added: what a person left out stays out.

Reading a sheet and connecting it changes nothing in the sheet, so there is no approval card.

## When a guess is wrong

The daily check against the sheet's own score (`fms_match.py`) shows it, for sheets that have such a tab. A person corrects a stage under "What BSM AI goes by" and the
tabs under "Check or change". Locked weeks keep their score.

## Approaches

1. **Decide and say why (chosen).** Few wrong guesses, each visible and quick to change.
2. Ask fewer things, but wait for the answers: a sheet that waits has no score at all, and nobody answered.
3. Let the language model read each sheet: slower, costs money for each sheet, and the answer can differ from one day to the next.
