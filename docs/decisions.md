# StudySpace — Architecture & Technology Decisions

This document records the significant technology, architectural, and implementation decisions made across stages.

## ADR-001: Separate `frontend/` and `backend/` Directories
Keep the React SPA in `frontend/` and the Python API in `backend/`, with shared `docs/`, `reports/`, `.gitignore`, and `.env.example` at root.

## ADR-002: React + TypeScript + Vite for Frontend
Fast HMR, transparent config, no SSR/hydration complexity.

## ADR-003: React Router (Declarative Mode)
Install `react-router` directly in declarative mode.

## ADR-004: Plain CSS with Custom Properties
Single stylesheet (`frontend/src/index.css`) with CSS variables and zero extra CSS framework dependencies.

## ADR-005: FastAPI + Uvicorn + Pydantic Settings
Python backend with automatic validation, OpenAPI docs, and environment-based config.

## ADR-006: Environment-Based Configuration & Explicit CORS
Explicit `CORS_ORIGINS` allowlist (`http://localhost:5173,http://127.0.0.1:5173`), no wildcard `*`. Exposes `Content-Disposition` for file downloads.

## ADR-007: Git Strategy
Initial grouped commit `1382ccc` covers Stages 001–004. Stage 005 changes remain uncommitted pending review.

## ADR-008: Windows `npm.cmd` Workaround
Invoke `npm.cmd` / `npx.cmd` instead of altering PowerShell execution policy.

## ADR-009: SQLite + SQLAlchemy 2.0 ORM (Stage 003)
Zero-setup local persistence with PostgreSQL portability via `DATABASE_URL`.

## ADR-010: Per-Request Session Dependency & Service Layer (Stage 003)
One SQLAlchemy `Session` per request via `get_db()`, with database logic in `backend/app/services/`.

## ADR-011: Non-Unique UUID-Keyed `subjects` Table (Stage 003)
UUID v4 string PK, indexed non-unique `name`, UTC timestamps.

## ADR-012: Subject → Unit → Topic Hierarchy (Stage 004)
Normalized `units` and `topics` tables with `ON DELETE CASCADE` and `cascade="all, delete-orphan"`.

## ADR-013: Explicit `position` Ordering & Scoped Routes (Stage 004)
Deterministic ordering (`position ASC, created_at ASC, id ASC`) and parent-scoped URLs returning `404` on mismatches.

## ADR-014: Local File Storage Abstraction (Stage 005)
- **Decision:** Store uploaded binary files on local disk at `backend/data/uploads/{subject_id}/{document_id}/{safe_filename}` (gitignored, configurable via `UPLOAD_DIR`), never inside SQLite or `frontend/public/`. Wrap file operations behind a `StorageBackend` protocol (`storage_service.py`) with `LocalStorageService` as the initial implementation.
- **Reasoning:** Zero cost, no cloud dependency during development, and allows swapping in S3/GCS/R2 later without changing the document router or service logic.
- **Trade-offs:** Local disk is not horizontally scalable across multiple backend instances; cloud storage will be needed for multi-instance production hosting.

## ADR-015: Shared Subject-Level Document Model & Category Metadata (Stage 005)
- **Decision:** Store all documents in a single `documents` table attached to `subject_id` (required), with optional `unit_id` and `topic_id`. Store `category` as structured metadata (`Syllabus`, `Notes`, `Previous Year Papers`, `Textbook / Reference Material`, `Assignments`, `Other`) rather than folder names.
- **Reasoning:** Keeps one shared document library per subject for all future modules (Study Assistant, Visual Learning, Exam Mode, Assignment & Research) without duplicating files.
- **Never expose internal paths:** API responses return `DocumentResponse` without `storage_key` or absolute server filesystem paths.

