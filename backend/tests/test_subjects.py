from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database import Base, ensure_fts_table, get_db
from app.main import app


@pytest.fixture()
def test_db_path(tmp_path: Path) -> Path:
    return tmp_path / "test_studyspace.db"


@pytest.fixture()
def client(test_db_path: Path) -> Generator[TestClient, None, None]:
    engine = create_engine(
        f"sqlite:///{test_db_path.as_posix()}",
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
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "studyspace-backend"}


def test_subject_crud_and_persistence(client: TestClient, test_db_path: Path) -> None:
    # Initially empty
    empty = client.get("/api/subjects")
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "total": 0, "offset": 0, "limit": 50}

    # Create
    created = client.post(
        "/api/subjects",
        json={"name": "  Algorithms  ", "description": "  CS 301 core course  "},
    )
    assert created.status_code == 201
    data = created.json()
    assert data["id"]
    assert data["name"] == "Algorithms"
    assert data["description"] == "CS 301 core course"
    assert data["created_at"]
    assert data["updated_at"]
    subject_id = data["id"]

    # Retrieve
    fetched = client.get(f"/api/subjects/{subject_id}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == subject_id

    # Duplicate names are allowed
    dup = client.post("/api/subjects", json={"name": "Algorithms"})
    assert dup.status_code == 201
    assert dup.json()["id"] != subject_id
    assert dup.json()["description"] is None

    # List & pagination
    page = client.get("/api/subjects?offset=0&limit=1")
    assert page.status_code == 200
    assert page.json()["total"] == 2
    assert len(page.json()["items"]) == 1

    # Partial update
    updated = client.patch(
        f"/api/subjects/{subject_id}",
        json={"description": "Updated syllabus notes"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Algorithms"
    assert updated.json()["description"] == "Updated syllabus notes"

    # Full update
    updated2 = client.patch(
        f"/api/subjects/{subject_id}",
        json={"name": "Data Structures & Algorithms", "description": ""},
    )
    assert updated2.status_code == 200
    assert updated2.json()["name"] == "Data Structures & Algorithms"
    assert updated2.json()["description"] is None

    # Verify persistence via a fresh engine/session against the same SQLite file
    fresh_engine = create_engine(
        f"sqlite:///{test_db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    with Session(fresh_engine) as fresh_session:
        from app.models.subject import Subject

        persisted = fresh_session.get(Subject, subject_id)
        assert persisted is not None
        assert persisted.name == "Data Structures & Algorithms"
    fresh_engine.dispose()

    # Delete
    deleted = client.delete(f"/api/subjects/{subject_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/subjects/{subject_id}").status_code == 404


def test_subject_validation_and_missing(client: TestClient) -> None:
    # Missing required name
    assert client.post("/api/subjects", json={}).status_code == 422
    # Blank/whitespace name
    assert client.post("/api/subjects", json={"name": "   "}).status_code == 422
    # Blank/whitespace name on PATCH
    created = client.post("/api/subjects", json={"name": "Physics"})
    sid = created.json()["id"]
    assert client.patch(f"/api/subjects/{sid}", json={"name": "  "}).status_code == 422
    # Missing subject IDs
    assert client.get("/api/subjects/non-existent-id").status_code == 404
    assert client.patch("/api/subjects/non-existent-id", json={"name": "X"}).status_code == 404
    assert client.delete("/api/subjects/non-existent-id").status_code == 404


def test_cors_headers_and_preflight(client: TestClient) -> None:
    allowed = client.options(
        "/api/subjects",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    allow_methods = allowed.headers.get("access-control-allow-methods", "")
    assert "POST" in allow_methods
    assert "PATCH" in allow_methods
    assert "DELETE" in allow_methods

    blocked = client.get(
        "/api/subjects",
        headers={"Origin": "http://evil.example"},
    )
    assert blocked.status_code == 200
    assert blocked.headers.get("access-control-allow-origin") is None
