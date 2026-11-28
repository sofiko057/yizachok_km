"""HTTP API + static frontend.

Run:  uvicorn backend.main:app --reload
"""
from __future__ import annotations

import mimetypes
import shutil
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from .ai import ExtractionError, get_extractor
from .analysis import analyse
from .models import Document, DocumentPatch, ExtractedFields, Extraction, Trip, TripInfo

ROOT = Path(__file__).resolve().parent.parent
UPLOADS = ROOT / "uploads"
SAMPLES = ROOT / "samples"
FRONTEND = ROOT / "frontend"
MAX_FILE_BYTES = 15 * 1024 * 1024
ALLOWED_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf", ".txt", ".eml"}

mimetypes.add_type("message/rfc822", ".eml")
mimetypes.add_type("image/webp", ".webp")

app = FastAPI(title="Vyúčtuj — travel expense assistant (prototype)")
extractor = get_extractor()
TRIPS: dict[str, Trip] = {}
LOCK = threading.Lock()

DEMO_TRIP = TripInfo(
    employee="Lucia Nováková (synthetic)", purpose="Client meetings — Vienna & Brno",
    home_city="Bratislava", home_country="SK", start="2026-11-17T06:30", end="2026-11-18T20:30",
    destinations="Wien (AT), Brno (CZ)",
)