## ADR-016: Multi-Layer Upload Validation (Stage 005)
- **Decision:** Validate every upload in `file_validation.py`: filename null-byte & path-traversal rejection, allowed extension check (`.pdf`, `.docx`, `.pptx`, `.txt`), empty-file and max-size check (default 25 MB via `MAX_UPLOAD_SIZE_BYTES`), plausible client MIME check, and real file-signature/container checks (`%PDF-` header for PDF, ZIP container with `[Content_Types].xml` + `word/document.xml` or `ppt/presentation.xml` for DOCX/PPTX, valid UTF-8 with no null bytes for TXT).
- **Trade-offs:** Basic magic/container checks do not perform full antivirus scanning or deep PDF structural parsing.

## ADR-017: Deletion & Consistency Semantics (Stage 005)
- **Decision:**
  - **Upload:** Write file first → insert & commit DB row → if DB commit fails, rollback session and delete the written file.
  - **Delete document:** Delete & commit DB row first → delete physical file and empty parent directories.
  - **Delete subject:** Cascade-delete metadata rows (`ON DELETE CASCADE`) and remove the subject's upload directory via `storage.delete_subject_dir()`.
  - **Delete unit / topic:** `ON DELETE SET NULL` (plus `detach_documents_from_unit()` before unit deletion) so deleting a syllabus unit/topic preserves the student's uploaded files at the subject level without leaving a dangling `topic_id` without a `unit_id`.
- **Trade-offs:** If the process crashes in the tiny window between DB delete commit and `unlink()`, an orphaned file could remain on disk; acceptable for local dev, and easy to sweep with a cleanup job later.

## ADR-018: Separate Extraction Tables (`document_extractions` + `document_text_segments`) (Stage 006)
- **Decision:** Store extraction status and combined text in a 1:1 `document_extractions` table (`document_id` UNIQUE FK → `documents.id ON DELETE CASCADE`), and store structured location-referenced chunks in `document_text_segments` (`extraction_id` FK → `document_extractions.id ON DELETE CASCADE`).
- **Reasoning:** Keeps `documents` lightweight for normal list endpoints (which only include `extraction_status`, never large extracted text), preserves page/slide/heading/paragraph/table references for future citations and modules, and avoids duplicating extracted text across modules.

## ADR-019: Modular Pure Extractors Using `StorageBackend.read_bytes()` (Stage 006)
- **Decision:** Implement pure format-specific extractors (`pdf_extractor.py`, `docx_extractor.py`, `pptx_extractor.py`, `txt_extractor.py`) sharing `ExtractedSegment` / `ExtractionResult` / `ExtractionError` dataclasses. They accept raw bytes read via `StorageBackend.read_bytes()` and do not touch the filesystem or database directly.
- **Libraries Selected (verified via Context7):** `pypdf 7.4.2` (PDF), `python-docx 1.2.0` (`iter_inner_content()` for exact document ordering of headings/paragraphs/tables), `python-pptx 1.0.2` (slides/shapes/tables), Python stdlib UTF-8 decoder (TXT).

## ADR-020: Safe Synchronous Extraction, Re-Extraction, and Scope Limits (Stage 006)
- **Decision:** Trigger extraction synchronously right after a successful upload, catching all extraction errors so a failed extraction never invalidates the uploaded original file. On re-extraction failure of an already `completed`/`partial` document, preserve the previous valid extraction intact instead of overwriting it. Enforce a `MAX_EXTRACTED_CHARS` limit (`2,000,000`) and fail explicitly with `EXTRACTION_LIMIT_EXCEEDED` instead of silently truncating.
- **Scope:** OCR (scanned image-only PDFs), embeddings, vector stores, RAG, and AI processing are intentionally excluded from Stage 006.

