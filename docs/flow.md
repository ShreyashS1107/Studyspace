# StudySpace — Execution Flow (Stage 005)

This document traces the **actual** runtime execution flow through implemented files and functions as of Stage 005.

## 1. Document Upload Flow

```mermaid
sequenceDiagram
    participant UI as DocumentLibrarySection.tsx
    participant Client as api/documents.ts
    participant Router as routers/documents.py
    participant Val as file_validation.py
    participant Svc as document_service.py
    participant Store as LocalStorageService
    participant DB as SQLite (documents)

    UI->>Client: uploadDocument(subjectId, FormData)
    Client->>Router: POST /api/subjects/{id}/documents
    Router->>Router: _require_subject(), validate title & category
    Router->>Svc: validate_associations(subject_id, unit_id, topic_id)
    Router->>Val: validate_uploaded_file(filename, mime, bytes, max_size)
    Val-->>Router: ValidatedFile (safe_filename, canonical mime, size)
    Router->>Svc: create_document(...)
    Svc->>Store: save_bytes("{subject_id}/{doc_id}/{safe_filename}", content)
    Svc->>DB: INSERT Document + commit + refresh
    alt DB commit fails
        Svc->>DB: rollback()
        Svc->>Store: delete(storage_key)
    end
    DB-->>Client: 201 DocumentResponse (no storage_key / server path)
    Client-->>UI: Show success message and refresh document list
```

## 2. Metadata Retrieval & Filtering

- `DocumentLibrarySection` calls `listDocuments(subjectId, { category, unit_id, topic_id })` whenever the component mounts, a filter changes, or `attempt` increments (after upload/edit/delete/Retry).
- `routers/documents.py` validates the subject and optional `category`, delegates filtering and pagination (`offset`/`limit`) to `document_service.list_documents()`, and returns `DocumentListResponse`.

## 3. Download / PDF Preview Flow

- **Download** links hit `GET /api/subjects/{subject_id}/documents/{document_id}/download` → `FileResponse` with `Content-Disposition: attachment; filename="..."`, canonical `media_type`, and `X-Content-Type-Options: nosniff`.
- **Preview** links (shown for `.pdf` only) append `?inline=true`, setting `Content-Disposition: inline`.

## 4. Metadata Update Flow

- Inline edit sends `PATCH /api/subjects/{subject_id}/documents/{document_id}` with updated `title`, `category`, `description`, `unit_id`, and/or `topic_id`.
- `document_service.update_document()` merges the incoming fields with existing values, clears `topic_id` if `unit_id` is explicitly cleared without a new `topic_id`, re-validates associations via `validate_associations()`, commits, and returns the updated `DocumentResponse`.

## 5. Deletion & Consistency Flow

- **Delete Document:** `window.confirm()` → `DELETE /api/subjects/{subject_id}/documents/{document_id}` → DB record deleted & committed → `storage.delete(storage_key)` removes the file and any empty parent directories.
- **Delete Unit:** `syllabus_service.delete_unit()` calls `detach_documents_from_unit()` first (setting `unit_id = NULL, topic_id = NULL`), then deletes the unit so files stay preserved at the subject level.
- **Delete Subject:** `DELETE /api/subjects/{subject_id}` cascades DB deletion of units/topics/documents and then calls `storage.delete_subject_dir(subject_id)` to remove the subject's upload folder.
