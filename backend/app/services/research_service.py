import io
import json
import re
from typing import Any

from docx import Document as DocxDocument
from pptx import Presentation
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.document import Document
from app.models.extraction import DocumentExtraction
from app.models.research import (
    AssignmentRequirement,
    AssignmentReview,
    GeneratedArtifact,
    ResearchNote,
    ResearchProject,
    ResearchSource,
)
from app.models.subject import Subject
from app.schemas import (
    ArtifactGenerateRequest,
    ArtifactUpdateRequest,
    ResearchProjectCreate,
    ResearchProjectUpdate,
    ResearchSearchRequest,
)
from app.services.ai import AIProvider, AIProviderError
from app.services.external_search import ExternalSearchError, ExternalSearchProvider
from app.services.search_service import search_subject_chunks

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


class ResearchValidationError(ValueError):
    """Raised when research inputs or linked documents are invalid."""


def _extract_json(raw_text: str) -> Any:
    cleaned = raw_text.strip()
    fence = _JSON_FENCE_RE.search(cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        s_obj, e_obj = cleaned.find("{"), cleaned.rfind("}")
        if s_obj != -1 and e_obj > s_obj:
            return json.loads(cleaned[s_obj : e_obj + 1])
        raise


def _load_document_text(db: Session, *, subject_id: str, document_id: str) -> tuple[Document, str]:
    doc = db.scalar(
        select(Document).where(
            Document.id == document_id, Document.subject_id == subject_id
        )
    )
    if doc is None:
        raise ResearchValidationError("Referenced document not found under this subject.")
    extraction = db.scalar(
        select(DocumentExtraction).where(DocumentExtraction.document_id == doc.id)
    )
    if extraction is None or not (extraction.extracted_text or "").strip():
        raise ResearchValidationError(
            "Referenced document has no extracted text available."
        )
    return doc, extraction.extracted_text


def create_project(
    db: Session, *, subject_id: str, payload: ResearchProjectCreate
) -> ResearchProject:
    project = ResearchProject(
        subject_id=subject_id,
        title=payload.title,
        project_type=payload.project_type,
        description=payload.description,
    )
    db.add(project)
    db.commit()
    return get_project(db, subject_id=subject_id, project_id=project.id)  # type: ignore[return-value]


def get_project(
    db: Session, *, subject_id: str, project_id: str
) -> ResearchProject | None:
    stmt = (
        select(ResearchProject)
        .options(
            joinedload(ResearchProject.requirements),
            joinedload(ResearchProject.sources),
            joinedload(ResearchProject.notes),
            joinedload(ResearchProject.artifacts),
            joinedload(ResearchProject.reviews),
        )
        .where(
            ResearchProject.id == project_id,
            ResearchProject.subject_id == subject_id,
        )
    )
    return db.scalar(stmt.execution_options(populate_existing=True))


def list_projects(db: Session, *, subject_id: str) -> list[ResearchProject]:
    stmt = (
        select(ResearchProject)
        .options(
            joinedload(ResearchProject.requirements),
            joinedload(ResearchProject.sources),
            joinedload(ResearchProject.artifacts),
        )
        .where(ResearchProject.subject_id == subject_id)
        .order_by(ResearchProject.updated_at.desc())
    )
    return list(db.scalars(stmt).unique().all())


def update_project(
    db: Session, project: ResearchProject, payload: ResearchProjectUpdate
) -> ResearchProject:
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        if v is not None:
            setattr(project, k, v)
    db.add(project)
    db.commit()
    return get_project(
        db, subject_id=project.subject_id, project_id=project.id
    )  # type: ignore[return-value]


def delete_project(db: Session, project: ResearchProject) -> None:
    db.delete(project)
    db.commit()


def serialize_project_summary(p: ResearchProject) -> dict[str, Any]:
    return {
        "id": p.id,
        "subject_id": p.subject_id,
        "title": p.title,
        "project_type": p.project_type,
        "description": p.description,
        "status": p.status,
        "requirement_count": len(p.requirements),
        "source_count": len(p.sources),
        "artifact_count": len(p.artifacts),
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    }


def serialize_project_detail(p: ResearchProject) -> dict[str, Any]:
    return {
        "id": p.id,
        "subject_id": p.subject_id,
        "title": p.title,
        "project_type": p.project_type,
        "description": p.description,
        "instructions_text": p.instructions_text,
        "instructions_doc_id": p.instructions_doc_id,
        "analysis": json.loads(p.analysis_json) if p.analysis_json else None,
        "status": p.status,
        "created_at": p.created_at,
        "updated_at": p.updated_at,
        "requirements": [
            {
                "id": r.id,
                "requirement_text": r.requirement_text,
                "category": r.category,
                "required": r.required,
                "position": r.position,
                "completion_status": r.completion_status,
            }
            for r in p.requirements
        ],
        "sources": [
            {
                "id": s.id,
                "source_type": s.source_type,
                "document_id": s.document_id,
                "title": s.title,
                "url": s.url,
                "publisher": s.publisher,
                "publication_date": s.publication_date,
                "verification_status": s.verification_status,
                "locator_label": s.locator_label,
                "excerpt": s.excerpt,
                "created_at": s.created_at,
            }
            for s in p.sources
        ],
        "notes": [
            {
                "id": n.id,
                "source_id": n.source_id,
                "content": n.content,
                "note_type": n.note_type,
                "created_at": n.created_at,
            }
            for n in p.notes
        ],
        "artifacts": [
            {
                "id": a.id,
                "artifact_type": a.artifact_type,
                "title": a.title,
                "content": json.loads(a.content_json),
                "citation_style": a.citation_style,
                "version": a.version,
                "created_at": a.created_at,
                "updated_at": a.updated_at,
            }
            for a in p.artifacts
        ],
        "reviews": [
            {
                "id": rv.id,
                "submitted_doc_id": rv.submitted_doc_id,
                "word_count": rv.word_count,
                "review": json.loads(rv.review_json),
                "created_at": rv.created_at,
            }
            for rv in p.reviews
        ],
    }


def analyze_instructions(
    db: Session,
    *,
    project: ResearchProject,
    instructions_text: str | None,
    document_id: str | None,
    provider: AIProvider,
) -> ResearchProject:
    text = (instructions_text or "").strip()
    doc_id = None
    if document_id:
        doc, extracted = _load_document_text(
            db, subject_id=project.subject_id, document_id=document_id
        )
        doc_id = doc.id
        text = f"{text}\n\n{extracted}".strip() if text else extracted.strip()
    if not text:
        raise ResearchValidationError(
            "Provide assignment instructions as text or reference an extracted document."
        )

    system_prompt = (
        "You are StudySpace Assignment Analyzer. Extract explicit assignment "
        "requirements from the instructions as ONLY valid JSON. Do not invent "
        "missing requirements; list ambiguities explicitly under missing_or_ambiguous."
    )
    prompt = (
        f"Instructions:\n{text[:10000]}\n\n"
        "Return JSON:\n"
        "{\n"
        '  "assignment_title": "string",\n'
        '  "objective": "string",\n'
        '  "main_topic": "string",\n'
        '  "expected_structure": ["section 1", ...],\n'
        '  "word_or_page_limit": "string or null",\n'
        '  "formatting": "string or null",\n'
        '  "citation_style": "string or null",\n'
        '  "deadline": "string or null",\n'
        '  "rubric_summary": "string or null",\n'
        '  "missing_or_ambiguous": ["item 1", ...],\n'
        '  "requirements": [{"text": "requirement", "category": "task|structure|format|citation|limit|rubric", "required": true}]\n'
        "}"
    )

    ai_response = provider.generate(system_prompt=system_prompt, prompt=prompt)
    try:
        parsed = _extract_json(ai_response.text)
    except Exception as exc:
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="AI analyzer returned malformed JSON.",
            status_code=502,
        ) from exc

    if not isinstance(parsed, dict):
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="AI analyzer returned an invalid structure.",
            status_code=502,
        )

    project.instructions_text = text
    project.instructions_doc_id = doc_id
    project.analysis_json = json.dumps(parsed)
    project.status = "in_progress"

    # Replace previous requirements cleanly
    for old_req in list(project.requirements):
        db.delete(old_req)
    db.flush()

    raw_reqs = parsed.get("requirements")
    if isinstance(raw_reqs, list):
        for pos, item in enumerate(raw_reqs, start=1):
            if not isinstance(item, dict):
                continue
            r_text = str(item.get("text") or "").strip()
            if not r_text:
                continue
            db.add(
                AssignmentRequirement(
                    project_id=project.id,
                    requirement_text=r_text,
                    category=str(item.get("category") or "task")[:50],
                    required=bool(item.get("required", True)),
                    position=pos,
                    completion_status="pending",
                )
            )

    db.commit()
    return get_project(
        db, subject_id=project.subject_id, project_id=project.id
    )  # type: ignore[return-value]


