# Vyúčtuj: travel expense report in 5 minutes

Prototype for **Challenge 5: Make It Disappear**. The full scenario is in [SCENARIO.md](SCENARIO.md).

**Who and what:** Lucia, a sales manager, comes back from a two-day business trip (Bratislava → Wien → Brno).
Today she types every receipt into Excel, looks up CZK rates, calculates the daily allowance and finds out
from accounting what is missing. With the prototype she uploads the documents and AI reads them.
Deterministic rules then calculate allowances and EUR amounts, she confirms each document, and a
ready report comes out.

## Run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn backend.main:app --reload
# open http://127.0.0.1:8000  →  "Load demo trip (Lucia)"
```

Without an API key the app runs fully offline with the **MOCK AI provider** (shown as an amber pill in the header).
To use real AI extraction:

```bash
export ANTHROPIC_API_KEY=sk-ant-...      # optional: AI_PROVIDER=claude, CLAUDE_MODEL=...
.venv/bin/uvicorn backend.main:app
```

Regenerate the synthetic documents: `.venv/bin/python scripts/make_samples.py`.

## How it works

```
upload ─▶ AI extraction ─▶ rule engine ─▶ human review ─▶ report ─▶ submit (SIMULATED)
          (backend/ai)     (analysis.py,    (confirm each   (print/PDF)
          fields +          currency.py)     document)
          confidence
```

| Part | File | Role |
|---|---|---|
| API + static site | `backend/main.py` | FastAPI endpoints, file storage in `uploads/` |
| AI interface | `backend/ai/base.py` | `Extractor` protocol + extraction prompt; swap providers without touching anything else |
| Claude provider | `backend/ai/claude.py` | Images/PDF/text → structured `Extraction` (Pydantic schema) |
| **Mock provider** | `backend/ai/mock.py` | **Simulated**: canned answers for the 7 sample files, empty result for anything else |
| Rules | `backend/analysis.py` | Timeline, daily allowances, breakfast reduction, checks, totals, metrics |
| Currency | `backend/currency.py` | Live ECB reference rates, synthetic fallback when offline |
| Rates config | `backend/config/rates.json` | **Placeholder** allowance rates: verify before real use |
| UI | `frontend/` | Vanilla HTML/CSS/JS, no build step |

**Roles:** AI understands and extracts, code checks and calculates, the human confirms.

## Non-ideal cases built into the demo

| Case | Sample | What happens |
|---|---|---|
| Blurry photo | `05_city_transport_brno_blurry.jpg` | Low confidence, uncertain fields highlighted, must be confirmed |
| Missing receipt | `06_note_taxi_brno.txt` | Blocking issue; AI drafts a statement in lieu of receipt; human edits and accepts |
| Foreign currency | hotel, CZK ticket | ECB rate for the expense date, source shown in report |
| Breakfast included | `04_hotel_brno_booking.eml` | Allowance reduced, reason shown |
| Meal receipt | `02_lunch_vienna.png` | Excluded by default (covered by allowance); human decides |
| AI failure / unreadable file | any file named `*corrupt*`, or any non-sample file in mock mode | Document marked "Needs manual entry", rest of flow continues |
| Route gaps, missing return ticket, missing hotel nights, duplicates, dates outside trip | rules | Shown as checks |

## Human control
- Every document starts as **AI draft**. The report is blocked until each one is **Confirmed by you**
  and there are no blocking errors.
- Fields the AI is unsure about are yellow, missing ones red, and the ones you corrected are marked.
- The report carries the stamp *DRAFT · REVIEWED BY EMPLOYEE*. Submission is labelled **SIMULATED**, and nothing is sent.

## What is real / mocked / manual

| Real | Mocked (labelled in UI) | Still manual |
|---|---|---|
| Upload, storage, rule engine, ECB rates, checks, report, metrics, Claude integration (needs a key) | AI extraction when no key is set; accounting submission; synthetic fallback FX rates | Final confirmation by employee, manager approval, PDF via browser print |

## Hassle receipt
Shown on the Report screen. "With Vyúčtuj" values are **measured** in the session
(elapsed time, fields filled by AI, fields corrected by hand, issues found). "Before" values are
**estimates** until the team times a manual run (see SCENARIO.md).

## Limitations
- The allowance calculation is a simplified model of Act 283/2002 Z. z. (travel time on a cross-border
  leg is counted to the foreign country) and the rates are placeholders.
- Single-user prototype, no authentication, data kept in `uploads/` as JSON.
