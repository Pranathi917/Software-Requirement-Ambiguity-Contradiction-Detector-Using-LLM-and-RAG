from __future__ import annotations

import csv
import re
from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO, StringIO
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.analysis.rules import RequirementText, analyze_requirements
from backend.app.api.routes.analysis import run_rule_analysis
from backend.app.api.routes.common import get_project_or_404, get_requirement_or_404
from backend.app.core.config import get_settings
from backend.app.db.models import (
    AcceptanceCriterion,
    AnalysisRun,
    Finding,
    Project,
    Requirement,
    RevisedRequirement,
    SrsArtifact,
    TestCase,
)
from backend.app.db.session import get_db
from backend.app.schemas import (
    AcceptanceCriterionCreate,
    AcceptanceCriterionRead,
    AcceptanceCriterionUpdate,
    FindingRead,
    LLMAnalysisRead,
    QualityReportRead,
    RelatedRequirementRead,
    RevisionDecisionCreate,
    RevisedRequirementCreate,
    RevisedRequirementRead,
    RevisedRequirementUpdate,
    SrsArtifactRead,
    TestCaseCreate,
    TestCaseRead,
    TestCaseUpdate,
    TraceabilityRow,
)
from backend.app.services.project_deliverables import (
    build_quality_report,
    build_quality_report_pdf,
    build_srs_content,
    build_test_cases_csv,
    build_traceability_csv,
    build_traceability_rows,
    generate_srs_docx,
    generate_srs_pdf,
)
from backend.app.services.rag_llm import EmbeddingIndex, StructuredLLMService

router = APIRouter(prefix="/projects/{project_id}", tags=["requirement-assistant"])


@lru_cache(maxsize=1)
def _embedding_index() -> EmbeddingIndex:
    settings = get_settings()
    return EmbeddingIndex(settings.chroma_persist_directory, settings.embedding_model)


@lru_cache(maxsize=1)
def _llm_service() -> StructuredLLMService:
    settings = get_settings()
    api_key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
    return StructuredLLMService(
        settings.llm_provider,
        api_key,
        settings.llm_base_url,
        settings.llm_model,
        settings.llm_timeout_seconds,
    )


def _project_requirements(db: Session, project_id: UUID) -> list[Requirement]:
    return list(db.scalars(
        select(Requirement).where(Requirement.project_id == project_id).order_by(Requirement.created_at, Requirement.id)
    ))


def _all_project_deliverables(db: Session, project_id: UUID):
    project = get_project_or_404(db, project_id)
    requirements = _project_requirements(db, project_id)
    latest_run = db.scalar(
        select(AnalysisRun).where(
            AnalysisRun.project_id == project_id,
            AnalysisRun.status == "completed",
        ).order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc()).limit(1)
    )
    findings = list(db.scalars(
        select(Finding).where(Finding.analysis_run_id == latest_run.id).order_by(Finding.created_at, Finding.id)
    )) if latest_run else []
    revisions = list(db.scalars(select(RevisedRequirement).where(RevisedRequirement.project_id == project_id)))
    criteria = list(db.scalars(select(AcceptanceCriterion).where(AcceptanceCriterion.project_id == project_id)))
    test_cases = list(db.scalars(select(TestCase).where(TestCase.project_id == project_id)))
    return project, requirements, findings, revisions, criteria, test_cases, latest_run


def _retrieve_related(project_id: UUID, requirement_id: UUID, requirements: list[Requirement]) -> list[dict]:
    settings = get_settings()
    return _embedding_index().retrieve(
        project_id,
        requirement_id,
        requirements,
        limit=settings.rag_retrieval_limit,
        threshold=settings.rag_similarity_threshold,
    )


