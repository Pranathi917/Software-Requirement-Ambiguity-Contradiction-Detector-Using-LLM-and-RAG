from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=10000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Project name cannot be blank")
        return normalized


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=10000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Project name cannot be blank")
        return normalized


class ProjectRead(ORMModel):
    id: UUID
    name: str
    description: str
    created_at: datetime
    updated_at: datetime


class RequirementCreate(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    requirement_key: str | None = Field(default=None, max_length=80)
    source_document: str | None = Field(default=None, max_length=255)
    source_page: int | None = Field(default=None, gt=0)
    source_section: str | None = Field(default=None, max_length=255)

    @field_validator("text")
    @classmethod
    def require_nonblank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Requirement text cannot be blank")
        return value

    @field_validator("requirement_key", "source_document", "source_section")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class RequirementUpdate(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=20000)
    requirement_key: str | None = Field(default=None, max_length=80)
    source_document: str | None = Field(default=None, max_length=255)
    source_page: int | None = Field(default=None, gt=0)
    source_section: str | None = Field(default=None, max_length=255)

    @field_validator("text")
    @classmethod
    def require_nonblank_text(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Requirement text cannot be blank")
        return value

    @field_validator("requirement_key", "source_document", "source_section")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class RequirementRead(ORMModel):
    id: UUID
    project_id: UUID
    requirement_key: str | None
    original_text: str
    current_text: str
    source_document: str | None
    source_page: int | None
    source_section: str | None
    created_at: datetime
    updated_at: datetime


AnalysisMethod = Literal["manual", "rule_based", "rag", "llm"]
AnalysisStatus = Literal["queued", "running", "completed", "failed"]


class AnalysisRunCreate(BaseModel):
    analysis_method: AnalysisMethod
    model_provider: str | None = Field(default=None, max_length=100)


class AnalysisRunUpdate(BaseModel):
    status: AnalysisStatus | None = None
    model_provider: str | None = Field(default=None, max_length=100)
    started_at: datetime | None = None
    completed_at: datetime | None = None


class AnalysisRunRead(ORMModel):
    id: UUID
    project_id: UUID
    status: str
    analysis_method: str
    model_provider: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


FindingCategory = Literal["ambiguity", "contradiction", "terminology", "missing_information", "security", "performance", "incomplete"]
FindingSeverity = Literal["low", "medium", "high", "critical"]
ReviewStatus = Literal["pending", "accepted", "rejected", "needs_clarification"]


class FindingCreate(BaseModel):
    requirement_id: UUID
    related_requirement_ids: list[UUID] = Field(default_factory=list, max_length=50)
    category: FindingCategory
    evidence: str = Field(min_length=1, max_length=10000)
    explanation: str = Field(min_length=1, max_length=10000)
    clarification_question: str | None = Field(default=None, max_length=5000)
    impact: str | None = Field(default=None, max_length=10000)
    assumptions: str | None = Field(default=None, max_length=10000)
    impact: str | None = Field(default=None, max_length=10000)
    assumptions: str | None = Field(default=None, max_length=10000)
    severity: FindingSeverity
    confidence: float | None = Field(default=None, ge=0, le=1)
    suggested_rewrite: str | None = Field(default=None, max_length=20000)
    analysis_method: AnalysisMethod
    review_status: ReviewStatus = "pending"

    @field_validator("evidence", "explanation")
    @classmethod
    def require_nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field cannot be blank")
        return value


class FindingUpdate(BaseModel):
    category: FindingCategory | None = None
    evidence: str | None = Field(default=None, min_length=1, max_length=10000)
    explanation: str | None = Field(default=None, min_length=1, max_length=10000)
    clarification_question: str | None = Field(default=None, max_length=5000)
    impact: str | None = Field(default=None, max_length=10000)
    assumptions: str | None = Field(default=None, max_length=10000)
    impact: str | None = Field(default=None, max_length=10000)
    assumptions: str | None = Field(default=None, max_length=10000)
    severity: FindingSeverity | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    suggested_rewrite: str | None = Field(default=None, max_length=20000)
    analysis_method: AnalysisMethod | None = None
    related_requirement_ids: list[UUID] | None = Field(default=None, max_length=50)

    @field_validator("evidence", "explanation")
    @classmethod
    def require_nonblank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Field cannot be blank")
        return value


class FindingRead(ORMModel):
    id: UUID
    analysis_run_id: UUID
    requirement_id: UUID
    requirement: RequirementRead
    related_requirements: list[RequirementRead]
    category: str
    evidence: str
    explanation: str
    clarification_question: str | None
    impact: str | None
    assumptions: str | None
    impact: str | None
    assumptions: str | None
    severity: str
    confidence: float | None
    suggested_rewrite: str | None
    analysis_method: str
    review_status: str
    created_at: datetime
    updated_at: datetime


class ReviewDecisionCreate(BaseModel):
    decision: Literal["accepted", "rejected", "needs_clarification"]
    reviewer: str | None = Field(default=None, max_length=160)
    comment: str | None = Field(default=None, max_length=5000)


class ReviewDecisionRead(ORMModel):
    id: UUID
    finding_id: UUID
    decision: str
    reviewer: str | None
    comment: str | None
    created_at: datetime
    updated_at: datetime


class DocumentTextPreview(BaseModel):
    filename: str = Field(default="Manual entry.txt", min_length=1, max_length=255)
    text: str = Field(min_length=1, max_length=2_000_000)


class DocumentPreviewItem(BaseModel):
    draft_id: UUID
    text: str = Field(min_length=1, max_length=20000)
    requirement_key: str | None = Field(default=None, max_length=80)
    source_page: int | None = Field(default=None, gt=0)
    source_section: str | None = Field(default=None, max_length=255)
    duplicate_matches: list[str] = Field(default_factory=list)


class DocumentPreviewRead(BaseModel):
    source_document: str
    items: list[DocumentPreviewItem]
    duplicate_count: int


class RequirementImportItem(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    requirement_key: str | None = Field(default=None, max_length=80)
    source_page: int | None = Field(default=None, gt=0)
    source_section: str | None = Field(default=None, max_length=255)

    @field_validator("text")
    @classmethod
    def require_nonblank_import_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Requirement text cannot be blank")
        return value


class DocumentImportCreate(BaseModel):
    source_document: str = Field(min_length=1, max_length=255)
    items: list[RequirementImportItem] = Field(min_length=1, max_length=500)


class DocumentImportRead(BaseModel):
    source_document: str
    imported_count: int
    duplicate_count: int
    warnings: list[str]
    requirements: list[RequirementRead]


class RevisedRequirementCreate(BaseModel):
    revised_text: str = Field(min_length=1, max_length=20000)
    rationale: str | None = Field(default=None, max_length=10000)
    assumptions: str | None = Field(default=None, max_length=10000)
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("revised_text")
    @classmethod
    def revised_text_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Revised requirement cannot be blank")
        return value


class RevisedRequirementUpdate(BaseModel):
    revised_text: str | None = Field(default=None, min_length=1, max_length=20000)
    rationale: str | None = Field(default=None, max_length=10000)
    assumptions: str | None = Field(default=None, max_length=10000)
    review_status: Literal["draft", "pending", "accepted", "rejected"] | None = None


class RevisionDecisionCreate(BaseModel):
    decision: Literal["accepted", "rejected", "pending"]


class RevisedRequirementRead(ORMModel):
    id: UUID
    project_id: UUID
    requirement_id: UUID
    revised_text: str
    rationale: str | None
    assumptions: str | None
    review_status: str
    created_at: datetime
    updated_at: datetime


class AcceptanceCriterionCreate(BaseModel):
    criterion_text: str = Field(min_length=1, max_length=5000)
    revised_requirement_id: UUID | None = None
    status: Literal["pending", "accepted", "rejected"] = "pending"

    @field_validator("criterion_text")
    @classmethod
    def criterion_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Acceptance criterion cannot be blank")
        return value


class AcceptanceCriterionUpdate(BaseModel):
    criterion_text: str | None = Field(default=None, min_length=1, max_length=5000)
    status: Literal["pending", "accepted", "rejected"] | None = None


class AcceptanceCriterionRead(ORMModel):
    id: UUID
    project_id: UUID
    requirement_id: UUID
    revised_requirement_id: UUID | None
    criterion_text: str
    status: str
    created_at: datetime
    updated_at: datetime


class TestCaseCreate(BaseModel):
    requirement_id: UUID
    revised_requirement_id: UUID | None = None
    test_case_key: str = Field(min_length=1, max_length=80)
    scenario: str = Field(min_length=1, max_length=5000)
    preconditions: str = Field(default="", max_length=5000)
    test_steps: str = Field(min_length=1, max_length=10000)
    expected_result: str = Field(min_length=1, max_length=5000)
    test_type: Literal["positive", "negative", "boundary", "security", "performance"]
    review_status: Literal["pending", "accepted", "rejected"] = "pending"


class TestCaseUpdate(BaseModel):
    scenario: str | None = Field(default=None, min_length=1, max_length=5000)
    preconditions: str | None = Field(default=None, max_length=5000)
    test_steps: str | None = Field(default=None, min_length=1, max_length=10000)
    expected_result: str | None = Field(default=None, min_length=1, max_length=5000)
    test_type: Literal["positive", "negative", "boundary", "security", "performance"] | None = None
    review_status: Literal["pending", "accepted", "rejected"] | None = None


class TestCaseRead(ORMModel):
    id: UUID
    project_id: UUID
    requirement_id: UUID
    requirement: RequirementRead
    revised_requirement_id: UUID | None
    test_case_key: str
    scenario: str
    preconditions: str
    test_steps: str
    expected_result: str
    test_type: str
    review_status: str
    created_at: datetime
    updated_at: datetime


class RelatedRequirementRead(BaseModel):
    requirement_id: UUID
    requirement_key: str | None
    text: str
    source_document: str | None
    source_page: int | None
    source_section: str | None
    cosine_similarity: float = Field(ge=-1, le=1)


class RAGIndexRead(BaseModel):
    project_id: UUID
    indexed_count: int
    backend: str = "chromadb"


class LLMAnalysisRead(BaseModel):
    run: AnalysisRunRead
    findings: list[FindingRead]
    mode: Literal["llm_rag", "rule_based_fallback"]
    fallback_reason: str | None = None


class QualityReportRead(BaseModel):
    project_id: UUID
    project_title: str
    total_requirements: int
    requirements_analyzed: int
    ambiguous_requirements: int
    contradictory_requirement_pairs: int
    missing_information_findings: int
    accepted_findings: int
    rejected_findings: int
    unresolved_requirements: int
    approved_revised_requirements: int
    generated_test_cases: int
    acceptance_criteria: int
    quality_score: int = Field(ge=0, le=100)
    quality_score_formula: str
    quality_score_basis: str


class SrsArtifactRead(ORMModel):
    id: UUID
    project_id: UUID
    title: str
    format: str
    status: str
    file_name: str
    created_at: datetime
    updated_at: datetime


class TraceabilityRow(BaseModel):
    requirement_id: str
    original_requirement: str
    detected_issues: str
    finding_ids: str
    revised_requirement: str
    revision_id: str
    review_status: str
    acceptance_criteria: str
    test_case_ids: str