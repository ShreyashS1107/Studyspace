import re
import sys

from app.services.extractors.base import (
    ExtractedSegment,
    ExtractionError,
    ExtractionResult,
)

_PARAGRAPH_SPLIT_RE = re.compile(r"\r?\n\s*\r?\n+")


def extract_txt(content: bytes) -> ExtractionResult:
    """Extract Unicode text paragraphs from a UTF-8 TXT file."""
    if b"\x00" in content:
        raise ExtractionError(
            "BINARY_CONTENT",
            "The text file contains binary null bytes and cannot be extracted as text.",
        )
    try:
        decoded = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ExtractionError(
            "INVALID_ENCODING",
            "The text file is not valid UTF-8.",
        ) from exc

    normalized = decoded.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        raise ExtractionError(
            "EMPTY_DOCUMENT",
            "The text file is empty or contains only whitespace.",
        )

    paragraphs = [p.strip() for p in _PARAGRAPH_SPLIT_RE.split(normalized) if p.strip()]
    segments = [
        ExtractedSegment(
            sequence_number=i,
            locator_type="paragraph",
            locator_index=i + 1,
            locator_label=f"Paragraph {i + 1}",
            text=paragraph,
        )
        for i, paragraph in enumerate(paragraphs)
    ]

    return ExtractionResult(
        status="completed",
        segments=segments,
        extractor_name="stdlib-utf8",
        extractor_version=f"{sys.version_info.major}.{sys.version_info.minor}",
    )
