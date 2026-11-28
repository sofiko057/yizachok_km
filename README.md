# Expensify (hackathon prototype)

This app turns receipts, tickets and hotel emails from a business trip into a travel expense report.
It is for employees of Slovak companies who now type this data into Excel by hand.

## Setup and run

You need Python 3.10 or newer. Run these from the project folder.

Windows (PowerShell):
```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env   # first time only, this overwrites an existing .env
.\.venv\Scripts\python.exe -X utf8 -m uvicorn backend.main:app
```

macOS/Linux:
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env   # first time only, this overwrites an existing .env
.venv/bin/python -m uvicorn backend.main:app
```

Before starting the server, edit `.env`. For real AI, put your key in `PERUN_API_KEY` and keep the other values.
Without a key, set `AI_PROVIDER=mock`; otherwise the server will not start.
Git ignores `.env`. Then open http://127.0.0.1:8000. The label at the top shows the AI mode.

## Demo

1. Click "Load demo trip (Lucia)". Seven made-up documents load and the AI starts reading them.
2. Open Review. Check the blurry ticket, fill in required fields, keep lunch excluded, and confirm every document.
3. For the taxi with no receipt, click "Draft statement with AI", edit and accept it. Same for other missing receipts.
4. Click "Generate report", then "Save as PDF / Print" or "Submit (simulated)". The Hassle Receipt is beside the report.

## What is real and what is not
- Real: file upload and storage, AI reading of images, PDFs, emails and text (PERUN mode), allowance and EUR
  calculations, checks, the report, and ECB exchange rates when the ECB service answers.
- Simulated or mocked: sending to accounting (nothing is sent), the demo people and documents, and backup exchange
  rates. Allowance rates are placeholders and the rules are simplified. Mock mode does not read files: it returns
  prepared answers for the seven samples, and other files need manual entry.
- Manual: checking and confirming documents, deciding on meals, accepting statements, saving the PDF, attaching the
  original receipts (the PDF does not include them), sending the report, and manager approval. There is no login.

In PERUN mode, document contents go to the PERUN API. Use only made-up or public documents.

## Hassle Receipt

We have not timed the manual process or a full user session. All "before" numbers are our estimates.

- Time: before about 45 min (estimated), after about 5 min (estimated target). The app measures first upload to report, breaks included.
- Manual steps: before 7 (estimated), after 3 (estimated; a fixed number in the app).
- Fields typed by hand: before about 30 (estimated), after 0 to 3 (estimated target). The app counts
  your edits (measured per session). Its report screen uses AI-filled fields plus edits as "before" (estimated).
- Fields filled by AI: before 0 (estimated), after 58 (simulated: mock run of the demo trip; measured per session with PERUN).
- Problems found before sending: before usually found by accounting (estimated), after 3 (simulated: same mock run).
- Hand-overs to accounting: before 2 to 3 (estimated), after 1 (simulated).
