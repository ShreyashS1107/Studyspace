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
from app.models.research import (
    AssignmentRequirement,
    AssignmentReview,
    GeneratedArtifact,
    ResearchNote,
    ResearchProject,
    ResearchSource,
)
from app.services.ai import AIProviderError, AIResponse, get_ai_provider
from app.services.external_search import (
    UnconfiguredExternalSearchProvider,
    get_external_search_provider,
)
from app.services.storage_service import LocalStorageService, get_storage


class MockResearchAIProvider:
    provider_name = "mock"
    model_name = "mock-research-1"

    def __init__(self) -> None:
        self.responses: list[str] = []
        self.error: AIProviderError | None = None

    def is_configured(self) -> bool:
        return True

    def queue_json(self, data: object) -> None:
        self.responses.append(json.dumps(data))

    def generate(self, *, system_prompt: str, prompt: str) -> AIResponse:
        if self.error is not None:
            raise self.error
        if not self.responses:
            raise AssertionError("No queued response in MockResearchAIProvider")
        return AIResponse(
            text=self.responses.pop(0),
            provider=self.provider_name,
            model=self.model_name,
        )


@pytest.fixture()
def res_env(tmp_path: Path):
    db_path = tmp_path / "test_research.db"
    storage = LocalStorageService(tmp_path / "uploads")
    provider = MockResearchAIProvider()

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
    app.dependency_overrides[get_external_search_provider] = (
        lambda: UnconfiguredExternalSearchProvider()
    )
    with TestClient(app) as client:
        yield client, provider, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def test_full_assignment_research_workflow_and_pptx_export(res_env):
    client, provider, session_factory = res_env
    subj = client.post("/api/subjects", json={"name": "Operating Systems"}).json()
    other = client.post("/api/subjects", json={"name": "DBMS"}).json()

    # Upload internal notes
    client.post(
        f"/api/subjects/{subj['id']}/documents",
        data={"title": "OS Notes", "category": "Notes"},
        files={
            "file": (
                "os_notes.txt",
                b"CPU scheduling selects the next ready process. Round Robin uses a fixed time quantum.",
                "text/plain",
            )
        },
    )

    # Check status reports external search honestly unconfigured
    st = client.get(f"/api/subjects/{subj['id']}/research/status").json()
    assert st["external_search_configured"] is False
    assert "not configured" in st["external_search_message"].lower()

    # Create project
    proj = client.post(
        f"/api/subjects/{subj['id']}/research/projects",
        json={
            "title": "CPU Scheduling Report",
            "project_type": "Research Report",
            "description": "Compare algorithms",
        },
    ).json()
    pid = proj["id"]

    # Subject isolation
    assert (
        client.get(f"/api/subjects/{other['id']}/research/projects/{pid}").status_code
        == 404
    )

    # Analyze instructions
    provider.queue_json(
        {
            "assignment_title": "CPU Scheduling Comparison",
            "objective": "Compare FCFS and Round Robin",
            "main_topic": "CPU Scheduling",
            "expected_structure": ["Introduction", "Comparison", "Conclusion"],
            "word_or_page_limit": "800 words",
            "formatting": "PDF",
            "citation_style": "APA",
            "deadline": None,
            "rubric_summary": None,
            "missing_or_ambiguous": ["Submission deadline not stated."],
            "requirements": [
                {"text": "Compare FCFS and Round Robin", "category": "task", "required": True},
                {"text": "Include APA citations", "category": "citation", "required": True},
            ],
        }
    )
    analyzed = client.post(
        f"/api/subjects/{subj['id']}/research/projects/{pid}/analyze",
        json={"instructions_text": "Write an 800 word report comparing FCFS and Round Robin with APA citations."},
    )
    assert analyzed.status_code == 200
    assert len(analyzed.json()["requirements"]) == 2
    req_id = analyzed.json()["requirements"][0]["id"]

    # Edit requirement
    patched_req = client.patch(
        f"/api/subjects/{subj['id']}/research/projects/{pid}/requirements/{req_id}",
        json={"completion_status": "satisfied", "requirement_text": "Compare FCFS, SJF, and Round Robin"},
    )
    assert patched_req.status_code == 200
    assert patched_req.json()["completion_status"] == "satisfied"

    # Internal + external research (external unconfigured notice returned honestly)
    sr = client.post(
        f"/api/subjects/{subj['id']}/research/projects/{pid}/search",
        json={"query": "Round Robin", "include_internal": True, "include_external": True},
    )
    assert sr.status_code == 200
    assert sr.json()["added_internal"] >= 1
    assert sr.json()["added_external"] == 0
    assert sr.json()["external_configured"] is False
    assert sr.json()["external_notice"] is not None

    # Add manual external source + note
    ext_src = client.post(
        f"/api/subjects/{subj['id']}/research/projects/{pid}/sources",
        json={"title": "NIST Reference", "source_type": "External", "url": "https://www.nist.gov"},
    ).json()
    assert ext_src["verification_status"] == "discovered_not_reviewed"

    note = client.post(
        f"/api/subjects/{subj['id']}/research/projects/{pid}/notes",
        json={"content": "RR prevents starvation.", "source_id": ext_src["id"], "note_type": "finding"},
    )
    assert note.status_code == 201

    # Generate report & edit (bumps version 1 -> 2)
    provider.queue_json(
        {
            "title": "CPU Scheduling Report",
            "abstract": "Short abstract",
            "sections": [{"heading": "Introduction", "content": "CPU scheduling overview.", "source_labels": ["S1"]}],
            "references": ["OS Notes (Uploaded Subject Library)"],
        }
    )
    report = client.post(
        f"/api/subjects/{subj['id']}/research/projects/{pid}/artifacts/generate",
        json={"artifact_type": "report", "citation_style": "APA"},
    )
    assert report.status_code == 201
    rid = report.json()["id"]
    assert report.json()["version"] == 1

    edited = client.patch(
        f"/api/subjects/{subj['id']}/research/projects/{pid}/artifacts/{rid}",
        json={"content": {**report.json()["content"], "abstract": "Updated abstract"}},
    )
    assert edited.status_code == 200
    assert edited.json()["version"] == 2

    # Generate presentation & test REAL PPTX export
    provider.queue_json(
        {
            "title": "Scheduling Deck",
            "slides": [
                {
                    "slide_number": 1,
                    "title": "Round Robin",
                    "bullets": ["Preemptive", "Fixed time quantum"],
                    "visual_suggestion": "Circular queue diagram",
                    "speaker_notes": "Explain quantum trade-off.",
                    "source_labels": ["S1"],
                }
            ],
        }
    )
    pres = client.post(
        f"/api/subjects/{subj['id']}/research/projects/{pid}/artifacts/generate",
        json={"artifact_type": "presentation", "slide_count": 3},
    )
    assert pres.status_code == 201
    pres_id = pres.json()["id"]

    pptx_resp = client.get(
        f"/api/subjects/{subj['id']}/research/projects/{pid}/artifacts/{pres_id}/export-pptx"
    )
    assert pptx_resp.status_code == 200
    assert pptx_resp.content[:2] == b"PK"  # Valid OOXML/ZIP header
    assert len(pptx_resp.content) > 1000

    # Submit assignment review
    provider.queue_json(
        {
            "overall_summary": "Addresses core comparison.",
            "checklist": [
                {"requirement": "Compare FCFS and RR", "status": "satisfied", "comment": "Well covered."}
            ],
            "missing_sections": ["APA citations"],
            "improvement_suggestions": ["Add reference list."],
            "disclaimer": "Qualitative AI-assisted check; not an official grade.",
        }
    )
    rev = client.post(
        f"/api/subjects/{subj['id']}/research/projects/{pid}/reviews",
        json={"submitted_text": "FCFS is non-preemptive while Round Robin uses time slices."},
    )
    assert rev.status_code == 201
    assert rev.json()["word_count"] == 9

    # Provider errors
    provider.error = AIProviderError(code="AI_NOT_CONFIGURED", message="Missing key", status_code=503)
    assert (
        client.post(
            f"/api/subjects/{subj['id']}/research/projects/{pid}/analyze",
            json={"instructions_text": "Test"},
        ).status_code
        == 503
    )

    provider.error = None
    provider.responses.append("broken json")
    assert (
        client.post(
            f"/api/subjects/{subj['id']}/research/projects/{pid}/reviews",
            json={"submitted_text": "Some submission"},
        ).status_code
        == 502
    )

    # Cascade delete subject removes all research records
    assert client.delete(f"/api/subjects/{subj['id']}").status_code == 204
    with session_factory() as db:
        for model in (
            ResearchProject,
            AssignmentRequirement,
            ResearchSource,
            ResearchNote,
            GeneratedArtifact,
            AssignmentReview,
        ):
            assert db.scalars(select(model)).all() == []
