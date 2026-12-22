import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.chunk import DocumentChunk
from app.models.document import Document
from app.models.learning import FlashcardProgress, LearningResource
from app.models.subject import Subject
from app.models.topic import Topic
from app.models.unit import Unit
from app.schemas import LearningResourceCreate
from app.services.ai import AIProvider, AIProviderError
from app.services.search_service import search_subject_chunks

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
MAX_CONTEXT_CHARS = 9000
MAX_RETRIEVED_CHUNKS = 8


class LearningValidationError(ValueError):
    """Raised when unit/topic scope or card identifier is invalid."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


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


def _resolve_scope(
    db: Session,
    *,
    subject_id: str,
    unit_id: str | None,
    topic_id: str | None,
) -> tuple[str, Unit | None, Topic | None, str]:
    if topic_id:
        topic = db.scalar(
            select(Topic).options(joinedload(Topic.unit)).where(Topic.id == topic_id)
        )
        if topic is None or topic.unit is None or topic.unit.subject_id != subject_id:
            raise LearningValidationError("Topic not found under this subject.")
        if unit_id and topic.unit_id != unit_id:
            raise LearningValidationError("Topic does not belong to the specified unit.")
        return f"Topic: {topic.title}", topic.unit, topic, f"{topic.title} {topic.unit.title}"

    if unit_id:
        unit = db.scalar(
            select(Unit).where(Unit.id == unit_id, Unit.subject_id == subject_id)
        )
        if unit is None:
            raise LearningValidationError("Unit not found under this subject.")
        return f"Unit: {unit.title}", unit, None, unit.title

    return "Full Subject", None, None, ""


def _retrieve_context(
    db: Session,
    *,
    subject_id: str,
    unit: Unit | None,
    topic: Topic | None,
    query: str,
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    if query.strip():
        try:
            hits, _, _ = search_subject_chunks(
                db,
                subject_id=subject_id,
                raw_query=query,
                unit_id=unit.id if unit else None,
                topic_id=topic.id if topic else None,
                limit=MAX_RETRIEVED_CHUNKS,
            )
            chunks.extend(hits)
        except Exception:
            pass

    if not chunks:
        stmt = (
            select(DocumentChunk, Document)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(DocumentChunk.subject_id == subject_id)
        )
        if unit is not None:
            stmt = stmt.where(Document.unit_id == unit.id)
        if topic is not None:
            stmt = stmt.where(Document.topic_id == topic.id)
        stmt = stmt.order_by(DocumentChunk.sequence_number.asc()).limit(
            MAX_RETRIEVED_CHUNKS
        )
        for chunk, doc in db.execute(stmt).all():
            chunks.append(
                {
                    "chunk_id": chunk.id,
                    "document_id": doc.id,
                    "document_title": doc.title,
                    "original_filename": doc.original_filename,
                    "locator_label": chunk.locator_label,
                    "segment_id": chunk.segment_id,
                    "snippet": chunk.text[:900],
                }
            )
    return chunks


def _format_schema_instruction(resource_type: str, card_count: int) -> str:
    if resource_type == "concept_explanation":
        return (
            "Return ONLY valid JSON with keys:\n"
            "{\n"
            '  "summary": "1-2 sentence overview",\n'
            '  "simple_explanation": "beginner-friendly explanation",\n'
            '  "step_by_step": ["step 1", "step 2", ...],\n'
            '  "detailed_explanation": "thorough technical explanation",\n'
            '  "definitions": [{"term": "...", "definition": "..."}],\n'
            '  "examples": ["example 1", ...],\n'
            '  "key_takeaways": ["takeaway 1", ...],\n'
            '  "misconceptions": ["misconception and correction", ...],\n'
            '  "supplementary_notes": "any extra general knowledge not in uploaded material, or empty string",\n'
            '  "source_indices": [1, 2]\n'
            "}"
        )
    if resource_type == "flowchart":
        return (
            "Return ONLY valid JSON for a directional flowchart:\n"
            "{\n"
            '  "description": "what process this flowchart illustrates",\n'
            '  "nodes": [{"id": "n1", "label": "Start ...", "node_type": "start"|"process"|"decision"|"end", "detail": "brief explanation"}],\n'
            '  "edges": [{"from_id": "n1", "to_id": "n2", "label": "optional condition e.g. Yes/No"}],\n'
            '  "source_indices": [1]\n'
            "}"
        )
    if resource_type == "concept_diagram":
        return (
            "Return ONLY valid JSON for a concept relationship diagram:\n"
            "{\n"
            '  "description": "overview of concepts and relationships",\n'
            '  "nodes": [{"id": "c1", "label": "Concept", "category": "core"|"subconcept"|"example", "detail": "brief note"}],\n'
            '  "edges": [{"from_id": "c1", "to_id": "c2", "label": "relationship verb"}],\n'
            '  "source_indices": [1]\n'
            "}"
        )
    if resource_type == "mind_map":
        return (
            "Return ONLY valid JSON for a hierarchical mind map:\n"
            "{\n"
            '  "root_label": "Central Topic",\n'
            '  "description": "brief overview",\n'
            '  "branches": [\n'
            '    {"id": "b1", "label": "Main Branch", "summary": "brief note", "children": [{"id": "b1_1", "label": "Subtopic", "summary": "brief note", "children": []}]}\n'
            "  ],\n"
            '  "source_indices": [1]\n'
            "}"
        )
    return (
        f"Return ONLY valid JSON with {card_count} revision flashcards:\n"
        "{\n"
        '  "description": "what these flashcards cover",\n'
        '  "cards": [\n'
        '    {"id": "card-1", "front": "question or concept", "back": "clear answer", "topic": "topic name", "source_indices": [1]}\n'
        "  ],\n"
        '  "source_indices": [1]\n'
        "}"
    )


def _validate_graph(content: dict[str, Any], kind: str) -> dict[str, Any]:
    raw_nodes = content.get("nodes")
    raw_edges = content.get("edges") or []
    if not isinstance(raw_nodes, list) or len(raw_nodes) == 0:
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message=f"Generated {kind} contained no nodes.",
            status_code=502,
        )
    nodes: list[dict[str, str]] = []
    node_ids: set[str] = set()
    for i, n in enumerate(raw_nodes, start=1):
        if not isinstance(n, dict):
            continue
        nid = str(n.get("id") or f"n{i}").strip()
        label = str(n.get("label") or "").strip()
        if not label or nid in node_ids:
            continue
        node_ids.add(nid)
        if kind == "flowchart":
            ntype = str(n.get("node_type") or "process").strip().lower()
            if ntype not in ("start", "process", "decision", "end"):
                ntype = "process"
            nodes.append(
                {
                    "id": nid,
                    "label": label,
                    "node_type": ntype,
                    "detail": str(n.get("detail") or "").strip(),
                }
            )
        else:
            nodes.append(
                {
                    "id": nid,
                    "label": label,
                    "category": str(n.get("category") or "concept").strip(),
                    "detail": str(n.get("detail") or "").strip(),
                }
            )

    if not nodes:
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message=f"Generated {kind} nodes were malformed.",
            status_code=502,
        )

    edges: list[dict[str, str]] = []
    if isinstance(raw_edges, list):
        for e in raw_edges:
            if not isinstance(e, dict):
                continue
            src = str(e.get("from_id") or "").strip()
            dst = str(e.get("to_id") or "").strip()
            if src in node_ids and dst in node_ids and src != dst:
                edges.append(
                    {
                        "from_id": src,
                        "to_id": dst,
                        "label": str(e.get("label") or "").strip(),
                    }
                )

    return {
        "description": str(content.get("description") or "").strip(),
        "nodes": nodes,
        "edges": edges,
    }


def _validate_mind_branches(raw_branches: Any, prefix: str = "b") -> list[dict[str, Any]]:
    if not isinstance(raw_branches, list):
        return []
    out: list[dict[str, Any]] = []
    for idx, b in enumerate(raw_branches, start=1):
        if not isinstance(b, dict):
            continue
        label = str(b.get("label") or "").strip()
        if not label:
            continue
        bid = str(b.get("id") or f"{prefix}{idx}").strip()
        children = _validate_mind_branches(b.get("children") or [], prefix=f"{bid}_")
        out.append(
            {
                "id": bid,
                "label": label,
                "summary": str(b.get("summary") or "").strip(),
                "children": children,
            }
        )
    return out


def _validate_content_and_sources(
    resource_type: str,
    raw: Any,
    chunks: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not isinstance(raw, dict):
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="AI provider returned malformed JSON object.",
            status_code=502,
        )

    def _collect_refs(indices: Any) -> list[dict[str, Any]]:
        refs: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        if isinstance(indices, list) and chunks:
            for item in indices:
                try:
                    idx = int(item) - 1
                except (TypeError, ValueError):
                    continue
                if 0 <= idx < len(chunks):
                    ch = chunks[idx]
                    key = f"{ch['document_id']}:{ch.get('chunk_id')}"
                    if key in seen_ids:
                        continue
                    seen_ids.add(key)
                    refs.append(
                        {
                            "document_id": ch["document_id"],
                            "document_title": ch["document_title"],
                            "original_filename": ch["original_filename"],
                            "locator_label": ch.get("locator_label"),
                            "chunk_id": ch.get("chunk_id"),
                            "segment_id": ch.get("segment_id"),
                        }
                    )
        return refs

    refs = _collect_refs(raw.get("source_indices"))

    if resource_type == "concept_explanation":
        simple = str(raw.get("simple_explanation") or "").strip()
        detailed = str(raw.get("detailed_explanation") or "").strip()
        if not simple and not detailed:
            raise AIProviderError(
                code="AI_INVALID_RESPONSE",
                message="Generated explanation was empty.",
                status_code=502,
            )
        defs = [
            {"term": str(d.get("term", "")).strip(), "definition": str(d.get("definition", "")).strip()}
            for d in (raw.get("definitions") or [])
            if isinstance(d, dict) and str(d.get("term", "")).strip()
        ]
        cleaned = {
            "summary": str(raw.get("summary") or simple[:200]).strip(),
            "simple_explanation": simple,
            "step_by_step": [str(s).strip() for s in (raw.get("step_by_step") or []) if str(s).strip()],
            "detailed_explanation": detailed,
            "definitions": defs,
            "examples": [str(s).strip() for s in (raw.get("examples") or []) if str(s).strip()],
            "key_takeaways": [str(s).strip() for s in (raw.get("key_takeaways") or []) if str(s).strip()],
            "misconceptions": [str(s).strip() for s in (raw.get("misconceptions") or []) if str(s).strip()],
            "supplementary_notes": str(raw.get("supplementary_notes") or "").strip(),
        }
        return cleaned, refs

    if resource_type in ("flowchart", "concept_diagram"):
        return _validate_graph(raw, resource_type), refs

    if resource_type == "mind_map":
        root_label = str(raw.get("root_label") or "").strip()
        branches = _validate_mind_branches(raw.get("branches") or [])
        if not root_label or not branches:
            raise AIProviderError(
                code="AI_INVALID_RESPONSE",
                message="Generated mind map was missing root label or branches.",
                status_code=502,
            )
        return {
            "root_label": root_label,
            "description": str(raw.get("description") or "").strip(),
            "branches": branches,
        }, refs

    # flashcards
    raw_cards = raw.get("cards")
    if not isinstance(raw_cards, list) or len(raw_cards) == 0:
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="Generated flashcard set was empty.",
            status_code=502,
        )
    cards: list[dict[str, Any]] = []
    all_card_indices: list[Any] = list(raw.get("source_indices") or [])
    for idx, c in enumerate(raw_cards, start=1):
        if not isinstance(c, dict):
            continue
        front = str(c.get("front") or "").strip()
        back = str(c.get("back") or "").strip()
        if not front or not back:
            continue
        c_refs = _collect_refs(c.get("source_indices"))
        all_card_indices.extend(c.get("source_indices") or [])
        cards.append(
            {
                "id": str(c.get("id") or f"card-{idx}").strip(),
                "front": front,
                "back": back,
                "topic": str(c.get("topic") or "General").strip(),
                "source_references": c_refs,
            }
        )
    if not cards:
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="No valid flashcards could be parsed.",
            status_code=502,
        )
    return {
        "description": str(raw.get("description") or "").strip(),
        "cards": cards,
    }, _collect_refs(all_card_indices)


def generate_learning_resource(
    db: Session,
    *,
    subject: Subject,
    payload: LearningResourceCreate,
    provider: AIProvider,
) -> LearningResource:
    scope_label, unit, topic, query = _resolve_scope(
        db,
        subject_id=subject.id,
        unit_id=payload.unit_id,
        topic_id=payload.topic_id,
    )
    chunks = _retrieve_context(
        db, subject_id=subject.id, unit=unit, topic=topic, query=query
    )

    context_blocks: list[str] = []
    used_chars = 0
    for idx, ch in enumerate(chunks, start=1):
        loc = f" ({ch['locator_label']})" if ch.get("locator_label") else ""
        block = f"[Source {idx}] {ch['document_title']}{loc}:\n{ch['snippet']}"
        if used_chars + len(block) > MAX_CONTEXT_CHARS:
            break
        context_blocks.append(block)
        used_chars += len(block)

    materials_text = (
        "\n\n".join(context_blocks)
        if context_blocks
        else "NO_UPLOADED_MATERIAL_FOUND"
    )

    system_prompt = (
        "You are StudySpace Visual Learning Assistant. Transform academic material "
        "into clear, structured JSON learning resources. Return ONLY valid JSON with "
        "no markdown prose outside the JSON. Never fabricate source_indices; use [] "
        "when relying on general subject knowledge."
    )
    prompt = (
        f"Subject: {subject.name}\n"
        f"Scope: {scope_label}\n"
        f"Format: {payload.resource_type}\n"
        f"Complexity: {payload.complexity}\n\n"
        f"Uploaded materials:\n{materials_text}\n\n"
        f"{_format_schema_instruction(payload.resource_type, payload.card_count)}"
    )

    ai_response = provider.generate(system_prompt=system_prompt, prompt=prompt)
    try:
        parsed = _extract_json(ai_response.text)
    except Exception as exc:
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="AI provider returned malformed JSON for the learning resource.",
            status_code=502,
        ) from exc

    content, refs = _validate_content_and_sources(payload.resource_type, parsed, chunks)

    grounding = "material_grounded" if refs else "supplementary"
    material_notice: str | None = None
    if not chunks:
        material_notice = (
            "No indexed uploaded material was found for this scope. "
            "This resource was generated from general subject knowledge (supplementary)."
        )
    elif not refs:
        material_notice = (
            "Generated content did not cite specific uploaded chunks and is marked supplementary."
        )

    pretty_type = payload.resource_type.replace("_", " ").title()
    resource = LearningResource(
        subject_id=subject.id,
        unit_id=unit.id if unit else None,
        topic_id=topic.id if topic else None,
        title=payload.title or f"{pretty_type}: {scope_label}",
        resource_type=payload.resource_type,
        complexity=payload.complexity,
        scope_label=scope_label,
        content_json=json.dumps(content),
        source_references_json=json.dumps(refs),
        grounding_type=grounding,
        material_notice=material_notice,
    )
    db.add(resource)
    db.commit()
    return get_resource_for_subject(db, subject_id=subject.id, resource_id=resource.id)  # type: ignore[return-value]


def get_resource_for_subject(
    db: Session, *, subject_id: str, resource_id: str
) -> LearningResource | None:
    stmt = (
        select(LearningResource)
        .options(joinedload(LearningResource.flashcard_progress))
        .where(
            LearningResource.id == resource_id,
            LearningResource.subject_id == subject_id,
        )
    )
    return db.scalar(stmt.execution_options(populate_existing=True))


def list_resources_for_subject(
    db: Session,
    *,
    subject_id: str,
    resource_type: str | None = None,
    unit_id: str | None = None,
    topic_id: str | None = None,
) -> list[LearningResource]:
    stmt = select(LearningResource).where(LearningResource.subject_id == subject_id)
    if resource_type:
        stmt = stmt.where(LearningResource.resource_type == resource_type)
    if unit_id:
        stmt = stmt.where(LearningResource.unit_id == unit_id)
    if topic_id:
        stmt = stmt.where(LearningResource.topic_id == topic_id)
    stmt = stmt.order_by(LearningResource.created_at.desc())
    return list(db.scalars(stmt).all())


def serialize_resource(resource: LearningResource) -> dict[str, Any]:
    content = json.loads(resource.content_json)
    refs = json.loads(resource.source_references_json or "[]")
    progress_map = {
        p.card_id: {
            "card_id": p.card_id,
            "review_status": p.review_status,
            "review_count": p.review_count,
            "last_reviewed_at": p.last_reviewed_at,
        }
        for p in resource.flashcard_progress
    }
    return {
        "id": resource.id,
        "subject_id": resource.subject_id,
        "unit_id": resource.unit_id,
        "topic_id": resource.topic_id,
        "title": resource.title,
        "resource_type": resource.resource_type,
        "complexity": resource.complexity,
        "scope_label": resource.scope_label,
        "content": content,
        "source_references": refs,
        "grounding_type": resource.grounding_type,
        "material_notice": resource.material_notice,
        "flashcard_progress": progress_map,
        "created_at": resource.created_at,
        "updated_at": resource.updated_at,
    }


def serialize_summary(resource: LearningResource) -> dict[str, Any]:
    content = json.loads(resource.content_json)
    refs = json.loads(resource.source_references_json or "[]")
    card_count = (
        len(content.get("cards", []))
        if resource.resource_type == "flashcards"
        else None
    )
    return {
        "id": resource.id,
        "subject_id": resource.subject_id,
        "unit_id": resource.unit_id,
        "topic_id": resource.topic_id,
        "title": resource.title,
        "resource_type": resource.resource_type,
        "complexity": resource.complexity,
        "scope_label": resource.scope_label,
        "grounding_type": resource.grounding_type,
        "source_count": len(refs),
        "card_count": card_count,
        "created_at": resource.created_at,
        "updated_at": resource.updated_at,
    }


def update_flashcard_progress(
    db: Session,
    *,
    resource: LearningResource,
    card_id: str,
    review_status: str,
) -> FlashcardProgress:
    if resource.resource_type != "flashcards":
        raise LearningValidationError("Resource is not a flashcard set.")
    content = json.loads(resource.content_json)
    valid_ids = {str(c.get("id")) for c in content.get("cards", [])}
    if card_id not in valid_ids:
        raise LearningValidationError("Flashcard not found in this set.")

    existing = db.scalar(
        select(FlashcardProgress).where(
            FlashcardProgress.resource_id == resource.id,
            FlashcardProgress.card_id == card_id,
        )
    )
    if existing is None:
        prog = FlashcardProgress(
            resource_id=resource.id,
            card_id=card_id,
            review_status=review_status,
            review_count=1 if review_status != "new" else 0,
            last_reviewed_at=_utc_now(),
        )
        db.add(prog)
    else:
        existing.review_status = review_status
        if review_status != "new":
            existing.review_count += 1
        existing.last_reviewed_at = _utc_now()
        prog = existing
        db.add(prog)

    db.commit()
    db.refresh(prog)
    return prog


def delete_resource(db: Session, resource: LearningResource) -> None:
    db.delete(resource)
    db.commit()
