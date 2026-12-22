# StudySpace — Current Architecture (Stage 008)

This document describes the **currently implemented** architecture of StudySpace as of **Stage 008**. Visual Learning, Assignment & Research, Exam Mode, Academic Planner, embeddings, vector databases, authentication, and background queues are not implemented yet.

## High-Level Flow

```mermaid
flowchart LR
    UI["StudyAssistantPage.tsx"] --> Router["routers/assistant.py"]
    Router --> Svc["study_assistant_service.py"]
    Svc --> Search["search_service.search_subject_chunks() (FTS5)"]
    Svc --> Provider["AIProvider (GeminiProvider / google-genai)"]
    Svc --> DB[("SQLite: conversations & conversation_messages")]
```

## Stage 008 Additions

| File | Responsibility |
| --- | --- |
| `backend/app/services/ai/base.py` | `AIProvider` protocol, `AIResponse`, and `AIProviderError`. |
| `backend/app/services/ai/gemini_provider.py` | `GeminiProvider` using `google-genai` (`HttpOptions(timeout=...)`, `GenerateContentConfig(system_instruction=...)`), safe error mapping. |
| `backend/app/services/ai/factory.py` | `get_ai_provider()` FastAPI dependency driven by `AI_PROVIDER`. |
| `backend/app/models/conversation.py` | `Conversation` and `ConversationMessage` ORM models (`ON DELETE CASCADE`). |
| `backend/app/services/study_assistant_service.py` | Grounded retrieval reusing Stage 007 FTS5 search, prompt builder with `SYSTEM_PROMPT`, conversation CRUD, and atomic turn persistence. |
| `backend/app/routers/assistant.py` | `/assistant/status`, `/conversations`, `/conversations/{id}`, `/conversations/{id}/messages`, and delete endpoints. |
| `frontend/src/api/assistant.ts` | Typed Study Assistant API client. |
| `frontend/src/pages/StudyAssistantPage.tsx` | Subject-scoped chat interface, conversation history, provider status badge, clickable citation chips opening `ExtractedContentPreview`. |

## Study Assistant API Endpoints

| Method | Path | Purpose | Status Codes |
| --- | --- | --- | --- |
| `GET` | `/api/subjects/{subject_id}/assistant/status` | Non-sensitive provider/model/configured status | `200`, `404` |
| `POST` | `/api/subjects/{subject_id}/conversations` | Create subject-scoped conversation | `201`, `404`, `422` |
| `GET` | `/api/subjects/{subject_id}/conversations` | List conversations for subject | `200`, `404` |
| `GET` | `/api/subjects/{subject_id}/conversations/{conversation_id}` | Conversation metadata + ordered messages + citations | `200`, `404` |
| `POST` | `/api/subjects/{subject_id}/conversations/{conversation_id}/messages` | Retrieve context, call AI provider, return answer + citations | `201`, `404`, `422`, `429`, `502`, `503`, `504` |
| `DELETE` | `/api/subjects/{subject_id}/conversations/{conversation_id}` | Delete conversation and messages | `204`, `404` |


---

## Stage 009 — Academic Planner

### Database Model: `academic_tasks` (`backend/app/models/task.py`)

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `String(36)` PK | UUID v4 |
| `subject_id` | `String(36)` FK | References `subjects.id` (`ON DELETE CASCADE`), indexed |
| `title` | `String(200)` | Required, non-blank |
| `description` | `Text` nullable | Optional notes/instructions |
| `task_type` | `String(30)` | `Assignment`, `Test`, `Exam`, `Study Task`, `Project`, `Other` |
| `due_date` | `Date` | Calendar date (`YYYY-MM-DD`), indexed |
| `due_time` | `String(5)` nullable | Optional `HH:MM` (24-hour validated) |
| `status` | `String(20)` | `Pending`, `In Progress`, `Completed` |
| `priority` | `String(10)` | `Low`, `Medium`, `High` |
| `created_at` | `DateTime(timezone=True)` | Creation timestamp |
| `updated_at` | `DateTime(timezone=True)` | Last update timestamp |
| `completed_at` | `DateTime(timezone=True)` nullable | Set when transitioning to `Completed`, cleared on reopen |

### Backend Layers

- **Router:** `backend/app/routers/planner.py` — thin handlers for global (`/api/planner/*`) and subject-scoped (`/api/subjects/{subject_id}/tasks`) endpoints.
- **Service:** `backend/app/services/planner_service.py` — urgency classification (`overdue`, `due_today`, `approaching` ≤3 days, `upcoming`, `completed`), filtering, deterministic sorting, summary aggregation, and `completed_at` lifecycle.
- **Schemas:** `backend/app/schemas.py` — `TaskCreateBase`, `TaskCreate`, `TaskUpdate`, `TaskResponse` (includes `subject_name` and `urgency`), and `PlannerSummaryResponse`.