@router.post("/assistant/index")
def index_project_requirements(project_id: UUID, db: Session = Depends(get_db)) -> dict:
    get_project_or_404(db, project_id)
    requirements = _project_requirements(db, project_id)
    try:
        return {"project_id": str(project_id), **_embedding_index().sync_project(project_id, requirements)}
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.get("/requirements/{requirement_id}/related", response_model=list[RelatedRequirementRead])
def related_requirements(project_id: UUID, requirement_id: UUID, db: Session = Depends(get_db)) -> list[dict]:
    get_requirement_or_404(db, project_id, requirement_id)
    requirements = _project_requirements(db, project_id)
    try:
        _embedding_index().sync_project(project_id, requirements)
        return [
            {**item, "cosine_similarity": item.pop("score")}
            for item in _retrieve_related(project_id, requirement_id, requirements)
        ]
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post("/assistant/run", response_model=LLMAnalysisRead, status_code=status.HTTP_201_CREATED)
def run_assistant_analysis(project_id: UUID, db: Session = Depends(get_db)) -> LLMAnalysisRead:
    get_project_or_404(db, project_id)
    requirements = _project_requirements(db, project_id)
    llm = _llm_service()
    fallback_reason = None
    try:
        if not llm.available():
            raise RuntimeError("LLM_PROVIDER/API credentials are not configured")
        _embedding_index().sync_project(project_id, requirements)
        candidate_map: dict[UUID, list] = {}
        all_candidates = analyze_requirements([RequirementText(item.id, item.current_text) for item in requirements])
        for candidate in all_candidates:
            candidate_map.setdefault(candidate.requirement_id, []).append(candidate)

        run = AnalysisRun(
            project_id=project_id,
            status="running",
            analysis_method="llm",
            model_provider=f"{get_settings().llm_provider}:{get_settings().llm_model or 'configured-model'}",
            started_at=datetime.now(timezone.utc),
        )
        db.add(run)
        db.flush()
        allowed_ids = {item.id for item in requirements}
        for requirement in requirements:
            related = _retrieve_related(project_id, requirement.id, requirements)
            retrieved_ids = {UUID(item["requirement_id"]) for item in related}
            rule_items = candidate_map.get(requirement.id, [])
            output = llm.analyze(requirement.current_text, requirement.id, rule_items, related)
            for item in output.findings:
                if item.affected_requirement_id != requirement.id or item.affected_requirement_id not in allowed_ids:
                    raise RuntimeError("LLM returned an invalid affected requirement reference")
                related_ids = set(item.related_requirement_ids)
                if not related_ids <= allowed_ids or requirement.id in related_ids:
                    raise RuntimeError("LLM returned a related requirement outside this project")
                if not related_ids <= retrieved_ids:
                    raise RuntimeError("LLM referenced a requirement that was not returned by project-scoped retrieval")
                evidence_sources = [requirement.current_text]
                evidence_sources.extend(req.current_text for req in requirements if req.id in related_ids)
                if not any(item.evidence in source for source in evidence_sources):
                    raise RuntimeError("LLM evidence did not match the stored requirement text")
                related_models = [req for req in requirements if req.id in related_ids]
                db.add(Finding(
                    analysis_run_id=run.id,
                    requirement_id=requirement.id,
                    related_requirements=related_models,
                    category=item.category,
                    evidence=item.evidence,
                    explanation=f"{item.explanation}\nPotential impact: {item.impact}",
                    impact=item.impact,
                    assumptions="\n".join(item.assumptions) or None,
                    clarification_question=item.clarification_question,
                    severity=item.severity,
                    confidence=item.confidence,
                    suggested_rewrite=item.suggested_rewrite,
                    analysis_method="llm",
                    review_status="pending",
                ))
        run.status = "completed"
        run.completed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
        saved = list(db.scalars(select(Finding).where(Finding.analysis_run_id == run.id)))
        return LLMAnalysisRead(run=run, findings=saved, mode="llm_rag")
    except Exception as error:
        db.rollback()
        fallback_reason = str(error)
        fallback_run = run_rule_analysis(project_id, db)
        saved = list(db.scalars(select(Finding).where(Finding.analysis_run_id == fallback_run.id)))
        return LLMAnalysisRead(
            run=fallback_run,
            findings=saved,
            mode="rule_based_fallback",
            fallback_reason=fallback_reason,
        )


@router.get("/requirements/{requirement_id}/revisions", response_model=list[RevisedRequirementRead])
def list_revisions(project_id: UUID, requirement_id: UUID, db: Session = Depends(get_db)) -> list[RevisedRequirement]:
    get_requirement_or_404(db, project_id, requirement_id)
    return list(db.scalars(
        select(RevisedRequirement).where(RevisedRequirement.project_id == project_id, RevisedRequirement.requirement_id == requirement_id).order_by(RevisedRequirement.created_at.desc())
    ))


