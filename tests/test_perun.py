"""Offline contract/failure tests. No credentials or live model calls are needed."""
import json
from email.message import EmailMessage
from pathlib import Path

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.ai.base import ExtractionError
from backend.ai.documents import prepare_document
from backend.ai.perun import PerunExtractor
from backend.models import Extraction, ExtractedFields


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setenv("PERUN_API_KEY", "unit-test-secret")
    monkeypatch.setenv("PERUN_BASE_URL", "https://perun.invalid/v1")
    instance = PerunExtractor()
    yield instance
    instance.client.close()


def result_data():
    return Extraction(fields=ExtractedFields(doc_type="meal", date="2026-11-17", amount=24.6,
                                             currency="EUR"), confidence=0.9).model_dump()


def reply(content, finish="stop"):
    return {"choices": [{"finish_reason": finish, "message": {"content": content}}]}


def transport(provider, handler):
    provider.client.close()
    provider.client = httpx.Client(transport=httpx.MockTransport(handler))


def test_strict_schema_and_real_source_contract(provider, tmp_path):
    path = tmp_path / "renamed.txt"
    path.write_text("Lunch paid 24.60 EUR on 17.11.2026", encoding="utf-8")

    def handler(request):
        assert request.headers["Authorization"] == "Bearer unit-test-secret"
        body = json.loads(request.content)
        assert body["model"] == "glm-5.3-flash"
        assert body["reasoning_effort"] == "low"
        assert body["response_format"]["json_schema"]["strict"]
        assert "Lunch paid" in body["messages"][1]["content"][0]["text"]
        return httpx.Response(200, json=reply(json.dumps(result_data())))

    transport(provider, handler)
    result = provider.extract(path, "text/plain", "renamed.txt", "")
    assert result.fields.amount == 24.6
    assert provider.name == "perun" and not provider.is_mock
    assert "decoded locally" in result.notes[0]


@pytest.mark.parametrize("status", [400, 401, 403, 429, 500])
def test_api_errors_do_not_leak_secrets_or_fall_back(provider, monkeypatch, status):
    monkeypatch.setattr("backend.ai.perun.time.sleep", lambda _: None)
    transport(provider, lambda _: httpx.Response(status, text="unit-test-secret private provider error"))
    with pytest.raises(ExtractionError) as error:
        provider._request([], Extraction)
    assert "unit-test-secret" not in str(error.value)
    assert "private provider" not in str(error.value)


@pytest.mark.parametrize("content,finish", [("not json", "stop"), (None, "stop"), ("{}", "length"),
                                            ('{"fields":{}}', "stop")])
def test_invalid_or_incomplete_response(provider, content, finish):
    transport(provider, lambda _: httpx.Response(200, json=reply(content, finish)))
    with pytest.raises(ExtractionError):
        provider._request([], Extraction)


@pytest.mark.parametrize("change", [
    {"date": "2026-02-30"}, {"amount": -10}, {"currency": "euros"},
    {"departure_datetime": "tomorrow"}, {"nights": -1},
])
def test_invalid_document_fields_are_rejected(provider, change):
    data = result_data()
    data["fields"].update(change)
    transport(provider, lambda _: httpx.Response(200, json=reply(json.dumps(data))))
    with pytest.raises(ExtractionError, match="invalid structured"):
        provider._request([], Extraction)


def test_unknown_uncertain_field_and_invalid_confidence(provider):
    for change in ({"confidence": 1.5}, {"uncertain_fields": ["invented"]}):
        data = {**result_data(), **change}
        transport(provider, lambda _, data=data: httpx.Response(200, json=reply(json.dumps(data))))
        with pytest.raises(ExtractionError):
            provider._request([], Extraction)


def test_network_timeout_is_safe(provider, monkeypatch):
    monkeypatch.setattr("backend.ai.perun.time.sleep", lambda _: None)
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout("unit-test-secret", request=request)

    transport(provider, handler)
    with pytest.raises(ExtractionError, match="timed out"):
        provider._request([], Extraction)
    assert len(calls) == 3


