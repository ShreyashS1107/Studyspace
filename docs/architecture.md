# StudySpace — Current Architecture (Stage 004)

This document describes the **currently implemented** architecture of StudySpace as of **Stage 004**. Document uploads, PDF/OCR extraction, RAG, AI chat, exam/assignment generation, and authentication are not implemented yet.

## High-Level View

```mermaid
flowchart LR
    Browser["Browser"] --> Frontend["React + Vite SPA (frontend/, :5173)"]
    Frontend -- "REST JSON (CORS)" --> Routers["FastAPI Routers (health, subjects, syllabus)"]
    Routers --> Services["Services (subject_service, syllabus_service)"]
    Services --> Session["SQLAlchemy Session (get_db)"]
    Session --> DB[("SQLite: backend/data/studyspace.db")]
```

## Entity Relationship Diagram

```mermaid
erDiagram
    SUBJECT ||--o{ UNIT : "has (CASCADE)"
    UNIT ||--o{ TOPIC : "has (CASCADE)"

    SUBJECT {
        string id PK "UUID v4"
        string name "NOT NULL, non-unique"
        text description "NULL"
        datetime created_at
        datetime updated_at
    }
    UNIT {
        string id PK "UUID v4"
        string subject_id FK "-> subjects.id"
        string title "NOT NULL"
        text description "NULL"
        int position "NOT NULL, >= 0"
        datetime created_at
        datetime updated_at
    }
    TOPIC {
        string id PK "UUID v4"
        string unit_id FK "-> units.id"
        string title "NOT NULL"
        text description "NULL"
        int position "NOT NULL, >= 0"
        datetime created_at
        datetime updated_at
    }
```

## Directory Structure

```text
collegeai/
├── backend/
│   ├── data/studyspace.db             # Gitignored SQLite database
│   ├── requirements.txt
│   ├── tests/
│   │   ├── test_subjects.py           # Subject CRUD, validation, CORS tests
│   │   └── test_syllabus.py           # Unit/Topic CRUD, scoping, cascade tests
│   └── app/
│       ├── main.py                    # Lifespan, CORS, error handlers, routers
│       ├── config.py                  # Settings (incl. DATABASE_URL)
│       ├── database.py                # Engine, Base, SessionLocal, get_db()
│       ├── schemas.py                 # Pydantic schemas for Health/Subject/Unit/Topic
│       ├── models/
│       │   ├── __init__.py
│       │   ├── subject.py             # Subject ORM model
│       │   ├── unit.py                # Unit ORM model
│       │   └── topic.py               # Topic ORM model
│       ├── services/
│       │   ├── subject_service.py     # Subject DB operations
│       │   └── syllabus_service.py    # Unit & Topic DB operations
│       └── routers/
│           ├── health.py              # GET /api/health
│           ├── subjects.py            # /api/subjects CRUD
│           └── syllabus.py            # /api/subjects/{id}/units/... CRUD
├── docs/
│   ├── architecture.md
│   ├── decisions.md
│   └── flow.md
├── frontend/
│   └── src/
│       ├── api/
│       │   ├── health.ts
│       │   ├── subjects.ts
│       │   └── syllabus.ts            # Typed Unit & Topic API client
│       ├── components/
│       │   ├── AppLayout.tsx
│       │   ├── BackendStatus.tsx
│       │   └── SyllabusSection.tsx    # Units/topics CRUD + expand/collapse UI
│       └── pages/
│           ├── DashboardPage.tsx
│           ├── SubjectsPage.tsx
│           ├── SubjectDetailPage.tsx  # Subject Workspace (details + SyllabusSection)
│           └── PlaceholderPage.tsx
└── reports/
    ├── stage-001.json
    ├── stage-002.json
    ├── stage-003.json
    ├── stage-004.json
    └── screenshots/
```

## Syllabus API Endpoints

| Method | Path | Purpose | Status Codes |
| --- | --- | --- | --- |
| `POST` | `/api/subjects/{subject_id}/units` | Create unit | `201`, `404`, `422` |
| `GET` | `/api/subjects/{subject_id}/units` | List units (ordered) | `200`, `404` |
| `GET` | `/api/subjects/{subject_id}/units/{unit_id}` | Get unit (scoped) | `200`, `404` |
| `PATCH` | `/api/subjects/{subject_id}/units/{unit_id}` | Update unit / order | `200`, `404`, `422` |
| `DELETE` | `/api/subjects/{subject_id}/units/{unit_id}` | Delete unit + topics | `204`, `404` |
| `POST` | `/api/subjects/{subject_id}/units/{unit_id}/topics` | Create topic | `201`, `404`, `422` |
| `GET` | `/api/subjects/{subject_id}/units/{unit_id}/topics` | List topics (ordered) | `200`, `404` |
| `GET` | `/api/subjects/{subject_id}/units/{unit_id}/topics/{topic_id}` | Get topic (scoped) | `200`, `404` |
| `PATCH` | `/api/subjects/{subject_id}/units/{unit_id}/topics/{topic_id}` | Update topic / order | `200`, `404`, `422` |
| `DELETE` | `/api/subjects/{subject_id}/units/{unit_id}/topics/{topic_id}` | Delete topic | `204`, `404` |