@router.post("/requirements/{requirement_id}/revisions", response_model=RevisedRequirementRead, status_code=status.HTTP_201_CREATED)
def create_revision(project_id: UUID, requirement_id: UUID, payload: RevisedRequirementCreate, db: Session = Depends(get_db)) -> RevisedRequirement:
    requirement = get_requirement_or_404(db, project_id, requirement_id)
    revision = RevisedRequirement(
        project_id=project_id,
        requirement_id=requirement.id,
        revised_text=payload.revised_text,
        rationale=payload.rationale,
        assumptions=payload.assumptions,
        review_status="draft",
    )
    db.add(revision)
    db.flush()
    for criterion_text in payload.acceptance_criteria:
        if criterion_text.strip():
            db.add(AcceptanceCriterion(project_id=project_id, requirement_id=requirement.id, revised_requirement_id=revision.id, criterion_text=criterion_text.strip()))
    db.commit()
    db.refresh(revision)
    return revision


@router.post("/requirements/{requirement_id}/improve", response_model=RevisedRequirementRead, status_code=status.HTTP_201_CREATED)
def generate_improvement(project_id: UUID, requirement_id: UUID, db: Session = Depends(get_db)) -> RevisedRequirement:
    requirement = get_requirement_or_404(db, project_id, requirement_id)
    llm = _llm_service()
    if not llm.available():
        raise HTTPException(status_code=503, detail="LLM credentials are not configured; no rewrite was generated.")
    requirements = _project_requirements(db, project_id)
    try:
        _embedding_index().sync_project(project_id, requirements)
        related = _retrieve_related(project_id, requirement_id, requirements)
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=f"RAG retrieval is unavailable: {error}") from error
    saved_findings = list(db.scalars(select(Finding).join(AnalysisRun).where(AnalysisRun.project_id == project_id, Finding.requirement_id == requirement_id)))
    findings_payload = [
        {
            "finding_id": str(item.id),
            "category": item.category,
            "evidence": item.evidence,
            "explanation": item.explanation,
            "clarification_question": item.clarification_question,
            "impact": item.impact,
            "assumptions": item.assumptions,
        }
        for item in saved_findings
    ]
    try:
        output = llm.revise(requirement.current_text, requirement.id, findings_payload, related)
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    revision = RevisedRequirement(project_id=project_id, requirement_id=requirement.id, revised_text=output.revised_text, rationale=output.rationale, assumptions="\n".join(output.assumptions) or None, review_status="draft")
    db.add(revision)
    db.flush()
    for criterion_text in output.acceptance_criteria:
        db.add(AcceptanceCriterion(project_id=project_id, requirement_id=requirement.id, revised_requirement_id=revision.id, criterion_text=criterion_text))
    db.commit()
    db.refresh(revision)
    return revision


