from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database import Base, ensure_fts_table, get_db
from app.main import app
from app.models.topic import Topic
from app.models.unit import Unit


@pytest.fixture()
def test_db_path(tmp_path: Path) -> Path:
    return tmp_path / "test_syllabus.db"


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


def _create_subject(client: TestClient, name: str) -> str:
    resp = client.post("/api/subjects", json={"name": name})
    assert resp.status_code == 201
    return resp.json()["id"]


def test_units_and_topics_crud_ordering_and_persistence(
    client: TestClient, test_db_path: Path
) -> None:
    subject_id = _create_subject(client, "Operating Systems")

    # Initially empty units
    assert client.get(f"/api/subjects/{subject_id}/units").json() == []

    # Create two units (auto position 0, 1)
    u1_resp = client.post(
        f"/api/subjects/{subject_id}/units",
        json={"title": "  Processes & Threads  ", "description": "  Unit 1  "},
    )
    assert u1_resp.status_code == 201
    u1 = u1_resp.json()
    assert u1["title"] == "Processes & Threads"
    assert u1["description"] == "Unit 1"
    assert u1["position"] == 0
    assert u1["subject_id"] == subject_id

    u2_resp = client.post(
        f"/api/subjects/{subject_id}/units",
        json={"title": "Memory Management"},
    )
    assert u2_resp.status_code == 201
    u2 = u2_resp.json()
    assert u2["position"] == 1

    # Reorder unit 2 before unit 1
    patch_u2 = client.patch(
        f"/api/subjects/{subject_id}/units/{u2['id']}",
        json={"title": "Virtual Memory", "position": 0},
    )
    assert patch_u2.status_code == 200
    assert patch_u2.json()["title"] == "Virtual Memory"
    assert patch_u2.json()["position"] == 0

    patch_u1 = client.patch(
        f"/api/subjects/{subject_id}/units/{u1['id']}",
        json={"position": 1},
    )
    assert patch_u1.status_code == 200

    listed_units = client.get(f"/api/subjects/{subject_id}/units").json()
    assert [u["id"] for u in listed_units] == [u2["id"], u1["id"]]

    # Retrieve single unit
    fetched_u1 = client.get(f"/api/subjects/{subject_id}/units/{u1['id']}")
    assert fetched_u1.status_code == 200
    assert fetched_u1.json()["title"] == "Processes & Threads"

    # Topics under unit 1
    assert client.get(
        f"/api/subjects/{subject_id}/units/{u1['id']}/topics"
    ).json() == []

    t1 = client.post(
        f"/api/subjects/{subject_id}/units/{u1['id']}/topics",
        json={"title": "CPU Scheduling", "description": "Round robin & SJF"},
    ).json()
    t2 = client.post(
        f"/api/subjects/{subject_id}/units/{u1['id']}/topics",
        json={"title": "Deadlocks"},
    ).json()
    assert t1["position"] == 0
    assert t2["position"] == 1

    # Update topic title & position
    t2_updated = client.patch(
        f"/api/subjects/{subject_id}/units/{u1['id']}/topics/{t2['id']}",
        json={"title": "Deadlock Avoidance", "position": 0},
    )
    assert t2_updated.status_code == 200
    assert t2_updated.json()["title"] == "Deadlock Avoidance"

    client.patch(
        f"/api/subjects/{subject_id}/units/{u1['id']}/topics/{t1['id']}",
        json={"position": 1},
    )
    topics = client.get(
        f"/api/subjects/{subject_id}/units/{u1['id']}/topics"
    ).json()
    assert [t["id"] for t in topics] == [t2["id"], t1["id"]]

    # Retrieve single topic
    fetched_t1 = client.get(
        f"/api/subjects/{subject_id}/units/{u1['id']}/topics/{t1['id']}"
    )
    assert fetched_t1.status_code == 200
    assert fetched_t1.json()["title"] == "CPU Scheduling"

    # Persistence via a fresh engine/session
    fresh_engine = create_engine(
        f"sqlite:///{test_db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    with Session(fresh_engine) as fresh_session:
        assert fresh_session.get(Unit, u1["id"]) is not None
        assert fresh_session.get(Topic, t2["id"]) is not None
    fresh_engine.dispose()

    # Delete a topic
    del_t = client.delete(
        f"/api/subjects/{subject_id}/units/{u1['id']}/topics/{t2['id']}"
    )
    assert del_t.status_code == 204
    assert (
        client.get(
            f"/api/subjects/{subject_id}/units/{u1['id']}/topics/{t2['id']}"
        ).status_code
        == 404
    )

    # Delete a unit (should cascade delete its remaining topic t1)
    del_u = client.delete(f"/api/subjects/{subject_id}/units/{u1['id']}")
    assert del_u.status_code == 204

    check_engine = create_engine(
        f"sqlite:///{test_db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    with Session(check_engine) as s:
        assert s.get(Unit, u1["id"]) is None
        assert s.get(Topic, t1["id"]) is None
        assert s.get(Unit, u2["id"]) is not None
    check_engine.dispose()


def test_relationship_isolation_and_cascade_subject_delete(
    client: TestClient, test_db_path: Path
) -> None:
    s1 = _create_subject(client, "Databases")
    s2 = _create_subject(client, "Networks")

    u1 = client.post(
        f"/api/subjects/{s1}/units", json={"title": "Normalization"}
    ).json()
    u2 = client.post(
        f"/api/subjects/{s2}/units", json={"title": "TCP/IP"}
    ).json()
    t1 = client.post(
        f"/api/subjects/{s1}/units/{u1['id']}/topics", json={"title": "3NF"}
    ).json()

    # Cross-subject unit access must fail with 404
    assert client.get(f"/api/subjects/{s2}/units/{u1['id']}").status_code == 404
    assert (
        client.patch(
            f"/api/subjects/{s2}/units/{u1['id']}", json={"title": "Hacked"}
        ).status_code
        == 404
    )
    assert client.delete(f"/api/subjects/{s2}/units/{u1['id']}").status_code == 404

    # Cross-unit topic access must fail with 404
    assert (
        client.get(
            f"/api/subjects/{s2}/units/{u2['id']}/topics/{t1['id']}"
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/subjects/{s1}/units/{u2['id']}/topics/{t1['id']}"
        ).status_code
        == 404
    )

    # Deleting subject s1 cascades to u1 and t1, leaves s2 and u2 intact
    assert client.delete(f"/api/subjects/{s1}").status_code == 204

    engine = create_engine(
        f"sqlite:///{test_db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    with Session(engine) as session:
        remaining_units = list(session.scalars(select(Unit)).all())
        remaining_topics = list(session.scalars(select(Topic)).all())
        assert [u.id for u in remaining_units] == [u2["id"]]
        assert remaining_topics == []
    engine.dispose()


def test_validation_and_missing_resources(client: TestClient) -> None:
    subject_id = _create_subject(client, "Calculus")
    unit = client.post(
        f"/api/subjects/{subject_id}/units", json={"title": "Derivatives"}
    ).json()

    # Missing subject
    assert client.get("/api/subjects/missing/units").status_code == 404
    assert (
        client.post("/api/subjects/missing/units", json={"title": "U"}).status_code
        == 404
    )
    # Missing unit/topic
    assert (
        client.get(f"/api/subjects/{subject_id}/units/missing").status_code == 404
    )
    assert (
        client.get(
            f"/api/subjects/{subject_id}/units/{unit['id']}/topics/missing"
        ).status_code
        == 404
    )

    # Invalid inputs (422)
    assert (
        client.post(
            f"/api/subjects/{subject_id}/units", json={"title": "   "}
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/subjects/{subject_id}/units",
            json={"title": "Integrals", "position": -1},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/subjects/{subject_id}/units/{unit['id']}/topics",
            json={"title": ""},
        ).status_code
        == 422
    )
