"""Picks the AI provider.

AI_PROVIDER=mock   -> always the simulated provider
AI_PROVIDER=claude -> Claude (needs ANTHROPIC_API_KEY)
unset              -> Claude if ANTHROPIC_API_KEY is set, otherwise mock
"""
from __future__ import annotations

import os

from .base import ExtractionError, Extractor
from .mock import MockExtractor


def get_extractor() -> Extractor:
    choice = os.getenv("AI_PROVIDER", "").lower()
    if choice == "mock" or (not choice and not os.getenv("ANTHROPIC_API_KEY")):
        return MockExtractor()
    from .claude import ClaudeExtractor  # imported lazily so mock mode needs no SDK

    return ClaudeExtractor()


__all__ = ["ExtractionError", "Extractor", "get_extractor"]