### Frontend Components

- `frontend/src/api/planner.ts` — typed `fetch` client for planner endpoints.
- `frontend/src/pages/AcademicPlannerPage.tsx` — overview counts, deduplicated in-app urgency reminder banner, add/edit form, filters + Clear Filters, **Upcoming** / **Calendar** / **Completed** views, loading/empty/error/retry states.
- `frontend/src/components/PlannerSummaryCard.tsx` — compact summary mounted on `DashboardPage.tsx`.


---

## Stage 010 — Exam Mode

### Database Models (`backend/app/models/exam.py`)

- **`exam_sessions`** (`ExamSession`): subject-scoped session with `mode` (`Practice` | `Mock Exam`), `scope_type` (`topic` | `unit` | `full_syllabus`), `difficulty`, `question_count`, `total_marks`, optional `time_limit_minutes`, `status` (`In Progress` | `Submitted` | `Evaluated` | `Abandoned`), `material_notice`, timestamps.
- **`exam_questions`** (`ExamQuestion`): ordered questions linked to `exam_sessions` (`ON DELETE CASCADE`), storing `question_type` (`MCQ` | `Short Answer` | `Long Answer`), `options_json`, `marks`, `difficulty`, `grounding_type` (`material_grounded` | `supplementary`), `expected_answer`, `marking_rubric`, `source_references_json`, optional `unit_id`/`topic_id`, and `topic_label`.
- **`exam_answers`** (`ExamAnswer`): one-to-one with `exam_questions` (`ON DELETE CASCADE`), storing `student_answer`, `marks_awarded`, `evaluation_feedback`, `missing_key_points_json`, `suggested_improvements`, `submitted_at`, and `evaluated_at`.

### Backend Layers

- **Service:** `backend/app/services/exam_service.py` — scope validation, FTS5 retrieval (reusing `search_subject_chunks`), PYQ awareness, Gemini JSON question generation (reusing `AIProvider`), deterministic MCQ scoring, rubric-based AI evaluation for Short/Long answers, answer-key protection, time-limit enforcement, and topic-wise performance / weak-topic detection.
- **Router:** `backend/app/routers/exams.py` — mounted at `/api/subjects/{subject_id}/exams`.

### Frontend

- `frontend/src/api/exams.ts` — typed API client.
- `frontend/src/pages/ExamModePage.tsx` — dashboard, configuration, active exam view (with URL-backed refresh recovery & UTC-safe countdown timer), and results view.


---

## Stage 011 — Visual Learning

### Database Models (`backend/app/models/learning.py`)

- **`learning_resources`** (`LearningResource`): subject-scoped generated learning material (`concept_explanation`, `flowchart`, `concept_diagram`, `mind_map`, `flashcards`), optional `unit_id`/`topic_id`, `complexity`, validated `content_json`, verified `source_references_json`, `grounding_type`, and `material_notice`.
- **`flashcard_progress`** (`FlashcardProgress`): tracks per-card `review_status` (`new` | `understood` | `needs_revision`), `review_count`, and `last_reviewed_at` with unique constraint `(resource_id, card_id)` and `ON DELETE CASCADE`.

### Backend Layers

- **Service:** `backend/app/services/visual_learning_service.py` — reuses `search_subject_chunks` and `AIProvider`, validates strict JSON schemas for all 5 formats (drops dangling graph edges, filters invalid `source_indices`), persists resources and flashcard progress.
- **Router:** `backend/app/routers/visual_learning.py` — mounted at `/api/subjects/{subject_id}/learning`.

### Frontend Viewers (Zero New Dependencies)

- `frontend/src/api/visualLearning.ts` — typed API client.
- `frontend/src/components/DiagramViewer.tsx` — interactive SVG flowchart & concept diagram renderer with zoom, node inspector, and step-by-step highlight.
- `frontend/src/components/MindMapViewer.tsx` — collapsible hierarchical mind map viewer with zoom.
- `frontend/src/components/FlashcardViewer.tsx` — flip deck with shuffle, prev/next, hidden answers until flipped, and persisted Understood / Needs Revision tracking.
- `frontend/src/pages/VisualLearningPage.tsx` — dashboard, generator form, format filter, and viewer switcher.


---

## Stage 012 — Assignment & Research

### Database Models (`backend/app/models/research.py`)

- **`research_projects`** (`ResearchProject`): subject-scoped project with `project_type`, `instructions_text`, optional `instructions_doc_id`, `analysis_json`, and `status`.
- **`assignment_requirements`** (`AssignmentRequirement`): editable checklist extracted from instructions (`completion_status`: `pending` | `partial` | `satisfied`).
- **`research_sources`** (`ResearchSource`): `Internal` (verified from uploaded subject documents) or `External` (honestly labeled `discovered_not_reviewed` when added manually/via search).
- **`research_notes`** (`ResearchNote`): findings, syntheses, quotes, or outlines optionally linked to a source.
- **`generated_artifacts`** (`GeneratedArtifact`): versioned JSON for `report`, `presentation`, `speech`, `debate`, `script`, `article`, `summary`.
- **`assignment_reviews`** (`AssignmentReview`): measured `word_count` plus AI-assisted requirement checklist review.

