import io
from collections.abc import Generator
from pathlib import Path

import docx
import pptx
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database import Base, ensure_fts_table, get_db
from app.main import app
from app.models.extraction import DocumentExtraction, DocumentTextSegment
from app.services import document_extraction_service
from app.services.extractors import (
    ExtractionError,
    extract_docx,
    extract_pdf,
    extract_pptx,
    extract_txt,
)
from app.services.storage_service import LocalStorageService, get_storage


def _build_simple_pdf(pages: list[str]) -> bytes:
    """Create a valid multi-page PDF with real extractable text (pure Python)."""
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    # Reserve 1=Catalog, 2=Pages
    add_obj(b"")
    add_obj(b"")
    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    page_ids: list[int] = []
    for text in pages:
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
        content_id = add_obj(
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>".encode("ascii")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n".encode("ascii"))
        out.extend(obj)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(out)


def _build_blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _build_docx_bytes() -> bytes:
    document = docx.Document()
    document.add_heading("Operating Systems — Unit 1", level=1)
    document.add_paragraph("Processes are programs in execution. Unicode: café, Ω.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Algorithm"
    table.cell(0, 1).text = "Preemptive"
    table.cell(1, 0).text = "Round Robin"
    table.cell(1, 1).text = "Yes"
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def _build_pptx_bytes() -> bytes:
    prs = pptx.Presentation()
    layout = prs.slide_layouts[1]

    s1 = prs.slides.add_slide(layout)
    s1.shapes.title.text = "Introduction"
    s1.placeholders[1].text = "Welcome to Operating Systems"

    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "CPU Scheduling"
    tbl = s2.shapes.add_table(2, 2, 100000, 1500000, 4000000, 1000000).table
    tbl.cell(0, 0).text = "Metric"
    tbl.cell(0, 1).text = "Goal"
    tbl.cell(1, 0).text = "Latency"
    tbl.cell(1, 1).text = "Minimize"

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


@pytest.fixture()
def env(tmp_path: Path):
    db_path = tmp_path / "test_extract.db"
    upload_dir = tmp_path / "uploads"
    storage = LocalStorageService(upload_dir)

    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    ensure_fts_table(engine)
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_storage] = lambda: storage
    with TestClient(app) as client:
        yield client, storage, upload_dir, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _create_subject(client: TestClient, name: str = "Operating Systems") -> str:
    return client.post("/api/subjects", json={"name": name}).json()["id"]


# --- Direct unit tests for extractors ---


def test_pdf_extractor_multipage_empty_and_corrupt() -> None:
    pdf = _build_simple_pdf(
        ["Page one: Introduction", "Page two: Unit 1 Syllabus", "Page three: Deadlocks"]
    )
    res = extract_pdf(pdf)
    assert res.status == "completed"
    assert res.page_count == 3
    assert [s.locator_label for s in res.segments] == ["Page 1", "Page 2", "Page 3"]
    assert "Unit 1 Syllabus" in res.segments[1].text

    with pytest.raises(ExtractionError) as exc_empty:
        extract_pdf(_build_blank_pdf())
    assert exc_empty.value.code == "NO_EXTRACTABLE_TEXT"

    with pytest.raises(ExtractionError) as exc_corrupt:
        extract_pdf(b"%PDF-1.4\nnot valid pdf body")
    assert exc_corrupt.value.code in {"CORRUPTED_PDF", "PDF_READ_ERROR"}


def test_docx_extractor_headings_paragraphs_tables_unicode() -> None:
    res = extract_docx(_build_docx_bytes())
    assert res.status == "completed"
    assert len(res.segments) == 3
    assert res.segments[0].locator_type == "heading"
    assert "Operating Systems" in res.segments[0].text
    assert res.segments[1].locator_type == "paragraph"
    assert "café, Ω" in res.segments[1].text
    assert res.segments[2].locator_type == "table"
    assert "Round Robin | Yes" in res.segments[2].text


def test_pptx_extractor_slides_shapes_and_tables() -> None:
    res = extract_pptx(_build_pptx_bytes())
    assert res.status == "completed"
    assert res.slide_count == 2
    assert [s.locator_label for s in res.segments] == ["Slide 1", "Slide 2"]
    assert "Welcome to Operating Systems" in res.segments[0].text
    assert "Latency | Minimize" in res.segments[1].text


