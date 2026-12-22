import io

import pypdf
from pypdf.errors import PdfReadError

from app.services.extractors.base import (
    ExtractedSegment,
    ExtractionError,
    ExtractionResult,
)


def extract_pdf(content: bytes) -> ExtractionResult:
    """Extract text page by page from a PDF using pypdf."""
    try:
        reader = pypdf.PdfReader(io.BytesIO(content))
    except PdfReadError as exc:
        raise ExtractionError(
            "CORRUPTED_PDF",
            "The PDF file could not be read or appears corrupted.",
        ) from exc
    except Exception as exc:
        raise ExtractionError(
            "PDF_READ_ERROR",
            "Unexpected error while opening the PDF file.",
        ) from exc

    if reader.is_encrypted:
        raise ExtractionError(
            "ENCRYPTED_PDF",
            "This PDF is password-protected and cannot be extracted without unlocking.",
        )

    page_count = len(reader.pages)
    if page_count == 0:
        raise ExtractionError(
            "EMPTY_DOCUMENT",
            "The PDF contains no pages.",
        )

    segments: list[ExtractedSegment] = []
    skipped_pages: list[int] = []
    empty_pages: int = 0

    for idx, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception:
            skipped_pages.append(idx)
            continue

        if not text:
            empty_pages += 1
            continue

        segments.append(
            ExtractedSegment(
                sequence_number=len(segments),
                locator_type="page",
                locator_index=idx,
                locator_label=f"Page {idx}",
                text=text,
            )
        )

    if not segments:
        if skipped_pages:
            raise ExtractionError(
                "PDF_EXTRACTION_FAILED",
                "Text could not be extracted from any page in this PDF.",
            )
        raise ExtractionError(
            "NO_EXTRACTABLE_TEXT",
            "No extractable text was found. This PDF may be scanned or image-only (OCR is not supported yet).",
        )

    status = "partial" if skipped_pages else "completed"
    warning_code = "SKIPPED_PAGES" if skipped_pages else None
    warning_message = (
        f"Skipped {len(skipped_pages)} unreadable page(s): {skipped_pages[:10]}"
        if skipped_pages
        else None
    )

    return ExtractionResult(
        status=status,
        segments=segments,
        extractor_name="pypdf",
        extractor_version=getattr(pypdf, "__version__", "unknown"),
        page_count=page_count,
        warning_code=warning_code,
        warning_message=warning_message,
    )
