import io
import json
from collections.abc import Generator
from datetime import date, timedelta
from pathlib import Path

import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from pptx import Presentation
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database import Base, ensure_fts_table, get_db
from app.main import app
from app.models.chunk import DocumentChunk
from app.models.conversation import Conversation
from app.models.document import Document
from app.models.exam import ExamSession
from app.models.learning import LearningResource
from app.models.research import ResearchProject
from app.models.task import AcademicTask
from app.services.ai import AIResponse, get_ai_provider
from app.services.external_search import (
    ExternalSearchError,
    ExternalSearchResult,
    get_external_search_provider,
)
from app.services.storage_service import LocalStorageService, get_storage


class _ScriptedAI:
    provider_name = "mock"
    model_name = "mock-integration"

    def __init__(self) -> None:
        self.queue: list[str] = []

    def is_configured(self) -> bool:
        return True

    def generate(self, *, system_prompt: str, prompt: str) -> AIResponse:
        return AIResponse(
            text=self.queue.pop(0),
            provider=self.provider_name,
            model=self.model_name,
        )


class _MockExternalSearch:
    provider_name = "mock-openalex"

    def __init__(self) -> None:
        self.fail = False

    def is_configured(self) -> bool:
        return True

    def status_message(self) -> str:
        return "Mock OpenAlex active."

    def search(self, query: str, *, limit: int = 5) -> list[ExternalSearchResult]:
        if self.fail:
            raise ExternalSearchError("Simulated timeout.")
        return [
            ExternalSearchResult(
                title="Survey of CPU Scheduling Algorithms",
                url="https://doi.org/10.1000/example.sched",
                publisher="Journal of Systems",
                publication_date="2024-01-15",
                excerpt="Evaluates Round Robin and FCFS fairness.",
                verification_status="discovered_not_reviewed",
            )
        ]


