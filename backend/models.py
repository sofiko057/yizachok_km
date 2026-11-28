"""Data models shared by the API, the AI layer and the rule engine."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

DocType = Literal[
    "train_ticket",
    "bus_ticket",
    "flight_ticket",
    "hotel_booking",
    "taxi",
    "public_transport",
    "meal",
    "parking",
    "fuel",
    "note",
    "other",
]

TRANSPORT_TYPES = {"train_ticket", "bus_ticket", "flight_ticket"}


class ExtractedFields(BaseModel):
    """Everything the AI is asked to read from one travel document.

    Unknown values must be null; the AI must never guess silently.
    """

    doc_type: DocType
    vendor: Optional[str] = None
    date: Optional[str] = Field(None, description="Expense date, YYYY-MM-DD")
    amount: Optional[float] = Field(None, description="Total paid, as printed")
    currency: Optional[str] = Field(None, description="ISO 4217 code, e.g. EUR, CZK")
    city: Optional[str] = None
    country: Optional[str] = Field(None, description="ISO 3166 alpha-2, e.g. SK, AT, CZ")
    departure_datetime: Optional[str] = Field(None, description="YYYY-MM-DDTHH:MM (transport only)")
    arrival_datetime: Optional[str] = Field(None, description="YYYY-MM-DDTHH:MM (transport only)")
    from_city: Optional[str] = None
    from_country: Optional[str] = None
    to_city: Optional[str] = None
    to_country: Optional[str] = None
    check_in: Optional[str] = Field(None, description="YYYY-MM-DD (hotel only)")
    check_out: Optional[str] = Field(None, description="YYYY-MM-DD (hotel only)")
    nights: Optional[int] = None
    breakfast_included: Optional[bool] = None
    has_receipt: bool = Field(
        True,
        description="False when the document only mentions an expense but is not a receipt/invoice for it",
    )
    description: str = ""


class Extraction(BaseModel):
    """AI output: fields + how sure the model is about them."""

    fields: ExtractedFields
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False, description="Overall confidence 0.0-1.0")
    uncertain_fields: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list, description="Problems noticed, e.g. blurry image")


DocStatus = Literal["uploaded", "extracting", "extracted", "failed", "verified"]


class Document(BaseModel):
    id: str
    filename: str
    content_type: str
    path: str
    size: int
    status: DocStatus = "uploaded"
    source: Optional[Literal["mock", "claude", "perun", "manual"]] = None
    extraction: Optional[Extraction] = None
    original_fields: Optional[ExtractedFields] = None  # AI draft before human edits
    edited_fields: list[str] = Field(default_factory=list)
    reimbursable: Optional[bool] = None  # human decision, used for meals
    error: Optional[str] = None


class TripInfo(BaseModel):
    employee: str = ""
    purpose: str = ""
    home_city: str = "Bratislava"
    home_country: str = "SK"
    start: str = Field("", description="YYYY-MM-DDTHH:MM")
    end: str = Field("", description="YYYY-MM-DDTHH:MM")
    destinations: str = ""


class Trip(BaseModel):
    id: str
    info: TripInfo = Field(default_factory=TripInfo)
    documents: dict[str, Document] = Field(default_factory=dict)
    explanations: dict[str, str] = Field(default_factory=dict)  # issue_id -> accepted text
    submitted: Optional[dict] = None
    created_at: float
    first_upload_at: Optional[float] = None
    report_at: Optional[float] = None


class DocumentPatch(BaseModel):
    fields: Optional[dict] = None
    verified: Optional[bool] = None
    reimbursable: Optional[bool] = None
