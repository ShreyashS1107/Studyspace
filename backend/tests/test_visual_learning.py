import json
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database import Base, ensure_fts_table, get_db
from app.main import app
from app.models.learning import FlashcardProgress, LearningResource
from app.services.ai import AIProviderError, AIResponse, get_ai_provider
from app.services.storage_service import LocalStorageService, get_storage


class MockLearningAIProvider:
    provider_name = "mock"
    model_name = "mock-visual-1"

    def __init__(self) -> None:
        self.responses: list[str] = []
        self.error: AIProviderError | None = None
        self._configured = True

    def is_configured(self) -> bool:
        return self._configured

    def queue_json(self, data: object) -> None:
        self.responses.append(json.dumps(data))

    def generate(self, *, system_prompt: str, prompt: str) -> AIResponse:
        if self.error is not None:
            raise self.error
        if not self.responses:
            raise AssertionError("No queued mock response")
        return AIResponse(
            text=self.responses.pop(0),
            provider=self.provider_name,
            model=self.model_name,
        )


@pytest.fixture()
def vl_env(tmp_path: Path):
    db_path = tmp_path / "test_vl.db"
    storage = LocalStorageService(tmp_path / "uploads")
    provider = MockLearningAIProvider()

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
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_ai_provider] = lambda: provider
    with TestClient(app) as client:
        yield client, provider, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _seed_subject(client: TestClient):
    subj = client.post("/api/subjects", json={"name": "Operating Systems"}).json()
    unit = client.post(
        f"/api/subjects/{subj['id']}/units", json={"title": "Processes"}
    ).json()
    topic = client.post(
        f"/api/subjects/{subj['id']}/units/{unit['id']}/topics",
        json={"title": "CPU Scheduling"},
    ).json()
    doc = client.post(
        f"/api/subjects/{subj['id']}/documents",
        data={
            "title": "Scheduling Notes",
            "category": "Notes",
            "unit_id": unit["id"],
            "topic_id": topic["id"],
        },
        files={
            "file": (
                "sched.txt",
                b"Round Robin uses a fixed time quantum for fair CPU scheduling.",
                "text/plain",
            )
        },
    ).json()
    return subj, unit, topic, doc


def test_generate_all_five_learning_formats_and_progress(vl_env):
    client, provider, session_factory = vl_env
    subj, unit, topic, doc = _seed_subject(client)

    # 1. Concept explanation (includes bogus source index 99 to test citation filtering)
    provider.queue_json(
        {
            "summary": "Overview of CPU scheduling.",
            "simple_explanation": "Decides which process runs next.",
            "step_by_step": ["Pick ready process", "Dispatch to CPU"],
            "detailed_explanation": "Scheduler manages ready queue transitions.",
            "definitions": [{"term": "Time Quantum", "definition": "Fixed CPU slice."}],
            "examples": ["Round Robin"],
            "key_takeaways": ["Prevents starvation"],
            "misconceptions": ["FCFS is not preemptive."],
            "supplementary_notes": "",
            "source_indices": [1, 99],
        }
    )
    exp = client.post(
        f"/api/subjects/{subj['id']}/learning/resources",
        json={
            "resource_type": "concept_explanation",
            "complexity": "simple",
            "unit_id": unit["id"],
            "topic_id": topic["id"],
        },
    )
    assert exp.status_code == 201
    exp_data = exp.json()
    assert exp_data["grounding_type"] == "material_grounded"
    assert len(exp_data["source_references"]) == 1
    assert exp_data["source_references"][0]["document_id"] == doc["id"]

    # 2. Flowchart (edge referencing missing node "ghost" is dropped safely)
    provider.queue_json(
        {
            "description": "Round Robin flow",
            "nodes": [
                {"id": "n1", "label": "Ready Queue", "node_type": "start", "detail": "Waiting"},
                {"id": "n2", "label": "Run Quantum", "node_type": "process", "detail": "Execute"},
                {"id": "n3", "label": "Done?", "node_type": "decision", "detail": "Check finish"},
            ],
            "edges": [
                {"from_id": "n1", "to_id": "n2", "label": "dispatch"},
                {"from_id": "n2", "to_id": "n3", "label": ""},
                {"from_id": "n3", "to_id": "ghost", "label": "invalid"},
            ],
            "source_indices": [1],
        }
    )
    fc = client.post(
        f"/api/subjects/{subj['id']}/learning/resources",
        json={"resource_type": "flowchart", "unit_id": unit["id"]},
    )
    assert fc.status_code == 201
    assert len(fc.json()["content"]["edges"]) == 2

    # 3. Concept diagram
    provider.queue_json(
        {
            "description": "Scheduling relationships",
            "nodes": [
                {"id": "c1", "label": "Scheduler", "category": "core", "detail": "Picks process"},
                {"id": "c2", "label": "Round Robin", "category": "subconcept", "detail": "Preemptive"},
            ],
            "edges": [{"from_id": "c1", "to_id": "c2", "label": "implements"}],
            "source_indices": [1],
        }
    )
    cd = client.post(
        f"/api/subjects/{subj['id']}/learning/resources",
        json={"resource_type": "concept_diagram"},
    )
    assert cd.status_code == 201
    assert len(cd.json()["content"]["nodes"]) == 2

    # 4. Mind map
    provider.queue_json(
        {
            "root_label": "CPU Scheduling",
            "description": "Key scheduling algorithms",
            "branches": [
                {
                    "id": "b1",
                    "label": "Preemptive",
                    "summary": "Can interrupt running process",
                    "children": [
                        {"id": "b1_1", "label": "Round Robin", "summary": "Fixed time quantum", "children": []}
                    ],
                }
            ],
            "source_indices": [1],
        }
    )
    mm = client.post(
        f"/api/subjects/{subj['id']}/learning/resources",
        json={"resource_type": "mind_map"},
    )
    assert mm.status_code == 201
    assert mm.json()["content"]["root_label"] == "CPU Scheduling"

    # 5. Flashcards + progress persistence
    provider.queue_json(
        {
            "description": "Scheduling revision cards",
            "cards": [
                {
                    "id": "card-1",
                    "front": "What does Round Robin use?",
                    "back": "A fixed time quantum.",
                    "topic": "CPU Scheduling",
                    "source_indices": [1],
                },
                {
                    "id": "card-2",
                    "front": "Is Round Robin preemptive?",
                    "back": "Yes.",
                    "topic": "CPU Scheduling",
                    "source_indices": [1],
                },
            ],
            "source_indices": [1],
        }
    )
    fl = client.post(
        f"/api/subjects/{subj['id']}/learning/resources",
        json={"resource_type": "flashcards", "card_count": 2},
    )
    assert fl.status_code == 201
    fl_id = fl.json()["id"]

    # Update card-1 progress twice
    p1 = client.post(
        f"/api/subjects/{subj['id']}/learning/resources/{fl_id}/flashcards/card-1/progress",
        json={"review_status": "needs_revision"},
    )
    assert p1.status_code == 200
    assert p1.json()["review_count"] == 1

    p2 = client.post(
        f"/api/subjects/{subj['id']}/learning/resources/{fl_id}/flashcards/card-1/progress",
        json={"review_status": "understood"},
    )
    assert p2.status_code == 200
    assert p2.json()["review_status"] == "understood"
    assert p2.json()["review_count"] == 2

    # Invalid card ID rejected
    assert (
        client.post(
            f"/api/subjects/{subj['id']}/learning/resources/{fl_id}/flashcards/missing/progress",
            json={"review_status": "understood"},
        ).status_code
        == 400
    )

    # Progress persists on GET resource and progress endpoint
    prog_get = client.get(
        f"/api/subjects/{subj['id']}/learning/resources/{fl_id}/flashcards/progress"
    )
    assert prog_get.status_code == 200
    assert prog_get.json()["card-1"]["review_status"] == "understood"

    # List & filter
    all_res = client.get(f"/api/subjects/{subj['id']}/learning/resources").json()
    assert len(all_res) == 5
    only_fc = client.get(
        f"/api/subjects/{subj['id']}/learning/resources?resource_type=flowchart"
    ).json()
    assert len(only_fc) == 1

    # Subject cascade delete removes resources and flashcard progress
    assert client.delete(f"/api/subjects/{subj['id']}").status_code == 204
    with session_factory() as db:
        assert db.scalars(select(LearningResource)).all() == []
        assert db.scalars(select(FlashcardProgress)).all() == []