# ---------------------------------------------------------------- persistence
def _save(trip: Trip) -> None:
    d = UPLOADS / trip.id
    d.mkdir(parents=True, exist_ok=True)
    with LOCK:  # extractions run in parallel threads
        tmp = d / "trip.json.tmp"
        tmp.write_text(trip.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(d / "trip.json")


def _load_all() -> None:
    for f in UPLOADS.glob("*/trip.json"):
        try:
            t = Trip.model_validate_json(f.read_text(encoding="utf-8"))
            TRIPS[t.id] = t
        except ValidationError:
            pass


UPLOADS.mkdir(exist_ok=True)
_load_all()


def _trip(trip_id: str) -> Trip:
    t = TRIPS.get(trip_id)
    if not t:
        raise HTTPException(404, "Trip not found")
    return t


def _doc(trip: Trip, doc_id: str) -> Document:
    d = trip.documents.get(doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    return d


def _context(trip: Trip) -> str:
    i = trip.info
    return f"{i.employee}; {i.purpose}; from {i.home_city} ({i.home_country}); {i.start} – {i.end}; {i.destinations}"


def _view(trip: Trip) -> dict:
    return {"trip": trip.model_dump(exclude={"documents": {"__all__": {"path"}}}), "analysis": analyse(trip)}


# ---------------------------------------------------------------- API
@app.get("/api/config")
def config():
    return {"provider": extractor.name, "is_mock": extractor.is_mock,
            "max_file_mb": MAX_FILE_BYTES // (1024 * 1024), "allowed": sorted(ALLOWED_EXT)}


@app.post("/api/trips")
def create_trip(info: TripInfo | None = None):
    t = Trip(id=uuid.uuid4().hex[:12], info=info or TripInfo(), created_at=time.time())
    TRIPS[t.id] = t
    _save(t)
    return _view(t)


@app.get("/api/trips/{trip_id}")
def get_trip(trip_id: str):
    return _view(_trip(trip_id))


@app.put("/api/trips/{trip_id}")
def update_trip(trip_id: str, info: TripInfo):
    t = _trip(trip_id)
    t.info = info
    _save(t)
    return _view(t)


def _add_file(t: Trip, filename: str, data: bytes) -> Document:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(415, f"{filename}: unsupported type. Allowed: {', '.join(sorted(ALLOWED_EXT))}")
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, f"{filename}: file is larger than {MAX_FILE_BYTES // 1048576} MB")
    if not data:
        raise HTTPException(400, f"{filename}: file is empty")
    doc_id = uuid.uuid4().hex[:10]
    safe = Path(filename).name.replace("/", "_")
    path = UPLOADS / t.id / f"{doc_id}{ext}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    ctype = mimetypes.guess_type(safe)[0] or "application/octet-stream"
    doc = Document(id=doc_id, filename=safe, content_type=ctype, path=str(path), size=len(data))
    t.documents[doc_id] = doc
    t.first_upload_at = t.first_upload_at or time.time()
    return doc


@app.post("/api/trips/{trip_id}/documents")
async def upload(trip_id: str, files: list[UploadFile] = File(...)):
    t = _trip(trip_id)
    added, errors = [], []
    for f in files:
        try:
            added.append(_add_file(t, f.filename or "file", await f.read()).id)
        except HTTPException as e:
            errors.append(e.detail)
    _save(t)
    return {**_view(t), "added": added, "errors": errors}


@app.post("/api/trips/{trip_id}/demo")
def load_demo(trip_id: str):
    """Load the synthetic demo trip (Lucia) and its sample documents."""
    t = _trip(trip_id)
    t.info = DEMO_TRIP.model_copy()
    added = []
    for p in sorted(SAMPLES.iterdir()):
        if p.suffix.lower() in ALLOWED_EXT:
            added.append(_add_file(t, p.name, p.read_bytes()).id)
    _save(t)
    return {**_view(t), "added": added, "errors": []}


@app.post("/api/trips/{trip_id}/documents/{doc_id}/extract")
def extract(trip_id: str, doc_id: str):
    t = _trip(trip_id)
    d = _doc(t, doc_id)
    d.status, d.error = "extracting", None
    try:
        result = extractor.extract(Path(d.path), d.content_type, d.filename, _context(t))
        d.extraction, d.original_fields = result, result.fields.model_copy()
        d.source, d.status, d.edited_fields = extractor.name, "extracted", []
    except ExtractionError as e:
        d.status, d.error, d.extraction = "failed", str(e), None
    except Exception:  # never leak provider bodies/secrets or leave a document stuck
        d.status, d.error, d.extraction = "failed", "Document processing failed. Retry or enter the fields manually.", None
    _save(t)
    return _view(t)


@app.patch("/api/trips/{trip_id}/documents/{doc_id}")
def patch_document(trip_id: str, doc_id: str, patch: DocumentPatch):
    t = _trip(trip_id)
    d = _doc(t, doc_id)
    if patch.fields is not None:
        if d.extraction is None:  # manual-entry fallback
            base = ExtractedFields(doc_type="other")
            d.extraction = Extraction(fields=base, confidence=1.0)
            d.original_fields, d.source = base.model_copy(), "manual"
        current = d.extraction.fields.model_dump()
        for k, v in patch.fields.items():
            if k not in current:
                raise HTTPException(422, f"Unknown field {k}")
            if v == "":
                v = None
            if current[k] != v:
                current[k] = v
                if k not in d.edited_fields:
                    d.edited_fields.append(k)
        try:
            d.extraction.fields = ExtractedFields.model_validate(current)
        except ValidationError as e:
            raise HTTPException(422, e.errors()[0]["msg"])
        if d.status in ("failed", "verified"):
            d.status = "extracted"
        d.error = None
    if patch.reimbursable is not None:
        d.reimbursable = patch.reimbursable
    if patch.verified is not None:
        if patch.verified and d.extraction is None:
            raise HTTPException(409, "Fill the fields before confirming this document.")
        d.status = "verified" if patch.verified else "extracted"
    _save(t)
    return _view(t)


@app.delete("/api/trips/{trip_id}/documents/{doc_id}")
def delete_document(trip_id: str, doc_id: str):
    t = _trip(trip_id)
    d = t.documents.pop(doc_id, None)
    if d:
        Path(d.path).unlink(missing_ok=True)
        t.explanations = {k: v for k, v in t.explanations.items() if not k.endswith(doc_id)}
    _save(t)
    return _view(t)


@app.get("/api/trips/{trip_id}/documents/{doc_id}/file")
def document_file(trip_id: str, doc_id: str):
    d = _doc(_trip(trip_id), doc_id)
    return FileResponse(d.path, media_type=d.content_type, filename=d.filename,
                        content_disposition_type="inline")


class ExplanationIn(BaseModel):
    text: str


@app.post("/api/trips/{trip_id}/issues/{issue_id}/draft")
def draft_explanation(trip_id: str, issue_id: str):
    t = _trip(trip_id)
    issue = next((i for i in analyse(t)["issues"] if i["id"] == issue_id), None)
    if not issue:
        raise HTTPException(404, "Issue not found")
    try:
        return {"draft": extractor.draft_explanation(issue, _context(t)), "source": extractor.name}
    except ExtractionError as e:
        raise HTTPException(502, f"{e} Write the statement manually.")


@app.put("/api/trips/{trip_id}/issues/{issue_id}/explanation")
def accept_explanation(trip_id: str, issue_id: str, body: ExplanationIn):
    t = _trip(trip_id)
    if not body.text.strip():
        raise HTTPException(400, "Statement is empty.")
    t.explanations[issue_id] = body.text.strip()
    _save(t)
    return _view(t)


@app.post("/api/trips/{trip_id}/report")
def make_report(trip_id: str):
    t = _trip(trip_id)
    a = analyse(t)
    if not a["ready"]:
        raise HTTPException(409, "Resolve blocking issues and confirm every document first.")
    t.report_at = t.report_at or time.time()
    _save(t)
    return _view(t)


@app.post("/api/trips/{trip_id}/submit")
def submit(trip_id: str):
    """SIMULATED hand-over to accounting. Nothing leaves this machine."""
    t = _trip(trip_id)
    if not analyse(t)["ready"]:
        raise HTTPException(409, "Report is not ready.")
    t.submitted = {"simulated": True, "reference": f"SIM-{t.id[:6].upper()}", "at": time.time(),
                   "target": "Accounting system (simulated — no data sent)"}
    _save(t)
    return _view(t)


@app.delete("/api/trips/{trip_id}")
def delete_trip(trip_id: str):
    TRIPS.pop(trip_id, None)
    shutil.rmtree(UPLOADS / trip_id, ignore_errors=True)
    return {"ok": True}


app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
