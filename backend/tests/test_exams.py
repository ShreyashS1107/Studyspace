import json
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database import Base, ensure_fts_table, get_db
from app.main import app
from app.models.exam import ExamAnswer, ExamQuestion, ExamSession
from app.services.ai import AIProviderError, AIResponse, get_ai_provider
from app.services.storage_service import LocalStorageService, get_storage


class MockExamAIProvider:
    provider_name = "mock"
    model_name = "mock-exam-1"

    def __init__(self) -> None:
        self.responses: list[str] = []
        self.error: AIProviderError | None = None
        self.calls: list[tuple[str, str]] = []
        self._configured = True

    def is_configured(self) -> bool:
        return self._configured

    def queue_json(self, data: object) -> None:
        self.responses.append(json.dumps(data))

    def generate(self, *, system_prompt: str, prompt: str) -> AIResponse:
        self.calls.append((system_prompt, prompt))
        if self.error is not None:
            raise self.error
        if not self.responses:
            raise AssertionError("MockExamAIProvider has no queued response")
        return AIResponse(
            text=self.responses.pop(0),
            provider=self.provider_name,
            model=self.model_name,
        )


@pytest.fixture()
def exam_env(tmp_path: Path):
    db_path = tmp_path / "test_exams.db"
    upload_dir = tmp_path / "uploads"
    storage = LocalStorageService(upload_dir)
    provider = MockExamAIProvider()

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
    app.dependency_overrides[get_ai_provider] = lambda: provider
    with TestClient(app) as client:
        yield client, provider, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _setup_subject_with_notes(client: TestClient):
    subj = client.post("/api/subjects", json={"name": "Operating Systems"}).json()
    unit = client.post(
        f"/api/subjects/{subj['id']}/units", json={"title": "Process Management"}
    ).json()
    topic = client.post(
        f"/api/subjects/{subj['id']}/units/{unit['id']}/topics",
        json={"title": "CPU Scheduling"},
    ).json()
    doc = client.post(
        f"/api/subjects/{subj['id']}/documents",
        data={
            "title": "OS Scheduling Notes",
            "category": "Notes",
            "unit_id": unit["id"],
            "topic_id": topic["id"],
        },
        files={
            "file": (
                "scheduling.txt",
                b"CPU scheduling decides which process gets the processor. Round Robin uses a fixed time quantum.",
                "text/plain",
            )
        },
    )
    assert doc.status_code == 201
    return subj, unit, topic, doc.json()


