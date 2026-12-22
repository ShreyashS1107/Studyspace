import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.chunk import DocumentChunk
from app.models.conversation import Conversation, ConversationMessage
from app.services import search_service
from app.services.ai.base import AIProvider

SYSTEM_PROMPT = """You are StudySpace Study Assistant, a helpful academic tutor.

Follow these grounding rules strictly:
1. Use the supplied subject material (labeled [Source 1], [Source 2], etc.) as your PRIMARY source.
2. Explain concepts clearly at a student level using headings, bullet points, and short examples when useful.
3. Never invent facts, quotes, page numbers, slide numbers, or source citations.
4. Only claim a source supports a statement if the provided source text actually supports it.
5. If the supplied subject material does not contain enough information to answer, state that clearly FIRST.
6. Whenever you include helpful context beyond the supplied documents, clearly label it under a separate "Supplementary General Knowledge" section.
"""

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "explain", "for", "from", "how", "i", "in", "is", "it", "me", "my",
    "of", "on", "or", "tell", "that", "the", "this", "to", "what", "when",
    "where", "which", "who", "why", "with", "about", "please", "give",
}
_WORD_RE = re.compile(r"\w+", re.UNICODE)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _extract_keywords(question: str, max_terms: int = 4) -> list[str]:
    words = [
        w for w in _WORD_RE.findall(question.lower())
        if len(w) > 2 and w not in _STOPWORDS
    ]
    seen: set[str] = set()
    unique: list[str] = []
    for w in words:
        if w not in seen:
            seen.add(w)
            unique.append(w)
        if len(unique) >= max_terms:
            break
    return unique


