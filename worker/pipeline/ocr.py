"""
Document text extraction.
Supports: PDF (pdf2image + pytesseract), DOCX (python-docx), JPG/JPEG (pytesseract).
"""
import io
import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

OCR_CONFIDENCE_THRESHOLD = 0.85


@dataclass
class PageText:
    page_number: int
    text: str
    ocr_confidence: float
    low_confidence: bool = False


@dataclass
class ParsedDocument:
    full_text: str
    pages: list[PageText] = field(default_factory=list)
    ocr_confidence: float = 1.0
    has_low_confidence_pages: bool = False
    source_type: str = "unknown"


def extract_text(content: bytes, filename: str) -> ParsedDocument:
    """
    Dispatch to appropriate extractor based on filename extension.
    Returns ParsedDocument with full text and per-page data.
    """
    fname_lower = filename.lower()
    if fname_lower.endswith(".pdf"):
        return _extract_pdf(content)
    elif fname_lower.endswith(".docx"):
        return _extract_docx(content)
    elif fname_lower.endswith((".jpg", ".jpeg")):
        return _extract_image(content)
    else:
        raise ValueError(f"Unsupported file type for: {filename}")


def _extract_pdf(content: bytes) -> ParsedDocument:
    """PDF: convert pages to images, OCR each page."""
    try:
        from pdf2image import convert_from_bytes  # type: ignore
        import pytesseract  # type: ignore
        from pytesseract import Output  # type: ignore
        import PIL.Image  # type: ignore
    except ImportError as e:
        logger.warning("pdf2image/pytesseract not available: %s", e)
        return ParsedDocument(full_text="[PDF OCR not available]", source_type="pdf")

    try:
        images = convert_from_bytes(content, dpi=300)
    except Exception as exc:
        raise RuntimeError(f"PDF page conversion failed: {exc}") from exc

    pages = []
    all_text_parts = []

    for i, img in enumerate(images, start=1):
        data = pytesseract.image_to_data(img, output_type=Output.DICT)
        confidences = [
            c for c in data["conf"] if isinstance(c, (int, float)) and c >= 0
        ]
        avg_conf = (sum(confidences) / len(confidences) / 100.0) if confidences else 0.0
        text = pytesseract.image_to_string(img)
        page = PageText(
            page_number=i,
            text=text,
            ocr_confidence=avg_conf,
            low_confidence=avg_conf < OCR_CONFIDENCE_THRESHOLD,
        )
        pages.append(page)
        all_text_parts.append(text)

    full_text = "\n\n".join(all_text_parts)
    overall_conf = sum(p.ocr_confidence for p in pages) / max(len(pages), 1)
    has_low = any(p.low_confidence for p in pages)

    return ParsedDocument(
        full_text=full_text,
        pages=pages,
        ocr_confidence=overall_conf,
        has_low_confidence_pages=has_low,
        source_type="pdf",
    )


def _extract_docx(content: bytes) -> ParsedDocument:
    """DOCX: extract paragraphs using python-docx."""
    try:
        from docx import Document  # type: ignore
    except ImportError as e:
        logger.warning("python-docx not available: %s", e)
        return ParsedDocument(full_text="[DOCX extraction not available]", source_type="docx")

    doc = Document(io.BytesIO(content))
    paragraphs = [para.text for para in doc.paragraphs]
    full_text = "\n".join(paragraphs)

    # Treat as single page for docx
    page = PageText(page_number=1, text=full_text, ocr_confidence=1.0, low_confidence=False)
    return ParsedDocument(
        full_text=full_text,
        pages=[page],
        ocr_confidence=1.0,
        has_low_confidence_pages=False,
        source_type="docx",
    )


def _extract_image(content: bytes) -> ParsedDocument:
    """JPG: OCR using pytesseract."""
    try:
        import pytesseract  # type: ignore
        from pytesseract import Output  # type: ignore
        import PIL.Image  # type: ignore
    except ImportError as e:
        logger.warning("pytesseract not available: %s", e)
        return ParsedDocument(full_text="[Image OCR not available]", source_type="image")

    img = PIL.Image.open(io.BytesIO(content))
    data = pytesseract.image_to_data(img, output_type=Output.DICT)
    confidences = [
        c for c in data["conf"] if isinstance(c, (int, float)) and c >= 0
    ]
    avg_conf = (sum(confidences) / len(confidences) / 100.0) if confidences else 0.0
    text = pytesseract.image_to_string(img)

    low = avg_conf < OCR_CONFIDENCE_THRESHOLD
    page = PageText(page_number=1, text=text, ocr_confidence=avg_conf, low_confidence=low)
    return ParsedDocument(
        full_text=text,
        pages=[page],
        ocr_confidence=avg_conf,
        has_low_confidence_pages=low,
        source_type="image",
    )
