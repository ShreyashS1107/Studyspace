import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.research import (
    AssignmentRequirement,
    GeneratedArtifact,
    ResearchNote,
    ResearchProject,
    ResearchSource,
)
from app.models.subject import Subject
from app.schemas import (
    AnalyzeInstructionsRequest,
    ArtifactGenerateRequest,
    ArtifactUpdateRequest,
    AssignmentReviewCreate,
    ManualSourceCreate,
    RequirementCreate,
    RequirementUpdate,
    ResearchNoteCreate,
    ResearchProjectCreate,
    ResearchProjectUpdate,
    ResearchSearchRequest,
)
from app.services import research_service, subject_service
from app.services.ai import AIProvider, AIProviderError, get_ai_provider
from app.services.external_search import (
    ExternalSearchProvider,
    get_external_search_provider,
)

router = APIRouter(prefix="/api/subjects/{subject_id}/research", tags=["assignment-research"])

DbSession = Annotated[Session, Depends(get_db)]
Provider = Annotated[AIProvider, Depends(get_ai_provider)]
ExtSearch = Annotated[ExternalSearchProvider, Depends(get_external_search_provider)]


def _require_subject(db: Session, subject_id: str) -> Subject:
    subj = subject_service.get_subject_by_id(db, subject_id)
    if subj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found"
        )
    return subj


def _require_project(
    db: Session, subject_id: str, project_id: str
) -> ResearchProject:
    _require_subject(db, subject_id)
    project = research_service.get_project(
        db, subject_id=subject_id, project_id=project_id
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Research project not found"
        )
    return project


@router.get("/status")
def get_research_status(
    subject_id: str, db: DbSession, provider: Provider, ext: ExtSearch
) -> dict:
    _require_subject(db, subject_id)
    return {
        "subject_id": subject_id,
        "ai_provider": provider.provider_name,
        "ai_model": provider.model_name,
        "ai_configured": provider.is_configured(),
        "external_search_provider": ext.provider_name,
        "external_search_configured": ext.is_configured(),
        "external_search_message": ext.status_message(),
    }


@router.post("/projects", status_code=status.HTTP_201_CREATED)
def create_project(
    subject_id: str, payload: ResearchProjectCreate, db: DbSession
) -> dict:
    _require_subject(db, subject_id)
    p = research_service.create_project(db, subject_id=subject_id, payload=payload)
    return research_service.serialize_project_detail(p)


@router.get("/projects")
def list_projects(subject_id: str, db: DbSession) -> list[dict]:
    _require_subject(db, subject_id)
    return [
        research_service.serialize_project_summary(p)
        for p in research_service.list_projects(db, subject_id=subject_id)
    ]


@router.get("/projects/{project_id}")
def get_project(subject_id: str, project_id: str, db: DbSession) -> dict:
    p = _require_project(db, subject_id, project_id)
    return research_service.serialize_project_detail(p)


@router.patch("/projects/{project_id}")
def update_project(
    subject_id: str, project_id: str, payload: ResearchProjectUpdate, db: DbSession
) -> dict:
    p = _require_project(db, subject_id, project_id)
    updated = research_service.update_project(db, p, payload)
    return research_service.serialize_project_detail(updated)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(subject_id: str, project_id: str, db: DbSession) -> Response:
    p = _require_project(db, subject_id, project_id)
    research_service.delete_project(db, p)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/projects/{project_id}/analyze")
def analyze_instructions(
    subject_id: str,
    project_id: str,
    payload: AnalyzeInstructionsRequest,
    db: DbSession,
    provider: Provider,
) -> dict:
    p = _require_project(db, subject_id, project_id)
    try:
        updated = research_service.analyze_instructions(
            db,
            project=p,
            instructions_text=payload.instructions_text,
            document_id=payload.document_id,
            provider=provider,
        )
    except research_service.ResearchValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AIProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return research_service.serialize_project_detail(updated)