def run_research(
    db: Session,
    *,
    project: ResearchProject,
    payload: ResearchSearchRequest,
    external_provider: ExternalSearchProvider,
) -> dict[str, Any]:
    added_internal = 0
    added_external = 0
    external_notice: str | None = None

    existing_doc_locs = {
        (s.document_id, s.locator_label)
        for s in project.sources
        if s.source_type == "Internal"
    }
    existing_urls = {
        s.url for s in project.sources if s.source_type == "External" and s.url
    }

    if payload.include_internal:
        try:
            hits, _, _ = search_subject_chunks(
                db,
                subject_id=project.subject_id,
                raw_query=payload.query,
                unit_id=payload.unit_id,
                topic_id=payload.topic_id,
                limit=6,
            )
        except Exception:
            hits = []

        for h in hits:
            key = (h["document_id"], h.get("locator_label"))
            if key in existing_doc_locs:
                continue
            existing_doc_locs.add(key)
            db.add(
                ResearchSource(
                    project_id=project.id,
                    source_type="Internal",
                    document_id=h["document_id"],
                    title=h["document_title"],
                    publisher="Uploaded Subject Library",
                    verification_status="verified",
                    locator_label=h.get("locator_label"),
                    excerpt=h.get("snippet"),
                    metadata_json=json.dumps({"category": h.get("category")}),
                )
            )
            added_internal += 1

    if payload.include_external:
        if not external_provider.is_configured():
            external_notice = external_provider.status_message()
        else:
            try:
                ext_results = external_provider.search(payload.query, limit=5)
            except ExternalSearchError as exc:
                ext_results = []
                external_notice = str(exc)
            for item in ext_results:
                if item.url in existing_urls:
                    continue
                existing_urls.add(item.url)
                db.add(
                    ResearchSource(
                        project_id=project.id,
                        source_type="External",
                        title=item.title,
                        url=item.url,
                        publisher=item.publisher,
                        publication_date=item.publication_date,
                        verification_status=item.verification_status,
                        excerpt=item.excerpt,
                    )
                )
                added_external += 1

    db.commit()
    return {
        "added_internal": added_internal,
        "added_external": added_external,
        "external_configured": external_provider.is_configured(),
        "external_notice": external_notice,
    }


