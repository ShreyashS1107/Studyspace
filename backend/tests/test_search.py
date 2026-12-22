from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database import Base, ensure_fts_table, get_db
from app.main import app
from app.models.chunk import DocumentChunk
from app.services.document_chunking_service import split_text_into_chunks
from app.services.storage_service import LocalStorageService, get_storage


@pytest.fixture()
def env(tmp_path: Path):
    db_path = tmp_path / "test_search.db"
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
        yield client, storage, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _create_subject(client: TestClient, name: str) -> str:
    return client.post("/api/subjects", json={"name": name}).json()["id"]


def test_split_text_into_chunks_unit() -> None:
    # Short text stays one chunk
    assert split_text_into_chunks("Short text.", chunk_size=800, chunk_overlap=120) == [
        "Short text."
    ]
    # Empty text produces no chunks
    assert split_text_into_chunks("   \n\n  ") == []

    # Large text produces multiple overlapping chunks
    long_text = " ".join(f"Sentence number {i} discusses CPU scheduling." for i in range(60))
    chunks = split_text_into_chunks(long_text, chunk_size=400, chunk_overlap=80)
    assert len(chunks) >= 3
    for c in chunks:
        assert len(c) <= 420
    # Overlap: tail words of chunk 0 appear in head of chunk 1
    assert any(word in chunks[1][:120] for word in chunks[0][-80:].split() if len(word) > 4)

    # Unicode preserved
    uni = "नमस्ते café Ω scheduling " * 40
    uni_chunks = split_text_into_chunks(uni, chunk_size=200, chunk_overlap=40)
    assert all(("café" in c or "Ω" in c or "नमस्ते" in c) for c in uni_chunks)


