"""Opt-in live PERUN smoke test: python -m scripts.check_perun [--workflow].

Only repository synthetic documents are sent. Never prints credentials or raw
provider failures. Test trips are confined to a temporary workspace directory.
"""
from __future__ import annotations

import argparse
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from backend.ai import get_extractor
from backend.ai.base import ExtractionError

ROOT = Path(__file__).resolve().parents[1]


def check_workflow():
    from backend import currency, main

    original_uploads, original_trips = main.UPLOADS, main.TRIPS
    original_series = currency._ecb_series
    scratch = ROOT / "tmp"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="perun-smoke-", dir=scratch) as directory:
        main.UPLOADS, main.TRIPS = Path(directory), {}
        currency._ecb_series = lambda *args: {}  # explicit synthetic FX fixture, not extraction data
        try:
            with TestClient(main.app) as client:
                assert client.get("/api/config").json()["provider"] == "perun"
                trip_id = client.post("/api/trips").json()["trip"]["id"]
                base = f"/api/trips/{trip_id}"
                response = client.post(base + "/demo")
                assert response.status_code == 200
                ids = response.json()["added"]
                assert len(ids) == 7

                def extract(doc_id):
                    response = client.post(base + f"/documents/{doc_id}/extract")
                    assert response.status_code == 200
                    doc = response.json()["trip"]["documents"][doc_id]
                    assert doc["status"] == "extracted", f"Extraction failed: {doc['filename']}: {doc.get('error')}"
                    assert doc["source"] == "perun"
                    fields = doc["extraction"]["fields"]
                    print(json.dumps({"file": doc["filename"], "category": fields["doc_type"],
                                      "amount": fields["amount"], "currency": fields["currency"],
                                      "confidence": doc["extraction"]["confidence"],
                                      "uncertain": doc["extraction"]["uncertain_fields"]}, ensure_ascii=True), flush=True)
                    return doc

                with ThreadPoolExecutor(max_workers=3) as pool:
                    documents = list(pool.map(extract, ids))
                by_name = {d["filename"]: d for d in documents}
                expected = [("01_train_bratislava_vienna.pdf", 15.90, "EUR"),
                            ("02_lunch_vienna.png", 24.60, "EUR"),
                            ("03_bus_vienna_brno.png", 13.99, "EUR"),
                            ("04_hotel_brno_booking.eml", 2480, "CZK"),
                            ("06_note_taxi_brno.txt", 320, "CZK"),
                            ("07_train_brno_bratislava.pdf", 289, "CZK")]
                for filename, amount, cur in expected:
                    fields = by_name[filename]["extraction"]["fields"]
                    assert fields["amount"] == amount and fields["currency"] == cur, filename
                hotel = by_name["04_hotel_brno_booking.eml"]["extraction"]["fields"]
                assert hotel["breakfast_included"] is True and hotel["has_receipt"] is False
                assert by_name["06_note_taxi_brno.txt"]["extraction"]["fields"]["has_receipt"] is False
                assert client.post(base + "/report").status_code == 409

                # Human corrections remain possible; these are explicit user edits, not AI data.
                blurry = by_name["05_city_transport_brno_blurry.jpg"]
                client.patch(base + f"/documents/{blurry['id']}", json={"fields": {
                    "doc_type": "public_transport", "amount": 99,
                    "date": "2026-11-18", "currency": "CZK"}}).raise_for_status()
                # Booking email says paid at check-out. Employee confirms the
                # expense date explicitly if the model correctly leaves it unknown.
                hotel_doc = by_name["04_hotel_brno_booking.eml"]
                client.patch(base + f"/documents/{hotel_doc['id']}", json={"fields": {
                    "date": "2026-11-18"}}).raise_for_status()
                for doc in documents:
                    if doc["extraction"]["fields"]["doc_type"] == "meal":
                        client.patch(base + f"/documents/{doc['id']}", json={"reimbursable": False}).raise_for_status()
                    client.patch(base + f"/documents/{doc['id']}", json={"verified": True}).raise_for_status()
                state = client.get(base).json()
                for issue in state["analysis"]["issues"]:
                    if issue["action"] == "explain" and not issue["resolved"]:
                        drafted = client.post(base + f"/issues/{issue['id']}/draft")
                        assert drafted.status_code == 200 and drafted.json()["source"] == "perun"
                        assert drafted.json()["draft"].strip()
                        client.put(base + f"/issues/{issue['id']}/explanation",
                                   json={"text": drafted.json()["draft"]}).raise_for_status()
                report = client.post(base + "/report")
                assert report.status_code == 200, report.json()["analysis"]["blocking"]
                assert report.json()["analysis"]["ready"]
                assert report.json()["analysis"]["totals"]["total_eur"] > 0
                submission = client.post(base + "/submit")
                assert submission.status_code == 200
                assert submission.json()["trip"]["submitted"]["simulated"] is True
                # Different filename AND different contents prove no canned matching.
                altered = (ROOT / "samples/06_note_taxi_brno.txt").read_text(encoding="utf-8").replace("320", "357.25")
                uploaded = client.post(base + "/documents", files={"files": (
                    "renamed_changed_expense.txt", altered.encode("utf-8"), "text/plain")}).json()
                changed_id = uploaded["added"][0]
                changed = client.post(base + f"/documents/{changed_id}/extract").json()["trip"]["documents"][changed_id]
                assert changed["source"] == "perun" and changed["extraction"]["fields"]["amount"] == 357.25
                print(json.dumps({"renamed_changed_document": "PASS", "amount": 357.25}), flush=True)
                client.delete(base + f"/documents/{changed_id}").raise_for_status()
                print(json.dumps({"workflow": "PASS", "documents": 7,
                                  "totals": report.json()["analysis"]["totals"],
                                  "fx": "synthetic fixture", "accounting": "simulated"}), flush=True)
        finally:
            main.UPLOADS, main.TRIPS = original_uploads, original_trips
            currency._ecb_series = original_series


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workflow", action="store_true")
    args = parser.parse_args()
    extractor = get_extractor()
    if extractor.name != "perun":
        raise ExtractionError("Select AI_PROVIDER=perun for this live test.")
    response = extractor.client.get(extractor.base_url + "/models",
                                    headers={"Authorization": "Bearer " + extractor._api_key})
    response.raise_for_status()
    models = [model["id"] for model in response.json()["data"]]
    assert extractor.model in models
    print(json.dumps({"connectivity": "PASS", "models": models, "selected": extractor.model}), flush=True)
    if args.workflow:
        check_workflow()


if __name__ == "__main__":
    try:
        main()
    except (httpx.HTTPError, ExtractionError) as error:
        # Exception repr/HTTP bodies can contain sensitive request metadata.
        print("PERUN check failed: " + (str(error) if isinstance(error, ExtractionError) else type(error).__name__))
        raise SystemExit(1)