def test_validation_malformed_and_isolation(vl_env):
    client, provider, _ = vl_env
    s1 = client.post("/api/subjects", json={"name": "S1"}).json()
    s2 = client.post("/api/subjects", json={"name": "S2"}).json()
    u2 = client.post(f"/api/subjects/{s2['id']}/units", json={"title": "U2"}).json()

    # Cross-subject unit rejected
    assert (
        client.post(
            f"/api/subjects/{s1['id']}/learning/resources",
            json={"resource_type": "mind_map", "unit_id": u2["id"]},
        ).status_code
        == 400
    )

    # Missing AI configuration
    provider.error = AIProviderError(
        code="AI_NOT_CONFIGURED", message="Missing key", status_code=503
    )
    assert (
        client.post(
            f"/api/subjects/{s1['id']}/learning/resources",
            json={"resource_type": "mind_map"},
        ).status_code
        == 503
    )

    # Malformed flowchart (no nodes)
    provider.error = None
    provider.queue_json({"description": "empty", "nodes": [], "edges": []})
    assert (
        client.post(
            f"/api/subjects/{s1['id']}/learning/resources",
            json={"resource_type": "flowchart"},
        ).status_code
        == 502
    )

    # Malformed mind map (missing branches)
    provider.queue_json({"root_label": "Only Root", "branches": []})
    assert (
        client.post(
            f"/api/subjects/{s1['id']}/learning/resources",
            json={"resource_type": "mind_map"},
        ).status_code
        == 502
    )

    # Supplementary fallback when no documents uploaded
    provider.queue_json(
        {
            "root_label": "General Topic",
            "description": "No docs",
            "branches": [{"id": "b1", "label": "Branch 1", "summary": "S", "children": []}],
            "source_indices": [],
        }
    )
    r = client.post(
        f"/api/subjects/{s1['id']}/learning/resources",
        json={"resource_type": "mind_map"},
    )
    assert r.status_code == 201
    assert r.json()["grounding_type"] == "supplementary"
    assert r.json()["material_notice"] is not None

    # Subject isolation: S2 cannot access S1's resource
    rid = r.json()["id"]
    assert (
        client.get(f"/api/subjects/{s2['id']}/learning/resources/{rid}").status_code
        == 404
    )
