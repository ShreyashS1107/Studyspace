import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".txt": "text/plain",
}

# Client MIME types considered plausible for each extension.
# `application/octet-stream` is tolerated when the real file signature matches.
_PLAUSIBLE_CLIENT_MIMES: dict[str, set[str]] = {
    ".pdf": {"application/pdf", "application/x-pdf", "application/octet-stream"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
    },
    ".pptx": {
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/zip",
        "application/octet-stream",
    },
    ".txt": {"text/plain", "application/octet-stream"},
}

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class FileValidationError(ValueError):
    """Raised when an uploaded file fails validation rules."""


@dataclass(frozen=True)
class ValidatedFile:
    original_filename: str
    safe_filename: str
    extension: str
    mime_type: str
    size: int


def sanitize_filename(raw_filename: str | None, fallback_ext: str = "") -> str:
    """Strip path segments and unsafe characters while keeping a readable name."""
    if not raw_filename:
        return f"document{fallback_ext}"
    # Normalize Windows and POSIX separators before extracting basename.
    normalized = raw_filename.replace("\\", "/")
    if "\x00" in normalized:
        raise FileValidationError("Filename contains invalid null bytes.")
    base = Path(normalized).name.strip()
    if not base or base in {".", ".."}:
        return f"document{fallback_ext}"

    stem = Path(base).stem
    ext = Path(base).suffix.lower() or fallback_ext
    safe_stem = _SAFE_NAME_RE.sub("_", stem).strip("._-") or "document"
    safe_stem = safe_stem[:120]
    return f"{safe_stem}{ext}"


def extract_display_filename(raw_filename: str | None) -> str:
    """Return a clean basename (no path traversal) for display metadata."""
    if not raw_filename:
        raise FileValidationError("Uploaded file must have a filename.")
    if "\x00" in raw_filename:
        raise FileValidationError("Filename contains invalid null bytes.")
    normalized = raw_filename.replace("\\", "/")
    if ".." in normalized.split("/"):
        raise FileValidationError("Filename must not contain path traversal segments.")
    base = Path(normalized).name.strip()
    if not base or base in {".", ".."}:
        raise FileValidationError("Invalid filename.")
    return base[:255]


def _validate_zip_ooxml(content: bytes, required_entry: str, label: str) -> None:
    if not content.startswith(b"PK\x03\x04"):
        raise FileValidationError(f"File content is not a valid {label} archive.")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile as exc:
        raise FileValidationError(f"File content is not a valid {label} document.") from exc

    if "[Content_Types].xml" not in names or required_entry not in names:
        raise FileValidationError(
            f"File content does not match the {label} container structure."
        )


def validate_uploaded_file(
    *,
    raw_filename: str | None,
    client_content_type: str | None,
    content: bytes,
    max_size_bytes: int,
) -> ValidatedFile:
    """Validate filename, extension, size, client MIME, and real file signature."""
    display_name = extract_display_filename(raw_filename)
    extension = Path(display_name).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS.keys()))
        raise FileValidationError(
            f"Unsupported file type '{extension or '(none)'}'. Allowed types: {allowed}."
        )

    size = len(content)
    if size == 0:
        raise FileValidationError("Uploaded file is empty.")
    if size > max_size_bytes:
        max_mb = round(max_size_bytes / (1024 * 1024), 1)
        raise FileValidationError(
            f"File exceeds the maximum allowed size of {max_mb} MB."
        )

    if client_content_type:
        normalized_mime = client_content_type.split(";", 1)[0].strip().lower()
        if (
            normalized_mime
            and normalized_mime not in _PLAUSIBLE_CLIENT_MIMES[extension]
        ):
            raise FileValidationError(
                f"Content type '{normalized_mime}' does not match '{extension}'."
            )

    if extension == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise FileValidationError("File content is not a valid PDF header.")
    elif extension == ".docx":
        _validate_zip_ooxml(content, "word/document.xml", "DOCX")
    elif extension == ".pptx":
        _validate_zip_ooxml(content, "ppt/presentation.xml", "PPTX")
    elif extension == ".txt":
        if b"\x00" in content:
            raise FileValidationError("Text file contains invalid binary null bytes.")
        try:
            content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise FileValidationError("Text file must be valid UTF-8 text.") from exc

    safe_name = sanitize_filename(display_name, fallback_ext=extension)
    return ValidatedFile(
        original_filename=display_name,
        safe_filename=safe_name,
        extension=extension,
        mime_type=ALLOWED_EXTENSIONS[extension],
        size=size,
    )
