from datetime import date, datetime
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DocumentCategory = Literal[
    "Syllabus",
    "Notes",
    "Previous Year Papers",
    "Textbook / Reference Material",
    "Assignments",
    "Other",
]


def _strip_required(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} must not be empty")
    return cleaned


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class HealthResponse(BaseModel):
    status: str
    service: str


class RootResponse(BaseModel):
    service: str
    status: str
    health_endpoint: str


class SubjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _strip_required(value, "Subject name")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class SubjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Subject name")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class SubjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class SubjectListResponse(BaseModel):
    items: list[SubjectResponse]
    total: int
    offset: int
    limit: int


class UnitCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    position: int | None = Field(default=None, ge=0)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _strip_required(value, "Unit title")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class UnitUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    position: int | None = Field(default=None, ge=0)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Unit title")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class UnitResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    subject_id: str
    title: str
    description: str | None
    position: int
    created_at: datetime
    updated_at: datetime


class TopicCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    position: int | None = Field(default=None, ge=0)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _strip_required(value, "Topic title")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class TopicUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    position: int | None = Field(default=None, ge=0)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Topic title")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class TopicResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    unit_id: str
    title: str
    description: str | None
    position: int
    created_at: datetime
    updated_at: datetime


class DocumentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    category: DocumentCategory | None = None
    description: str | None = Field(default=None, max_length=2000)
    unit_id: str | None = None
    topic_id: str | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Document title")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @field_validator("unit_id", "topic_id")
    @classmethod
    def normalize_optional_id(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class DocumentResponse(BaseModel):
    """Public document metadata (never exposes absolute filesystem paths)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    subject_id: str
    unit_id: str | None
    topic_id: str | None
    title: str
    original_filename: str
    file_extension: str
    mime_type: str
    file_size: int
    category: str
    description: str | None
    extraction_status: str = "pending"
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    offset: int
    limit: int


class ExtractionStatusResponse(BaseModel):
    document_id: str
    status: str
    character_count: int
    segment_count: int
    page_count: int | None
    slide_count: int | None
    extractor_name: str | None
    extractor_version: str | None
    extracted_at: datetime | None
    error_code: str | None
    error_message: str | None
    updated_at: datetime | None


class ExtractionContentResponse(BaseModel):
    document_id: str
    status: str
    character_count: int
    extracted_text: str


class TextSegmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    sequence_number: int
    locator_type: str
    locator_index: int
    locator_label: str | None
    text: str


class ExtractionSegmentsResponse(BaseModel):
    document_id: str
    status: str
    items: list[TextSegmentResponse]
    total: int
    offset: int
    limit: int


class ChunkGenerateResponse(BaseModel):
    status: str
    document_id: str
    total_segments: int
    chunks_generated: int
    characters_processed: int


class ChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    subject_id: str
    document_id: str
    extraction_id: str
    segment_id: str
    sequence_number: int
    locator_type: str
    locator_index: int
    locator_label: str | None
    text: str
    character_count: int
    created_at: datetime
    updated_at: datetime


class ChunkListResponse(BaseModel):
    document_id: str
    items: list[ChunkResponse]
    total: int
    offset: int
    limit: int


class SearchResultItem(BaseModel):
    chunk_id: str
    document_id: str
    document_title: str
    original_filename: str
    category: str
    segment_id: str
    locator_type: str
    locator_index: int
    locator_label: str | None
    snippet: str
    rank: float
    score: float


class SearchResponse(BaseModel):
    subject_id: str
    query: str
    total: int
    offset: int
    limit: int
    items: list[SearchResultItem]


class SearchStatusResponse(BaseModel):
    subject_id: str
    fts5_available: bool
    total_eligible_documents: int
    indexed_documents: int
    documents_needing_indexing: int
    total_chunks_indexed: int


class CitationItem(BaseModel):
    document_id: str
    document_title: str
    original_filename: str
    chunk_id: str
    segment_id: str
    locator_type: str
    locator_index: int
    locator_label: str | None
    snippet: str


class AssistantStatusResponse(BaseModel):
    subject_id: str
    provider: str
    model: str
    configured: bool


class ConversationCreate(BaseModel):
    title: str = Field(default="New Conversation", min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _strip_required(value, "Conversation title")


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    subject_id: str
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        return _strip_required(value, "Message")


class ConversationMessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    citations: list[CitationItem] = Field(default_factory=list)
    retrieval_meta: dict[str, object] | None = None
    created_at: datetime


class ConversationDetailResponse(BaseModel):
    conversation: ConversationResponse
    messages: list[ConversationMessageResponse]


class AskResponse(BaseModel):
    user_message: ConversationMessageResponse
    assistant_message: ConversationMessageResponse
    citations: list[CitationItem]


TaskType = Literal[
    "Assignment",
    "Test",
    "Exam",
    "Study Task",
    "Project",
    "Other",
]
TaskStatus = Literal["Pending", "In Progress", "Completed"]
TaskPriority = Literal["Low", "Medium", "High"]

_TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def _validate_optional_time(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _TIME_RE.match(cleaned):
        raise ValueError("due_time must be in HH:MM 24-hour format")
    return cleaned


class TaskCreateBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    task_type: TaskType = "Assignment"
    due_date: date
    due_time: str | None = None
    status: TaskStatus = "Pending"
    priority: TaskPriority = "Medium"

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _strip_required(value, "Task title")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @field_validator("due_time")
    @classmethod
    def validate_due_time(cls, value: str | None) -> str | None:
        return _validate_optional_time(value)


class TaskCreate(TaskCreateBase):
    subject_id: str = Field(min_length=1)


class TaskUpdate(BaseModel):
    subject_id: str | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    task_type: TaskType | None = None
    due_date: date | None = None
    due_time: str | None = None
    status: TaskStatus | None = None
    priority: TaskPriority | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Task title")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @field_validator("due_time")
    @classmethod
    def validate_due_time(cls, value: str | None) -> str | None:
        return _validate_optional_time(value)


class TaskResponse(BaseModel):
    id: str
    subject_id: str
    subject_name: str
    title: str
    description: str | None
    task_type: str
    due_date: date
    due_time: str | None
    status: str
    priority: str
    urgency: str
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class PlannerSummaryResponse(BaseModel):
    total_active: int
    upcoming_count: int
    approaching_count: int
    overdue_count: int
    completed_count: int
    next_upcoming: list[TaskResponse]


# --- Stage 010: Exam Mode ---

ExamMode = Literal["Practice", "Mock Exam"]
ExamScopeType = Literal["topic", "unit", "full_syllabus"]
ExamDifficulty = Literal["Easy", "Medium", "Hard", "Mixed"]
QuestionType = Literal["MCQ", "Short Answer", "Long Answer"]


class ExamSessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    mode: ExamMode = "Practice"
    scope_type: ExamScopeType = "full_syllabus"
    unit_id: str | None = None
    topic_id: str | None = None
    question_count: int = Field(default=3, ge=1, le=20)
    total_marks: float | None = Field(default=None, gt=0, le=200)
    difficulty: ExamDifficulty = "Mixed"
    question_types: list[QuestionType] = Field(
        default_factory=lambda: ["MCQ", "Short Answer"], min_length=1
    )
    time_limit_minutes: int | None = Field(default=None, ge=1, le=300)

    @field_validator("title")
    @classmethod
    def normalize_exam_title(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class ExamSourceRef(BaseModel):
    document_id: str
    document_title: str
    original_filename: str
    locator_label: str | None = None
    chunk_id: str | None = None
    segment_id: str | None = None


class ExamAnswerSave(BaseModel):
    student_answer: str = Field(max_length=10000)


class ExamAnswerView(BaseModel):
    id: str
    student_answer: str
    marks_awarded: float | None = None
    evaluation_feedback: str | None = None
    missing_key_points: list[str] = Field(default_factory=list)
    suggested_improvements: str | None = None
    evaluated_at: datetime | None = None
    submitted_at: datetime


class ExamQuestionView(BaseModel):
    id: str
    session_id: str
    question_order: int
    question_text: str
    question_type: str
    options: list[str] | None = None
    marks: float
    difficulty: str
    grounding_type: str
    unit_id: str | None = None
    topic_id: str | None = None
    topic_label: str | None = None
    source_references: list[ExamSourceRef] = Field(default_factory=list)
    # Answer-key protected during active Mock Exam (returned as null until evaluated)
    expected_answer: str | None = None
    marking_rubric: str | None = None
    answer: ExamAnswerView | None = None


class ExamSessionResponse(BaseModel):
    id: str
    subject_id: str
    title: str
    mode: str
    scope_type: str
    scope_unit_id: str | None
    scope_topic_id: str | None
    scope_label: str
    difficulty: str
    question_count: int
    total_marks: float
    time_limit_minutes: int | None
    status: str
    material_notice: str | None
    started_at: datetime
    submitted_at: datetime | None
    completed_at: datetime | None
    marks_obtained: float | None = None
    percentage: float | None = None
    answered_count: int = 0
    evaluated_count: int = 0


class ExamSessionDetailResponse(BaseModel):
    session: ExamSessionResponse
    questions: list[ExamQuestionView]


class ExamTopicBreakdown(BaseModel):
    topic_label: str
    topic_id: str | None = None
    attempts: int
    marks_obtained: float
    max_marks: float
    accuracy_pct: float


class ExamResultsResponse(BaseModel):
    session: ExamSessionResponse
    marks_obtained: float
    total_marks: float
    percentage: float
    questions: list[ExamQuestionView]
    topic_breakdown: list[ExamTopicBreakdown]
    disclaimer: str


class WeakTopicRecommendation(BaseModel):
    topic_label: str
    topic_id: str | None = None
    attempts: int
    marks_obtained: float
    max_marks: float
    accuracy_pct: float
    reason: str
    recommended_documents: list[str] = Field(default_factory=list)


class ExamPerformanceResponse(BaseModel):
    subject_id: str
    total_sessions: int
    evaluated_sessions: int
    total_evaluated_answers: int
    overall_marks_obtained: float
    overall_max_marks: float
    overall_accuracy_pct: float | None
    by_topic: list[ExamTopicBreakdown]
    by_question_type: list[dict[str, Any]]
    by_difficulty: list[dict[str, Any]]
    weak_topics: list[WeakTopicRecommendation]


# --- Stage 011: Visual Learning ---

LearningResourceType = Literal[
    "concept_explanation",
    "flowchart",
    "concept_diagram",
    "mind_map",
    "flashcards",
]
LearningComplexity = Literal["simple", "standard", "detailed"]
FlashcardReviewStatus = Literal["new", "understood", "needs_revision"]


class LearningResourceCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    resource_type: LearningResourceType
    complexity: LearningComplexity = "standard"
    unit_id: str | None = None
    topic_id: str | None = None
    card_count: int = Field(default=6, ge=2, le=20)

    @field_validator("title")
    @classmethod
    def normalize_lr_title(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class FlashcardProgressUpdate(BaseModel):
    review_status: FlashcardReviewStatus


class FlashcardProgressItem(BaseModel):
    card_id: str
    review_status: str
    review_count: int
    last_reviewed_at: datetime


class LearningResourceResponse(BaseModel):
    id: str
    subject_id: str
    unit_id: str | None
    topic_id: str | None
    title: str
    resource_type: str
    complexity: str
    scope_label: str
    content: dict[str, Any]
    source_references: list[ExamSourceRef] = Field(default_factory=list)
    grounding_type: str
    material_notice: str | None
    flashcard_progress: dict[str, FlashcardProgressItem] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class LearningResourceSummary(BaseModel):
    id: str
    subject_id: str
    unit_id: str | None
    topic_id: str | None
    title: str
    resource_type: str
    complexity: str
    scope_label: str
    grounding_type: str
    source_count: int
    card_count: int | None = None
    created_at: datetime
    updated_at: datetime


# --- Stage 012: Assignment & Research ---

ResearchProjectType = Literal[
    "Academic Assignment",
    "Research Report",
    "Presentation",
    "Speech",
    "Debate Preparation",
    "Script",
    "General Academic Writing",
]
ResearchArtifactType = Literal[
    "report",
    "presentation",
    "speech",
    "debate",
    "script",
    "article",
    "summary",
]
RequirementStatus = Literal["pending", "partial", "satisfied"]


class ResearchProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    project_type: ResearchProjectType = "Academic Assignment"
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("title")
    @classmethod
    def validate_rp_title(cls, value: str) -> str:
        return _strip_required(value, "Project title")

    @field_validator("description")
    @classmethod
    def normalize_rp_desc(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class ResearchProjectUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    status: Literal["draft", "in_progress", "completed"] | None = None


class AnalyzeInstructionsRequest(BaseModel):
    instructions_text: str | None = Field(default=None, max_length=20000)
    document_id: str | None = None


class RequirementCreate(BaseModel):
    requirement_text: str = Field(min_length=1, max_length=1000)
    category: str = Field(default="task", max_length=50)
    required: bool = True


class RequirementUpdate(BaseModel):
    requirement_text: str | None = Field(default=None, min_length=1, max_length=1000)
    category: str | None = Field(default=None, max_length=50)
    required: bool | None = None
    completion_status: RequirementStatus | None = None


class ResearchSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=400)
    include_internal: bool = True
    include_external: bool = False
    unit_id: str | None = None
    topic_id: str | None = None


class ManualSourceCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    source_type: Literal["Internal", "External"] = "External"
    url: str | None = Field(default=None, max_length=1000)
    publisher: str | None = Field(default=None, max_length=200)
    publication_date: str | None = Field(default=None, max_length=50)
    excerpt: str | None = Field(default=None, max_length=4000)


class ResearchNoteCreate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    source_id: str | None = None
    note_type: Literal["finding", "synthesis", "quote", "outline"] = "finding"


class ArtifactGenerateRequest(BaseModel):
    artifact_type: ResearchArtifactType
    title: str | None = Field(default=None, max_length=250)
    tone: str = Field(default="academic", max_length=50)
    audience: str = Field(default="university students", max_length=120)
    target_word_count: int = Field(default=600, ge=100, le=5000)
    citation_style: Literal["APA", "IEEE"] = "APA"
    instructions: str | None = Field(default=None, max_length=2000)
    slide_count: int = Field(default=6, ge=3, le=15)


class ArtifactUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=250)
    content: dict[str, Any]


class AssignmentReviewCreate(BaseModel):
    submitted_text: str | None = Field(default=None, max_length=30000)
    document_id: str | None = None
