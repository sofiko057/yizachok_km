"""Provider-neutral interface of the AI layer.

Any provider (mock, Claude, ...) implements `Extractor`. The rest of the app
only talks to this interface, so swapping providers never touches the API,
rules or UI.
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from ..models import Extraction


class ExtractionError(Exception):
    """AI could not produce a usable result. The UI falls back to manual entry."""


class Extractor(Protocol):
    name: str
    is_mock: bool

    def extract(self, path: Path, content_type: str, filename: str, trip_context: str) -> Extraction:
        """Read one document and return structured fields with confidence."""
        ...

    def draft_explanation(self, issue: dict, trip_context: str) -> str:
        """Draft a short statement explaining a missing supporting document."""
        ...


SYSTEM_PROMPT = """You extract data from business-travel documents of an employee of a Slovak company
for a travel expense report (vyúčtovanie pracovnej cesty).

Rules:
- Read only what is in the document. If a value is not present or not legible, return null
  and list the field name in uncertain_fields. Never invent values.
- If a value is legible but ambiguous (e.g. blurry digit), give your best reading, list the
  field in uncertain_fields and explain in notes.
- Dates as YYYY-MM-DD, datetimes as YYYY-MM-DDTHH:MM, countries as ISO alpha-2, currency as ISO 4217.
- amount = the total actually paid.
- For tickets fill departure/arrival datetimes and from/to city and country.
- For hotels fill check_in, check_out, nights and breakfast_included.
- If the document only mentions an expense (a note, an e-mail) but is not a receipt for it,
  set has_receipt=false and still fill the amount if stated.
- confidence: 0.0-1.0 for the whole extraction; below 0.75 means a human must check it.
"""
