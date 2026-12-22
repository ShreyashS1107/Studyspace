import json
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.chunk import DocumentChunk
from app.models.document import Document
from app.models.exam import ExamAnswer, ExamQuestion, ExamSession
from app.models.subject import Subject
from app.models.topic import Topic
from app.models.unit import Unit
from app.schemas import ExamSessionCreate
from app.services.ai import AIProvider, AIProviderError
from app.services.search_service import search_subject_chunks

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_LETTER_RE = re.compile(r"^\s*([A-D])(?:[\.\)\s:]|$)", re.IGNORECASE)

DEFAULT_MARKS = {
    "MCQ": 1.0,
    "Short Answer": 5.0,
    "Long Answer": 10.0,
}

MAX_CONTEXT_CHARS = 9000
MAX_RETRIEVED_CHUNKS = 8
WEAK_TOPIC_MIN_ATTEMPTS = 2
WEAK_TOPIC_THRESHOLD_PCT = 60.0

EVAL_DISCLAIMER = (
    "Marks and feedback for short/long answers are AI-assisted estimates based on "
    "the stored rubric, not official examiner scores."
)


class ExamConflictError(ValueError):
    """Raised when an operation violates session status or immutability rules."""


class ExamValidationError(ValueError):
    """Raised when exam scope or configuration references are invalid."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _extract_json(raw_text: str) -> Any:
    """Parse JSON from an AI response, stripping optional markdown code fences."""
    cleaned = raw_text.strip()
    fence_match = _JSON_FENCE_RE.search(cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Fallback: extract outermost JSON object or array
        start_obj = cleaned.find("{")
        end_obj = cleaned.rfind("}")
        if start_obj != -1 and end_obj > start_obj:
            return json.loads(cleaned[start_obj : end_obj + 1])
        start_arr = cleaned.find("[")
        end_arr = cleaned.rfind("]")
        if start_arr != -1 and end_arr > start_arr:
            return json.loads(cleaned[start_arr : end_arr + 1])
        raise


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", text.lower())).strip()


def _parse_json_list(raw: str | None) -> list[Any]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def resolve_scope(
    db: Session,
    *,
    subject_id: str,
    scope_type: str,
    unit_id: str | None,
    topic_id: str | None,
) -> tuple[str, Unit | None, Topic | None, str]:
    """Validate scope belongs to subject and return (scope_label, unit, topic, query)."""
    if scope_type == "topic":
        if not topic_id:
            raise ExamValidationError("topic_id is required when scope_type is 'topic'.")
        topic = db.scalar(
            select(Topic).options(joinedload(Topic.unit)).where(Topic.id == topic_id)
        )
        if topic is None or topic.unit is None or topic.unit.subject_id != subject_id:
            raise ExamValidationError("Topic not found under this subject.")
        unit = topic.unit
        label = f"Topic: {topic.title}"
        return label, unit, topic, f"{topic.title} {unit.title}"

    if scope_type == "unit":
        if not unit_id:
            raise ExamValidationError("unit_id is required when scope_type is 'unit'.")
        unit = db.scalar(
            select(Unit).where(Unit.id == unit_id, Unit.subject_id == subject_id)
        )
        if unit is None:
            raise ExamValidationError("Unit not found under this subject.")
        return f"Unit: {unit.title}", unit, None, unit.title

    return "Full Syllabus", None, None, ""


def _retrieve_exam_context(
    db: Session,
    *,
    subject_id: str,
    unit: Unit | None,
    topic: Topic | None,
    query: str,
) -> tuple[list[dict[str, Any]], bool]:
    """Retrieve subject-scoped chunks and detect whether PYQs exist."""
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

    # Fallback: pull chunks directly for the subject/unit/topic if keyword search returned empty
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
                    "category": doc.category,
                    "segment_id": chunk.segment_id,
                    "locator_label": chunk.locator_label,
                    "snippet": chunk.text[:900],
                }
            )

    has_pyq = (
        db.scalar(
            select(Document.id)
            .where(
                Document.subject_id == subject_id,
                Document.category == "Previous Year Papers",
            )
            .limit(1)
        )
        is not None
    )
    return chunks, has_pyq


def _build_marks_distribution(
    question_types: list[str], count: int, total_marks: float | None
) -> list[tuple[str, float]]:
    plan: list[tuple[str, float]] = []
    for idx in range(count):
        qtype = question_types[idx % len(question_types)]
        plan.append((qtype, DEFAULT_MARKS[qtype]))

    if total_marks is not None and count > 0:
        current_sum = sum(m for _, m in plan)
        if current_sum > 0:
            scale = total_marks / current_sum
            scaled = [round(m * scale * 2) / 2 for _, m in plan]
            scaled = [max(0.5, val) for val in scaled]
            diff = round(total_marks - sum(scaled), 2)
            scaled[-1] = max(0.5, round(scaled[-1] + diff, 2))
            plan = [(plan[i][0], scaled[i]) for i in range(count)]
    return plan


def _build_generation_prompt(
    *,
    subject: Subject,
    scope_label: str,
    difficulty: str,
    plan: list[tuple[str, float]],
    chunks: list[dict[str, Any]],
    has_pyq: bool,
    syllabus_summary: str,
) -> tuple[str, str]:
    system_prompt = (
        "You are StudySpace Exam Generator. Generate academically sound, unique exam "
        "questions strictly as a valid JSON array. Do not include markdown prose "
        "outside the JSON array. Ground questions in the supplied material when "
        "available. Never fabricate document IDs or source references. If material "
        "is insufficient for a question, set grounding_type to \"supplementary\" and "
        "source_indices to []. Never claim questions are guaranteed to appear in exams."
    )

    context_blocks: list[str] = []
    used_chars = 0
    for idx, ch in enumerate(chunks, start=1):
        loc = f" ({ch['locator_label']})" if ch.get("locator_label") else ""
        block = f"[Source {idx}] {ch['document_title']}{loc} [{ch['category']}]:\n{ch['snippet']}"
        if used_chars + len(block) > MAX_CONTEXT_CHARS:
            break
        context_blocks.append(block)
        used_chars += len(block)

    plan_desc = "\n".join(
        f"- Question {i + 1}: type={qt}, marks={mk}" for i, (qt, mk) in enumerate(plan)
    )

    materials_text = (
        "\n\n".join(context_blocks)
        if context_blocks
        else "NO_UPLOADED_MATERIAL_FOUND_FOR_SCOPE"
    )

    pyq_note = (
        "Previous Year Papers exist for this subject; match academic exam rigor."
        if has_pyq
        else "No Previous Year Papers uploaded for this subject."
    )

    prompt = (
        f"Subject: {subject.name}\n"
        f"Scope: {scope_label}\n"
        f"Difficulty: {difficulty}\n"
        f"Syllabus context: {syllabus_summary or 'Not specified'}\n"
        f"{pyq_note}\n\n"
        f"Required questions:\n{plan_desc}\n\n"
        f"Uploaded materials:\n{materials_text}\n\n"
        "Return ONLY a JSON array where each element has:\n"
        "{\n"
        '  "question_text": "string",\n'
        '  "question_type": "MCQ" | "Short Answer" | "Long Answer",\n'
        '  "options": ["A. ...", "B. ...", "C. ...", "D. ..."] (required only for MCQ, else null),\n'
        '  "marks": number,\n'
        '  "difficulty": "Easy" | "Medium" | "Hard",\n'
        '  "topic_label": "short topic name",\n'
        '  "grounding_type": "material_grounded" | "supplementary",\n'
        '  "source_indices": [1, 2] (1-based indices from Uploaded materials, or [] if supplementary),\n'
        '  "expected_answer": "For MCQ, exact option letter A/B/C/D and brief explanation; for others, concise model answer",\n'
        '  "marking_rubric": "Explicit rubric describing how marks are awarded"\n'
        "}"
    )
    return system_prompt, prompt


def generate_exam_session(
    db: Session,
    *,
    subject: Subject,
    payload: ExamSessionCreate,
    provider: AIProvider,
) -> ExamSession:
    scope_label, unit, topic, query = resolve_scope(
        db,
        subject_id=subject.id,
        scope_type=payload.scope_type,
        unit_id=payload.unit_id,
        topic_id=payload.topic_id,
    )

    chunks, has_pyq = _retrieve_exam_context(
        db, subject_id=subject.id, unit=unit, topic=topic, query=query
    )

    # Compact syllabus summary
    units = list(
        db.scalars(
            select(Unit)
            .options(joinedload(Unit.topics))
            .where(Unit.subject_id == subject.id)
            .order_by(Unit.position.asc())
        )
        .unique()
        .all()
    )
    syllabus_parts = []
    for u in units[:8]:
        t_names = ", ".join(t.title for t in u.topics[:8])
        syllabus_parts.append(f"{u.title} ({t_names})" if t_names else u.title)
    syllabus_summary = "; ".join(syllabus_parts)

    plan = _build_marks_distribution(
        payload.question_types, payload.question_count, payload.total_marks
    )

    system_prompt, prompt = _build_generation_prompt(
        subject=subject,
        scope_label=scope_label,
        difficulty=payload.difficulty,
        plan=plan,
        chunks=chunks,
        has_pyq=has_pyq,
        syllabus_summary=syllabus_summary,
    )

    ai_response = provider.generate(system_prompt=system_prompt, prompt=prompt)

    try:
        parsed = _extract_json(ai_response.text)
    except Exception as exc:
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="AI provider returned malformed question data. Please retry.",
            status_code=502,
        ) from exc

    if isinstance(parsed, dict) and isinstance(parsed.get("questions"), list):
        parsed = parsed["questions"]

    if not isinstance(parsed, list) or len(parsed) == 0:
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="AI provider did not return a valid list of questions.",
            status_code=502,
        )

    valid_questions: list[dict[str, Any]] = []
    seen_texts: set[str] = set()
    for idx, item in enumerate(parsed):
        if not isinstance(item, dict):
            continue
        q_text = str(item.get("question_text") or "").strip()
        if not q_text:
            continue
        norm = _normalize_text(q_text)
        if norm in seen_texts:
            continue
        seen_texts.add(norm)

        planned_type, planned_marks = plan[idx] if idx < len(plan) else plan[-1]
        q_type = str(item.get("question_type") or planned_type).strip()
        if q_type not in DEFAULT_MARKS:
            q_type = planned_type

        options: list[str] | None = None
        if q_type == "MCQ":
            raw_opts = item.get("options")
            if isinstance(raw_opts, list) and len(raw_opts) >= 2:
                options = [str(o).strip() for o in raw_opts[:4] if str(o).strip()]
            if not options or len(options) < 2:
                raise AIProviderError(
                    code="AI_INVALID_RESPONSE",
                    message="Generated MCQ question was missing valid options.",
                    status_code=502,
                )

        try:
            marks = float(item.get("marks") or planned_marks)
            if marks <= 0:
                marks = planned_marks
        except (TypeError, ValueError):
            marks = planned_marks

        diff = str(item.get("difficulty") or "Medium").strip()
        if diff not in ("Easy", "Medium", "Hard"):
            diff = payload.difficulty if payload.difficulty != "Mixed" else "Medium"

        expected_answer = str(item.get("expected_answer") or "").strip()
        marking_rubric = str(item.get("marking_rubric") or "").strip()
        if not expected_answer:
            raise AIProviderError(
                code="AI_INVALID_RESPONSE",
                message="Generated question was missing an expected answer.",
                status_code=502,
            )
        if not marking_rubric:
            marking_rubric = (
                "Full marks for selecting the correct option."
                if q_type == "MCQ"
                else f"Award up to {marks} marks for accuracy, completeness, and key concepts."
            )

        # Grounding & source reference verification (never fabricate references)
        raw_indices = item.get("source_indices")
        source_refs: list[dict[str, Any]] = []
        if isinstance(raw_indices, list) and chunks:
            for raw_i in raw_indices:
                try:
                    i_int = int(raw_i) - 1
                except (TypeError, ValueError):
                    continue
                if 0 <= i_int < len(chunks):
                    ch = chunks[i_int]
                    source_refs.append(
                        {
                            "document_id": ch["document_id"],
                            "document_title": ch["document_title"],
                            "original_filename": ch["original_filename"],
                            "locator_label": ch.get("locator_label"),
                            "chunk_id": ch.get("chunk_id"),
                            "segment_id": ch.get("segment_id"),
                        }
                    )

        grounding = (
            "material_grounded"
            if source_refs
            else "supplementary"
        )
        topic_lbl = str(item.get("topic_label") or "").strip() or (
            topic.title if topic else (unit.title if unit else subject.name)
        )

        valid_questions.append(
            {
                "question_text": q_text,
                "question_type": q_type,
                "options": options,
                "marks": marks,
                "difficulty": diff,
                "grounding_type": grounding,
                "expected_answer": expected_answer,
                "marking_rubric": marking_rubric,
                "source_references": source_refs,
                "unit_id": unit.id if unit else None,
                "topic_id": topic.id if topic else None,
                "topic_label": topic_lbl,
            }
        )

    if not valid_questions:
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="No valid questions could be parsed from the AI response.",
            status_code=502,
        )

    total_marks_actual = round(sum(q["marks"] for q in valid_questions), 2)
    supp_count = sum(1 for q in valid_questions if q["grounding_type"] == "supplementary")
    material_notice: str | None = None
    if not chunks:
        material_notice = (
            "No indexed uploaded material was found for this scope. "
            "All questions are marked as supplementary (general subject knowledge)."
        )
    elif supp_count > 0:
        material_notice = (
            f"{supp_count} of {len(valid_questions)} question(s) are marked as supplementary "
            "because uploaded materials did not fully cover them."
        )

    default_title = f"{payload.mode}: {scope_label}"
    session = ExamSession(
        subject_id=subject.id,
        title=payload.title or default_title,
        mode=payload.mode,
        scope_type=payload.scope_type,
        scope_unit_id=unit.id if unit else None,
        scope_topic_id=topic.id if topic else None,
        scope_label=scope_label,
        difficulty=payload.difficulty,
        question_count=len(valid_questions),
        total_marks=total_marks_actual,
        time_limit_minutes=payload.time_limit_minutes if payload.mode == "Mock Exam" else None,
        status="In Progress",
        material_notice=material_notice,
    )
    db.add(session)
    db.flush()

    for order, q in enumerate(valid_questions, start=1):
        db.add(
            ExamQuestion(
                session_id=session.id,
                question_order=order,
                question_text=q["question_text"],
                question_type=q["question_type"],
                options_json=json.dumps(q["options"]) if q["options"] is not None else None,
                marks=q["marks"],
                difficulty=q["difficulty"],
                grounding_type=q["grounding_type"],
                expected_answer=q["expected_answer"],
                marking_rubric=q["marking_rubric"],
                source_references_json=json.dumps(q["source_references"]),
                unit_id=q["unit_id"],
                topic_id=q["topic_id"],
                topic_label=q["topic_label"],
            )
        )

    db.commit()
    return get_session_for_subject(db, subject_id=subject.id, session_id=session.id)  # type: ignore[return-value]


def get_session_for_subject(
    db: Session, *, subject_id: str, session_id: str
) -> ExamSession | None:
    stmt = (
        select(ExamSession)
        .options(
            joinedload(ExamSession.questions).joinedload(ExamQuestion.answer)
        )
        .where(ExamSession.id == session_id, ExamSession.subject_id == subject_id)
    )
    return db.scalar(stmt.execution_options(populate_existing=True))


def list_sessions_for_subject(db: Session, *, subject_id: str) -> list[ExamSession]:
    stmt = (
        select(ExamSession)
        .options(
            joinedload(ExamSession.questions).joinedload(ExamQuestion.answer)
        )
        .where(ExamSession.subject_id == subject_id)
        .order_by(ExamSession.started_at.desc())
    )
    return list(db.scalars(stmt).unique().all())


def _is_time_expired(session: ExamSession) -> bool:
    if session.mode != "Mock Exam" or not session.time_limit_minutes:
        return False
    deadline = _ensure_utc(session.started_at) + timedelta(
        minutes=session.time_limit_minutes
    )
    return _utc_now() > deadline


def _hide_answer_keys(session: ExamSession) -> bool:
    return session.mode == "Mock Exam" and session.status == "In Progress"


def serialize_question(
    question: ExamQuestion, *, hide_key: bool
) -> dict[str, Any]:
    ans = question.answer
    answer_view = None
    if ans is not None:
        answer_view = {
            "id": ans.id,
            "student_answer": ans.student_answer,
            "marks_awarded": None if hide_key else ans.marks_awarded,
            "evaluation_feedback": None if hide_key else ans.evaluation_feedback,
            "missing_key_points": []
            if hide_key
            else _parse_json_list(ans.missing_key_points_json),
            "suggested_improvements": None if hide_key else ans.suggested_improvements,
            "evaluated_at": None if hide_key else ans.evaluated_at,
            "submitted_at": ans.submitted_at,
        }

    # In Practice Mode, hide answer key until the student evaluates this question
    hide_this_key = hide_key or (
        question.session.mode == "Practice"
        and (ans is None or ans.evaluated_at is None)
    )

    return {
        "id": question.id,
        "session_id": question.session_id,
        "question_order": question.question_order,
        "question_text": question.question_text,
        "question_type": question.question_type,
        "options": _parse_json_list(question.options_json)
        if question.options_json
        else None,
        "marks": question.marks,
        "difficulty": question.difficulty,
        "grounding_type": question.grounding_type,
        "unit_id": question.unit_id,
        "topic_id": question.topic_id,
        "topic_label": question.topic_label,
        "source_references": _parse_json_list(question.source_references_json),
        "expected_answer": None if hide_this_key else question.expected_answer,
        "marking_rubric": None if hide_this_key else question.marking_rubric,
        "answer": answer_view,
    }


def serialize_session(session: ExamSession) -> dict[str, Any]:
    answered_count = 0
    evaluated_count = 0
    marks_obtained = 0.0
    for q in session.questions:
        if q.answer is not None:
            if q.answer.student_answer.strip():
                answered_count += 1
            if q.answer.evaluated_at is not None and q.answer.marks_awarded is not None:
                evaluated_count += 1
                marks_obtained += q.answer.marks_awarded

    hide = _hide_answer_keys(session)
    show_score = (not hide) and evaluated_count > 0
    final_marks = round(marks_obtained, 2) if show_score else None
    percentage = (
        round((marks_obtained / session.total_marks) * 100, 1)
        if show_score and session.total_marks > 0
        else None
    )

    return {
        "id": session.id,
        "subject_id": session.subject_id,
        "title": session.title,
        "mode": session.mode,
        "scope_type": session.scope_type,
        "scope_unit_id": session.scope_unit_id,
        "scope_topic_id": session.scope_topic_id,
        "scope_label": session.scope_label,
        "difficulty": session.difficulty,
        "question_count": session.question_count,
        "total_marks": session.total_marks,
        "time_limit_minutes": session.time_limit_minutes,
        "status": session.status,
        "material_notice": session.material_notice,
        "started_at": session.started_at,
        "submitted_at": session.submitted_at,
        "completed_at": session.completed_at,
        "marks_obtained": final_marks,
        "percentage": percentage,
        "answered_count": answered_count,
        "evaluated_count": evaluated_count,
    }


def save_student_answer(
    db: Session,
    *,
    session: ExamSession,
    question: ExamQuestion,
    student_answer: str,
) -> ExamAnswer:
    if session.status != "In Progress":
        raise ExamConflictError("Cannot modify answers after the exam has ended.")
    if _is_time_expired(session):
        raise ExamConflictError(
            "Time limit has expired. Submit the exam to evaluate your saved answers."
        )
    if question.answer is not None and question.answer.evaluated_at is not None:
        raise ExamConflictError("This answer has already been evaluated and is locked.")

    if question.answer is None:
        answer = ExamAnswer(
            question_id=question.id,
            student_answer=student_answer.strip(),
            submitted_at=_utc_now(),
        )
        db.add(answer)
    else:
        answer = question.answer
        answer.student_answer = student_answer.strip()
        answer.submitted_at = _utc_now()
        db.add(answer)

    db.commit()
    db.refresh(answer)
    return answer


def _extract_mcq_letter(text: str) -> str | None:
    match = _LETTER_RE.match(text.strip())
    if match:
        return match.group(1).upper()
    return None


def _evaluate_mcq(question: ExamQuestion, student_answer: str) -> dict[str, Any]:
    expected_letter = _extract_mcq_letter(question.expected_answer)
    student_letter = _extract_mcq_letter(student_answer)

    is_correct = False
    if expected_letter and student_letter:
        is_correct = expected_letter == student_letter
    elif student_answer.strip():
        is_correct = (
            student_answer.strip().lower() == question.expected_answer.strip().lower()
        )

    marks = question.marks if is_correct else 0.0
    if is_correct:
        feedback = f"Correct! {question.expected_answer}"
        missing: list[str] = []
        improvements = ""
    else:
        feedback = f"Incorrect. Expected answer: {question.expected_answer}"
        missing = [f"Selected '{student_answer or 'no answer'}' instead of '{expected_letter or question.expected_answer}'."]
        improvements = "Review the related source section before retrying."
    return {
        "marks_awarded": marks,
        "feedback": feedback,
        "missing_key_points": missing,
        "suggested_improvements": improvements,
    }


def _evaluate_subjective(
    question: ExamQuestion, student_answer: str, provider: AIProvider
) -> dict[str, Any]:
    if not student_answer.strip():
        return {
            "marks_awarded": 0.0,
            "feedback": "No answer was submitted for this question.",
            "missing_key_points": ["Answer not provided."],
            "suggested_improvements": "Review the expected answer and marking rubric.",
        }

    system_prompt = (
        "You are StudySpace Exam Evaluator. Grade the student's answer strictly "
        "against the provided expected answer and marking rubric. Return ONLY a "
        "valid JSON object with no surrounding markdown prose."
    )
    prompt = (
        f"Question ({question.marks} marks, {question.question_type}):\n"
        f"{question.question_text}\n\n"
        f"Expected Answer:\n{question.expected_answer}\n\n"
        f"Marking Rubric:\n{question.marking_rubric}\n\n"
        f"Student Answer:\n{student_answer}\n\n"
        "Return JSON:\n"
        "{\n"
        f'  "marks_awarded": number between 0 and {question.marks},\n'
        '  "feedback": "clear explanation of strengths and errors",\n'
        '  "missing_key_points": ["point 1", "point 2"],\n'
        '  "suggested_improvements": "actionable advice"\n'
        "}"
    )

    ai_response = provider.generate(system_prompt=system_prompt, prompt=prompt)
    try:
        parsed = _extract_json(ai_response.text)
    except Exception as exc:
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="AI evaluator returned malformed feedback. Your answer is saved; please retry evaluation.",
            status_code=502,
        ) from exc

    if not isinstance(parsed, dict):
        raise AIProviderError(
            code="AI_INVALID_RESPONSE",
            message="AI evaluator returned an invalid response structure.",
            status_code=502,
        )

    try:
        raw_marks = float(parsed.get("marks_awarded", 0))
    except (TypeError, ValueError):
        raw_marks = 0.0
    clamped = round(max(0.0, min(question.marks, raw_marks)), 2)

    missing_raw = parsed.get("missing_key_points")
    missing = (
        [str(x).strip() for x in missing_raw if str(x).strip()]
        if isinstance(missing_raw, list)
        else []
    )
    return {
        "marks_awarded": clamped,
        "feedback": str(parsed.get("feedback") or "Evaluation completed.").strip(),
        "missing_key_points": missing,
        "suggested_improvements": str(
            parsed.get("suggested_improvements") or ""
        ).strip()
        or None,
    }


def evaluate_single_question(
    db: Session,
    *,
    session: ExamSession,
    question: ExamQuestion,
    student_answer: str,
    provider: AIProvider,
) -> ExamQuestion:
    if session.mode != "Practice":
        raise ExamConflictError(
            "Question-by-question evaluation is only available in Practice Mode. "
            "Submit the Mock Exam to evaluate all answers."
        )
    if session.status != "In Progress":
        raise ExamConflictError("This session is no longer active.")
    if question.answer is not None and question.answer.evaluated_at is not None:
        raise ExamConflictError("This question has already been evaluated.")

    answer = save_student_answer(
        db, session=session, question=question, student_answer=student_answer
    )
    result = (
        _evaluate_mcq(question, answer.student_answer)
        if question.question_type == "MCQ"
        else _evaluate_subjective(question, answer.student_answer, provider)
    )
    answer.marks_awarded = result["marks_awarded"]
    answer.evaluation_feedback = result["feedback"]
    answer.missing_key_points_json = json.dumps(result["missing_key_points"])
    answer.suggested_improvements = result["suggested_improvements"]
    answer.evaluated_at = _utc_now()
    db.add(answer)
    db.commit()

    return db.scalar(
        select(ExamQuestion)
        .options(
            joinedload(ExamQuestion.answer),
            joinedload(ExamQuestion.session),
        )
        .where(ExamQuestion.id == question.id)
        .execution_options(populate_existing=True)
    )  # type: ignore[return-value]


def submit_and_evaluate_session(
    db: Session,
    *,
    session: ExamSession,
    provider: AIProvider,
) -> ExamSession:
    if session.status in ("Submitted", "Evaluated"):
        raise ExamConflictError("This exam session has already been submitted.")
    if session.status == "Abandoned":
        raise ExamConflictError("Cannot submit an abandoned exam session.")

    now = _utc_now()
    session.status = "Submitted"
    session.submitted_at = now
    db.add(session)
    db.commit()

    for q in session.questions:
        ans = q.answer
        if ans is None:
            ans = ExamAnswer(
                question_id=q.id,
                student_answer="",
                submitted_at=now,
            )
            db.add(ans)
            db.flush()
        if ans.evaluated_at is not None:
            continue
        result = (
            _evaluate_mcq(q, ans.student_answer)
            if q.question_type == "MCQ"
            else _evaluate_subjective(q, ans.student_answer, provider)
        )
        ans.marks_awarded = result["marks_awarded"]
        ans.evaluation_feedback = result["feedback"]
        ans.missing_key_points_json = json.dumps(result["missing_key_points"])
        ans.suggested_improvements = result["suggested_improvements"]
        ans.evaluated_at = _utc_now()
        db.add(ans)

    session.status = "Evaluated"
    session.completed_at = _utc_now()
    db.add(session)
    db.commit()

    return get_session_for_subject(
        db, subject_id=session.subject_id, session_id=session.id
    )  # type: ignore[return-value]


def build_topic_breakdown(questions: list[ExamQuestion]) -> list[dict[str, Any]]:
    buckets: dict[str, dict[str, Any]] = {}
    for q in questions:
        if q.answer is None or q.answer.evaluated_at is None or q.answer.marks_awarded is None:
            continue
        label = q.topic_label or "General"
        bucket = buckets.setdefault(
            label,
            {
                "topic_label": label,
                "topic_id": q.topic_id,
                "attempts": 0,
                "marks_obtained": 0.0,
                "max_marks": 0.0,
            },
        )
        bucket["attempts"] += 1
        bucket["marks_obtained"] += q.answer.marks_awarded
        bucket["max_marks"] += q.marks

    results = []
    for b in buckets.values():
        acc = (
            round((b["marks_obtained"] / b["max_marks"]) * 100, 1)
            if b["max_marks"] > 0
            else 0.0
        )
        results.append(
            {
                "topic_label": b["topic_label"],
                "topic_id": b["topic_id"],
                "attempts": b["attempts"],
                "marks_obtained": round(b["marks_obtained"], 2),
                "max_marks": round(b["max_marks"], 2),
                "accuracy_pct": acc,
            }
        )
    results.sort(key=lambda r: r["accuracy_pct"])
    return results


def get_subject_performance(db: Session, *, subject_id: str) -> dict[str, Any]:
    sessions = list_sessions_for_subject(db, subject_id=subject_id)
    evaluated_sessions = [s for s in sessions if s.status == "Evaluated"]
    all_questions = [q for s in sessions for q in s.questions]

    by_topic = build_topic_breakdown(all_questions)

    type_buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"attempts": 0, "marks_obtained": 0.0, "max_marks": 0.0}
    )
    diff_buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"attempts": 0, "marks_obtained": 0.0, "max_marks": 0.0}
    )

    total_answers = 0
    total_obtained = 0.0
    total_max = 0.0

    for q in all_questions:
        if q.answer is None or q.answer.evaluated_at is None or q.answer.marks_awarded is None:
            continue
        total_answers += 1
        total_obtained += q.answer.marks_awarded
        total_max += q.marks

        tb = type_buckets[q.question_type]
        tb["attempts"] += 1
        tb["marks_obtained"] += q.answer.marks_awarded
        tb["max_marks"] += q.marks

        dbkt = diff_buckets[q.difficulty]
        dbkt["attempts"] += 1
        dbkt["marks_obtained"] += q.answer.marks_awarded
        dbkt["max_marks"] += q.marks

    def _finalize(buckets: dict[str, dict[str, Any]], key_name: str) -> list[dict[str, Any]]:
        out = []
        for k, v in buckets.items():
            pct = (
                round((v["marks_obtained"] / v["max_marks"]) * 100, 1)
                if v["max_marks"] > 0
                else 0.0
            )
            out.append(
                {
                    key_name: k,
                    "attempts": v["attempts"],
                    "marks_obtained": round(v["marks_obtained"], 2),
                    "max_marks": round(v["max_marks"], 2),
                    "accuracy_pct": pct,
                }
            )
        return out

    # Identify weak topics only when sufficient evidence exists (>= 2 attempts and < 60%)
    docs = list(
        db.scalars(
            select(Document).where(Document.subject_id == subject_id)
        ).all()
    )
    weak_topics = []
    for t in by_topic:
        if t["attempts"] >= WEAK_TOPIC_MIN_ATTEMPTS and t["accuracy_pct"] < WEAK_TOPIC_THRESHOLD_PCT:
            recommended = [
                d.title
                for d in docs
                if (t["topic_id"] and d.topic_id == t["topic_id"])
                or (t["topic_label"].lower() in d.title.lower())
            ]
            if not recommended:
                recommended = [d.title for d in docs[:3]]
            weak_topics.append(
                {
                    **t,
                    "reason": (
                        f"{t['attempts']} evaluated attempts with {t['accuracy_pct']}% average "
                        f"score (below {int(WEAK_TOPIC_THRESHOLD_PCT)}% threshold)."
                    ),
                    "recommended_documents": recommended,
                }
            )

    overall_pct = (
        round((total_obtained / total_max) * 100, 1) if total_max > 0 else None
    )

    return {
        "subject_id": subject_id,
        "total_sessions": len(sessions),
        "evaluated_sessions": len(evaluated_sessions),
        "total_evaluated_answers": total_answers,
        "overall_marks_obtained": round(total_obtained, 2),
        "overall_max_marks": round(total_max, 2),
        "overall_accuracy_pct": overall_pct,
        "by_topic": by_topic,
        "by_question_type": _finalize(type_buckets, "question_type"),
        "by_difficulty": _finalize(diff_buckets, "difficulty"),
        "weak_topics": weak_topics,
    }


def abandon_session(db: Session, session: ExamSession) -> ExamSession:
    if session.status != "In Progress":
        raise ExamConflictError("Only in-progress sessions can be abandoned.")
    session.status = "Abandoned"
    session.completed_at = _utc_now()
    db.add(session)
    db.commit()
    return get_session_for_subject(
        db, subject_id=session.subject_id, session_id=session.id
    )  # type: ignore[return-value]


def delete_session(db: Session, session: ExamSession) -> None:
    db.delete(session)
    db.commit()