def generate_artifact(
    db: Session,
    *,
    subject: Subject,
    project: ResearchProject,
    payload: ArtifactGenerateRequest,
    provider: AIProvider,
) -> GeneratedArtifact:
    source_blocks = []
    for idx, s in enumerate(project.sources[:10], start=1):
        origin = "Internal" if s.source_type == "Internal" else "External"
        loc = f" ({s.locator_label})" if s.locator_label else ""
        source_blocks.append(
            f"[S{idx}] ({origin}) {s.title}{loc}: {(s.excerpt or '')[:600]}"
        )
    sources_text = (
        "\n".join(source_blocks)
        if source_blocks
        else "NO_SAVED_SOURCES_AVAILABLE"
    )
    reqs_text = "\n".join(
        f"- {r.requirement_text}" for r in project.requirements
    ) or "None specified."

    if payload.artifact_type == "presentation":
        schema_hint = (
            f"Return ONLY valid JSON for a {payload.slide_count}-slide presentation:\n"
            "{\n"
            '  "title": "Presentation Title",\n'
            '  "slides": [\n'
            '    {"slide_number": 1, "title": "Slide Title", "bullets": ["concise point"], "visual_suggestion": "diagram idea", "speaker_notes": "notes", "source_labels": ["S1"]}\n'
            "  ]\n"
            "}"
        )
    elif payload.artifact_type == "report":
        schema_hint = (
            f"Return ONLY valid JSON for an academic report (~{payload.target_word_count} words, {payload.citation_style} style):\n"
            "{\n"
            '  "title": "Report Title",\n'
            '  "abstract": "summary",\n'
            '  "sections": [{"heading": "Introduction", "content": "text...", "source_labels": ["S1"]}],\n'
            '  "references": ["Verified reference strings only"]\n'
            "}"
        )
    else:
        schema_hint = (
            f"Return ONLY valid JSON for a {payload.artifact_type} (tone={payload.tone}, audience={payload.audience}, ~{payload.target_word_count} words):\n"
            "{\n"
            '  "title": "Title",\n'
            '  "sections": [{"heading": "Opening", "content": "text..."}],\n'
            '  "sourced_facts_note": "distinguish sourced facts from AI-generated arguments/suggestions"\n'
            "}"
        )

    system_prompt = (
        "You are StudySpace Academic Writing Assistant. Produce structured, "
        "truthful JSON output. Cite ONLY the provided [S#] source labels. "
        "Never fabricate authors, URLs, publication dates, or page numbers."
    )
    prompt = (
        f"Subject: {subject.name}\n"
        f"Project: {project.title} ({project.project_type})\n"
        f"Extra instructions: {payload.instructions or 'None'}\n\n"
        f"Requirements:\n{reqs_text}\n\n"
        f"Saved Sources:\n{sources_text}\n\n"
        f"{schema_hint}"
    )

    ai_response = provider.generate(system_prompt=system_prompt, prompt=prompt)
    try:
        parsed = _extract_json(ai_response.text)
    except Exception as exc:
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="AI provider returned malformed JSON for the artifact.",
            status_code=502,
        ) from exc

    if not isinstance(parsed, dict):
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="Generated artifact structure was invalid.",
            status_code=502,
        )

    title = payload.title or str(parsed.get("title") or f"{payload.artifact_type.title()}: {project.title}")
    artifact = GeneratedArtifact(
        project_id=project.id,
        artifact_type=payload.artifact_type,
        title=title[:250],
        content_json=json.dumps(parsed),
        citation_style=payload.citation_style if payload.artifact_type == "report" else None,
        version=1,
    )
    db.add(artifact)
    db.commit()
    db.refresh(artifact)
    return artifact