## ADR-021: Derived Character-Based Chunking (`document_chunks`) (Stage 007)
- **Decision:** Keep `document_text_segments` as the authoritative extracted source, and generate derived overlapping chunks in `document_chunks` (`CHUNK_SIZE_CHARS=800`, `CHUNK_OVERLAP_CHARS=120`, configurable via environment variables). Never merge unrelated segments or documents; preserve `subject_id`, `document_id`, `extraction_id`, `segment_id`, and original `locator_type`/`locator_index`/`locator_label`.
- **Boundary strategy:** Split long segments along paragraph → newline → sentence → whitespace boundaries before falling back to hard length cuts. Segments shorter than `chunk_size_chars` remain a single chunk.

## ADR-022: Standalone SQLite FTS5 Virtual Table (`document_chunks_fts`) (Stage 007)
- **Decision:** Verified SQLite `3.50.4` includes FTS5 (`bm25()`, `snippet()`, `UNINDEXED`, `unicode61`). Use a standalone virtual table `document_chunks_fts(chunk_id UNINDEXED, subject_id UNINDEXED, document_id UNINDEXED, text, tokenize='unicode61')`.
- **Synchronization:** Delete and rebuild FTS5 rows explicitly inside the same DB transaction on chunk generation/re-chunking, extraction replacement, document deletion (`delete_fts_for_document`), and subject deletion (`delete_fts_for_subject`). Avoids fragile external-content triggers while preventing orphaned search entries.
- **Query safety & isolation:** Every search query quotes terms/phrases safely in `build_fts_query()` and strictly scopes `subject_id` across `document_chunks_fts`, `document_chunks`, and `documents`.

## ADR-023: AI Provider Abstraction & Google Gemini (`google-genai`) (Stage 008)
- **Decision:** Define a provider-agnostic `AIProvider` protocol (`services/ai/base.py`) with safe `AIProviderError` codes (`AI_NOT_CONFIGURED`, `AI_AUTH_ERROR`, `AI_RATE_LIMIT`, `AI_TIMEOUT`, `AI_INVALID_RESPONSE`, `AI_PROVIDER_ERROR`). Implement `GeminiProvider` using the official `google-genai 3.12.0` SDK selected via `AI_PROVIDER=gemini` and `GEMINI_API_KEY` (server-side only, never exposed to frontend or logged).
- **Trade-offs:** Only Gemini is implemented in Stage 008 to avoid unnecessary multi-provider complexity; new providers can be added by implementing `AIProvider` and registering in `services/ai/factory.py`.

## ADR-024: FTS5 Keyword Retrieval, Grounding Prompt & Structured Citations (Stage 008)
- **Decision:** Reuse `search_service.search_subject_chunks()` directly inside `study_assistant_service.retrieve_subject_context()` with bounded `ASSISTANT_MAX_CHUNKS=6` and `ASSISTANT_MAX_CONTEXT_CHARS=6000`. If a conversational question returns no AND-match hits, fall back to stopword-filtered keywords strictly inside the same `subject_id`. Store structured citations separately in `citations_json` (never trusting the LLM to invent citation metadata).
- **Trade-offs:** Keyword retrieval may miss synonyms or paraphrased concepts until embeddings/semantic search are added in a future stage.

## ADR-025: Subject-Scoped Conversations & Atomic Turn Persistence (Stage 008)
- **Decision:** Persist `conversations` (`subject_id` FK → `subjects.id ON DELETE CASCADE`) and `conversation_messages` (`conversation_id` FK → `conversations.id ON DELETE CASCADE`). Only persist the user + assistant messages **after** `provider.generate()` succeeds, preventing half-answered orphaned turns on provider failures.





---

## Stage 009 — Architectural Decision Records

### ADR-020: Subject-Centric `academic_tasks` Table with Cascade Deletion
- **Decision:** Store all academic tasks in `academic_tasks` with a required `subject_id` foreign key using `ON DELETE CASCADE`.
- **Reasoning:** StudySpace is subject-centric; every assignment, test, exam, or study task belongs to a subject, and deleting a subject should cleanly remove its tasks without leaving orphaned records.
- **Trade-off:** Standalone non-subject tasks are intentionally disallowed in this stage.

