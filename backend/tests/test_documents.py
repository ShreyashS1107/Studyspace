import io
import zipfile
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.config import settings
from app.database import Base, ensure_fts_table, get_db
from app.main import app
from app.models.document import Document
from app.services import document_service
from app.services.storage_service import LocalStorageService, get_storage


def _make_ooxml_bytes(required_entry: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr(required_entry, "<root/>")
    return buf.getvalue()


SAMPLE_PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
SAMPLE_DOCX = _make_ooxml_bytes("word/document.xml")
SAMPLE_PPTX = _make_ooxml_bytes("ppt/presentation.xml")
SAMPLE_TXT = b"Operating Systems unit notes: scheduling algorithms."


@pytest.fixture()
def isolated_env(tmp_path: Path):
    db_path = tmp_path / "test_docs.db"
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

    def override_get_storage() -> LocalStorageService:
        return storage

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_storage] = override_get_storage
    with TestClient(app) as client:
        yield client, storage, db_path, upload_dir, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _create_subject(client: TestClient, name: str = "Operating Systems") -> str:
    resp = client.post("/api/subjects", json={"name": name})
    assert resp.status_code == 201
    return resp.json()["id"]


def test_upload_all_supported_types_and_download(isolated_env) -> None:
    client, storage, db_path, upload_dir, _SessionLocal = isolated_env
    sid = _create_subject(client)

    cases = [
        ("syllabus.pdf", SAMPLE_PDF, "application/pdf", "Syllabus", "Course Syllabus"),
        (
            "notes.docx",
            SAMPLE_DOCX,
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "Notes",
            "Unit 1 Notes",
        ),
        (
            "slides.pptx",
            SAMPLE_PPTX,
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "Textbook / Reference Material",
            "Lecture Slides",
        ),
        ("summary.txt", SAMPLE_TXT, "text/plain", "Other", "Quick Summary"),
    ]

    uploaded_ids: list[str] = []
    for filename, content, mime, category, title in cases:
        resp = client.post(
            f"/api/subjects/{sid}/documents",
            files={"file": (filename, content, mime)},
            data={"title": title, "category": category, "description": f"Desc for {title}"},
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["subject_id"] == sid
        assert body["original_filename"] == filename
        assert body["mime_type"] == mime
        assert body["file_size"] == len(content)
        assert body["category"] == category
        # Must NOT expose internal storage_key or absolute server path
        assert "storage_key" not in body
        assert "file_path" not in body
        uploaded_ids.append(body["id"])

        # Download and verify exact bytes + headers
        dl = client.get(f"/api/subjects/{sid}/documents/{body['id']}/download")
        assert dl.status_code == 200
        assert dl.content == content
        assert dl.headers["content-type"].startswith(mime)
        assert "attachment" in dl.headers["content-disposition"]
        assert dl.headers["x-content-type-options"] == "nosniff"

    # Inline preview for PDF
    pdf_preview = client.get(
        f"/api/subjects/{sid}/documents/{uploaded_ids[0]}/download?inline=true"
    )
    assert pdf_preview.status_code == 200
    assert "inline" in pdf_preview.headers["content-disposition"]

    # List & persistence across fresh DB session
    listed = client.get(f"/api/subjects/{sid}/documents")
    assert listed.status_code == 200
    assert listed.json()["total"] == 4

    fresh_engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    with Session(fresh_engine) as s:
        assert s.get(Document, uploaded_ids[0]) is not None
    fresh_engine.dispose()

    # Delete a document and confirm physical file is removed
    doc_id = uploaded_ids[0]
    del_resp = client.delete(f"/api/subjects/{sid}/documents/{doc_id}")
    assert del_resp.status_code == 204
    assert client.get(f"/api/subjects/{sid}/documents/{doc_id}").status_code == 404
    assert not (upload_dir / sid / doc_id).exists()


def test_associations_filtering_metadata_update_and_duplicates(isolated_env) -> None:
    client, _storage, _db_path, _upload_dir, _SessionLocal = isolated_env
    s1 = _create_subject(client, "OS")
    s2 = _create_subject(client, "DBMS")

    u1 = client.post(f"/api/subjects/{s1}/units", json={"title": "Processes"}).json()
    u2 = client.post(f"/api/subjects/{s2}/units", json={"title": "SQL"}).json()
    t1 = client.post(
        f"/api/subjects/{s1}/units/{u1['id']}/topics",
        json={"title": "CPU Scheduling"},
    ).json()

    # Upload two files with the SAME filename (no overwrite)
    d1 = client.post(
        f"/api/subjects/{s1}/documents",
        files={"file": ("notes.pdf", SAMPLE_PDF, "application/pdf")},
        data={
            "title": "Scheduling Notes",
            "category": "Notes",
            "unit_id": u1["id"],
            "topic_id": t1["id"],
        },
    )
    assert d1.status_code == 201
    doc1 = d1.json()

    d2 = client.post(
        f"/api/subjects/{s1}/documents",
        files={"file": ("notes.pdf", SAMPLE_PDF + b"%extra\n", "application/pdf")},
        data={"title": "Past Paper 2025", "category": "Previous Year Papers"},
    )
    assert d2.status_code == 201
    doc2 = d2.json()
    assert doc1["id"] != doc2["id"]

    # Filtering
    by_cat = client.get(
        f"/api/subjects/{s1}/documents", params={"category": "Previous Year Papers"}
    ).json()
    assert [d["id"] for d in by_cat["items"]] == [doc2["id"]]

    by_unit = client.get(
        f"/api/subjects/{s1}/documents", params={"unit_id": u1["id"]}
    ).json()
    assert [d["id"] for d in by_unit["items"]] == [doc1["id"]]

    by_topic = client.get(
        f"/api/subjects/{s1}/documents", params={"topic_id": t1["id"]}
    ).json()
    assert [d["id"] for d in by_topic["items"]] == [doc1["id"]]

    # Metadata update
    upd = client.patch(
        f"/api/subjects/{s1}/documents/{doc2['id']}",
        json={
            "title": "Midterm Paper 2025",
            "category": "Assignments",
            "unit_id": u1["id"],
            "topic_id": t1["id"],
        },
    )
    assert upd.status_code == 200
    assert upd.json()["title"] == "Midterm Paper 2025"
    assert upd.json()["topic_id"] == t1["id"]

    # Clear unit_id clears topic_id automatically
    cleared = client.patch(
        f"/api/subjects/{s1}/documents/{doc2['id']}",
        json={"unit_id": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["unit_id"] is None
    assert cleared.json()["topic_id"] is None

    # Invalid associations: topic without unit (422)
    bad_topic = client.post(
        f"/api/subjects/{s1}/documents",
        files={"file": ("a.pdf", SAMPLE_PDF, "application/pdf")},
        data={"title": "Bad", "category": "Notes", "topic_id": t1["id"]},
    )
    assert bad_topic.status_code == 422

    # Unit belonging to another subject (404)
    cross_unit = client.post(
        f"/api/subjects/{s1}/documents",
        files={"file": ("b.pdf", SAMPLE_PDF, "application/pdf")},
        data={"title": "Cross", "category": "Notes", "unit_id": u2["id"]},
    )
    assert cross_unit.status_code == 404


def test_validation_rejects_bad_uploads(isolated_env, monkeypatch) -> None:
    client, _storage, _db_path, upload_dir, _SessionLocal = isolated_env
    sid = _create_subject(client)

    # Missing subject
    resp = client.post(
        "/api/subjects/missing/documents",
        files={"file": ("a.pdf", SAMPLE_PDF, "application/pdf")},
        data={"title": "A", "category": "Notes"},
    )
    assert resp.status_code == 404

    # Unsupported extension
    resp = client.post(
        f"/api/subjects/{sid}/documents",
        files={"file": ("script.exe", b"MZ...", "application/octet-stream")},
        data={"title": "Bad", "category": "Other"},
    )
    assert resp.status_code == 422

    # Invalid PDF signature
    resp = client.post(
        f"/api/subjects/{sid}/documents",
        files={"file": ("fake.pdf", b"not a pdf", "application/pdf")},
        data={"title": "Fake PDF", "category": "Notes"},
    )
    assert resp.status_code == 422

    # Invalid DOCX container
    resp = client.post(
        f"/api/subjects/{sid}/documents",
        files={"file": ("fake.docx", b"PK\x03\x04broken", "application/octet-stream")},
        data={"title": "Fake DOCX", "category": "Notes"},
    )
    assert resp.status_code == 422

    # Empty upload
    resp = client.post(
        f"/api/subjects/{sid}/documents",
        files={"file": ("empty.txt", b"", "text/plain")},
        data={"title": "Empty", "category": "Notes"},
    )
    assert resp.status_code == 422

    # Path traversal attempt in filename
    resp = client.post(
        f"/api/subjects/{sid}/documents",
        files={"file": ("../../etc/passwd.txt", SAMPLE_TXT, "text/plain")},
        data={"title": "Traversal", "category": "Other"},
    )
    assert resp.status_code == 422

    # Oversized upload
    monkeypatch.setattr(settings, "max_upload_size_bytes", 10)
    resp = client.post(
        f"/api/subjects/{sid}/documents",
        files={"file": ("big.pdf", SAMPLE_PDF, "application/pdf")},
        data={"title": "Big", "category": "Notes"},
    )
    assert resp.status_code == 422

    # No stray files written
    assert list(upload_dir.rglob("*")) == []


def test_rollback_cleans_up_file_and_cascade_deletes(isolated_env, monkeypatch) -> None:
    client, _storage, _db_path, upload_dir, SessionLocal = isolated_env
    sid = _create_subject(client, "Cascade Test")
    u = client.post(f"/api/subjects/{sid}/units", json={"title": "Unit 1"}).json()
    t = client.post(
        f"/api/subjects/{sid}/units/{u['id']}/topics", json={"title": "Topic 1"}
    ).json()

    # Upload linked to unit + topic
    d = client.post(
        f"/api/subjects/{sid}/documents",
        files={"file": ("u1.pdf", SAMPLE_PDF, "application/pdf")},
        data={
            "title": "Unit Doc",
            "category": "Notes",
            "unit_id": u["id"],
            "topic_id": t["id"],
        },
    ).json()

    # Deleting the unit detaches the document (keeps the file safely under the subject)
    assert client.delete(f"/api/subjects/{sid}/units/{u['id']}").status_code == 204
    refreshed = client.get(f"/api/subjects/{sid}/documents/{d['id']}").json()
    assert refreshed["unit_id"] is None
    assert refreshed["topic_id"] is None

    # Simulate DB commit failure -> physical file must be cleaned up
    with SessionLocal() as db:
        def fail_commit():
            raise RuntimeError("Simulated DB failure")

        monkeypatch.setattr(db, "commit", fail_commit)
        storage = LocalStorageService(upload_dir)
        from app.services.file_validation import validate_uploaded_file

        validated = validate_uploaded_file(
            raw_filename="rollback.pdf",
            client_content_type="application/pdf",
            content=SAMPLE_PDF,
            max_size_bytes=25 * 1024 * 1024,
        )
        with pytest.raises(RuntimeError, match="Simulated DB failure"):
            document_service.create_document(
                db,
                storage,
                subject_id=sid,
                title="Will Fail",
                category="Notes",
                description=None,
                unit_id=None,
                topic_id=None,
                validated_file=validated,
                content=SAMPLE_PDF,
            )

    # Only u1.pdf remains (rollback.pdf was cleaned up)
    remaining_files = [p.name for p in upload_dir.rglob("*") if p.is_file()]
    assert remaining_files == ["u1.pdf"]

    # Deleting the subject cascades metadata and removes the subject upload directory
    assert client.delete(f"/api/subjects/{sid}").status_code == 204
    assert not (upload_dir / sid).exists()