def test_provider_selection_never_silently_falls_back(monkeypatch):
    from backend import ai

    monkeypatch.setattr(ai, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.delenv("PERUN_API_KEY", raising=False)
    monkeypatch.setenv("AI_PROVIDER", "perun")
    with pytest.raises(ExtractionError, match="PERUN_API_KEY"):
        ai.get_extractor()
    monkeypatch.setenv("AI_PROVIDER", "unknown-provider")
    with pytest.raises(ExtractionError, match="Unknown AI_PROVIDER"):
        ai.get_extractor()
    monkeypatch.setenv("AI_PROVIDER", "mock")
    assert ai.get_extractor().is_mock


def test_refusal(provider):
    transport(provider, lambda _: httpx.Response(200, json={"choices": [{
        "finish_reason": "stop", "message": {"refusal": "declined", "content": None}}]}))
    with pytest.raises(ExtractionError, match="declined"):
        provider._request([], Extraction)


def test_scanned_and_text_pdf_preparation(tmp_path):
    root = Path(__file__).resolve().parents[1]
    parts, notes = prepare_document(root / "samples/01_train_bratislava_vienna.pdf", "application/pdf")
    assert any(part["type"] == "image_url" for part in parts)
    assert "1 rendered" in notes[0]
    path = tmp_path / "text.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 40), "Receipt: Vendor Example, paid EUR 17.50, date 2026-11-17.")
        doc.save(path)
    parts, _ = prepare_document(path, "application/pdf")
    assert all(part["type"] == "text" for part in parts)
    assert "17.50" in parts[1]["text"]


def test_pdf_limits_and_encryption(tmp_path):
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a PDF")
    with pytest.raises(ExtractionError, match="corrupt"):
        prepare_document(broken, "application/pdf")
    path = tmp_path / "long.pdf"
    with pymupdf.open() as doc:
        for _ in range(13):
            doc.new_page()
        doc.save(path)
    with pytest.raises(ExtractionError, match="1–12"):
        prepare_document(path, "application/pdf")
    path = tmp_path / "locked.pdf"
    with pymupdf.open() as doc:
        doc.new_page()
        doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="secret")
    with pytest.raises(ExtractionError, match="password"):
        prepare_document(path, "application/pdf")


def test_mixed_pdf_does_not_lose_image_receipts(tmp_path):
    import io

    image = io.BytesIO()
    Image.new("RGB", (100, 100), "white").save(image, "PNG")
    path = tmp_path / "mixed.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 40), "Attached expense document. The receipt itself is an embedded image below.")
        page.insert_image(pymupdf.Rect(40, 80, 140, 180), stream=image.getvalue())
        doc.save(path)
    parts, _ = prepare_document(path, "application/pdf")
    assert any(part["type"] == "image_url" for part in parts)


def test_mime_email_decoding(tmp_path):
    message = EmailMessage()
    message["Subject"] = "Hotel confirmation"
    message.set_content("Snídaně v ceně; cena 2480 CZK", charset="utf-8", cte="base64")
    path = tmp_path / "booking.eml"
    path.write_bytes(message.as_bytes())
    parts, _ = prepare_document(path, "message/rfc822")
    assert "Snídaně" in parts[0]["text"]
    assert "2480 CZK" in parts[0]["text"]


def test_corrupt_and_animated_image_rejected(tmp_path):
    path = tmp_path / "bad.png"
    path.write_bytes(b"not an image")
    with pytest.raises(ExtractionError):
        prepare_document(path, "image/png")
    path = tmp_path / "animated.gif"
    Image.new("RGB", (20, 20), "red").save(path, save_all=True,
        append_images=[Image.new("RGB", (20, 20), "blue")], duration=100, loop=0)
    with pytest.raises(ExtractionError, match="Animated"):
        prepare_document(path, "image/gif")


def test_api_manual_fallback_and_safe_config(provider, monkeypatch, tmp_path):
    from backend import main

    monkeypatch.setattr(main, "UPLOADS", tmp_path)
    monkeypatch.setattr(main, "TRIPS", {})
    monkeypatch.setattr(main, "extractor", provider)
    transport(provider, lambda _: httpx.Response(401, text="unit-test-secret"))
    with TestClient(main.app) as client:
        config = client.get("/api/config")
        assert config.json()["provider"] == "perun"
        assert "unit-test-secret" not in config.text
        trip_id = client.post("/api/trips").json()["trip"]["id"]
        base = f"/api/trips/{trip_id}"
        upload = client.post(base + "/documents", files={"files": ("note.txt", b"Paid 12 EUR", "text/plain")})
        doc_id = upload.json()["added"][0]
        extracted = client.post(base + f"/documents/{doc_id}/extract")
        document = extracted.json()["trip"]["documents"][doc_id]
        assert document["status"] == "failed" and document["extraction"] is None
        assert "unit-test-secret" not in extracted.text
        edited = client.patch(base + f"/documents/{doc_id}", json={"fields": {
            "doc_type": "taxi", "date": "2026-11-17", "amount": 12, "currency": "EUR"}})
        assert edited.json()["trip"]["documents"][doc_id]["source"] == "manual"
        confirmed = client.patch(base + f"/documents/{doc_id}", json={"verified": True})
        assert confirmed.json()["trip"]["documents"][doc_id]["status"] == "verified"
        assert client.post(base + "/report").status_code == 409
