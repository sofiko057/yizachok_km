"""Explicit provider selection. Live failures never fall back to demo data."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from .base import ExtractionError, Extractor
from .mock import MockExtractor


def get_extractor() -> Extractor:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    choice = os.getenv("AI_PROVIDER", "").strip().lower()
    if not choice:
        choice = "perun" if os.getenv("PERUN_API_KEY") else "mock"
    if choice == "mock":
        return MockExtractor()
    if choice == "perun":
        from .perun import PerunExtractor
        return PerunExtractor()
    if choice == "claude":
        from .claude import ClaudeExtractor  # legacy, explicit opt-in only
        return ClaudeExtractor()
    raise ExtractionError("Unknown AI_PROVIDER. Choose perun, mock or claude.")


__all__ = ["ExtractionError", "Extractor", "get_extractor"]
