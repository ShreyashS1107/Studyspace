import io

import docx
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.services.extractors.base import (
    ExtractedSegment,
    ExtractionError,
    ExtractionResult,
)


def _table_to_text(table: Table) -> str:
    rows: list[str] = []
    for row in table.rows:
        cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def extract_docx(content: bytes) -> ExtractionResult:
    """Extract paragraphs, headings, and tables in document order from DOCX."""
    try:
        document = docx.Document(io.BytesIO(content))
    except Exception as exc:
        raise ExtractionError(
            "CORRUPTED_DOCX",
            "The DOCX file could not be read or appears corrupted.",
        ) from exc

    segments: list[ExtractedSegment] = []
    paragraph_index = 0
    table_index = 0

    for block in document.iter_inner_content():
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if not text:
                continue
            paragraph_index += 1
            style_name = (block.style.name if block.style else "") or ""
            is_heading = style_name.lower().startswith("heading")
            locator_type = "heading" if is_heading else "paragraph"
            locator_label = (
                f"{style_name} · Paragraph {paragraph_index}"
                if is_heading
                else f"Paragraph {paragraph_index}"
            )
            segments.append(
                ExtractedSegment(
                    sequence_number=len(segments),
                    locator_type=locator_type,
                    locator_index=paragraph_index,
                    locator_label=locator_label,
                    text=text,
                )
            )
        elif isinstance(block, Table):
            table_text = _table_to_text(block)
            if not table_text:
                continue
            table_index += 1
            segments.append(
                ExtractedSegment(
                    sequence_number=len(segments),
                    locator_type="table",
                    locator_index=table_index,
                    locator_label=f"Table {table_index}",
                    text=table_text,
                )
            )

    if not segments:
        raise ExtractionError(
            "NO_EXTRACTABLE_TEXT",
            "No extractable text was found in this DOCX document.",
        )

    return ExtractionResult(
        status="completed",
        segments=segments,
        extractor_name="python-docx",
        extractor_version=getattr(docx, "__version__", "unknown"),
    )
