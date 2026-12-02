from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    Column,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base

finding_related_requirements = Table(
    "finding_related_requirements",
    Base.metadata,
    Column("finding_id", Uuid(as_uuid=True), ForeignKey("findings.id", ondelete="CASCADE"), primary_key=True),
    Column("requirement_id", Uuid(as_uuid=True), ForeignKey("requirements.id", ondelete="CASCADE"), primary_key=True),
)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Project(TimestampMixin, Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")

    requirements: Mapped[list[Requirement]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    analysis_runs: Mapped[list[AnalysisRun]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    revised_requirements: Mapped[list[RevisedRequirement]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    acceptance_criteria: Mapped[list[AcceptanceCriterion]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    test_cases: Mapped[list[TestCase]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    srs_artifacts: Mapped[list[SrsArtifact]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )


class Requirement(TimestampMixin, Base):
    __tablename__ = "requirements"
    __table_args__ = (
        UniqueConstraint("project_id", "requirement_key", name="uq_requirement_project_key"),
        CheckConstraint("source_page IS NULL OR source_page > 0", name="ck_requirement_source_page_positive"),
        Index("ix_requirements_project_created", "project_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    requirement_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    current_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_document: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_section: Mapped[str | None] = mapped_column(String(255), nullable=True)

    project: Mapped[Project] = relationship(back_populates="requirements")
    findings: Mapped[list[Finding]] = relationship(back_populates="requirement", passive_deletes=True)


class AnalysisRun(TimestampMixin, Base):
    __tablename__ = "analysis_runs"
    __table_args__ = (Index("ix_analysis_runs_project_created", "project_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued", server_default="queued")
    analysis_method: Mapped[str] = mapped_column(String(40), nullable=False)
    model_provider: Mapped[str | None] = mapped_column(String(100), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped[Project] = relationship(back_populates="analysis_runs")
    findings: Mapped[list[Finding]] = relationship(
        back_populates="analysis_run", cascade="all, delete-orphan", passive_deletes=True
    )


class Finding(TimestampMixin, Base):
    __tablename__ = "findings"
    __table_args__ = (
        CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="ck_finding_confidence_range"),
        Index("ix_findings_run_category", "analysis_run_id", "category"),
        Index("ix_findings_requirement", "requirement_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    clarification_question: Mapped[str | None] = mapped_column(Text, nullable=True)
    impact: Mapped[str | None] = mapped_column(Text, nullable=True)
    assumptions: Mapped[str | None] = mapped_column(Text, nullable=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    confidence: Mapped[float | None] = mapped_column(nullable=True)
    suggested_rewrite: Mapped[str | None] = mapped_column(Text, nullable=True)
    analysis_method: Mapped[str] = mapped_column(String(40), nullable=False)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")

    analysis_run: Mapped[AnalysisRun] = relationship(back_populates="findings")
    requirement: Mapped[Requirement] = relationship(back_populates="findings")
    related_requirements: Mapped[list[Requirement]] = relationship(secondary=finding_related_requirements)
    review_decisions: Mapped[list[ReviewDecision]] = relationship(
        back_populates="finding", cascade="all, delete-orphan", passive_deletes=True
    )


class ReviewDecision(TimestampMixin, Base):
    __tablename__ = "review_decisions"
    __table_args__ = (Index("ix_review_decisions_finding_created", "finding_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    finding_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("findings.id", ondelete="CASCADE"), nullable=False
    )
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    reviewer: Mapped[str | None] = mapped_column(String(160), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    finding: Mapped[Finding] = relationship(back_populates="review_decisions")


class RevisedRequirement(TimestampMixin, Base):
    __tablename__ = "revised_requirements"
    __table_args__ = (
        CheckConstraint("review_status IN ('draft', 'pending', 'accepted', 'rejected')", name="ck_revised_requirement_status"),
        Index("ix_revised_requirements_project_requirement", "project_id", "requirement_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    requirement_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False)
    revised_text: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    assumptions: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", server_default="draft")

    project: Mapped[Project] = relationship(back_populates="revised_requirements")
    requirement: Mapped[Requirement] = relationship()
    acceptance_criteria: Mapped[list[AcceptanceCriterion]] = relationship(back_populates="revised_requirement", cascade="all, delete-orphan", passive_deletes=True)
    test_cases: Mapped[list[TestCase]] = relationship(back_populates="revised_requirement", cascade="all, delete-orphan", passive_deletes=True)


class AcceptanceCriterion(TimestampMixin, Base):
    __tablename__ = "acceptance_criteria"
    __table_args__ = (Index("ix_acceptance_criteria_project_requirement", "project_id", "requirement_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    requirement_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False)
    revised_requirement_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("revised_requirements.id", ondelete="SET NULL"), nullable=True)
    criterion_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")

    project: Mapped[Project] = relationship(back_populates="acceptance_criteria")
    requirement: Mapped[Requirement] = relationship()
    revised_requirement: Mapped[RevisedRequirement | None] = relationship(back_populates="acceptance_criteria")


class TestCase(TimestampMixin, Base):
    __tablename__ = "test_cases"
    __table_args__ = (
        CheckConstraint("test_type IN ('positive', 'negative', 'boundary', 'security', 'performance')", name="ck_test_case_type"),
        Index("ix_test_cases_project_requirement", "project_id", "requirement_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    requirement_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False)
    revised_requirement_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("revised_requirements.id", ondelete="SET NULL"), nullable=True)
    test_case_key: Mapped[str] = mapped_column(String(80), nullable=False)
    scenario: Mapped[str] = mapped_column(Text, nullable=False)
    preconditions: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    test_steps: Mapped[str] = mapped_column(Text, nullable=False)
    expected_result: Mapped[str] = mapped_column(Text, nullable=False)
    test_type: Mapped[str] = mapped_column(String(24), nullable=False)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")

    project: Mapped[Project] = relationship(back_populates="test_cases")
    requirement: Mapped[Requirement] = relationship()
    revised_requirement: Mapped[RevisedRequirement | None] = relationship(back_populates="test_cases")


class SrsArtifact(TimestampMixin, Base):
    __tablename__ = "srs_artifacts"
    __table_args__ = (Index("ix_srs_artifacts_project_created", "project_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    format: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="generated", server_default="generated")
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[bytes | None] = mapped_column(nullable=True)

    project: Mapped[Project] = relationship(back_populates="srs_artifacts")