def retrieve_subject_context(
    db: Session,
    *,
    subject_id: str,
    question: str,
    max_chunks: int | None = None,
    max_context_chars: int | None = None,
) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Retrieve bounded subject-only chunks using the existing FTS5 search service."""
    limit = max_chunks if max_chunks is not None else settings.assistant_max_chunks
    char_budget = (
        max_context_chars
        if max_context_chars is not None
        else settings.assistant_max_context_chars
    )

    hits: list[dict[str, Any]] = []
    seen_chunk_ids: set[str] = set()
    queries_tried: list[str] = []

    def _collect(query_text: str) -> None:
        if not query_text.strip() or len(hits) >= limit:
            return
        queries_tried.append(query_text)
        try:
            items, _total, _fts = search_service.search_subject_chunks(
                db,
                subject_id=subject_id,
                raw_query=query_text,
                limit=limit,
                offset=0,
            )
        except search_service.SearchQueryError:
            return
        for item in items:
            if item["chunk_id"] not in seen_chunk_ids and len(hits) < limit:
                seen_chunk_ids.add(item["chunk_id"])
                hits.append(item)

    # First try the full question as an AND query via existing FTS5 search.
    _collect(question)

    # If the conversational phrasing matched nothing, try extracted key terms.
    if not hits:
        keywords = _extract_keywords(question)
        if keywords:
            _collect(" ".join(keywords))
        if not hits:
            for kw in keywords:
                _collect(kw)

    context_blocks: list[str] = []
    citations: list[dict[str, Any]] = []
    used_chars = 0

    for idx, hit in enumerate(hits, start=1):
        chunk = db.get(DocumentChunk, hit["chunk_id"])
        if chunk is None or chunk.subject_id != subject_id:
            continue
        locator = (
            hit["locator_label"]
            or f"{hit['locator_type'].title()} {hit['locator_index']}"
        )
        block = f"[Source {idx}] {hit['document_title']} ({locator}):\n{chunk.text.strip()}"
        if used_chars + len(block) > char_budget:
            remaining = char_budget - used_chars
            if remaining < 120:
                break
            block = block[:remaining]
        context_blocks.append(block)
        used_chars += len(block)

        citations.append(
            {
                "document_id": hit["document_id"],
                "document_title": hit["document_title"],
                "original_filename": hit["original_filename"],
                "chunk_id": hit["chunk_id"],
                "segment_id": hit["segment_id"],
                "locator_type": hit["locator_type"],
                "locator_index": hit["locator_index"],
                "locator_label": locator,
                "snippet": hit["snippet"],
            }
        )

    context_text = "\n\n---\n\n".join(context_blocks)
    meta = {
        "queries_tried": queries_tried,
        "chunk_count": len(citations),
        "context_chars": used_chars,
        "sufficient_context": len(citations) > 0,
    }
    return context_text, citations, meta


def _build_prompt(
    *,
    subject_name: str,
    context_text: str,
    history: list[ConversationMessage],
    question: str,
) -> str:
    parts: list[str] = [f"Subject: {subject_name}"]

    if context_text:
        parts.append("Retrieved Subject Material:\n" + context_text)
    else:
        parts.append(
            "Retrieved Subject Material:\n"
            "(No matching excerpts were found in this subject's uploaded documents.)"
        )

    recent = history[-settings.assistant_max_history_messages :]
    if recent:
        hist_lines = [
            f"{'Student' if m.role == 'user' else 'Assistant'}: {m.content[:800]}"
            for m in recent
        ]
        parts.append("Recent Conversation History:\n" + "\n".join(hist_lines))

    parts.append(f"Student Question:\n{question}")
    return "\n\n".join(parts)


def create_conversation(
    db: Session, *, subject_id: str, title: str
) -> Conversation:
    conv = Conversation(subject_id=subject_id, title=title)
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def list_conversations(db: Session, *, subject_id: str) -> list[Conversation]:
    stmt = (
        select(Conversation)
        .where(Conversation.subject_id == subject_id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.asc())
    )
    return list(db.scalars(stmt).all())


def get_conversation_for_subject(
    db: Session, *, subject_id: str, conversation_id: str
) -> Conversation | None:
    stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.subject_id == subject_id,
    )
    return db.scalar(stmt)


def get_messages(db: Session, *, conversation_id: str) -> list[ConversationMessage]:
    stmt = (
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation_id)
        .order_by(ConversationMessage.created_at.asc(), ConversationMessage.id.asc())
    )
    return list(db.scalars(stmt).all())


def delete_conversation(db: Session, conversation: Conversation) -> None:
    db.delete(conversation)
    db.commit()


def serialize_message(message: ConversationMessage) -> dict[str, Any]:
    citations: list[dict[str, Any]] = []
    if message.citations_json:
        try:
            parsed = json.loads(message.citations_json)
            if isinstance(parsed, list):
                citations = parsed
        except ValueError:
            citations = []

    retrieval_meta: dict[str, Any] | None = None
    if message.retrieval_meta_json:
        try:
            parsed_meta = json.loads(message.retrieval_meta_json)
            if isinstance(parsed_meta, dict):
                retrieval_meta = parsed_meta
        except ValueError:
            retrieval_meta = None

    return {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "role": message.role,
        "content": message.content,
        "citations": citations,
        "retrieval_meta": retrieval_meta,
        "created_at": message.created_at,
    }


def ask_in_conversation(
    db: Session,
    provider: AIProvider,
    *,
    subject_id: str,
    subject_name: str,
    conversation: Conversation,
    question: str,
) -> tuple[ConversationMessage, ConversationMessage, list[dict[str, Any]]]:
    """Retrieve subject-grounded context, call AI provider, and persist both messages.

    Only persists messages when the provider succeeds so failed calls do not leave
    broken half-answered turns in conversation history.
    """
    history = get_messages(db, conversation_id=conversation.id)
    context_text, citations, retrieval_meta = retrieve_subject_context(
        db, subject_id=subject_id, question=question
    )

    prompt = _build_prompt(
        subject_name=subject_name,
        context_text=context_text,
        history=history,
        question=question,
    )

    ai_response = provider.generate(system_prompt=SYSTEM_PROMPT, prompt=prompt)

    now = _utc_now()
    user_msg = ConversationMessage(
        conversation_id=conversation.id,
        role="user",
        content=question,
        created_at=now,
    )
    assistant_meta = {
        **retrieval_meta,
        "provider": ai_response.provider,
        "model": ai_response.model,
    }
    assistant_msg = ConversationMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=ai_response.text,
        citations_json=json.dumps(citations),
        retrieval_meta_json=json.dumps(assistant_meta),
        created_at=_utc_now(),
    )

    conversation.updated_at = _utc_now()
    db.add(user_msg)
    db.add(assistant_msg)
    db.add(conversation)
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)
    return user_msg, assistant_msg, citations
