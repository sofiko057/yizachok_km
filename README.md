# Vyúčtuj: travel expense report in 5 minutes

Prototype for **Challenge 5: Make It Disappear**. The full scenario is in [SCENARIO.md](SCENARIO.md).

**Who and what:** Lucia, a sales manager, comes back from a two-day business trip (Bratislava → Wien → Brno).
Today she types every receipt into Excel, looks up CZK rates, calculates the daily allowance and finds out
from accounting what is missing. With the prototype she uploads the documents and AI reads them.
Deterministic rules then calculate allowances and EUR amounts, she confirms each document, and a
ready report comes out.

## Run

Windows PowerShell (Python 3.10+):

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env  # only on first setup; do not overwrite an existing key
# Set PERUN_API_KEY in .env, then:
.\.venv\Scripts\python.exe -X utf8 -m uvicorn backend.main:app --reload
# Open http://127.0.0.1:8000 → "Load demo trip (Lucia)"
```

On Linux/macOS use `python3 -m venv .venv` and `.venv/bin/python` instead.
The backend automatically reads the root `.env` without overriding existing process environment variables.
The `.env` file is ignored by Git and is never served to the browser.

```dotenv
AI_PROVIDER=perun
PERUN_BASE_URL=https://api.telit-hackathon2026.com/v1
PERUN_API_KEY=<your server-side key>
PERUN_MODEL=glm-5.3-flash
```

Set `AI_PROVIDER=mock` explicitly for a simulated offline demo. Without a provider or PERUN key,
the app also starts in clearly labelled mock mode. An explicitly selected PERUN provider with
no key fails startup; API errors never silently switch to mock data.

### Verified PERUN capabilities

Live probes of this hackathon deployment confirmed:
- `glm-5.3-flash` reads receipt images and accepts `response_format=json_schema` with `strict=true`.
  Requests use verified `reasoning_effort=low`; the deployment's default reasoning exhausted
  the output token limit on a booking email during testing.
- `deepseek-v4.1-flash` accepts text JSON requests but rejects images.
- `gpt-oss-120b` accepts text requests but did not read image/PDF attachments in the probes.
- Direct PDF `file` content is unsupported by GLM. PDFs are processed locally with PyMuPDF:
  text pages become text; scanned pages are rendered as images and sent to GLM vision.

No n8n, Anthropic, hosted OCR service, or extra OCR model is used in the PERUN path.
Images are oriented and resized locally; text/EML is decoded locally. Email attachments must
be uploaded separately. Limits: 15 MiB per upload, 12 PDF pages, 80,000 text characters,
40 million source image pixels; encrypted PDFs and animated images require another copy.
Only synthetic/public documents should be used for the hackathon.

Regenerate the synthetic documents: `.venv/bin/python scripts/make_samples.py` (use the Windows interpreter path on Windows).

### Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
# Explicit live API calls; sends only synthetic repository documents:
.\.venv\Scripts\python.exe -X utf8 -m scripts.check_perun --workflow
```

The live check discovers models, extracts all seven documents, exercises review/correction,
PERUN statement drafting, report readiness and simulated submission. It uses explicit synthetic
FX fixtures to keep calculation checks repeatable and does not save trips in normal storage.
Live extraction is probabilistic: a blurry document can need human correction; confidence is
a model self-assessment. All documents still require employee confirmation.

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
| PERUN provider | `backend/ai/perun.py` | GLM vision/text → strict JSON Schema → validated Pydantic `Extraction` |
| Document preparation | `backend/ai/documents.py` | Local PDF text/rendering, image preparation and MIME email decoding |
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
| Upload, storage, rule engine, ECB rates, checks, report, metrics, PERUN integration (needs a key) | AI extraction in mock mode; accounting submission; synthetic fallback FX rates | Final confirmation by employee, manager approval, PDF via browser print |

## Hassle receipt
Shown on the Report screen. "With Vyúčtuj" values are **measured** in the session
(elapsed time, fields filled by AI, fields corrected by hand, issues found). "Before" values are
**estimates** until the team times a manual run (see SCENARIO.md).

## Limitations
- The allowance calculation is a simplified model of Act 283/2002 Z. z. (travel time on a cross-border
  leg is counted to the foreign country) and the rates are placeholders.
- Single-user prototype, no authentication, data kept in `uploads/` as JSON.
- Browser print creates the report PDF; original receipts are stored/viewable separately and
  are not embedded in the printed PDF. This integration does not add an accounting connection.
- Legacy `AI_PROVIDER=claude` is an explicit optional path; it requires a separately installed
  `anthropic` package and its own credentials. It is not used or installed by the PERUN setup.
