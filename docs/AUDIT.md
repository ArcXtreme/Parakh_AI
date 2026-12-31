# Audit

This is a self-assessment. Each line was scored before and after the last round of work, from the code and its tests. A 10 would mean ready for a bank.

| What a judge checks | Before | Now | Where | What still holds it back |
|---|---|---|---|---|
| Routing that depends on findings | 5 | 8 | `agent.py`: `plan_builtin`, `possible`, `required`, `act` | The offline planner follows rules we wrote. The AI planner has not run with a real model. |
| Verifier that forces a rewrite | 6 | 8 | `note.py`: `verify`; `agent.py`: the verify → write edge | It checks words and numbers, not deep meaning. Two true figures swapped in one sentence can pass. |
| Catching a careful forger | 4 | 8 | `intake.py`: `edit_signs`; `checks.py`: `check_payslips`, `check_form`; `real.py`: `Pattern` | A cleanly redrawn PDF with matching papers gets past. |
| Memory across applications | 4 | 7 | `cases.py`: `links`; `memory.py`: `Memory.learn` | Names are matched by spelling. A real lender would match on PAN, stored as a code. |
| Honest machine learning | 3 | 7 | `train_real.py`; `risk.py`: `score`; `real.py`: `loan_facts` | Real loans, but Czech and from the 1990s, with only 76 bad ones. |
| Rules with exact citations | 7 | 8 | `rules.py`; `data/rules.json` | Short notes in our words, not the full legal text. |
| A demo you can see inside | 5 | 8 | `web/app.js`: `drawMarks`, `route`, `waterfall` | No login or multi-user mode. |
| **Average** | **4.9** | **7.7** | | |

What changed in numbers: 800 test files used to give 4 different step orders. Now 842 files give 15. A tool that failed used to end the review. Now it gets a second try, then becomes a gap that blocks approval.

## Five hard questions

**1. I redraw the PDF cleanly and fix the payslip too. Do you catch it?**
Not from the file. In our test, none of 160 clean redraws were found that way. If only the statement was changed, the payslip gives it away. If every paper was changed, the pattern model may still notice, and it misses about 1 in 9. That is why the note tells the officer to get the statement straight from the bank, and why Parakh never says a file is genuine.

**2. Your reader gets a digit wrong. Do you accuse an honest person?**
It reads the text stored in the PDF and doesn't guess from pictures. It read 11,520 of 11,520 rows correctly in four layouts, all of them ours. A misread digit would show up as a mismatch, with a box on the page, so the officer can see the real figure. The verifier removes words like "forged", and nothing is declined automatically.

**3. Why LangGraph? Isn't this a chain of ifs?**
The offline planner is a set of rules, yes. LangGraph holds the parts a chain can't: going back to plan after every result, the rewrite loop, the pause for the officer, the step limit and the stop. The planner can be swapped for a language model, and the guard rails stay the same.

**4. Where does the customer's data go?**
Nowhere. It runs offline. Papers stay in memory and the review is deleted after the decision. A test checks that the name isn't in the case database. The AI model is off until someone sets it up, and it can run on the same computer.

**5. Your risk model learned from Czech loans in the 1990s. Why should an Indian bank trust it?**
It shouldn't, yet. It shows the method on loans whose outcomes are known: five facts from the statement, no sex, age or home town, exact points for each fact, and a warning when a file is outside the range it learned from. A lender would retrain it on its own loans with `train_real.py` as the pattern.

## What we would do next

1. Reading scans, with a confidence score for each digit.
2. A live test with a real language model as planner and writer.
3. Fetching the statement through the Account Aggregator system, with consent, when a file is in doubt.
4. Retraining on an Indian lender's own anonymised loans.
