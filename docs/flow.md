# StudySpace — Execution Flow (Stage 008)

This document traces the **actual** runtime execution flow through implemented files and functions as of Stage 008.

## 1. Study Assistant Question & Answer Flow

```mermaid
sequenceDiagram
    participant UI as StudyAssistantPage.tsx
    participant Router as routers/assistant.py
    participant Svc as study_assistant_service.py
    participant FTS as search_service.py (FTS5)
    participant AI as AIProvider (GeminiProvider)
    participant DB as SQLite

    UI->>Router: POST /api/subjects/{sid}/conversations/{cid}/messages
    Router->>Router: Verify subject & conversation ownership (404 on mismatch)
    Router->>Svc: ask_in_conversation(...)
    Svc->>FTS: search_subject_chunks(subject_id, question)
    FTS-->>Svc: Bounded chunks + structured citations
    Svc->>AI: generate(system_prompt, prompt_with_sources_and_history)
    alt Provider succeeds
        AI-->>Svc: AIResponse(text, provider, model)
        Svc->>DB: Persist user_msg + assistant_msg + citations_json + retrieval_meta_json
        Router-->>UI: 201 AskResponse (messages + clickable citations)
    else Provider fails (unconfigured / timeout / rate limit / auth)
        AI-->>Router: AIProviderError(code, message, status_code)
        Router-->>UI: Safe HTTP error (no messages persisted, no fake reply)
    end
```

## 2. Citation Traceability

- Citations are generated strictly from the retrieved `document_chunks` rows returned by Stage 007 FTS5 search (`document_id`, `document_title`, `original_filename`, `chunk_id`, `segment_id`, `locator_label`, `snippet`).
- Clicking a citation chip in `StudyAssistantPage.tsx` opens `ExtractedContentPreview.tsx` for that document.


---

## Stage 009 — Academic Planner Execution Flow

```mermaid
flowchart LR
  UI["AcademicPlannerPage / PlannerSummaryCard"] --> API["frontend/src/api/planner.ts"]
  API --> Router["backend/app/routers/planner.py"]
  Router --> SubjectCheck["subject_service.get_subject_by_id"]
  Router --> Service["backend/app/services/planner_service.py"]
  Service --> DB[("SQLite: academic_tasks")]
  Service --> Urgency["classify_urgency (UTC date)"]
  Urgency --> Router
  Router --> API
  API --> UI
```

1. **Create Task:** Frontend submits `POST /api/planner/tasks` (or `POST /api/subjects/{subject_id}/tasks`). Router verifies the target subject exists (`404` otherwise), service persists `AcademicTask` (setting `completed_at` if created as `Completed`), and returns serialized `TaskResponse` with `subject_name` and `urgency`.
2. **List & Filter:** `GET /api/planner/tasks` accepts optional `subject_id`, `task_type`, `status`, `priority`, `due_from`, `due_to` (`422` if `due_from > due_to`). Tasks are sorted by `due_date ASC`, `due_time ASC NULLS LAST`, `created_at ASC`.
3. **Update / Status Transition:** `PATCH /api/planner/tasks/{task_id}` updates specified fields. Setting `status="Completed"` populates `completed_at` if unset; changing away from `Completed` clears `completed_at`.
4. **Summary & In-App Reminders:** `GET /api/planner/summary` computes real DB counts (`total_active`, `upcoming_count`, `approaching_count`, `overdue_count`, `completed_count`) and returns `next_upcoming`. The planner displays a single deduplicated reminder banner summarizing overdue and approaching (≤3 days) active tasks.
5. **Cascade Delete:** Deleting a subject deletes its `academic_tasks` rows via SQLite `ON DELETE CASCADE`.


---

## Stage 010 — Exam Mode Execution Flow

```mermaid
flowchart LR
  UI["ExamModePage.tsx"] --> API["frontend/src/api/exams.ts"]
  API --> Router["backend/app/routers/exams.py"]
  Router --> Service["backend/app/services/exam_service.py"]
  Service --> FTS["search_subject_chunks (FTS5)"]
  Service --> AI["AIProvider (GeminiProvider)"]
  Service --> DB[("SQLite: exam_sessions / questions / answers")]
```

1. **Generate Session:** `POST /api/subjects/{subject_id}/exams` validates scope against subject, retrieves subject-scoped chunks (plus PYQ presence), calls `AIProvider` for strict JSON questions, verifies source indices (never fabricating citations), marks uncovered questions `supplementary`, and persists the session + questions.
2. **Answer-Key Protection:** While a **Mock Exam** is `In Progress` (or before a **Practice** question is evaluated), `expected_answer`, `marking_rubric`, and evaluation fields are returned as `null`. `GET /results` returns `409 Conflict` for in-progress Mock Exams.
3. **Evaluation:**
   - **MCQ:** Evaluated deterministically by matching the option letter (`A`-`D`) with zero LLM cost.
   - **Short/Long Answer:** Evaluated via `AIProvider` against the stored `expected_answer` and `marking_rubric`; marks are clamped to `[0, question.marks]`.