@router.post("/projects/{project_id}/requirements", status_code=status.HTTP_201_CREATED)
def add_requirement(
    subject_id: str, project_id: str, payload: RequirementCreate, db: DbSession
) -> dict:
    p = _require_project(db, subject_id, project_id)
    req = AssignmentRequirement(
        project_id=p.id,
        requirement_text=payload.requirement_text.strip(),
        category=payload.category,
        required=payload.required,
        position=len(p.requirements) + 1,
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    return {
        "id": req.id,
        "requirement_text": req.requirement_text,
        "category": req.category,
        "required": req.required,
        "position": req.position,
        "completion_status": req.completion_status,
    }


@router.patch("/projects/{project_id}/requirements/{req_id}")
def update_requirement(
    subject_id: str,
    project_id: str,
    req_id: str,
    payload: RequirementUpdate,
    db: DbSession,
) -> dict:
    p = _require_project(db, subject_id, project_id)
    req = db.scalar(
        select(AssignmentRequirement).where(
            AssignmentRequirement.id == req_id,
            AssignmentRequirement.project_id == p.id,
        )
    )
    if req is None:
        raise HTTPException(status_code=404, detail="Requirement not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(req, k, v)
    db.add(req)
    db.commit()
    db.refresh(req)
    return {
        "id": req.id,
        "requirement_text": req.requirement_text,
        "category": req.category,
        "required": req.required,
        "position": req.position,
        "completion_status": req.completion_status,
    }


@router.delete(
    "/projects/{project_id}/requirements/{req_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_requirement(
    subject_id: str, project_id: str, req_id: str, db: DbSession
) -> Response:
    p = _require_project(db, subject_id, project_id)
    req = db.scalar(
        select(AssignmentRequirement).where(
            AssignmentRequirement.id == req_id,
            AssignmentRequirement.project_id == p.id,
        )
    )
    if req is None:
        raise HTTPException(status_code=404, detail="Requirement not found")
    db.delete(req)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/projects/{project_id}/search")
def search_sources(
    subject_id: str,
    project_id: str,
    payload: ResearchSearchRequest,
    db: DbSession,
    ext: ExtSearch,
) -> dict:
    p = _require_project(db, subject_id, project_id)
    res = research_service.run_research(
        db, project=p, payload=payload, external_provider=ext
    )
    updated = research_service.get_project(db, subject_id=subject_id, project_id=p.id)
    return {
        **res,
        "project": research_service.serialize_project_detail(updated),  # type: ignore[arg-type]
    }


@router.post("/projects/{project_id}/sources", status_code=status.HTTP_201_CREATED)
def add_manual_source(
    subject_id: str, project_id: str, payload: ManualSourceCreate, db: DbSession
) -> dict:
    p = _require_project(db, subject_id, project_id)
    src = ResearchSource(
        project_id=p.id,
        source_type=payload.source_type,
        title=payload.title.strip(),
        url=payload.url,
        publisher=payload.publisher,
        publication_date=payload.publication_date,
        verification_status="discovered_not_reviewed"
        if payload.source_type == "External"
        else "verified",
        excerpt=payload.excerpt,
    )
    db.add(src)
    db.commit()
    db.refresh(src)
    return {
        "id": src.id,
        "source_type": src.source_type,
        "title": src.title,
        "url": src.url,
        "publisher": src.publisher,
        "verification_status": src.verification_status,
        "excerpt": src.excerpt,
    }


@router.delete(
    "/projects/{project_id}/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_source(
    subject_id: str, project_id: str, source_id: str, db: DbSession
) -> Response:
    p = _require_project(db, subject_id, project_id)
    src = db.scalar(
        select(ResearchSource).where(
            ResearchSource.id == source_id, ResearchSource.project_id == p.id
        )
    )
    if src is None:
        raise HTTPException(status_code=404, detail="Source not found")
    db.delete(src)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/projects/{project_id}/notes", status_code=status.HTTP_201_CREATED)
def add_note(
    subject_id: str, project_id: str, payload: ResearchNoteCreate, db: DbSession
) -> dict:
    p = _require_project(db, subject_id, project_id)
    note = ResearchNote(
        project_id=p.id,
        source_id=payload.source_id,
        content=payload.content.strip(),
        note_type=payload.note_type,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return {
        "id": note.id,
        "source_id": note.source_id,
        "content": note.content,
        "note_type": note.note_type,
        "created_at": note.created_at,
    }


@router.post(
    "/projects/{project_id}/artifacts/generate",
    status_code=status.HTTP_201_CREATED,
)
def generate_artifact(
    subject_id: str,
    project_id: str,
    payload: ArtifactGenerateRequest,
    db: DbSession,
    provider: Provider,
) -> dict:
    subj = _require_subject(db, subject_id)
    p = _require_project(db, subject_id, project_id)
    try:
        art = research_service.generate_artifact(
            db, subject=subj, project=p, payload=payload, provider=provider
        )
    except AIProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return {
        "id": art.id,
        "artifact_type": art.artifact_type,
        "title": art.title,
        "content": json.loads(art.content_json),
        "citation_style": art.citation_style,
        "version": art.version,
        "created_at": art.created_at,
        "updated_at": art.updated_at,
    }


@router.patch("/projects/{project_id}/artifacts/{artifact_id}")
def update_artifact(
    subject_id: str,
    project_id: str,
    artifact_id: str,
    payload: ArtifactUpdateRequest,
    db: DbSession,
) -> dict:
    p = _require_project(db, subject_id, project_id)
    art = db.scalar(
        select(GeneratedArtifact).where(
            GeneratedArtifact.id == artifact_id, GeneratedArtifact.project_id == p.id
        )
    )
    if art is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    updated = research_service.update_artifact(db, art, payload)
    return {
        "id": updated.id,
        "artifact_type": updated.artifact_type,
        "title": updated.title,
        "content": json.loads(updated.content_json),
        "citation_style": updated.citation_style,
        "version": updated.version,
        "created_at": updated.created_at,
        "updated_at": updated.updated_at,
    }


@router.delete(
    "/projects/{project_id}/artifacts/{artifact_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_artifact(
    subject_id: str, project_id: str, artifact_id: str, db: DbSession
) -> Response:
    p = _require_project(db, subject_id, project_id)
    art = db.scalar(
        select(GeneratedArtifact).where(
            GeneratedArtifact.id == artifact_id, GeneratedArtifact.project_id == p.id
        )
    )
    if art is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    db.delete(art)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/artifacts/{artifact_id}/export-pptx")
def export_pptx(
    subject_id: str, project_id: str, artifact_id: str, db: DbSession
) -> Response:
    p = _require_project(db, subject_id, project_id)
    art = db.scalar(
        select(GeneratedArtifact).where(
            GeneratedArtifact.id == artifact_id, GeneratedArtifact.project_id == p.id
        )
    )
    if art is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    try:
        pptx_bytes = research_service.export_presentation_pptx(art)
    except research_service.ResearchValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=pptx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": 'attachment; filename="studyspace-presentation.pptx"'},
    )


@router.get("/projects/{project_id}/artifacts/{artifact_id}/export-docx")
def export_docx(
    subject_id: str, project_id: str, artifact_id: str, db: DbSession
) -> Response:
    p = _require_project(db, subject_id, project_id)
    art = db.scalar(
        select(GeneratedArtifact).where(
            GeneratedArtifact.id == artifact_id, GeneratedArtifact.project_id == p.id
        )
    )
    if art is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    docx_bytes = research_service.export_artifact_docx(art)
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": 'attachment; filename="studyspace-artifact.docx"'},
    )


@router.post("/projects/{project_id}/reviews", status_code=status.HTTP_201_CREATED)
def submit_review(
    subject_id: str,
    project_id: str,
    payload: AssignmentReviewCreate,
    db: DbSession,
    provider: Provider,
) -> dict:
    p = _require_project(db, subject_id, project_id)
    try:
        rv = research_service.review_assignment(
            db,
            project=p,
            submitted_text=payload.submitted_text,
            document_id=payload.document_id,
            provider=provider,
        )
    except research_service.ResearchValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AIProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return {
        "id": rv.id,
        "submitted_doc_id": rv.submitted_doc_id,
        "word_count": rv.word_count,
        "review": json.loads(rv.review_json),
        "created_at": rv.created_at,
    }
