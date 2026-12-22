from dataclasses import dataclass, field


class ExtractionError(RuntimeError):
    """Structured error raised by format-specific extractors."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ExtractedSegment:
    sequence_number: int
    locator_type: str
    locator_index: int
    locator_label: str
    text: str


@dataclass(frozen=True)
class ExtractionResult:
    status: str  # "completed" or "partial"
    segments: list[ExtractedSegment] = field(default_factory=list)
    extractor_name: str = ""
    extractor_version: str = ""
    page_count: int | None = None
    slide_count: int | None = None
    warning_code: str | None = None
    warning_message: str | None = None

    @property
    def combined_text(self) -> str:
        return "\n\n".join(seg.text for seg in self.segments if seg.text)
