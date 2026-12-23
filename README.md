# StudySpace

StudySpace is a **subject-centric local AI academic platform**. You upload your course materials once under a subject—syllabus, notes, textbooks, and previous-year papers—and reuse that shared knowledge base across every module.

> **Important:** StudySpace is designed for **local, single-user use exclusively on desktop PC browsers** (no mobile or tablet layouts/testing). It does **not** include user authentication, multi-tenant access control, email/push notifications, or external calendar sync.

---

## Core Modules

1. **My Subjects & Shared Knowledge Base** (`/subjects`, `/subjects/:subjectId`)
   - Subject CRUD, syllabus units & topics, document upload/download (PDF, DOCX, PPTX, TXT up to 25 MB).
   - Automatic text extraction (`pypdf`, `python-docx`, `python-pptx`, UTF-8 TXT), segment-preserving chunking, and local **SQLite FTS5** keyword search.
2. **Study Assistant** (`/study-assistant`)
   - Subject-isolated conversational Q&A grounded in your uploaded documents with clickable source citations.
3. **Visual Learning** (`/visual-learning`)
   - Generates structured **Concept Explanations**, interactive SVG **Flowcharts** and **Concept Diagrams**, collapsible **Mind Maps**, and persistent **Flashcards** (flip, shuffle, Understood / Needs Revision tracking).
4. **Assignment & Research** (`/assignment-research`)
   - Extracts editable requirements from assignment instructions.
   - Combines internal FTS5 evidence with free, no-key **OpenAlex** scholarly discovery (discovered sources are always labeled `discovered_not_reviewed`).
   - Generates reports, presentations, speeches, debates, scripts, articles, and summaries.
   - Document-oriented artifact editor with real **DOCX** (`python-docx`) and **PPTX** (`python-pptx`) exports.
   - Requirement-by-requirement assignment review with deterministic word counts.
5. **Exam Mode** (`/exam-mode`)
   - Topic-wise, unit-wise, and full-syllabus **Practice** and timed **Mock Exams**.
   - Server-side answer-key protection during active mock exams.
   - Deterministic MCQ grading and rubric-grounded AI evaluation for short/long answers (estimates, not official examiner marks).
   - Topic-wise performance tracking and weak-topic identification (`>= 2` attempts and `< 60%` accuracy).
6. **Academic Planner** (`/academic-planner`)
   - Subject-linked tasks, assignments, tests, exams, and projects.
   - **Upcoming**, **Calendar** (monthly grid + date inspector), and **Completed** views with filters and deduplicated in-app deadline reminders.
   - Summary card integrated into the main Dashboard.

---

## Technology Stack

- **Frontend:** React 19, TypeScript, Vite, React Router (`frontend/`)
- **Backend:** Python 3.14, FastAPI, Uvicorn, SQLAlchemy 2.0 (`backend/`)
- **Database & Search:** SQLite with `PRAGMA foreign_keys=ON` and **FTS5** full-text search
- **Document Processing:** `pypdf`, `python-docx`, `python-pptx`, Python stdlib
- **AI Provider:** Google Gemini via `google-genai` SDK behind a replaceable `AIProvider` interface (default model: `gemini-3.5-flash-lite`)
- **External Research:** OpenAlex API (free, no API key required) behind `ExternalSearchProvider`
- **Testing:** `pytest` + `httpx` (backend), `oxlint` + `tsc` + Vite build (frontend), Playwright MCP (browser E2E)

---

## Prerequisites

- **Python 3.11+** (tested on Python 3.14.7)
- **Node.js 20+** and `npm`
- Optional: A Google AI Studio **Gemini API key** (required for AI generation features; subjects, syllabus, documents, FTS5 search, and Academic Planner work without an API key)

---

## Local Setup

### 1. Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

Create `backend/.env` (gitignored — copy variable names from the root `.env.example`):

```env
BACKEND_HOST=127.0.0.1
BACKEND_PORT=8000
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
DATABASE_URL=sqlite:///./data/studyspace.db
UPLOAD_DIR=./data/uploads
AI_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
AI_TIMEOUT_SECONDS=30
```

Start the FastAPI backend:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

API health check: `http://127.0.0.1:8000/api/health`
Interactive API docs: `http://127.0.0.1:8000/docs`

### 2. Frontend

In a second terminal:

```powershell
cd frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173` in your browser.

---

## Storage Locations

- **SQLite database:** `backend/data/studyspace.db` (gitignored; tables created automatically on startup)
- **Uploaded documents:** `backend/data/uploads/{subject_id}/{document_id}/` (gitignored)

---

## Running Tests & Checks

### Backend (`pytest`)

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

Uses isolated temporary SQLite databases, temporary upload directories, and deterministic mock AI/external-search providers. Never modifies your local database.

### Frontend Build & Lint

```powershell
cd frontend
npm.cmd run build
npm.cmd run lint
```

---

## Troubleshooting

- **AI features return "not configured" (`503`):** Ensure `GEMINI_API_KEY` is set in `backend/.env` and restart the Uvicorn server.
- **PowerShell blocks `npm.ps1`:** Use `npm.cmd` and `npx.cmd` instead of `npm` / `npx`.
- **Dashboard shows "Disconnected":** Confirm the backend is running on `http://127.0.0.1:8000` and that `CORS_ORIGINS` includes your frontend URL.
- **OpenAlex external search returns a timeout or rate-limit notice:** Internal FTS5 subject search still succeeds; retry external discovery shortly or add verified URLs manually.
- **Scanned/image-only PDF extracts empty text:** OCR is intentionally not included in this version; upload text-based PDFs, DOCX, PPTX, or TXT files.

---

## Current Limitations

- **Desktop PC browsers only:** Designed, developed, and tested exclusively for desktop PC browsers; no mobile or tablet layouts or responsive breakpoints are maintained.
- **Local single-user only:** No authentication, user accounts, or multi-user authorization.
- **No OCR:** Image-only scanned PDFs do not yield extracted text.
- **Keyword retrieval (FTS5):** No vector embeddings or semantic search.
- **AI estimates:** Subjective exam scores and assignment reviews are AI-assisted estimates, not official examiner marks.
- **OpenAlex review status:** Discovered scholarly papers are labeled `discovered_not_reviewed` and should be reviewed directly before formal citation.
- **No external integrations:** No Google Calendar, Outlook, Teams, email, or push notifications.

---

## Documentation

- [Architecture](docs/architecture.md)
- [Execution Flow](docs/flow.md)
- [Architectural Decisions (ADRs)](docs/decisions.md)
- Stage verification reports: `reports/stage-001.json` through `reports/stage-015.json`