def test_txt_extractor_unicode_empty_and_bad_encoding() -> None:
    res = extract_txt("First paragraph: नमस्ते\nline 2\n\nSecond paragraph: café".encode("utf-8"))
    assert res.status == "completed"
    assert len(res.segments) == 2
    assert res.segments[0].locator_label == "Paragraph 1"
    assert "नमस्ते\nline 2" in res.segments[0].text
    assert "café" in res.segments[1].text

    with pytest.raises(ExtractionError) as exc_empty:
        extract_txt(b"   \n\n  ")
    assert exc_empty.value.code == "EMPTY_DOCUMENT"

    with pytest.raises(ExtractionError) as exc_enc:
        extract_txt(b"\xff\xfe\xfd")
    assert exc_enc.value.code == "INVALID_ENCODING"


# --- Integration tests: upload hook, API endpoints, re-extraction, cascade ---


def test_upload_triggers_extraction_and_endpoints(env) -> None:
    client, _storage, _upload_dir, SessionLocal = env
    sid = _create_subject(client)

    # Upload multi-page PDF
    pdf_bytes = _build_simple_pdf(["Intro to OS", "Process Management"])
    up = client.post(
        f"/api/subjects/{sid}/documents",
        files={"file": ("os.pdf", pdf_bytes, "application/pdf")},
        data={"title": "OS Notes", "category": "Notes"},
    )
    assert up.status_code == 201
    doc = up.json()
    assert doc["extraction_status"] == "completed"
    did = doc["id"]

    # List endpoint omits large extracted text
    listed = client.get(f"/api/subjects/{sid}/documents").json()["items"][0]
    assert "extracted_text" not in listed
    assert listed["extraction_status"] == "completed"

    # Status endpoint
    st = client.get(f"/api/subjects/{sid}/documents/{did}/extraction").json()
    assert st["status"] == "completed"
    assert st["page_count"] == 2
    assert st["segment_count"] == 2
    assert st["extractor_name"] == "pypdf"

    # Content endpoint
    content = client.get(f"/api/subjects/{sid}/documents/{did}/extraction/content").json()
    assert "Intro to OS" in content["extracted_text"]
    assert "Process Management" in content["extracted_text"]

    # Segments endpoint with pagination
    segs = client.get(
        f"/api/subjects/{sid}/documents/{did}/extraction/segments?offset=0&limit=1"
    ).json()
    assert segs["total"] == 2
    assert len(segs["items"]) == 1
    assert segs["items"][0]["locator_label"] == "Page 1"

    # Original file download still intact
    dl = client.get(f"/api/subjects/{sid}/documents/{did}/download")
    assert dl.status_code == 200
    assert dl.content == pdf_bytes

    # Re-extraction replaces segments cleanly (still 2, not 4)
    re_ext = client.post(f"/api/subjects/{sid}/documents/{did}/extract")
    assert re_ext.status_code == 200
    assert re_ext.json()["segment_count"] == 2

    # Failed retry does NOT corrupt previous successful extraction
    with SessionLocal() as db:
        from app.models.document import Document

        db_doc = db.get(Document, did)
        bad_storage = LocalStorageService(_upload_dir / "empty_storage")
        ext, ok = document_extraction_service.extract_document(db, bad_storage, db_doc)
        assert ok is False
        assert ext.status == "completed"
        assert ext.segment_count == 2

    # Delete document cascades to extraction and segments
    assert client.delete(f"/api/subjects/{sid}/documents/{did}").status_code == 204
    with SessionLocal() as db:
        assert list(db.scalars(select(DocumentExtraction)).all()) == []
        assert list(db.scalars(select(DocumentTextSegment)).all()) == []


def test_failed_extraction_preserves_original_document(env) -> None:
    client, storage, _upload_dir, _SessionLocal = env
    sid = _create_subject(client)

    blank_pdf = _build_blank_pdf()
    up = client.post(
        f"/api/subjects/{sid}/documents",
        files={"file": ("scan.pdf", blank_pdf, "application/pdf")},
        data={"title": "Scanned PDF", "category": "Notes"},
    )
    # Upload succeeds even though extraction fails!
    assert up.status_code == 201
    doc = up.json()
    assert doc["extraction_status"] == "failed"

    st = client.get(f"/api/subjects/{sid}/documents/{doc['id']}/extraction").json()
    assert st["status"] == "failed"
    assert st["error_code"] == "NO_EXTRACTABLE_TEXT"

    # Original file is still downloadable
    dl = client.get(f"/api/subjects/{sid}/documents/{doc['id']}/download")
    assert dl.status_code == 200
    assert dl.content == blank_pdf