def test_chunk_generation_search_filters_ranking_and_isolation(env) -> None:
    client, _storage, SessionLocal = env

    os_id = _create_subject(client, "Operating Systems")
    db_id = _create_subject(client, "Database Systems")

    u1 = client.post(f"/api/subjects/{os_id}/units", json={"title": "Processes"}).json()
    t1 = client.post(
        f"/api/subjects/{os_id}/units/{u1['id']}/topics",
        json={"title": "CPU Scheduling"},
    ).json()

    # Upload 2 docs into OS and 1 doc into DB
    d1 = client.post(
        f"/api/subjects/{os_id}/documents",
        files={
            "file": (
                "scheduling.txt",
                (
                    "CPU scheduling determines which process gets the processor. "
                    "Round Robin scheduling uses a time quantum for fair preemption.\n\n"
                    "Virtual memory allows paging and swapping."
                ).encode("utf-8"),
                "text/plain",
            )
        },
        data={
            "title": "Scheduling Notes",
            "category": "Notes",
            "unit_id": u1["id"],
            "topic_id": t1["id"],
        },
    ).json()

    d2 = client.post(
        f"/api/subjects/{os_id}/documents",
        files={
            "file": (
                "pyq.txt",
                b"Question 1: Explain CPU scheduling objectives and deadlocks.",
                "text/plain",
            )
        },
        data={"title": "OS PYQ 2025", "category": "Previous Year Papers"},
    ).json()

    client.post(
        f"/api/subjects/{db_id}/documents",
        files={
            "file": (
                "sql.txt",
                b"CPU scheduling is mentioned here only inside Database Systems.",
                "text/plain",
            )
        },
        data={"title": "DBMS Notes", "category": "Notes"},
    )

    # Search status shows both OS docs indexed automatically
    status_data = client.get(f"/api/subjects/{os_id}/search/status").json()
    assert status_data["fts5_available"] is True
    assert status_data["total_eligible_documents"] == 2
    assert status_data["indexed_documents"] == 2
    assert status_data["documents_needing_indexing"] == 0
    assert status_data["total_chunks_indexed"] >= 3

    # Manual re-chunk replaces chunks without duplicates
    chunk_count_before = client.get(
        f"/api/subjects/{os_id}/documents/{d1['id']}/chunks"
    ).json()["total"]
    regen = client.post(
        f"/api/subjects/{os_id}/documents/{d1['id']}/chunks/generate"
    ).json()
    assert regen["status"] == "completed"
    assert regen["chunks_generated"] == chunk_count_before
    chunk_count_after = client.get(
        f"/api/subjects/{os_id}/documents/{d1['id']}/chunks"
    ).json()["total"]
    assert chunk_count_after == chunk_count_before

    # Exact keyword search (case-insensitive) + subject isolation
    res = client.get(f"/api/subjects/{os_id}/search", params={"q": "cpu scheduling"})
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 2
    assert all(item["document_id"] in {d1["id"], d2["id"]} for item in body["items"])
    assert body["items"][0]["locator_label"]
    assert body["items"][0]["snippet"]

    # Phrase search
    phrase = client.get(
        f"/api/subjects/{os_id}/search", params={"q": '"time quantum"'}
    ).json()
    assert phrase["total"] == 1
    assert phrase["items"][0]["document_id"] == d1["id"]

    # Category filter
    cat = client.get(
        f"/api/subjects/{os_id}/search",
        params={"q": "scheduling", "category": "Previous Year Papers"},
    ).json()
    assert [i["document_id"] for i in cat["items"]] == [d2["id"]]

    # Unit & topic filter
    ut = client.get(
        f"/api/subjects/{os_id}/search",
        params={"q": "scheduling", "unit_id": u1["id"], "topic_id": t1["id"]},
    ).json()
    assert [i["document_id"] for i in ut["items"]] == [d1["id"]]

    # Document filter
    df = client.get(
        f"/api/subjects/{os_id}/search",
        params={"q": "scheduling", "document_id": d2["id"]},
    ).json()
    assert [i["document_id"] for i in df["items"]] == [d2["id"]]

    # Pagination
    pg = client.get(
        f"/api/subjects/{os_id}/search",
        params={"q": "scheduling", "limit": 1, "offset": 0},
    ).json()
    assert pg["total"] == 2
    assert len(pg["items"]) == 1

    # No-result query
    none_res = client.get(
        f"/api/subjects/{os_id}/search", params={"q": "quantumcomputingxyz"}
    ).json()
    assert none_res["total"] == 0
    assert none_res["items"] == []

    # Empty & punctuation-only / malformed queries return 422 cleanly
    assert client.get(f"/api/subjects/{os_id}/search", params={"q": "   "}).status_code == 422
    assert client.get(f"/api/subjects/{os_id}/search", params={"q": "***(())"}).status_code == 422
    assert (
        client.get(
            f"/api/subjects/{os_id}/search",
            params={"q": "scheduling", "topic_id": t1["id"]},
        ).status_code
        == 422
    )

    # Delete d2 -> removed from chunks & FTS5 index
    assert client.delete(f"/api/subjects/{os_id}/documents/{d2['id']}").status_code == 204
    after_del = client.get(
        f"/api/subjects/{os_id}/search", params={"q": "deadlocks"}
    ).json()
    assert after_del["total"] == 0

    # Delete OS subject -> removes all OS chunks & FTS rows, leaves DB subject untouched
    assert client.delete(f"/api/subjects/{os_id}").status_code == 204
    with SessionLocal() as db:
        os_chunks = list(
            db.scalars(
                select(DocumentChunk).where(DocumentChunk.subject_id == os_id)
            ).all()
        )
        assert os_chunks == []
        fts_os = db.execute(
            text("SELECT COUNT(*) FROM document_chunks_fts WHERE subject_id = :sid"),
            {"sid": os_id},
        ).scalar()
        assert fts_os == 0
        fts_db = db.execute(
            text("SELECT COUNT(*) FROM document_chunks_fts WHERE subject_id = :sid"),
            {"sid": db_id},
        ).scalar()
        assert fts_db == 1
