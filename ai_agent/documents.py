"""Document input handling, PDF text extraction and OCR.

Invoice text is untrusted data. This module only turns bytes into lines of
text with an optional confidence score; it never follows instructions found
inside the document.
"""

from __future__ import annotations

import io
import os
import shutil
from dataclasses import dataclass, field
from typing import Optional

from pypdf import PdfReader

MAX_FILE_BYTES = 10 * 1024 * 1024  # same 10 MB limit as the Express upload
SUPPORTED_MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
MIN_PDF_TEXT_CHARS = 30  # below this a PDF is treated as scanned / image-only


class AgentInputError(Exception):
    """Raised when the input cannot be read. Carries a machine-readable code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class TextLine:
    text: str
    confidence: Optional[float] = None  # 0..1, only when OCR supplies it


@dataclass
class DocumentText:
    lines: list[TextLine] = field(default_factory=list)
    text_method: str = "none"  # pdf_text | ocr | none
    input_kind: str = "unknown"  # pdf_text | pdf_scanned | image | unknown
    ocr_engine: Optional[str] = None
    ocr_confidence: Optional[float] = None
    pages: int = 0
    media_type: Optional[str] = None

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


def validate_input(filename: Optional[str], data: bytes) -> tuple[str, str]:
    """Check file name, size and magic bytes. Returns (extension, media_type)."""
    if not data:
        raise AgentInputError("empty_file", "The uploaded file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise AgentInputError(
            "file_too_large", f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB."
        )
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in SUPPORTED_MEDIA_TYPES:
        raise AgentInputError(
            "unsupported_format",
            "Unsupported file format. Use PDF, PNG or JPG.",
        )
    media_type = SUPPORTED_MEDIA_TYPES[ext]
    if not _magic_matches(ext, data):
        raise AgentInputError(
            "invalid_file",
            f"The file content does not match the '{ext}' extension.",
        )
    return ext, media_type


def _magic_matches(ext: str, data: bytes) -> bool:
    if ext == ".pdf":
        return data[:5] == b"%PDF-"
    if ext == ".png":
        return data[:8] == b"\x89PNG\r\n\x1a\n"
    if ext in (".jpg", ".jpeg"):
        return data[:3] == b"\xff\xd8\xff"
    return False


# ---------------------------------------------------------------------------
# OCR
# ---------------------------------------------------------------------------

def detect_ocr_engine() -> Optional[str]:
    """Pick an OCR engine. Env AI_AGENT_OCR_ENGINE=auto|rapidocr|tesseract|none."""
    wanted = os.environ.get("AI_AGENT_OCR_ENGINE", "auto").strip().lower()
    if wanted == "none":
        return None
    if wanted in ("rapidocr", "tesseract"):
        return wanted if _engine_available(wanted) else None
    for name in ("rapidocr", "tesseract"):
        if _engine_available(name):
            return name
    return None


def _engine_available(name: str) -> bool:
    try:
        if name == "rapidocr":
            import importlib.util

            return importlib.util.find_spec("rapidocr_onnxruntime") is not None or (
                importlib.util.find_spec("rapidocr") is not None
            )
        if name == "tesseract":
            if shutil.which("tesseract") is None:
                return False
            import importlib.util

            return importlib.util.find_spec("pytesseract") is not None
    except Exception:
        return False
    return False


def ocr_image_bytes(data: bytes, engine: Optional[str] = None) -> tuple[list[TextLine], str, Optional[float]]:
    """Run OCR on an image. Returns (lines, engine_name, mean_confidence).

    Raises AgentInputError if OCR is unavailable or fails.
    """
    engine = engine or detect_ocr_engine()
    if engine is None:
        raise AgentInputError(
            "ocr_unavailable",
            "This document needs OCR, but no OCR engine is available. "
            "Install rapidocr-onnxruntime (or Tesseract + pytesseract).",
        )
    try:
        if engine == "rapidocr":
            lines = _ocr_rapidocr(data)
        else:
            lines = _ocr_tesseract(data)
    except AgentInputError:
        raise
    except Exception as exc:  # OCR library failure must not crash the service
        raise AgentInputError("ocr_failed", f"OCR failed: {exc}") from exc

    scored = [line.confidence for line in lines if line.confidence is not None]
    mean_conf = round(sum(scored) / len(scored), 4) if scored else None
    return lines, engine, mean_conf


def _group_words_to_lines(words: list[dict], tolerance: float = 8.0) -> list[TextLine]:
    """Group OCR words (x, y, text, confidence) into reading-order lines."""
    words = sorted(words, key=lambda w: (w["y"], w["x"]))
    groups: list[list[dict]] = []
    for word in words:
        if groups and abs(word["y"] - groups[-1][0]["y"]) <= tolerance:
            groups[-1].append(word)
        else:
            groups.append([word])
    lines: list[TextLine] = []
    for group in groups:
        group.sort(key=lambda w: w["x"])
        text = " ".join(w["text"] for w in group).strip()
        if not text:
            continue
        confs = [w["confidence"] for w in group if w.get("confidence") is not None]
        lines.append(TextLine(text=text, confidence=round(sum(confs) / len(confs), 4) if confs else None))
    return [line for line in lines if line.text]


def _ocr_rapidocr(data: bytes) -> list[TextLine]:
    import numpy as np
    from PIL import Image

    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError:  # newer package name
        from rapidocr import RapidOCR  # type: ignore

    image = Image.open(io.BytesIO(data)).convert("RGB")
    array = np.asarray(image)[:, :, ::-1]  # RGB -> BGR
    result, _ = RapidOCR()(array)
    words: list[dict] = []
    for item in result or []:
        box, text, score = item[0], item[1], item[2]
        ys = [point[1] for point in box]
        xs = [point[0] for point in box]
        words.append(
            {
                "x": min(xs),
                "y": sum(ys) / len(ys),
                "text": str(text),
                "confidence": float(score),
            }
        )
    return _group_words_to_lines(words, tolerance=14.0)


def _ocr_tesseract(data: bytes) -> list[TextLine]:
    import pytesseract
    from PIL import Image

    image = Image.open(io.BytesIO(data))
    # Scale small images up: Tesseract reads better.
    if min(image.size) < 1000:
        scale = 1000 / min(image.size)
        image = image.resize((int(image.size[0] * scale), int(image.size[1] * scale)))
    payload = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
    words: list[dict] = []
    for i in range(len(payload.get("text", []))):
        text = str(payload["text"][i]).strip()
        try:
            conf = float(payload["conf"][i])
        except (ValueError, TypeError):
            conf = -1.0
        if not text or conf < 0:
            continue
        # Use line key (block, par, line) to preserve Tesseract line breaks.
        line_key = (
            payload.get("block_num", [0] * len(payload["text"]))[i],
            payload.get("par_num", [0] * len(payload["text"]))[i],
            payload.get("line_num", [0] * len(payload["text"]))[i],
        )
        words.append(
            {
                "x": float(payload["left"][i]),
                "y": float(payload["top"][i]),
                "text": text,
                "confidence": conf / 100.0,
                "line_key": line_key,
            }
        )
    lines: list[TextLine] = []
    current_key = None
    current: list[dict] = []
    for word in sorted(words, key=lambda w: (w["line_key"], w["x"])):
        if word["line_key"] != current_key:
            if current:
                lines.append(_make_line(current))
            current = []
            current_key = word["line_key"]
        current.append(word)
    if current:
        lines.append(_make_line(current))
    return [line for line in lines if line.text]


def _make_line(words: list[dict]) -> TextLine:
    confs = [w["confidence"] for w in words if w.get("confidence") is not None]
    return TextLine(
        text=" ".join(w["text"] for w in words),
        confidence=round(sum(confs) / len(confs), 4) if confs else None,
    )


# ---------------------------------------------------------------------------
# Document readers
# ---------------------------------------------------------------------------

def _lines_from_text(text: str) -> list[TextLine]:
    return [TextLine(text=line.strip()) for line in text.splitlines() if line.strip()]


def read_pdf_text(data: bytes) -> tuple[str, int]:
    """Extract embedded text from a PDF using pypdf."""
    reader = PdfReader(io.BytesIO(data))
    pages = len(reader.pages)
    parts: list[str] = []
    for page in reader.pages:
        try:
            parts.append(page.extract_text() or "")
        except Exception:
            parts.append("")
    return "\n".join(parts), pages


def _pdf_images(data: bytes) -> list[bytes]:
    """Return embedded raster images from a scanned PDF (no rasterizer needed)."""
    reader = PdfReader(io.BytesIO(data))
    images: list[bytes] = []
    for page in reader.pages:
        try:
            page_images = list(page.images)
        except Exception:
            continue
        for image in page_images:
            images.append(image.data)
    return images


def read_document(filename: Optional[str], data: bytes) -> DocumentText:
    """Validate and read a document into text lines (PDF text or OCR)."""
    ext, media_type = validate_input(filename, data)

    if ext != ".pdf":
        if not _engine_available(detect_ocr_engine() or ""):
            raise AgentInputError(
                "ocr_unavailable",
                "Image invoices need OCR, but no OCR engine is available.",
            )
        lines, engine, mean_conf = ocr_image_bytes(data)
        if not lines:
            raise AgentInputError("unreadable_document", "OCR returned no text from the image.")
        return DocumentText(
            lines=lines,
            text_method="ocr",
            input_kind="image",
            ocr_engine=engine,
            ocr_confidence=mean_conf,
            pages=1,
            media_type=media_type,
        )

    # PDF: try embedded text first.
    try:
        text, page_count = read_pdf_text(data)
    except Exception as exc:
        raise AgentInputError("unreadable_document", f"The PDF could not be opened: {exc}") from exc

    alnum = sum(ch.isalnum() for ch in text)
    if alnum >= MIN_PDF_TEXT_CHARS:
        lines = _lines_from_text(text)
        return DocumentText(
            lines=lines,
            text_method="pdf_text",
            input_kind="pdf_text",
            pages=page_count,
            media_type=media_type,
        )

    # Scanned PDF: OCR the embedded page images.
    images = _pdf_images(data)
    if not images:
        raise AgentInputError(
            "unreadable_document",
            "The PDF has no readable text and no page images to OCR.",
        )
    all_lines: list[TextLine] = []
    engine_used = None
    mean_conf = None
    for image_bytes in images:
        lines, engine, conf = ocr_image_bytes(image_bytes)
        engine_used = engine
        mean_conf = conf if mean_conf is None else round((mean_conf + conf) / 2, 4)
        all_lines.extend(lines)
    if not all_lines:
        raise AgentInputError("unreadable_document", "OCR returned no text from the scanned PDF.")
    return DocumentText(
        lines=all_lines,
        text_method="ocr",
        input_kind="pdf_scanned",
        ocr_engine=engine_used,
        ocr_confidence=mean_conf,
        pages=page_count,
        media_type=media_type,
    )