@router.patch("/revisions/{revision_id}", response_model=RevisedRequirementRead)
def update_revision(project_id: UUID, revision_id: UUID, payload: RevisedRequirementUpdate, db: Session = Depends(get_db)) -> RevisedRequirement:
    revision = db.get(RevisedRequirement, revision_id)
    if revision is None or revision.project_id != project_id:
        raise HTTPException(status_code=404, detail="Revised requirement not found")
    if revision.review_status == "accepted" and payload.revised_text is not None and payload.revised_text != revision.revised_text:
        raise HTTPException(status_code=409, detail="Accepted revisions are immutable; create a new revision to change approved wording.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(revision, field, value)
    db.commit()
    db.refresh(revision)
    return revision


@router.post("/revisions/{revision_id}/decision", response_model=RevisedRequirementRead)
def decide_revision(project_id: UUID, revision_id: UUID, payload: RevisionDecisionCreate, db: Session = Depends(get_db)) -> RevisedRequirement:
    revision = db.get(RevisedRequirement, revision_id)
    if revision is None or revision.project_id != project_id:
        raise HTTPException(status_code=404, detail="Revised requirement not found")
    revision.review_status = payload.decision
    db.commit()
    db.refresh(revision)
    return revision


@router.get("/acceptance-criteria", response_model=list[AcceptanceCriterionRead])
def list_acceptance_criteria(project_id: UUID, db: Session = Depends(get_db)) -> list[AcceptanceCriterion]:
    get_project_or_404(db, project_id)
    return list(db.scalars(select(AcceptanceCriterion).where(AcceptanceCriterion.project_id == project_id).order_by(AcceptanceCriterion.created_at)))


@router.post("/requirements/{requirement_id}/acceptance-criteria", response_model=AcceptanceCriterionRead, status_code=status.HTTP_201_CREATED)
def create_acceptance_criterion(project_id: UUID, requirement_id: UUID, payload: AcceptanceCriterionCreate, db: Session = Depends(get_db)) -> AcceptanceCriterion:
    get_requirement_or_404(db, project_id, requirement_id)
    if payload.revised_requirement_id:
        revision = db.get(RevisedRequirement, payload.revised_requirement_id)
        if revision is None or revision.project_id != project_id or revision.requirement_id != requirement_id:
            raise HTTPException(status_code=422, detail="Revision must belong to this requirement and project")
    criterion = AcceptanceCriterion(project_id=project_id, requirement_id=requirement_id, **payload.model_dump())
    db.add(criterion)
    db.commit()
    db.refresh(criterion)
    return criterion


@router.patch("/acceptance-criteria/{criterion_id}", response_model=AcceptanceCriterionRead)
def update_acceptance_criterion(project_id: UUID, criterion_id: UUID, payload: AcceptanceCriterionUpdate, db: Session = Depends(get_db)) -> AcceptanceCriterion:
    criterion = db.get(AcceptanceCriterion, criterion_id)
    if criterion is None or criterion.project_id != project_id:
        raise HTTPException(status_code=404, detail="Acceptance criterion not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(criterion, field, value)
    db.commit()
    db.refresh(criterion)
    return criterion


@router.get("/test-cases", response_model=list[TestCaseRead])
def list_test_cases(project_id: UUID, db: Session = Depends(get_db)) -> list[TestCase]:
    get_project_or_404(db, project_id)
    return list(db.scalars(select(TestCase).where(TestCase.project_id == project_id).order_by(TestCase.test_case_key)))


@router.post("/test-cases", response_model=TestCaseRead, status_code=status.HTTP_201_CREATED)
def create_test_case(project_id: UUID, payload: TestCaseCreate, db: Session = Depends(get_db)) -> TestCase:
    requirement = get_requirement_or_404(db, project_id, payload.requirement_id)
    if payload.revised_requirement_id:
        revision = db.get(RevisedRequirement, payload.revised_requirement_id)
        if revision is None or revision.project_id != project_id or revision.requirement_id != requirement.id:
            raise HTTPException(status_code=422, detail="Revision must belong to this requirement and project")
    case = TestCase(project_id=project_id, **payload.model_dump())
    db.add(case)
    db.commit()
    db.refresh(case)
    return case


@router.patch("/test-cases/{test_case_id}", response_model=TestCaseRead)
def update_test_case(project_id: UUID, test_case_id: UUID, payload: TestCaseUpdate, db: Session = Depends(get_db)) -> TestCase:
    case = db.get(TestCase, test_case_id)
    if case is None or case.project_id != project_id:
        raise HTTPException(status_code=404, detail="Test case not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(case, field, value)
    db.commit()
    db.refresh(case)
    return case


@router.post("/test-cases/generate")
def generate_test_cases(project_id: UUID, db: Session = Depends(get_db)) -> dict:
    get_project_or_404(db, project_id)
    criteria = list(db.scalars(select(AcceptanceCriterion).where(AcceptanceCriterion.project_id == project_id, AcceptanceCriterion.status == "accepted")))
    existing = list(db.scalars(select(TestCase).where(TestCase.project_id == project_id)))
    existing_signatures = {
        (case.requirement_id, case.expected_result.casefold())
        for case in existing
    } | {
        (case.requirement_id, case.scenario.casefold())
        for case in existing
    }
    counter = len(existing) + 1
    generated = []
    for criterion in criteria:
        signature = (criterion.requirement_id, criterion.criterion_text.casefold())
        if signature in existing_signatures:
            continue
        requirement = db.get(Requirement, criterion.requirement_id)
        if requirement is None or requirement.project_id != project_id:
            continue
        revised = db.get(RevisedRequirement, criterion.revised_requirement_id) if criterion.revised_requirement_id else None
        if revised is None or revised.review_status != "accepted":
            continue
        key = f"TC-{counter:04d}"
        counter += 1
        folded = criterion.criterion_text.casefold()
        test_type = "negative" if any(word in folded for word in ("invalid", "reject", "not allowed", "unauthorized", "fail")) else "positive"
        generated.append(TestCase(
            project_id=project_id,
            requirement_id=requirement.id,
            revised_requirement_id=revised.id if revised else None,
            test_case_key=key,
            scenario=f"Verify acceptance criterion: {criterion.criterion_text}",
            preconditions="Use the project-defined test environment and required actor/access state.",
            test_steps="1. Arrange the stated preconditions.\n2. Perform the action described by the acceptance criterion.\n3. Observe the system result.",
            expected_result=criterion.criterion_text,
            test_type=test_type,
            review_status="pending",
        ))
    db.add_all(generated)
    db.commit()
    for item in generated:
        db.refresh(item)
    return {"generated_count": len(generated), "test_cases": [TestCaseRead.model_validate(item) for item in generated], "message": "Generated only from accepted acceptance criteria; review before execution."}


@router.get("/traceability", response_model=list[TraceabilityRow])
def traceability_matrix(project_id: UUID, db: Session = Depends(get_db)) -> list[dict[str, str]]:
    project, requirements, findings, revisions, criteria, cases, _latest = _all_project_deliverables(db, project_id)
    return build_traceability_rows(requirements, findings, revisions, criteria, cases)


@router.get("/traceability.csv")
def download_traceability(project_id: UUID, db: Session = Depends(get_db)) -> StreamingResponse:
    rows = traceability_matrix(project_id, db)
    content = build_traceability_csv(rows)
    return StreamingResponse(BytesIO(content), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="clearspec-{project_id}-traceability.csv"'})


@router.get("/test-cases.csv")
def download_test_cases(project_id: UUID, db: Session = Depends(get_db)) -> StreamingResponse:
    get_project_or_404(db, project_id)
    cases = list(db.scalars(select(TestCase).where(TestCase.project_id == project_id).order_by(TestCase.test_case_key)))
    return StreamingResponse(BytesIO(build_test_cases_csv(cases)), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="clearspec-{project_id}-test-cases.csv"'})


@router.get("/quality-report", response_model=QualityReportRead)
def quality_report(project_id: UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    return build_quality_report(*_all_project_deliverables(db, project_id))


@router.get("/quality-report.pdf")
def download_quality_report(project_id: UUID, db: Session = Depends(get_db)) -> StreamingResponse:
    project, requirements, findings, revisions, criteria, cases, latest = _all_project_deliverables(db, project_id)
    metrics = build_quality_report(project, requirements, findings, revisions, criteria, cases, latest)
    content = build_quality_report_pdf(project, metrics)
    return StreamingResponse(BytesIO(content), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="clearspec-{project_id}-quality-report.pdf"'})


@router.post("/srs/generate", response_model=SrsArtifactRead, status_code=status.HTTP_201_CREATED)
def generate_srs(project_id: UUID, format: str = "docx", db: Session = Depends(get_db)) -> SrsArtifact:
    if format not in {"docx", "pdf"}:
        raise HTTPException(status_code=422, detail="SRS format must be docx or pdf")
    project, requirements, findings, revisions, criteria, _cases, latest = _all_project_deliverables(db, project_id)
    content_data = build_srs_content(project, requirements, revisions, criteria, findings, latest)
    content = generate_srs_docx(content_data) if format == "docx" else generate_srs_pdf(content_data)
    safe_project_name = re.sub(r"[^A-Za-z0-9._-]+", "-", project.name).strip(".-_")[:100] or "project"
    file_name = f"{safe_project_name}-SRS.{format}"
    artifact = SrsArtifact(project_id=project_id, title=f"{project.name} SRS", format=format, file_name=file_name, content=content, status="generated")
    db.add(artifact)
    db.commit()
    db.refresh(artifact)
    return artifact


@router.get("/srs/artifacts", response_model=list[SrsArtifactRead])
def list_srs_artifacts(project_id: UUID, db: Session = Depends(get_db)) -> list[SrsArtifact]:
    get_project_or_404(db, project_id)
    return list(db.scalars(select(SrsArtifact).where(SrsArtifact.project_id == project_id).order_by(SrsArtifact.created_at.desc())))


@router.get("/srs/artifacts/{artifact_id}/download")
def download_srs_artifact(project_id: UUID, artifact_id: UUID, db: Session = Depends(get_db)) -> Response:
    artifact = db.get(SrsArtifact, artifact_id)
    if artifact is None or artifact.project_id != project_id:
        raise HTTPException(status_code=404, detail="SRS artifact not found")
    media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document" if artifact.format == "docx" else "application/pdf"
    return Response(content=artifact.content or b"", media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{artifact.file_name}"'})
