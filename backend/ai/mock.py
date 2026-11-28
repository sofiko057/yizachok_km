"""MOCK AI provider — clearly simulated.

It does NOT read file contents. It returns pre-written extractions for the
synthetic demo documents in /samples (matched by filename) and an empty,
low-confidence result for anything else, so the manual-entry fallback is shown.
Used only in mock mode, so the demo can run offline.
"""
from __future__ import annotations

import random
import time
from pathlib import Path

from ..models import ExtractedFields, Extraction
from .base import ExtractionError

F = ExtractedFields

CANNED: dict[str, Extraction] = {
    "01_train_bratislava_vienna.pdf": Extraction(
        fields=F(
            doc_type="train_ticket", vendor="CentralRail", date="2026-11-17", amount=15.90, currency="EUR",
            departure_datetime="2026-11-17T07:10", arrival_datetime="2026-11-17T08:16",
            from_city="Bratislava", from_country="SK", to_city="Wien", to_country="AT",
            description="REX 2511 Bratislava hl.st. → Wien Hbf, 2nd class",
        ),
        confidence=0.97,
    ),
    "02_lunch_vienna.png": Extraction(
        fields=F(
            doc_type="meal", vendor="Café Donaublick", date="2026-11-17", amount=24.60, currency="EUR",
            city="Wien", country="AT", description="Lunch: 2× menu, 2× mineral water",
        ),
        confidence=0.93,
        notes=["Meal receipt — normally covered by the daily allowance."],
    ),
    "03_bus_vienna_brno.png": Extraction(
        fields=F(
            doc_type="bus_ticket", vendor="DanubeBus", date="2026-11-17", amount=13.99, currency="EUR",
            departure_datetime="2026-11-17T15:30", arrival_datetime="2026-11-17T17:15",
            from_city="Wien", from_country="AT", to_city="Brno", to_country="CZ",
            description="Bus Wien Erdberg → Brno ÚAN Zvonařka, seat 14C",
        ),
        confidence=0.9,
    ),
    "04_hotel_brno_booking.eml": Extraction(
        fields=F(
            doc_type="hotel_booking", vendor="Hotel Moravia Garden", date="2026-11-18", amount=2480,
            currency="CZK", city="Brno", country="CZ", check_in="2026-11-17", check_out="2026-11-18",
            nights=1, breakfast_included=True, description="Single room, 1 night, breakfast included",
        ),
        confidence=0.96,
    ),
    "05_city_transport_brno_blurry.jpg": Extraction(
        fields=F(
            doc_type="public_transport", vendor="MHD Brno", date="2026-11-18", amount=99, currency="CZK",
            city="Brno", country="CZ", description="24-hour city transport ticket (photo blurry)",
        ),
        confidence=0.48,
        uncertain_fields=["amount", "date"],
        notes=["Photo is blurry: amount reads as 99 CZK but could be 90 CZK.", "Day of month partly unreadable."],
    ),
    "06_note_taxi_brno.txt": Extraction(
        fields=F(
            doc_type="taxi", vendor="Taxi (unknown)", date="2026-11-18", amount=320, currency="CZK",
            city="Brno", country="CZ", has_receipt=False,
            description="Taxi hotel → client office, paid cash, receipt lost (per employee note)",
        ),
        confidence=0.82,
        notes=["This is a personal note, not a receipt. Supporting document is missing."],
    ),
    "07_train_brno_bratislava.pdf": Extraction(
        fields=F(
            doc_type="train_ticket", vendor="CentralRail", date="2026-11-18", amount=289, currency="CZK",
            departure_datetime="2026-11-18T18:22", arrival_datetime="2026-11-18T19:51",
            from_city="Brno", from_country="CZ", to_city="Bratislava", to_country="SK",
            description="EC 277 Brno hl.n. → Bratislava hl.st., 2nd class",
        ),
        confidence=0.95,
    ),
}


class MockExtractor:
    name = "mock"
    is_mock = True

    def extract(self, path: Path, content_type: str, filename: str, trip_context: str) -> Extraction:
        time.sleep(random.uniform(0.6, 1.4))  # SIMULATED latency so the UI flow looks realistic
        if "corrupt" in filename.lower():
            raise ExtractionError("Simulated AI failure: file could not be processed.")
        if filename in CANNED:
            return CANNED[filename].model_copy(deep=True)
        return Extraction(
            fields=F(doc_type="other", description=""),
            confidence=0.0,
            uncertain_fields=["doc_type", "date", "amount", "currency"],
            notes=[
                "MOCK provider cannot read arbitrary files. Fill the fields manually, "
                "or configure AI_PROVIDER=perun and PERUN_API_KEY to enable real AI extraction."
            ],
        )

    def draft_explanation(self, issue: dict, trip_context: str) -> str:
        d = issue.get("data", {})
        return (
            "Čestné vyhlásenie / Statement in lieu of receipt\n\n"
            f"I declare that on {d.get('date', '[date]')} during the business trip "
            f"I paid {d.get('amount', '[amount]')} {d.get('currency', '')} for "
            f"{d.get('description', '[expense]')}. The original receipt was lost. "
            "The expense was necessary for the purpose of the trip.\n\n"
            "[MOCK draft — review and edit before accepting]"
        )