@pytest.fixture()
def platform_env(tmp_path: Path):
    db_path = tmp_path / "integration.db"
    storage = LocalStorageService(tmp_path / "uploads")
    ai = _ScriptedAI()
    ext = _MockExternalSearch()

    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _fk(conn, _rec) -> None:
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    ensure_fts_table(engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    def _get_db() -> Generator[Session, None, None]:
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_ai_provider] = lambda: ai
    app.dependency_overrides[get_external_search_provider] = lambda: ext
    with TestClient(app) as client:
        yield client, ai, ext, SessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def test_end_to_end_cross_module_journey_and_cascade(platform_env):
    client, ai, ext, SessionLocal = platform_env

    # 1. Subject + Syllabus + Document + FTS5 Search
    subj = client.post("/api/subjects", json={"name": "Operating Systems"}).json()
    sid = subj["id"]
    other = client.post("/api/subjects", json={"name": "History"}).json()
    unit = client.post(f"/api/subjects/{sid}/units", json={"title": "Processes"}).json()
    topic = client.post(
        f"/api/subjects/{sid}/units/{unit['id']}/topics", json={"title": "CPU Scheduling"}
    ).json()
    doc = client.post(
        f"/api/subjects/{sid}/documents",
        data={"title": "OS Notes", "category": "Notes", "unit_id": unit["id"], "topic_id": topic["id"]},
        files={"file": ("os.txt", b"Round Robin scheduling uses a fixed time quantum.", "text/plain")},
    ).json()
    assert doc["extraction_status"] == "completed"

    search_hits = client.get(f"/api/subjects/{sid}/search?q=quantum").json()
    assert search_hits["total"] >= 1
    assert client.get(f"/api/subjects/{other['id']}/search?q=quantum").json()["total"] == 0

    # 2. Study Assistant grounded citation
    conv = client.post(f"/api/subjects/{sid}/conversations", json={"title": "Q&A"}).json()
    ai.queue.append("Round Robin uses a fixed time quantum [1].")
    ask = client.post(
        f"/api/subjects/{sid}/conversations/{conv['id']}/messages",
        json={"content": "What does Round Robin use?"},
    )
    assert ask.status_code == 201
    assert ask.json()["citations"][0]["document_id"] == doc["id"]

    # 3. Visual Learning
    ai.queue.append(
        json.dumps(
            {
                "description": "Flow",
                "nodes": [{"id": "n1", "label": "Start", "node_type": "start", "detail": "Begin"}],
                "edges": [],
                "source_indices": [1],
            }
        )
    )
    vl = client.post(
        f"/api/subjects/{sid}/learning/resources",
        json={"resource_type": "flowchart", "unit_id": unit["id"], "topic_id": topic["id"]},
    )
    assert vl.status_code == 201
    assert vl.json()["source_references"][0]["document_id"] == doc["id"]

    # 4. Exam Mode
    ai.queue.append(
        json.dumps(
            [
                {
                    "question_text": "What does Round Robin use?",
                    "question_type": "MCQ",
                    "options": ["A. Time quantum", "B. Stack", "C. Heap", "D. Disk"],
                    "marks": 1,
                    "difficulty": "Easy",
                    "topic_label": "CPU Scheduling",
                    "source_indices": [1],
                    "expected_answer": "A. Time quantum.",
                    "marking_rubric": "1 mark for A.",
                }
            ]
        )
    )
    exam = client.post(
        f"/api/subjects/{sid}/exams",
        json={"mode": "Practice", "scope_type": "topic", "topic_id": topic["id"], "question_count": 1, "question_types": ["MCQ"]},
    )
    assert exam.status_code == 201
    assert exam.json()["questions"][0]["source_references"][0]["document_id"] == doc["id"]

    # 5. Assignment & Research + OpenAlex + Error resilience + DOCX & PPTX round-trip validation
    proj = client.post(
        f"/api/subjects/{sid}/research/projects",
        json={"title": "Scheduling Paper", "project_type": "Research Report"},
    ).json()
    pid = proj["id"]

    sr = client.post(
        f"/api/subjects/{sid}/research/projects/{pid}/search",
        json={"query": "Round Robin", "include_internal": True, "include_external": True},
    ).json()
    assert sr["added_internal"] >= 1
    assert sr["added_external"] == 1
    ext_source = [s for s in sr["project"]["sources"] if s["source_type"] == "External"][0]
    assert ext_source["verification_status"] == "discovered_not_reviewed"

    # Simulated external provider failure still preserves internal search cleanly
    ext.fail = True
    sr_fail = client.post(
        f"/api/subjects/{sid}/research/projects/{pid}/search",
        json={"query": "quantum", "include_internal": False, "include_external": True},
    ).json()
    assert sr_fail["external_notice"] == "Simulated timeout."
    ext.fail = False

    # Report -> DOCX round-trip validation
    ai.queue.append(
        json.dumps(
            {
                "title": "Scheduling Paper",
                "abstract": "Concise abstract.",
                "sections": [{"heading": "Intro", "content": "Round Robin body.", "source_labels": ["S1"]}],
                "references": ["OS Notes"],
            }
        )
    )
    rep = client.post(
        f"/api/subjects/{sid}/research/projects/{pid}/artifacts/generate",
        json={"artifact_type": "report", "citation_style": "APA"},
    ).json()
    docx_bytes = client.get(
        f"/api/subjects/{sid}/research/projects/{pid}/artifacts/{rep['id']}/export-docx"
    ).content
    parsed_docx = DocxDocument(io.BytesIO(docx_bytes))
    assert any("Scheduling Paper" in p.text for p in parsed_docx.paragraphs)

    # Presentation -> PPTX round-trip validation
    ai.queue.append(
        json.dumps(
            {
                "title": "Scheduling Deck",
                "slides": [{"slide_number": 1, "title": "Overview", "bullets": ["Fair sharing"], "speaker_notes": "Note 1"}],
            }
        )
    )
    pres = client.post(
        f"/api/subjects/{sid}/research/projects/{pid}/artifacts/generate",
        json={"artifact_type": "presentation", "slide_count": 3},
    ).json()
    pptx_bytes = client.get(
        f"/api/subjects/{sid}/research/projects/{pid}/artifacts/{pres['id']}/export-pptx"
    ).content
    parsed_pptx = Presentation(io.BytesIO(pptx_bytes))
    assert len(parsed_pptx.slides) == 2  # title + 1 content slide

    # 6. Academic Planner
    task = client.post(
        "/api/planner/tasks",
        json={"subject_id": sid, "title": "Submit Paper", "task_type": "Assignment", "due_date": (date.today() + timedelta(days=3)).isoformat()},
    )
    assert task.status_code == 201

    # 7. Delete subject cascades across ALL 6 modules
    assert client.delete(f"/api/subjects/{sid}").status_code == 204
    with SessionLocal() as db:
        for model in (Document, DocumentChunk, Conversation, LearningResource, ExamSession, ResearchProject, AcademicTask):
            assert db.scalars(select(model)).all() == []
