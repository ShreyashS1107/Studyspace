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
