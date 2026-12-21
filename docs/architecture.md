# StudySpace — Current Architecture (Stage 005)

This document describes the **currently implemented** architecture of StudySpace as of **Stage 005**. PDF text extraction, OCR, embeddings, vector databases, RAG, AI chat, exam/assignment generation, cloud storage, and authentication are not implemented yet.

## High-Level View

```mermaid
flowchart LR
    Browser["Browser"] --> Frontend["React + Vite SPA (frontend/, :5173)"]
    Frontend -- "REST / Multipart (CORS)" --> Routers["FastAPI Routers (health, subjects, syllabus, documents)"]
    Routers --> Services["Services (subject, syllabus, document, file_validation)"]
    Services --> DB[("SQLite: backend/data/studyspace.db")]
    Services --> Storage["LocalStorageService (StorageBackend)"]
    Storage --> Disk[("backend/data/uploads/{subject_id}/{document_id}/")]
```

## Entity Relationship Diagram

```mermaid
erDiagram
    SUBJECT ||--o{ UNIT : "has (CASCADE)"
    UNIT ||--o{ TOPIC : "has (CASCADE)"
    SUBJECT ||--o{ DOCUMENT : "owns (CASCADE)"
    UNIT |o--o{ DOCUMENT : "optional (SET NULL)"
    TOPIC |o--o{ DOCUMENT : "optional (SET NULL)"

    DOCUMENT {
        string id PK "UUID v4"
        string subject_id FK "-> subjects.id"
        string unit_id FK "NULL -> units.id"
        string topic_id FK "NULL -> topics.id"
        string title "NOT NULL"
        string original_filename "NOT NULL"
        string storage_key "UNIQUE, internal only"
        string file_extension ".pdf/.docx/.pptx/.txt"
        string mime_type "canonical validated MIME"
        int file_size "bytes"
        string category "6 supported categories"
        text description "NULL"
        datetime created_at
        datetime updated_at
    }
```

## Backend Responsibilities (Stage 005 Additions)

| File | Responsibility |
| --- | --- |
| `backend/app/models/document.py` | `Document` ORM model and `DOCUMENT_CATEGORIES` constant. |
| `backend/app/services/file_validation.py` | Filename sanitization, path-traversal checks, extension/size/MIME/signature/container validation. |
| `backend/app/services/storage_service.py` | `StorageBackend` protocol and `LocalStorageService` with safe path resolution and directory cleanup. |
| `backend/app/services/document_service.py` | Relationship checks (`topic` requires `unit`), upload rollback cleanup, filtered listing, metadata update, delete, and `detach_documents_from_unit()`. |
| `backend/app/routers/documents.py` | Thin FastAPI routes for upload, list, get, patch, download/inline PDF preview (`FileResponse` with `X-Content-Type-Options: nosniff`), and delete. |

## Document API Endpoints

| Method | Path | Purpose | Status Codes |
| --- | --- | --- | --- |
| `POST` | `/api/subjects/{subject_id}/documents` | Multipart upload | `201`, `404`, `422`, `500` |
| `GET` | `/api/subjects/{subject_id}/documents` | List + filter (`category`, `unit_id`, `topic_id`) + paginate | `200`, `404`, `422` |
| `GET` | `/api/subjects/{subject_id}/documents/{document_id}` | Metadata retrieval | `200`, `404` |
| `PATCH` | `/api/subjects/{subject_id}/documents/{document_id}` | Update title, category, description, unit/topic | `200`, `404`, `422` |
| `GET` | `/api/subjects/{subject_id}/documents/{document_id}/download` | Download original file (`?inline=true` for PDF preview) | `200`, `404` |
| `DELETE` | `/api/subjects/{subject_id}/documents/{document_id}` | Delete metadata + physical file | `204`, `404` |

## Frontend Additions

| File | Responsibility |
| --- | --- |
| `frontend/src/api/documents.ts` | Typed client for document upload, list/filter, update, delete, and download/preview URLs. |
| `frontend/src/components/DocumentLibrarySection.tsx` | Subject workspace Document Library: upload form, category/unit/topic selectors and filters, metadata display, preview/download links, inline edit, delete with confirmation, empty/loading/uploading/error/retry/success states. |

## Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./data/studyspace.db` | SQLAlchemy connection URL |
| `UPLOAD_DIR` | `./data/uploads` | Local upload storage root (gitignored) |
| `MAX_UPLOAD_SIZE_BYTES` | `26214400` | Max upload size (25 MB) |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Explicit CORS allowlist |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | Frontend API base URL |
