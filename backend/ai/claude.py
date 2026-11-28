"""Real AI provider: Claude via the official Anthropic SDK.

Enabled when ANTHROPIC_API_KEY is set (see backend/ai/__init__.py).
Images and PDFs are sent as base64 content blocks; .txt/.eml as text.
The answer is forced into the `Extraction` schema with structured outputs.
"""
from __future__ import annotations

import base64
import os
from pathlib import Path

import anthropic

from ..models import Extraction
from .base import SYSTEM_PROMPT, ExtractionError

MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
TEXT_EXT = {".txt", ".eml", ".md", ".csv"}


def _content_block(path: Path, content_type: str) -> dict:
    data = path.read_bytes()
    if content_type in IMAGE_TYPES:
        return {"type": "image", "source": {"type": "base64", "media_type": content_type,
                                            "data": base64.standard_b64encode(data).decode()}}
    if content_type == "application/pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                               "data": base64.standard_b64encode(data).decode()}}
    if path.suffix.lower() in TEXT_EXT or content_type.startswith("text/") or content_type == "message/rfc822":
        return {"type": "text", "text": "Document content:\n\n" + data.decode("utf-8", errors="replace")}
    raise ExtractionError(f"Unsupported file type: {content_type}. Use PNG/JPEG/WebP, PDF or text.")


class ClaudeExtractor:
    name = "claude"
    is_mock = False

    def __init__(self) -> None:
        self.client = anthropic.Anthropic(timeout=120, max_retries=2)

    def _call(self, **kwargs):
        try:
            return self.client.beta.messages.parse(
                model=MODEL,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # re-run on a fallback model if the request is declined
                output_config={"effort": "medium"},
                **kwargs,
            )
        except anthropic.AuthenticationError as e:
            raise ExtractionError("AI provider rejected the API key.") from e
        except anthropic.RateLimitError as e:
            raise ExtractionError("AI provider is rate-limited. Try again in a minute.") from e
        except anthropic.APIStatusError as e:
            raise ExtractionError(f"AI provider error ({e.status_code}).") from e
        except anthropic.APIConnectionError as e:
            raise ExtractionError("Cannot reach the AI provider (network).") from e

    def extract(self, path: Path, content_type: str, filename: str, trip_context: str) -> Extraction:
        block = _content_block(path, content_type)
        response = self._call(
            system=SYSTEM_PROMPT,
            messages=[{
                "role": "user",
                "content": [
                    block,
                    {"type": "text", "text": f"File name: {filename}\nTrip context: {trip_context}\n"
                                             "Extract the fields."},
                ],
            }],
            output_format=Extraction,
        )
        if response.stop_reason == "refusal":
            raise ExtractionError("AI declined to process this document.")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise ExtractionError("AI returned an incomplete answer.")
        return response.parsed_output

    def draft_explanation(self, issue: dict, trip_context: str) -> str:
        response = self._call(
            messages=[{
                "role": "user",
                "content": (
                    "Write a short, factual statement in lieu of a lost receipt (čestné vyhlásenie) for a "
                    "Slovak travel expense report, in Slovak followed by an English translation. "
                    "Use only the facts below; leave [placeholders] for anything unknown. Plain text, no markdown.\n\n"
                    f"Trip: {trip_context}\nExpense: {issue.get('data')}"
                ),
            }],
        )
        if response.stop_reason == "refusal":
            raise ExtractionError("AI declined to draft the statement.")
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        if not text:
            raise ExtractionError("AI returned an empty draft.")
        return text + "\n\n[AI draft — review and edit before accepting]"
