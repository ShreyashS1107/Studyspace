from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database import Base, ensure_fts_table, get_db
from app.main import app
from app.models.conversation import Conversation, ConversationMessage
from app.services.ai import AIProviderError, AIResponse, get_ai_provider
from app.services.ai.gemini_provider import GeminiProvider
from app.services.storage_service import LocalStorageService, get_storage


class MockAIProvider:
    provider_name = "mock"
    model_name = "mock-academic-1"

    def __init__(self, reply: str = "Mock grounded answer.", error: AIProviderError | None = None):
        self.reply = reply
        self.error = error
        self.calls: list[tuple[str, str]] = []
        self._configured = True

    def is_configured(self) -> bool:
        return self._configured

    def generate(self, *, system_prompt: str, prompt: str) -> AIResponse:
        self.calls.append((system_prompt, prompt))
        if self.error is not None:
            raise self.error
        return AIResponse(text=self.reply, provider=self.provider_name, model=self.model_name)


@pytest.fixture()
def env(tmp_path: Path):
    db_path = tmp_path / "test_assistant.db"
    upload_dir = tmp_path / "uploads"
    storage = LocalStorageService(upload_dir)
    mock_provider = MockAIProvider()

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
    app.dependency_overrides[get_ai_provider] = lambda: mock_provider
    with TestClient(app) as client:
        yield client, mock_provider, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _create_subject(client: TestClient, name: str) -> str:
    return client.post("/api/subjects", json={"name": name}).json()["id"]


def test_gemini_provider_missing_key_raises_safe_error() -> None:
    provider = GeminiProvider(api_key="", model_name="gemini-2.5-flash", timeout_seconds=10)
    assert provider.is_configured() is False
    with pytest.raises(AIProviderError) as exc:
        provider.generate(system_prompt="sys", prompt="hello")
    assert exc.value.code == "AI_NOT_CONFIGURED"
    assert exc.value.status_code == 503


def test_assistant_grounding_citations_persistence_and_isolation(env) -> None:
    client, mock_provider, SessionLocal = env

    os_id = _create_subject(client, "Operating Systems")
    db_id = _create_subject(client, "Database Systems")

    # Upload documents to separate subjects with overlapping keywords
    os_doc = client.post(
        f"/api/subjects/{os_id}/documents",
        files={
            "file": (
                "os-scheduling.txt",
                b"CPU scheduling selects the next process from the ready queue. Round Robin uses a fixed time quantum.",
                "text/plain",
            )
        },
        data={"title": "OS Scheduling Notes", "category": "Notes"},
    ).json()

    client.post(
        f"/api/subjects/{db_id}/documents",
        files={
            "file": (
                "dbms-secret.txt",
                b"SECRET_DBMS_SENTINEL: CPU scheduling note inside Database Systems.",
                "text/plain",
            )
        },
        data={"title": "DBMS Notes", "category": "Notes"},
    )

    # Status endpoint never leaks API keys
    st = client.get(f"/api/subjects/{os_id}/assistant/status").json()
    assert st == {
        "subject_id": os_id,
        "provider": "mock",
        "model": "mock-academic-1",
        "configured": True,
    }

    # Create conversation in OS
    conv = client.post(
        f"/api/subjects/{os_id}/conversations",
        json={"title": "Scheduling Q&A"},
    )
    assert conv.status_code == 201
    cid = conv.json()["id"]

    # Cross-subject conversation access must fail with 404
    assert client.get(f"/api/subjects/{db_id}/conversations/{cid}").status_code == 404
    assert (
        client.post(
            f"/api/subjects/{db_id}/conversations/{cid}/messages",
            json={"content": "Hi"},
        ).status_code
        == 404
    )

    # Ask grounded question
    mock_provider.reply = "## CPU Scheduling\nIt picks the next process from the ready queue [Source 1]."
    ask1 = client.post(
        f"/api/subjects/{os_id}/conversations/{cid}/messages",
        json={"content": "How does Round Robin CPU scheduling work?"},
    )
    assert ask1.status_code == 201
    body1 = ask1.json()
    assert "CPU Scheduling" in body1["assistant_message"]["content"]
    assert len(body1["citations"]) == 1
    c0 = body1["citations"][0]
    assert c0["document_id"] == os_doc["id"]
    assert c0["document_title"] == "OS Scheduling Notes"
    assert c0["original_filename"] == "os-scheduling.txt"
    assert c0["locator_label"] == "Paragraph 1"

    # Subject isolation: prompt MUST contain OS content and NEVER DBMS sentinel
    sent_system, sent_prompt = mock_provider.calls[-1]
    assert "PRIMARY source" in sent_system
    assert "ready queue" in sent_prompt
    assert "SECRET_DBMS_SENTINEL" not in sent_prompt

    # Continue conversation -> history passed to provider & messages ordered
    mock_provider.reply = "A smaller time quantum increases context switching overhead."
    ask2 = client.post(
        f"/api/subjects/{os_id}/conversations/{cid}/messages",
        json={"content": "What about a smaller time quantum?"},
    )
    assert ask2.status_code == 201
    assert "Recent Conversation History:" in mock_provider.calls[-1][1]

    detail = client.get(f"/api/subjects/{os_id}/conversations/{cid}").json()
    assert [m["role"] for m in detail["messages"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert len(detail["messages"][1]["citations"]) == 1

    # Empty retrieval still works gracefully (0 citations, explicit prompt note)
    mock_provider.reply = "The uploaded material does not cover photosynthesis."
    ask3 = client.post(
        f"/api/subjects/{os_id}/conversations/{cid}/messages",
        json={"content": "Explain photosynthesis chloroplast chlorophyll"},
    )
    assert ask3.status_code == 201
    assert ask3.json()["citations"] == []
    assert "No matching excerpts were found" in mock_provider.calls[-1][1]

    # Deleting OS subject cascades to conversations and messages
    assert client.delete(f"/api/subjects/{os_id}").status_code == 204
    with SessionLocal() as db:
        assert list(db.scalars(select(Conversation)).all()) == []
        assert list(db.scalars(select(ConversationMessage)).all()) == []


@pytest.mark.parametrize(
    ("code", "http_status"),
    [
        ("AI_NOT_CONFIGURED", 503),
        ("AI_AUTH_ERROR", 502),
        ("AI_RATE_LIMIT", 429),
        ("AI_TIMEOUT", 504),
        ("AI_INVALID_RESPONSE", 502),
    ],
)
def test_provider_errors_do_not_corrupt_history(env, code: str, http_status: int) -> None:
    client, mock_provider, _SessionLocal = env
    sid = _create_subject(client, "Networks")
    cid = client.post(
        f"/api/subjects/{sid}/conversations", json={"title": "Error test"}
    ).json()["id"]

    mock_provider.error = AIProviderError(code=code, message=f"Simulated {code}", status_code=http_status)
    resp = client.post(
        f"/api/subjects/{sid}/conversations/{cid}/messages",
        json={"content": "Explain TCP handshake"},
    )
    assert resp.status_code == http_status
    assert code in resp.json()["detail"]

    # Failed turn must NOT leave an unanswered user message behind
    detail = client.get(f"/api/subjects/{sid}/conversations/{cid}").json()
    assert detail["messages"] == []
