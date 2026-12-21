# StudySpace — Architecture & Technology Decisions

This document records the significant technology, architectural, and implementation decisions made across stages.

## ADR-001: Separate `frontend/` and `backend/` Directories
- **Decision:** Keep the React SPA in `frontend/` and the Python API in `backend/`, with shared `docs/`, `reports/`, `.gitignore`, and `.env.example` at root.

## ADR-002: React + TypeScript + Vite for Frontend
- **Decision:** Use React, TypeScript, and Vite for fast HMR and transparent config.

## ADR-003: React Router (Declarative Mode)
- **Decision:** Use `react-router` directly in declarative mode (`BrowserRouter`, `Routes`, `Route`, `NavLink`, `Outlet`).

## ADR-004: Plain CSS with Custom Properties
- **Decision:** Single stylesheet (`frontend/src/index.css`) with CSS variables and zero extra CSS framework dependencies.

## ADR-005: FastAPI + Uvicorn + Pydantic Settings
- **Decision:** Use FastAPI served by Uvicorn with `pydantic-settings` for environment-based configuration.

## ADR-006: Environment-Based Configuration & Explicit CORS
- **Decision:** Explicit comma-separated `CORS_ORIGINS` allowlist (`http://localhost:5173,http://127.0.0.1:5173`), no wildcard `*` origins. Methods allowed: `GET`, `POST`, `PATCH`, `DELETE`, `OPTIONS`.

## ADR-007: Git Initialization & Deferred Commit Strategy
- **Decision:** Initialize Git with `.gitignore` and `.env.example`; defer initial commit until ~4–5 completed stages.

## ADR-008: Windows `npm.cmd` Workaround
- **Decision:** Invoke `npm.cmd` / `npx.cmd` instead of changing system PowerShell execution policy.

## ADR-009: SQLite + SQLAlchemy 2.0 ORM (Stage 003)
- **Decision:** Use SQLite (`backend/data/studyspace.db`, gitignored) via SQLAlchemy 2.0 (`DeclarativeBase`, `Mapped`, `mapped_column`, `sessionmaker`), keeping PostgreSQL migration straightforward by gating SQLite-specific flags behind `database_url.startswith("sqlite")`.

## ADR-010: Per-Request Session Dependency & Service Layer (Stage 003)
- **Decision:** Inject one SQLAlchemy `Session` per request via `get_db()` and place all database logic in `backend/app/services/`.

## ADR-011: Non-Unique UUID-Keyed `subjects` Table (Stage 003)
- **Decision:** String UUID v4 primary key, indexed non-unique `name`, optional `description`, UTC timestamps.

## ADR-012: Subject → Unit → Topic Hierarchy with Cascading Deletes (Stage 004)
- **Decision:** Model syllabus structure directly as two normalized relational tables:
  - `units` (`subject_id` FK → `subjects.id ON DELETE CASCADE`)
  - `topics` (`unit_id` FK → `units.id ON DELETE CASCADE`)
  - Both SQLAlchemy relationships declare `cascade="all, delete-orphan"` and `passive_deletes=True`, paired with SQLite `PRAGMA foreign_keys=ON`.
- **Reasoning:**
  - Keeps `Subject` as the single canonical parent entity for future modules (Study Assistant, Visual Learning, Assignment & Research, Exam Mode, Academic Planner) instead of duplicating syllabus data per module.
  - Deleting a subject automatically removes its units and topics; deleting a unit removes its topics — zero orphans.
  - Future resources (documents, notes, papers, assignments) can attach nullable foreign keys to `subject_id`, `unit_id`, and/or `topic_id`.
- **Alternatives Considered:**
  - *JSON blob column on `subjects`:* Simpler initially, but cannot enforce foreign keys or attach documents/questions cleanly to individual units/topics later.
  - *Separate `syllabi` intermediary table:* Adds a 1:1 join with no current requirement; can be introduced later if multiple syllabus versions per subject are needed.
- **Trade-offs:** Loading a full subject syllabus currently fetches units and each unit's topics in separate `GET` calls from the frontend (`Promise.all`). That is simple and reuses exact REST endpoints, and can later be supplemented with an aggregated endpoint if a subject grows very large.

## ADR-013: Explicit Integer `position` Ordering & Scoped Routes (Stage 004)
- **Decision:**
  - Give both `units` and `topics` an indexed integer `position` field (`>= 0`). When omitted on create, `syllabus_service.py` assigns `max(position) + 1` (or `0`). Ordering is always deterministic (`position ASC, created_at ASC, id ASC`).
  - Nest endpoints under `/api/subjects/{subject_id}/units/...` and verify ownership in the service/router layer (`Unit.subject_id == subject_id`, `Topic.unit_id == unit_id`), returning `404` on mismatches to prevent cross-subject or cross-unit access.
- **Trade-offs:** Manual reordering updates individual records via `PATCH` rather than a dedicated bulk reorder endpoint.