def test_practice_mode_grounding_and_evaluation(exam_env):
    client, provider, _ = exam_env
    subj, unit, topic, doc = _setup_subject_with_notes(client)

    provider.queue_json(
        [
            {
                "question_text": "Which algorithm uses a fixed time quantum?",
                "question_type": "MCQ",
                "options": ["A. FCFS", "B. Round Robin", "C. SJF", "D. Priority"],
                "marks": 1,
                "difficulty": "Easy",
                "topic_label": "CPU Scheduling",
                "grounding_type": "material_grounded",
                "source_indices": [1],
                "expected_answer": "B. Round Robin allocates CPU using a fixed time quantum.",
                "marking_rubric": "1 mark for selecting B.",
            },
            {
                "question_text": "Explain how context switching affects CPU utilization.",
                "question_type": "Short Answer",
                "options": None,
                "marks": 5,
                "difficulty": "Medium",
                "topic_label": "CPU Scheduling",
                "grounding_type": "supplementary",
                "source_indices": [],
                "expected_answer": "Context switching saves/restores PCB state and adds overhead.",
                "marking_rubric": "2 marks definition, 3 marks overhead impact.",
            },
        ]
    )

    resp = client.post(
        f"/api/subjects/{subj['id']}/exams",
        json={
            "mode": "Practice",
            "scope_type": "topic",
            "topic_id": topic["id"],
            "question_count": 2,
            "difficulty": "Mixed",
            "question_types": ["MCQ", "Short Answer"],
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    session_id = data["session"]["id"]
    q_mcq, q_short = data["questions"]

    # Grounding & source verification
    assert q_mcq["grounding_type"] == "material_grounded"
    assert q_mcq["source_references"][0]["document_id"] == doc["id"]
    assert q_short["grounding_type"] == "supplementary"
    assert q_short["source_references"] == []
    assert data["session"]["material_notice"] is not None

    # Practice Mode hides answer key before evaluating each question
    assert q_mcq["expected_answer"] is None
    assert q_short["expected_answer"] is None

    # Evaluate MCQ deterministically (no extra AI call)
    calls_before = len(provider.calls)
    mcq_eval = client.post(
        f"/api/subjects/{subj['id']}/exams/{session_id}/questions/{q_mcq['id']}/evaluate",
        json={"student_answer": "B"},
    )
    assert mcq_eval.status_code == 200
    assert len(provider.calls) == calls_before
    ev_data = mcq_eval.json()
    assert ev_data["answer"]["marks_awarded"] == 1.0
    assert ev_data["expected_answer"] is not None

    # Cannot re-evaluate locked question
    dup_eval = client.post(
        f"/api/subjects/{subj['id']}/exams/{session_id}/questions/{q_mcq['id']}/evaluate",
        json={"student_answer": "A"},
    )
    assert dup_eval.status_code == 409

    # Evaluate Short Answer via AI provider
    provider.queue_json(
        {
            "marks_awarded": 4,
            "feedback": "Good explanation of overhead.",
            "missing_key_points": ["Mention PCB state saving."],
            "suggested_improvements": "Describe registers and program counter saved in PCB.",
        }
    )
    short_eval = client.post(
        f"/api/subjects/{subj['id']}/exams/{session_id}/questions/{q_short['id']}/evaluate",
        json={"student_answer": "Switching between processes causes CPU overhead."},
    )
    assert short_eval.status_code == 200
    assert short_eval.json()["answer"]["marks_awarded"] == 4.0
    assert short_eval.json()["answer"]["missing_key_points"] == ["Mention PCB state saving."]


def test_mock_exam_answer_key_protection_submit_and_weak_topics(exam_env):
    client, provider, session_factory = exam_env
    subj, unit, topic, _ = _setup_subject_with_notes(client)

    # Create a mock exam with 2 MCQ questions on the same topic
    provider.queue_json(
        [
            {
                "question_text": "What does Round Robin use?",
                "question_type": "MCQ",
                "options": ["A. Time quantum", "B. Stack", "C. Heap", "D. Cache"],
                "marks": 2,
                "difficulty": "Easy",
                "topic_label": "CPU Scheduling",
                "source_indices": [1],
                "expected_answer": "A. Time quantum.",
                "marking_rubric": "2 marks for A.",
            },
            {
                "question_text": "Which scheduler selects from ready queue?",
                "question_type": "MCQ",
                "options": ["A. Long-term", "B. Short-term", "C. Job", "D. Disk"],
                "marks": 2,
                "difficulty": "Medium",
                "topic_label": "CPU Scheduling",
                "source_indices": [1],
                "expected_answer": "B. Short-term CPU scheduler.",
                "marking_rubric": "2 marks for B.",
            },
        ]
    )

    created = client.post(
        f"/api/subjects/{subj['id']}/exams",
        json={
            "mode": "Mock Exam",
            "scope_type": "unit",
            "unit_id": unit["id"],
            "question_count": 2,
            "difficulty": "Mixed",
            "question_types": ["MCQ"],
            "time_limit_minutes": 30,
        },
    ).json()
    session_id = created["session"]["id"]
    q1, q2 = created["questions"]

    # Answer keys MUST be hidden during active Mock Exam
    assert q1["expected_answer"] is None
    assert q1["marking_rubric"] is None
    assert q2["expected_answer"] is None

    # Fetching /results while In Progress MUST return 409
    assert (
        client.get(f"/api/subjects/{subj['id']}/exams/{session_id}/results").status_code
        == 409
    )

    # Save both answers wrong (0/4 -> 0% across 2 attempts -> weak topic!)
    assert (
        client.post(
            f"/api/subjects/{subj['id']}/exams/{session_id}/questions/{q1['id']}/answer",
            json={"student_answer": "B"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/subjects/{subj['id']}/exams/{session_id}/questions/{q2['id']}/answer",
            json={"student_answer": "A"},
        ).status_code
        == 200
    )

    # Cannot use Practice evaluate on Mock Exam
    assert (
        client.post(
            f"/api/subjects/{subj['id']}/exams/{session_id}/questions/{q1['id']}/evaluate",
            json={"student_answer": "A"},
        ).status_code
        == 409
    )

    # Submit and evaluate
    submit_resp = client.post(f"/api/subjects/{subj['id']}/exams/{session_id}/submit")
    assert submit_resp.status_code == 200
    res = submit_resp.json()
    assert res["session"]["status"] == "Evaluated"
    assert res["marks_obtained"] == 0.0
    assert res["total_marks"] == 4.0
    assert res["percentage"] == 0.0
    assert res["questions"][0]["expected_answer"] is not None

    # Duplicate submit rejected
    assert (
        client.post(f"/api/subjects/{subj['id']}/exams/{session_id}/submit").status_code
        == 409
    )

    # Modifying answer after submit rejected
    assert (
        client.post(
            f"/api/subjects/{subj['id']}/exams/{session_id}/questions/{q1['id']}/answer",
            json={"student_answer": "A"},
        ).status_code
        == 409
    )

    # Performance & Weak topic classification (2 attempts, 0% < 60%)
    perf = client.get(f"/api/subjects/{subj['id']}/exams/performance").json()
    assert perf["evaluated_sessions"] == 1
    assert perf["total_evaluated_answers"] == 2
    assert len(perf["weak_topics"]) == 1
    assert perf["weak_topics"][0]["topic_label"] == "CPU Scheduling"
    assert "OS Scheduling Notes" in perf["weak_topics"][0]["recommended_documents"]

    # Cascade delete subject removes exam sessions, questions, and answers
    assert client.delete(f"/api/subjects/{subj['id']}").status_code == 204
    with session_factory() as db:
        assert db.scalars(select(ExamSession)).all() == []
        assert db.scalars(select(ExamQuestion)).all() == []
        assert db.scalars(select(ExamAnswer)).all() == []


def test_errors_time_limit_and_isolation(exam_env):
    client, provider, session_factory = exam_env
    subj = client.post("/api/subjects", json={"name": "DBMS"}).json()
    other_subj = client.post("/api/subjects", json={"name": "Networks"}).json()
    other_unit = client.post(
        f"/api/subjects/{other_subj['id']}/units", json={"title": "Layers"}
    ).json()

    # Cross-subject unit scope rejected
    assert (
        client.post(
            f"/api/subjects/{subj['id']}/exams",
            json={"scope_type": "unit", "unit_id": other_unit["id"]},
        ).status_code
        == 400
    )

    # Provider error (not configured)
    provider.error = AIProviderError(
        code="AI_NOT_CONFIGURED", message="Missing key", status_code=503
    )
    assert (
        client.post(
            f"/api/subjects/{subj['id']}/exams",
            json={"scope_type": "full_syllabus", "question_count": 1},
        ).status_code
        == 503
    )

    # Malformed JSON from AI
    provider.error = None
    provider.responses.append("not valid json at all")
    assert (
        client.post(
            f"/api/subjects/{subj['id']}/exams",
            json={"scope_type": "full_syllabus", "question_count": 1},
        ).status_code
        == 502
    )

    # Time limit expired prevents saving new answer but allows submit
    provider.queue_json(
        [
            {
                "question_text": "Define normalization.",
                "question_type": "MCQ",
                "options": ["A. Redundancy reduction", "B. Sorting", "C. Indexing", "D. Hashing"],
                "marks": 1,
                "difficulty": "Easy",
                "topic_label": "Normalization",
                "expected_answer": "A. Reduces redundancy.",
                "marking_rubric": "1 mark for A.",
            }
        ]
    )
    created = client.post(
        f"/api/subjects/{subj['id']}/exams",
        json={
            "mode": "Mock Exam",
            "scope_type": "full_syllabus",
            "question_count": 1,
            "question_types": ["MCQ"],
            "time_limit_minutes": 1,
        },
    ).json()
    session_id = created["session"]["id"]
    qid = created["questions"][0]["id"]

    # Subject isolation: cannot view session from another subject
    assert (
        client.get(f"/api/subjects/{other_subj['id']}/exams/{session_id}").status_code
        == 404
    )

    # Backdate started_at to simulate expiry
    with session_factory() as db:
        sess = db.get(ExamSession, session_id)
        assert sess is not None
        sess.started_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()

    assert (
        client.post(
            f"/api/subjects/{subj['id']}/exams/{session_id}/questions/{qid}/answer",
            json={"student_answer": "A"},
        ).status_code
        == 409
    )
    assert (
        client.post(f"/api/subjects/{subj['id']}/exams/{session_id}/submit").status_code
        == 200
    )