4. **Immutability & Time Limit:** Once evaluated or submitted, answers are locked (`409 Conflict`). Timed Mock Exams reject saving new answers after expiry while still permitting `POST /submit`.
5. **Performance Tracking:** Aggregated from evaluated `ExamAnswer` records per subject. A topic is flagged weak only when `attempts >= 2` and `accuracy_pct < 60%`, with recommended subject documents listed for revision.


---

## Stage 011 — Visual Learning Execution Flow

```mermaid
flowchart LR
  UI["VisualLearningPage"] --> API["frontend/src/api/visualLearning.ts"]
  API --> Router["backend/app/routers/visual_learning.py"]
  Router --> Service["backend/app/services/visual_learning_service.py"]
  Service --> FTS["search_subject_chunks (FTS5)"]
  Service --> AI["AIProvider (GeminiProvider)"]
  Service --> DB[("SQLite: learning_resources / flashcard_progress")]
```

1. **Generate Resource:** Validates optional `unit_id`/`topic_id` against the subject, retrieves subject-scoped chunks via FTS5, calls `AIProvider` for strict JSON matching the chosen format schema, validates graph edges/nodes/branches/cards and `source_indices`, and saves to `learning_resources`.
2. **View & Interact:**
   - Explanations display structured beginner-to-detailed sections with separated supplementary notes.
   - Flowcharts & Concept Diagrams render validated `{nodes, edges}` as interactive SVG with zoom, click-to-inspect details, and step-by-step highlight.
   - Mind Maps render validated hierarchical trees with expand/collapse branches.
   - Flashcards hide backs until flipped and persist review status via `POST .../flashcards/{card_id}/progress`.


---

## Stage 012 — Assignment & Research Execution Flow

```mermaid
flowchart LR
  UI["AssignmentResearchPage"] --> API["frontend/src/api/research.ts"]
  API --> Router["backend/app/routers/research.py"]
  Router --> Service["backend/app/services/research_service.py"]
  Service --> FTS["search_subject_chunks (FTS5)"]
  Service --> Ext["ExternalSearchProvider (unconfigured fallback)"]
  Service --> AI["AIProvider (GeminiProvider)"]
  Service --> PPTX["python-pptx (.pptx export)"]
  Service --> DB[("SQLite: research_* / assignment_* / generated_artifacts")]
```

1. **Analyze Instructions:** Extracts explicit requirements and ambiguities into `assignment_requirements` (editable by the student).
2. **Research:** Internal search queries subject-scoped FTS5 chunks (`verification_status="verified"`). External search uses the replaceable `ExternalSearchProvider` interface and honestly reports when no free API is configured.
3. **Generate & Export:** Produces versioned reports (APA/IEEE), presentations (with real `python-pptx` download at `GET .../export-pptx`), speeches, debates, scripts, articles, and summaries citing only saved `[S#]` sources.
4. **Assignment Review:** Computes measurable `word_count` and compares completed work against project requirements with explicit disclaimer that feedback is qualitative, not an official grade.


---

## Stage 013 — Cross-Module Integration Flow

1. **Shared Knowledge Base:** A single uploaded subject document flows through Extraction → Chunking → FTS5 Index and is reused directly by:
   - **Study Assistant** (grounded Q&A citations)
   - **Visual Learning** (source-grounded explanations, diagrams, mind maps, flashcards)
   - **Exam Mode** (topic/unit/syllabus questions with rubric evaluation & answer-key protection)
   - **Assignment & Research** (internal FTS5 evidence alongside OpenAlex scholarly discovery)
2. **External Discovery Resilience:** When OpenAlex times out or rate-limits (`429`), `research_service.run_research` captures `ExternalSearchError` and returns an honest notice without breaking internal search or corrupting saved sources.
3. **Full Cascade Cleanup:** Deleting a subject deletes dependent units, topics, documents, extractions, chunks, conversations, learning resources, exam sessions, research projects, sources, artifacts, and academic tasks via SQLite `ON DELETE CASCADE`.


---

## Stage 014 — Subject Context Navigation Flow

- Students entering **Dashboard** see real existing subjects (or contextual first-time onboarding if empty), backend health status, and live **Academic Planner** summary.
- Clicking a subject opens `/subjects/:subjectId`, whose **Open Subject in Modules** bar routes directly to:
  - `/study-assistant?subjectId=...`
  - `/visual-learning?subjectId=...`
  - `/exam-mode?subjectId=...`
  - `/assignment-research?subjectId=...`
  - `/academic-planner`
- All target modules initialize `selectedSubjectId` from URL query parameters, preserving subject context across navigation and browser refresh.


---

## Stage 015 — Persistent URL Subject Context Flow

- Switching the active subject in **Study Assistant**, **Visual Learning**, **Exam Mode**, **Assignment & Research**, or the subject filter in **Academic Planner** updates `?subjectId=<uuid>` in the URL.
- Refreshing the browser in any module restores the exact same subject context.
- Clicking any quick-launch button inside a Subject Workspace opens the target module pre-scoped to that subject.