### ADR-021: Calendar `Date` + Optional `HH:MM` String for Deadlines
- **Decision:** Store `due_date` as a timezone-naive SQL `Date` (`YYYY-MM-DD`) and `due_time` as an optional validated `HH:MM` string, computing urgency against `datetime.now(timezone.utc).date()`.
- **Reasoning:** Avoids timezone-shift bugs where a deadline saved as midnight shifts to the previous or next day on different client/server offsets.
- **Trade-off:** Deadlines are date-based rather than full instant timestamps with per-user timezone conversion.

### ADR-022: Deduplicated In-App Deadline Reminders (No Background Jobs)
- **Decision:** Surface overdue and approaching (≤3 days) tasks via a single aggregated banner on the planner page and summary counts on the dashboard, computed on read from SQLite.
- **Reasoning:** Matches Stage 009 scope boundaries (no email, push notifications, or background job infrastructure) and prevents duplicate per-task alert banners.


---

## Stage 010 — Architectural Decision Records

### ADR-023: Server-Side Answer-Key Protection During Active Exams
- **Decision:** Omit `expected_answer`, `marking_rubric`, and evaluation details from API responses while a Mock Exam is `In Progress` (and for unevaluated Practice Mode questions). Reject `GET /results` with `409` until submission.
- **Reasoning:** Prevents accidental or client-side exposure of answers before the student finishes attempting the exam.

### ADR-024: Deterministic MCQ Grading + Rubric-Grounded Subjective Evaluation
- **Decision:** Grade MCQs deterministically via option-letter matching and evaluate Short/Long answers with the existing `AIProvider` using the stored rubric, clamping scores to `[0, marks]`.
- **Reasoning:** Eliminates unnecessary LLM cost/variance on MCQs while keeping subjective grading transparent and consistent. AI marks are explicitly labeled as estimates, not official examiner scores.

### ADR-025: Minimum Evidence Threshold for Weak-Topic Classification
- **Decision:** Classify a topic as weak only when it has at least `2` evaluated attempts and average accuracy below `60%`, and explain the reason in the UI.
- **Reasoning:** Avoids prematurely labeling a topic weak based on a single mistake.

### ADR-026: Naive SQLite UTC Timestamp Parsing in Browser Timer
- **Decision:** Normalize ISO timestamps without an explicit offset by appending `Z` before calling `Date.parse()` in the Mock Exam countdown timer.
- **Reasoning:** SQLite returns UTC timestamps without a timezone suffix; without `Z`, browsers parse them as local time and compute wrong remaining durations.


---

## Stage 011 — Architectural Decision Records

### ADR-027: Structured JSON + Native Interactive SVG/DOM Viewers (Zero Extra Dependencies)
- **Decision:** Store diagrams, mind maps, explanations, and flashcards as validated JSON and render them with native React SVG (`DiagramViewer`), collapsible DOM tree (`MindMapViewer`), and flip deck (`FlashcardViewer`).
- **Reasoning:** Avoids fragile syntax strings, heavy bundle additions, and image-generation hallucinations while providing click-to-inspect nodes, step-by-step traversal, zoom, and expand/collapse interactions.

### ADR-028: Server-Side Graph & Citation Validation
- **Decision:** Validate every AI-generated resource before persistence: drop edges referencing missing node IDs, reject empty graphs/branches/cards with `502`, and accept only `source_indices` within the actually retrieved chunk list.
- **Reasoning:** Guarantees malformed AI responses never break rendering or fabricate document citations.

### ADR-029: Persistent Per-Card Flashcard Progress
- **Decision:** Store flashcard review status in `flashcard_progress` keyed by `(resource_id, card_id)` with explicit user-triggered status updates (never auto-marked understood).
- **Reasoning:** Ensures revision progress survives browser refreshes and cascades cleanly when a resource or subject is deleted.


---

## Stage 012 — Architectural Decision Records

