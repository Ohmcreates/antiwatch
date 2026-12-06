"""PDF text extraction using PyMuPDF with pytesseract OCR fallback."""

import io
from pathlib import Path
from typing import Any, Optional

import fitz  # PyMuPDF
import pytesseract
from PIL import Image

from project_watch.config.logging import get_logger
from project_watch.config.settings import get_settings

logger = get_logger(__name__)

MIN_CHARS_BEFORE_OCR = 50


def extract_pdf_text(
    pdf_path: Path,
    bid_id: str,
    output_dir: Optional[Path] = None,
    min_chars: int = MIN_CHARS_BEFORE_OCR,
) -> tuple[Path, dict[str, Any]]:
    """Extract text from a PDF using PyMuPDF, falling back to pytesseract if page < 50 chars.

    Saves extracted text to `data/processed/text/{bid_id}.txt` with page markers.

    Args:
        pdf_path: Path to the input PDF file.
        bid_id: Bid identifier used for the output filename.
        output_dir: Optional directory override (defaults to `data/processed/text`).
        min_chars: Minimum character count per page before triggering OCR fallback.

    Returns:
        Tuple of (output_text_path, pdf_metadata_dict).
    """
    settings = get_settings()
    target_dir = output_dir or (settings.processed_data_dir / "text")
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / f"{bid_id}.txt"

    doc = fitz.open(str(pdf_path))
    metadata = dict(doc.metadata or {})
    chunks: list[str] = []

    for page_idx, page in enumerate(doc, start=1):
        text = page.get_text("text").strip()
        if len(text) < min_chars:
            logger.info(
                "Page %d of %s has %d chars (< %d); running pytesseract OCR fallback.",
                page_idx,
                pdf_path.name,
                len(text),
                min_chars,
            )
            try:
                pix = page.get_pixmap(dpi=200)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                ocr_text = pytesseract.image_to_string(img).strip()
                if ocr_text:
                    text = ocr_text
            except Exception as exc:
                logger.warning("OCR fallback failed on %s page %d: %s", pdf_path.name, page_idx, exc)

        chunks.append(f"--- PAGE {page_idx} ---\n{text}")

    doc.close()
    out_path.write_text("\n\n".join(chunks), encoding="utf-8")
    return out_path, metadata
