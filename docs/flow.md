# StudySpace — Execution Flow (Stage 004)

This document traces the **actual** runtime execution flow through implemented files and functions as of Stage 004.

## 1. Opening a Subject Workspace (`/subjects/:subjectId`)

```mermaid
sequenceDiagram
    participant Page as SubjectDetailPage.tsx
    participant Syllabus as SyllabusSection.tsx
    participant API as api/subjects.ts & api/syllabus.ts
    participant Router as routers/subjects.py & syllabus.py
    participant Service as subject_service & syllabus_service
    participant DB as SQLite

    Page->>API: getSubject(subjectId)
    API->>Router: GET /api/subjects/{subjectId}
    Router->>Service: get_subject_by_id(db, subjectId)
    Service->>DB: SELECT from subjects
    DB-->>Page: Subject details (renders SyllabusSection)

    Syllabus->>API: listUnits(subjectId)
    API->>Router: GET /api/subjects/{subjectId}/units
    Router->>Service: _require_subject -> list_units_by_subject
    Service->>DB: SELECT units ORDER BY position, created_at, id
    DB-->>Syllabus: Ordered Unit[]

    loop For each Unit (Promise.all)
        Syllabus->>API: listTopics(subjectId, unit.id)
        API->>Router: GET /api/subjects/{subjectId}/units/{unit.id}/topics
        Router->>Service: _require_unit -> list_topics_by_unit
        Service->>DB: SELECT topics ORDER BY position, created_at, id
        DB-->>Syllabus: Ordered Topic[]
    end
```

## 2. Unit & Topic Mutations

1. **Create Unit / Topic:**
   - Submitting the form in `SyllabusSection.tsx` calls `createUnit()` or `createTopic()`.
   - FastAPI validates the body via `UnitCreate` / `TopicCreate` (`422` on empty/invalid values).
   - `_require_subject()` / `_require_unit()` verifies parent existence and scoping (`404` otherwise).
   - `syllabus_service` assigns `position = max(position) + 1` (or `0`) when omitted, inserts, commits, refreshes, and returns the created record (`201`).
   - React state updates **only after** the API returns success.
2. **Update Unit / Topic:**
   - Inline edit forms call `updateUnit()` or `updateTopic()` (`PATCH`).
   - Service applies only fields provided (`exclude_unset=True`), including optional `position`, commits, and returns the updated object.
3. **Delete Unit / Topic / Subject (Cascading):**
   - Frontend prompts `window.confirm(...)` before sending `DELETE`.
   - `DELETE /api/subjects/{subject_id}/units/{unit_id}/topics/{topic_id}` removes only that topic.
   - `DELETE /api/subjects/{subject_id}/units/{unit_id}` removes the unit and cascade-deletes its topics (`ON DELETE CASCADE`).
   - `DELETE /api/subjects/{subject_id}` removes the subject and cascade-deletes all its units and topics.
4. **Expand / Collapse & Error Handling:**
   - `SyllabusSection` tracks `expandedUnits: Record<string, boolean>` in client state (default `true`).
   - Failed network/HTTP requests show an inline error notice with a **Retry** button (no crash).