### ADR-030: Honest External Search Provider Abstraction
- **Decision:** Place external web search behind `ExternalSearchProvider` and default to `UnconfiguredExternalSearchProvider` rather than introducing paid APIs or brittle web scraping.
- **Reasoning:** Respects Stage 012 cost/reliability constraints, never fabricates URLs or citations, and allows plugging in a free institutional/search API later without rewriting `research_service.py`.

### ADR-031: Real PPTX Export via Existing `python-pptx`
- **Decision:** Export presentation artifacts directly to OOXML `.pptx` using the already installed `python-pptx` library (`1.0.2`), including title slide, bullet slides, and speaker notes.
- **Reasoning:** Zero new dependencies and produces a verified, valid PowerPoint file (`PK` header, tested in both pytest and live curl/API verification).

### ADR-032: Measurable Checks Separated from AI-Assisted Review Feedback
- **Decision:** Compute `word_count` deterministically in Python and clearly distinguish it from qualitative AI checklist assessments, with an explicit disclaimer that reviews are not official grades.
- **Reasoning:** Keeps assignment review transparent and honest.


---

## Stage 013 — Architectural Decision Records

### ADR-033: OpenAlex as Default Free External Scholarly Search Provider
- **Decision:** Implement `OpenAlexExternalSearchProvider` behind `ExternalSearchProvider` as the default external discovery backend.
- **Reasoning:** OpenAlex is free, requires no API key, returns genuine peer-reviewed metadata/DOIs legally, and requires no brittle HTML scraping.
- **Safeguards:** Always tags discovered items `discovered_not_reviewed`, validates `http://`/`https://` URLs, reconstructs excerpts cleanly from `abstract_inverted_index`, and isolates failures via `ExternalSearchError`.

### ADR-034: Document-Oriented Artifact Editor & Real DOCX Export
- **Decision:** Replace raw JSON preview with `ArtifactEditor.tsx` and add OOXML `.docx` export via the existing `python-docx` dependency.
- **Reasoning:** Gives students readable, editable sections/slides and genuine Word/PowerPoint exports with zero new dependencies.


---

## Stage 014 — Architectural Decision Records

### ADR-035: URL Query-Based Subject Context Propagation
- **Decision:** Pass active subject context between `SubjectDetailPage` and modules via `?subjectId=<uuid>` query parameters rather than introducing a global client state store.
- **Reasoning:** Keeps links shareable/bookmarkable, survives browser refreshes cleanly, and avoids adding state-management dependencies.

### ADR-036: Contextual Empty-State Guidance Over Mandatory Onboarding Wizard
- **Decision:** Guide first-time users with an unobtrusive checklist inside the Dashboard's **Your Subjects** card when `subjects.length === 0`.
- **Reasoning:** Zero fake sample records, no unnecessary profile/registration friction, and immediate access to subject creation.


---

## Stage 015 — Architectural Decision Records

### ADR-037: Desktop-First Single-User Local Scope
- **Decision:** Keep StudySpace focused on local, single-user desktop workflows (`1440×900` and `1280×800`) without authentication, multi-tenancy, or mobile-specific complexity.
- **Reasoning:** Matches the actual personal-use goal and keeps the codebase simple, fast, and easy to maintain.

### ADR-038: Two-Way URL Query Synchronization for Subject Context
- **Decision:** Synchronize `?subjectId=<uuid>` both on initial read and on every subject dropdown change across all five modules.
- **Reasoning:** Eliminates context loss when refreshing the browser after switching subjects.


### ADR-039: Desktop-Only Development and Testing Policy
- **Decision:** Design, develop, and test StudySpace **exclusively for desktop PC browsers**. Do not implement, maintain, or test mobile or tablet layouts, and do not spend effort on phone/tablet responsive breakpoints.
- **Reasoning:** Explicitly confirmed by the user for this personal local desktop academic workspace.
