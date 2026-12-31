# Parakh

Parakh is an AI assistant for loan officers. It opens a bank statement PDF, looks for signs of editing, plans its own checks, marks its proof on the page and writes a credit note that is checked line by line. Then it stops, and the officer decides.

*Parakh* (परख) means a careful test of whether something is genuine.

## Run it

You need Python 3.11 or newer.

```
python -m venv .venv
.venv\Scripts\activate          (Windows)
source .venv/bin/activate       (Mac or Linux)
pip install -r requirements.txt
python run.py
```

Open http://localhost:8000. To let judges open it on their phones over the same Wi-Fi, use `python run.py --share` and give them your computer's address.

No internet or key is needed after the install. The page also runs with no server at all from any static host, because `web/engine.js` and `web/intake.js` are copies of the Python engine that a test keeps in step.

## 90-second demo

1. **Genuine statement.** Every paper agrees. The loan is a little too big for the salary, so the note suggests a smaller one. Press Decline.
2. **Quick edit.** The same person comes back with one salary raised. The balance on row 52 gives it away, and the risk score is put on hold.
3. Tick **Spoil the first draft**, then **Careful edit.** Now every sum agrees, but ₹41,818 is still hidden under the ₹61,000 on row 62. The payslip disagrees and case memory remembers the name. Putting the salary back shows the motive: 52.4% of pay, not 48.6%. The verifier sends the spoiled note back, then passes the rewrite.
4. Hand over the laptop: **Can you fool it?**

## How it works

```mermaid
flowchart LR
  A[PDF or CSV, payslips, form] --> B[Read and look for edits]
  B --> C{Plan}
  C -->|next check| D[Run a tool]
  D -->|result, or one retry| C
  C -->|papers contradict| E[Hold the score, put figures back, look at earlier cases]
  E --> C
  C -->|paper missing| F[Ask for it]
  F --> C
  C -->|enough evidence| G[Write the note]
  G --> H{Verify every line}
  H -->|problem| G
  H -->|passed| I[Officer decides]
  I --> J[(Case memory)]
  J --> D
```

| Part | File |
|---|---|
| Agent and routing (LangGraph) | `parakh/agent.py` |
| PDF and CSV reading, signs of editing | `parakh/intake.py` |
| Balance, interest, payslip and form checks | `parakh/checks.py` |
| Putting likely figures back, tracing odd rows | `parakh/dig.py` |
| Pattern model and risk facts for real statements | `parakh/real.py`, `parakh/risk.py` |
| Learning from fakes that got past | `parakh/memory.py`, `parakh/duel.py`, `parakh/challenger.py` |
| Earlier cases and officers' decisions | `parakh/cases.py` |
| Credit note and verifier | `parakh/note.py` |
| Rule search | `parakh/rules.py`, `data/rules.json` |
| Action log, server, MCP tools | `parakh/log.py`, `parakh/server.py`, `parakh/mcp_server.py` |

`docs/AUDIT.md` scores the project against a hard judge's checklist and answers the toughest questions.

## Results

| Test | Result |
|---|---|
| 28,000 real six-month statements, sums only | 1 flagged by mistake |
| 1,12,000 single changed numbers in them | all found, all at the right row |
| 56,765 altered statements with the balances redone too, on accounts the model never saw | 88.6% caught, 3.2% of genuine ones flagged |
| Edited PDFs that left a trace | 640 of 640 found |
| Edited PDFs redrawn cleanly | 0 of 160 found from the file, so a second paper has to disagree |
| Risk model on 682 real loans | 0.849 AUC in cross-validation |
| Ten-trick duel on invented files | 50% caught before learning, 80% after 30 attacks, 3.0% false alarms |
| Verifier, 32 sentences written after tuning | 16 of 16 false ones stopped, 3 of 16 true ones sent back |

Repeat them with `pip install -r requirements-dev.txt`, then:

```
python -m pytest -q             tests, including Python against JavaScript
python samples.py --test        PDF reading and edit checks
python evaluate.py              the duel
python real_data.py --download  fetch the real records (about 70 MB)
python train_real.py            train and test on them
python build_web.py             copy the results into web/
```

## Limits

- The real data is Czech, from 1993 to 1998. Indian accounts look different, so a lender must retrain both models on its own data before trusting a score.
- This project made the changes itself. No real forged file was available.
- A PDF redrawn from scratch, with payslips and form to match, can't be caught from the papers alone. The note then has nothing to say, and only a statement sent straight from the bank settles it.
- It doesn't read scans or photos. For unknown banks it skips the reference and interest checks.
- The AI planner has been tested only with a stand-in model. Without one, the built-in planner does the work.
- There is no login. This is a prototype, not something to put in front of real customers.

## Optional AI model

Any service that speaks the OpenAI chat format works, including Ollama on the same computer. Set `PARAKH_LLM_URL`, `PARAKH_LLM_MODEL` and, if needed, `PARAKH_LLM_KEY`. The model may plan and write. The required checks, the hold on scoring, the verifier and the officer's decision stay outside its reach.

## Privacy

Files are read in memory and never saved. Case memory keeps a keyed code of the name, the employer, the stated income and what was found. It keeps no papers.

## Credits

- Real records: Petr Berka and Marta Sochorova's anonymised Czech bank data for the PKDD'99 Discovery Challenge, from a [public copy](https://github.com/zhouxu-ds/loan-default-prediction). No licence is stated there. Thirty of the loans are included for the demo, so check the terms before any use beyond a student project.
- PDF drawing in the browser: Mozilla pdf.js 3.11.174, Apache 2.0 (`web/pdf/LICENSE.txt`).
- Rules: short notes in our own words on [RBI's fraud directions of 31 July 2026](https://www.rbi.org.in/SCRIPts/BS_ViewMasDirections.aspx?id=13641) and [RBI's AI guidance of 10 December 2026](https://rbi.org.in/Scripts/BS_CircularIndexDisplay.aspx?Id=13782). Read the originals before relying on them. The lending policy (SP) is invented.
- Every person, employer and bank in the invented files is made up.
