import io

import pptx

from app.services.extractors.base import (
    ExtractedSegment,
    ExtractionError,
    ExtractionResult,
)


def _extract_slide_text(slide) -> list[str]:
    parts: list[str] = []
    for shape in slide.shapes:
        if getattr(shape, "has_text_frame", False):
            text = shape.text_frame.text.strip()
            if text:
                parts.append(text)
        if getattr(shape, "has_table", False):
            rows: list[str] = []
            for row in shape.table.rows:
                cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                if any(cells):
                    rows.append(" | ".join(cells))
            if rows:
                parts.append("\n".join(rows))
    return parts


def extract_pptx(content: bytes) -> ExtractionResult:
    """Extract slide text, shapes, and tables slide by slide from PPTX."""
    try:
        presentation = pptx.Presentation(io.BytesIO(content))
    except Exception as exc:
        raise ExtractionError(
            "CORRUPTED_PPTX",
            "The PPTX file could not be read or appears corrupted.",
        ) from exc

    slide_count = len(presentation.slides)
    if slide_count == 0:
        raise ExtractionError(
            "EMPTY_DOCUMENT",
            "The PPTX presentation contains no slides.",
        )

    segments: list[ExtractedSegment] = []
    skipped_slides: list[int] = []

    for idx, slide in enumerate(presentation.slides, start=1):
        try:
            parts = _extract_slide_text(slide)
        except Exception:
            skipped_slides.append(idx)
            continue

        combined = "\n".join(parts).strip()
        if not combined:
            continue

        segments.append(
            ExtractedSegment(
                sequence_number=len(segments),
                locator_type="slide",
                locator_index=idx,
                locator_label=f"Slide {idx}",
                text=combined,
            )
        )

    if not segments:
        raise ExtractionError(
            "NO_EXTRACTABLE_TEXT",
            "No extractable text was found in this PPTX presentation.",
        )

    status = "partial" if skipped_slides else "completed"
    warning_code = "SKIPPED_SLIDES" if skipped_slides else None
    warning_message = (
        f"Skipped {len(skipped_slides)} unreadable slide(s): {skipped_slides[:10]}"
        if skipped_slides
        else None
    )

    return ExtractionResult(
        status=status,
        segments=segments,
        extractor_name="python-pptx",
        extractor_version=getattr(pptx, "__version__", "unknown"),
        slide_count=slide_count,
        warning_code=warning_code,
        warning_message=warning_message,
    )
