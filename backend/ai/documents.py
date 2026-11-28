"""Local document preparation for PERUN's vision chat endpoint.

PDF files never rely on an unsupported remote PDF input: text pages are read
locally and scanned pages are rendered. Originals are left untouched.
"""
from __future__ import annotations

import base64
import io
import warnings
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .base import ExtractionError

MAX_PAGES = 12
MAX_TEXT = 80_000
MAX_IMAGE_PIXELS = 40_000_000


class _HTMLText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)
        if tag in {"p", "div", "br", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _text(text: str) -> dict:
    if len(text) > MAX_TEXT:
        raise ExtractionError("Document text is too long. Split it into smaller documents.")
    if not text.strip():
        raise ExtractionError("Document contains no readable text. Enter the fields manually.")
    return {"type": "text", "text": text}


def _image(image: Image.Image) -> dict:
    if image.width * image.height > MAX_IMAGE_PIXELS:
        raise ExtractionError("Image dimensions are too large. Use a smaller image.")
    image = ImageOps.exif_transpose(image)
    image.thumbnail((2200, 2200))
    if image.mode in ("RGBA", "LA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, "white")
        image = Image.alpha_composite(background, rgba)
    image = image.convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=92)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + encoded}}


def prepare_document(path: Path, content_type: str) -> tuple[list[dict], list[str]]:
    """Return chat content and honest preprocessing provenance, never sample data."""
    try:
        if path.suffix.lower() == ".pdf":
            import pymupdf

            with pymupdf.open(path) as pdf:
                if pdf.needs_pass:
                    raise ExtractionError("PDF is password-protected. Upload an unlocked copy.")
                if not 0 < len(pdf) <= MAX_PAGES:
                    raise ExtractionError(f"PDF must contain 1–{MAX_PAGES} pages. Split a longer file.")
                content, rendered, text_length = [], 0, 0
                for number, page in enumerate(pdf, 1):
                    text = page.get_text("text").strip()
                    text_length += len(text)
                    if text_length > MAX_TEXT:
                        raise ExtractionError("PDF text is too long. Split it into smaller documents.")
                    content.append({"type": "text", "text": f"Document page {number}:"})
                    if len(text) >= 40:
                        content.append(_text(text))
                    # A native header can coexist with a scanned receipt image.
                    if len(text) < 40 or page.get_images():
                        scale = min(2.5, 2200 / max(page.rect.width, page.rect.height))
                        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False,
                                             colorspace=pymupdf.csRGB)
                        content.append(_image(Image.frombytes("RGB", (pix.width, pix.height), pix.samples)))
                        rendered += 1
                return content, [f"PDF prepared locally: {len(pdf)} page(s), {rendered} rendered for PERUN vision."]
        if path.suffix.lower() == ".eml":
            message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
            body = message.get_body(preferencelist=("plain", "html"))
            if body is None:
                raise ExtractionError("Email has no readable body. Upload its receipt attachment separately.")
            text = body.get_content()
            if body.get_content_type() == "text/html":
                parser = _HTMLText()
                parser.feed(text)
                text = " ".join(parser.parts)
            headers = "\n".join(f"{key}: {message.get(key, '')}" for key in ("From", "Subject", "Date"))
            return [_text(headers + "\n\n" + text)], ["Email body decoded locally; attachments must be uploaded separately."]
        if content_type.startswith("image/"):
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(path) as image:
                    if getattr(image, "n_frames", 1) > 1:
                        raise ExtractionError("Animated images are unsupported. Upload a still image.")
                    return [_image(image)], ["Image read by PERUN vision; original file preserved."]
        if path.suffix.lower() == ".txt" or content_type.startswith("text/"):
            return [_text(path.read_text(encoding="utf-8-sig"))], ["Text document decoded locally."]
    except ExtractionError:
        raise
    except (OSError, ValueError, RuntimeError, UnicodeError, UnidentifiedImageError,
            Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ExtractionError("Document is corrupt or unreadable. Upload another copy or enter fields manually.") from exc
    raise ExtractionError("Unsupported document type. Use an image, PDF, TXT or EML.")