def update_artifact(
    db: Session, artifact: GeneratedArtifact, payload: ArtifactUpdateRequest
) -> GeneratedArtifact:
    if payload.title:
        artifact.title = payload.title
    artifact.content_json = json.dumps(payload.content)
    artifact.version += 1
    db.add(artifact)
    db.commit()
    db.refresh(artifact)
    return artifact


def export_presentation_pptx(artifact: GeneratedArtifact) -> bytes:
    if artifact.artifact_type != "presentation":
        raise ResearchValidationError("Only presentation artifacts can be exported as PPTX.")
    data = json.loads(artifact.content_json)
    slides_data = data.get("slides") or []
    prs = Presentation()

    # Title slide
    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = str(data.get("title") or artifact.title)
    if len(title_slide.placeholders) > 1:
        title_slide.placeholders[1].text = "Generated by StudySpace"

    for s in slides_data:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = str(s.get("title") or "Slide")
        tf = slide.placeholders[1].text_frame
        tf.clear()
        bullets = s.get("bullets") or []
        for idx, b in enumerate(bullets):
            p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
            p.text = str(b)
        notes = str(s.get("speaker_notes") or "").strip()
        if notes:
            slide.notes_slide.notes_text_frame.text = notes

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def export_artifact_docx(artifact: GeneratedArtifact) -> bytes:
    """Export a report, writing artifact, or presentation outline to valid DOCX."""
    data = json.loads(artifact.content_json)
    doc = DocxDocument()
    doc.add_heading(str(data.get("title") or artifact.title), level=0)

    if artifact.citation_style:
        doc.add_paragraph(f"Citation style: {artifact.citation_style} · Version {artifact.version}")

    if isinstance(data.get("abstract"), str) and data["abstract"].strip():
        doc.add_heading("Abstract", level=1)
        doc.add_paragraph(data["abstract"].strip())

    if isinstance(data.get("sections"), list):
        for sec in data["sections"]:
            if not isinstance(sec, dict):
                continue
            heading = str(sec.get("heading") or "Section").strip()
            body = str(sec.get("content") or "").strip()
            doc.add_heading(heading, level=1)
            if body:
                doc.add_paragraph(body)
            labels = sec.get("source_labels")
            if isinstance(labels, list) and labels:
                doc.add_paragraph(f"Sources: {', '.join(str(x) for x in labels)}")

    if isinstance(data.get("slides"), list):
        for s in data["slides"]:
            if not isinstance(s, dict):
                continue
            doc.add_heading(
                f"Slide {s.get('slide_number', '')}: {s.get('title', 'Slide')}".strip(),
                level=1,
            )
            for bullet in s.get("bullets") or []:
                doc.add_paragraph(str(bullet), style="List Bullet")
            notes = str(s.get("speaker_notes") or "").strip()
            if notes:
                doc.add_paragraph(f"Speaker notes: {notes}")

    if isinstance(data.get("references"), list) and data["references"]:
        doc.add_heading("References", level=1)
        for ref in data["references"]:
            doc.add_paragraph(str(ref), style="List Bullet")

    if isinstance(data.get("sourced_facts_note"), str) and data["sourced_facts_note"].strip():
        doc.add_heading("Note on Sources & Synthesis", level=2)
        doc.add_paragraph(data["sourced_facts_note"].strip())

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def review_assignment(
    db: Session,
    *,
    project: ResearchProject,
    submitted_text: str | None,
    document_id: str | None,
    provider: AIProvider,
) -> AssignmentReview:
    text = (submitted_text or "").strip()
    doc_id = None
    if document_id:
        doc, extracted = _load_document_text(
            db, subject_id=project.subject_id, document_id=document_id
        )
        doc_id = doc.id
        text = f"{text}\n\n{extracted}".strip() if text else extracted.strip()
    if not text:
        raise ResearchValidationError(
            "Provide your completed assignment as text or select an uploaded document."
        )

    word_count = len(text.split())
    reqs_text = "\n".join(
        f"- [{r.category}] {r.requirement_text}" for r in project.requirements
    ) or "No explicit requirements recorded."

    system_prompt = (
        "You are StudySpace Assignment Reviewer. Compare the student submission "
        "against the listed requirements. Do NOT predict official examiner grades. "
        "Return ONLY valid JSON."
    )
    prompt = (
        f"Project: {project.title} ({project.project_type})\n"
        f"Measured word count: {word_count}\n\n"
        f"Requirements:\n{reqs_text}\n\n"
        f"Submission:\n{text[:12000]}\n\n"
        "Return JSON:\n"
        "{\n"
        '  "overall_summary": "concise qualitative assessment",\n'
        '  "checklist": [{"requirement": "...", "status": "satisfied|partial|missing", "comment": "..."}],\n'
        '  "missing_sections": ["..."],\n'
        '  "improvement_suggestions": ["..."],\n'
        '  "disclaimer": "Qualitative AI-assisted check; not an official grade."\n'
        "}"
    )

    ai_response = provider.generate(system_prompt=system_prompt, prompt=prompt)
    try:
        parsed = _extract_json(ai_response.text)
    except Exception as exc:
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="AI reviewer returned malformed JSON.",
            status_code=502,
        ) from exc

    if not isinstance(parsed, dict):
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="AI reviewer returned an invalid response structure.",
            status_code=502,
        )

    parsed.setdefault("measured_word_count", word_count)
    review = AssignmentReview(
        project_id=project.id,
        submitted_doc_id=doc_id,
        submitted_text=text,
        word_count=word_count,
        review_json=json.dumps(parsed),
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    return review