### Backend Layers

- **External Search Abstraction:** `backend/app/services/external_search.py` (`ExternalSearchProvider` protocol + honest `UnconfiguredExternalSearchProvider` fallback — zero paid APIs, zero brittle scraping, zero fabricated URLs).
- **Service:** `backend/app/services/research_service.py` — reuses FTS5 `search_subject_chunks`, `AIProvider`, and `python-pptx` for real OOXML `.pptx` export.
- **Router:** `backend/app/routers/research.py` mounted at `/api/subjects/{subject_id}/research`.

### Frontend

- `frontend/src/api/research.ts` — typed API client including PPTX export URL builder.
- `frontend/src/pages/AssignmentResearchPage.tsx` — dashboard + 4-tab project workspace (**Instructions**, **Research & Sources**, **Reports & Slides**, **Assignment Review**).
- All 6 StudySpace modules are now implemented; placeholder routes and `"Soon"` badges have been removed from `App.tsx`, `AppLayout.tsx`, and `DashboardPage.tsx`.


---

## Stage 013 — Integration, OpenAlex, DOCX Export & Reliability Audit

- **External Scholarly Discovery:** `backend/app/services/external_search.py` now defaults to `OpenAlexExternalSearchProvider` (free, no API key, `https://api.openalex.org/works`). Discovered sources are always labeled `discovered_not_reviewed` and validated to use `http://`/`https://` URLs. `UnconfiguredExternalSearchProvider` remains available as an explicit fallback.
- **Document-Oriented Artifact Editor:** `frontend/src/components/ArtifactEditor.tsx` replaces raw JSON preview in `AssignmentResearchPage.tsx` with structured, editable sections (title, abstract, headings, paragraphs) and slides (title, bullets, speaker notes), persisting changes via `PATCH` (version bump).
- **DOCX & PPTX Exports:** Added `GET /api/subjects/{subject_id}/research/projects/{project_id}/artifacts/{artifact_id}/export-docx` using `python-docx 1.2.0` alongside existing `export-pptx` using `python-pptx 1.0.2`.
- **Clean Test Suite:** Replaced deprecated `HTTP_422_UNPROCESSABLE_ENTITY` in `backend/app/services/document_service.py` with `HTTP_422_UNPROCESSABLE_CONTENT`, achieving **38 passed, 0 warnings**.
- **Single-User Local Security Notes:** `backend/.env` is gitignored; zero API keys exist in `frontend/src/`. Because authentication is intentionally deferred, StudySpace is suited for local single-user academic use only.


---

## Stage 014 — Product Completion, UX Refinement & Release Readiness

- **Design System & Consistency:** Defined missing `.btn-primary`, `.btn-secondary`, and `.btn-danger` classes in `frontend/src/index.css` plus global `:focus-visible` keyboard focus outlines. Removed unused starter files (`PlaceholderPage.tsx`, `App.css`, `assets/hero.png`, `assets/react.svg`, `assets/vite.svg`).
- **Dashboard & First-Time UX:** `DashboardPage.tsx` now displays live subjects (loaded from `/api/subjects`), a direct **Manage Subjects** CTA, and an unobtrusive getting-started guide when no subjects exist (no fake data or mandatory wizard).
- **Subject Context Propagation:** Added `?subjectId=...` URL hydration to `StudyAssistantPage.tsx`, `VisualLearningPage.tsx`, and `AssignmentResearchPage.tsx` (matching `ExamModePage.tsx`) and a **Open Subject in Modules** quick-launch bar on `SubjectDetailPage.tsx`.
- **Documentation & Setup:** Added comprehensive root-level `README.md` covering setup, env vars, storage locations, testing, troubleshooting, and explicit local single-user limitations.


---

## Stage 015 — Desktop-First Personal Workflow Validation & Final Polish

- **Project Scope Confirmation:** StudySpace is a **personal, local, single-user, desktop-first** academic workspace (`1440×900` and `1280×800` validated). No authentication, multi-user infrastructure, SaaS deployment, or phone-specific optimization is planned.
- **Subject Context Consistency:** All 5 modules (`StudyAssistantPage`, `VisualLearningPage`, `ExamModePage`, `AssignmentResearchPage`, and `AcademicPlannerPage`) now both **read** and **write** `?subjectId=` URL query parameters so refreshing a module or jumping from `SubjectDetailPage` preserves subject context reliably.
- **Desktop Polish:** Fixed `Syllabus (1 unit)` / `(N units)` pluralization in `SyllabusSection.tsx`.
