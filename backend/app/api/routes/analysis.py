from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.analysis.rules import RequirementText, analyze_requirements
from backend.app.api.routes.common import (
    get_finding_or_404,
    get_project_or_404,
    get_requirement_or_404,
    get_run_or_404,
)
from backend.app.db.models import AnalysisRun, Finding, Requirement, ReviewDecision
from backend.app.db.session import get_db
from backend.app.schemas import (
    AnalysisRunCreate,
    AnalysisRunRead,
    AnalysisRunUpdate,
    FindingCreate,
    FindingRead,
    FindingUpdate,
    ReviewDecisionCreate,
    ReviewDecisionRead,
)

router = APIRouter(prefix="/projects/{project_id}/analysis-runs", tags=["analysis"])


@router.get("", response_model=list[AnalysisRunRead])
def list_analysis_runs(project_id: UUID, db: Session = Depends(get_db)) -> list[AnalysisRun]:
    get_project_or_404(db, project_id)
    query = select(AnalysisRun).where(AnalysisRun.project_id == project_id).order_by(
        AnalysisRun.created_at.desc(), AnalysisRun.id
    )
    return list(db.scalars(query))


@router.post("", response_model=AnalysisRunRead, status_code=status.HTTP_201_CREATED)
def create_analysis_run(
    project_id: UUID, payload: AnalysisRunCreate, db: Session = Depends(get_db)
) -> AnalysisRun:
    get_project_or_404(db, project_id)
    run = AnalysisRun(
        project_id=project_id,
        analysis_method=payload.analysis_method,
        model_provider=payload.model_provider,
        status="queued",
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


@router.post("/run-rule-analysis", response_model=AnalysisRunRead, status_code=status.HTTP_201_CREATED)
def run_rule_analysis(project_id: UUID, db: Session = Depends(get_db)) -> AnalysisRun:
    get_project_or_404(db, project_id)
    requirements = list(
        db.scalars(
            select(Requirement).where(Requirement.project_id == project_id).order_by(
                Requirement.created_at, Requirement.id
            )
        )
    )
    started_at = datetime.now(timezone.utc)
    run = AnalysisRun(
        project_id=project_id,
        status="running",
        analysis_method="rule_based",
        started_at=started_at,
    )
    db.add(run)
    db.flush()
    try:
        candidates = analyze_requirements(
            [RequirementText(id=item.id, text=item.current_text) for item in requirements]
        )
        for candidate in candidates:
            related = [
                item for item in requirements if item.id in candidate.related_requirement_ids
            ]
            db.add(
                Finding(
                    analysis_run_id=run.id,
                    requirement_id=candidate.requirement_id,
                    related_requirements=related,
                    category=candidate.category,
                    evidence=candidate.evidence,
                    explanation=candidate.explanation,
                    clarification_question=candidate.clarification_question,
                    severity=candidate.severity,
                    confidence=candidate.confidence,
                    suggested_rewrite=None,
                    analysis_method="rule_based",
                    review_status="pending",
                )
            )
        run.status = "completed"
        run.completed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
        return run
    except Exception:
        db.rollback()
        raise


@router.get("/{run_id}", response_model=AnalysisRunRead)
def read_analysis_run(project_id: UUID, run_id: UUID, db: Session = Depends(get_db)) -> AnalysisRun:
    return get_run_or_404(db, project_id, run_id)


@router.patch("/{run_id}", response_model=AnalysisRunRead)
def update_analysis_run(
    project_id: UUID,
    run_id: UUID,
    payload: AnalysisRunUpdate,
    db: Session = Depends(get_db),
) -> AnalysisRun:
    run = get_run_or_404(db, project_id, run_id)
    for field, value in payload.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(run, field, value)
    db.commit()
    db.refresh(run)
    return run


@router.delete("/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_analysis_run(project_id: UUID, run_id: UUID, db: Session = Depends(get_db)) -> Response:
    run = get_run_or_404(db, project_id, run_id)
    db.delete(run)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{run_id}/findings", response_model=list[FindingRead])
def list_findings(project_id: UUID, run_id: UUID, db: Session = Depends(get_db)) -> list[Finding]:
    run = get_run_or_404(db, project_id, run_id)
    query = select(Finding).where(Finding.analysis_run_id == run.id).order_by(Finding.created_at, Finding.id)
    return list(db.scalars(query))


def validate_related_requirements(
    db: Session,
    project_id: UUID,
    primary_requirement_id: UUID,
    related_requirement_ids: list[UUID],
) -> list[Requirement]:
    unique_ids = list(dict.fromkeys(related_requirement_ids))
    if primary_requirement_id in unique_ids:
        raise HTTPException(status_code=422, detail="A finding cannot relate a requirement to itself")
    requirements = list(db.scalars(select(Requirement).where(Requirement.id.in_(unique_ids)))) if unique_ids else []
    if len(requirements) != len(unique_ids) or any(req.project_id != project_id for req in requirements):
        raise HTTPException(status_code=422, detail="Related requirements must belong to this project")
    return requirements


@router.post("/{run_id}/findings", response_model=FindingRead, status_code=status.HTTP_201_CREATED)
def create_finding(
    project_id: UUID,
    run_id: UUID,
    payload: FindingCreate,
    db: Session = Depends(get_db),
) -> Finding:
    run = get_run_or_404(db, project_id, run_id)
    requirement = get_requirement_or_404(db, project_id, payload.requirement_id)
    related = validate_related_requirements(
        db, project_id, requirement.id, payload.related_requirement_ids
    )
    finding = Finding(
        analysis_run_id=run.id,
        requirement_id=requirement.id,
        category=payload.category,
        evidence=payload.evidence,
        explanation=payload.explanation,
        severity=payload.severity,
        confidence=payload.confidence,
        suggested_rewrite=payload.suggested_rewrite,
        analysis_method=payload.analysis_method,
        review_status=payload.review_status,
        related_requirements=related,
    )
    db.add(finding)
    db.commit()
    db.refresh(finding)
    return finding


@router.get("/{run_id}/findings/{finding_id}", response_model=FindingRead)
def read_finding(
    project_id: UUID, run_id: UUID, finding_id: UUID, db: Session = Depends(get_db)
) -> Finding:
    get_run_or_404(db, project_id, run_id)
    return get_finding_or_404(db, run_id, finding_id)


@router.patch("/{run_id}/findings/{finding_id}", response_model=FindingRead)
def update_finding(
    project_id: UUID,
    run_id: UUID,
    finding_id: UUID,
    payload: FindingUpdate,
    db: Session = Depends(get_db),
) -> Finding:
    get_run_or_404(db, project_id, run_id)
    finding = get_finding_or_404(db, run_id, finding_id)
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    related_ids = changes.pop("related_requirement_ids", None)
    for field, value in changes.items():
        setattr(finding, field, value)
    if related_ids is not None:
        finding.related_requirements = validate_related_requirements(
            db, project_id, finding.requirement_id, related_ids
        )
    db.commit()
    db.refresh(finding)
    return finding


@router.delete("/{run_id}/findings/{finding_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_finding(
    project_id: UUID, run_id: UUID, finding_id: UUID, db: Session = Depends(get_db)
) -> Response:
    get_run_or_404(db, project_id, run_id)
    finding = get_finding_or_404(db, run_id, finding_id)
    db.delete(finding)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{run_id}/findings/{finding_id}/review-decisions",
    response_model=list[ReviewDecisionRead],
)
def list_review_decisions(
    project_id: UUID, run_id: UUID, finding_id: UUID, db: Session = Depends(get_db)
) -> list[ReviewDecision]:
    get_run_or_404(db, project_id, run_id)
    finding = get_finding_or_404(db, run_id, finding_id)
    query = select(ReviewDecision).where(ReviewDecision.finding_id == finding.id).order_by(
        ReviewDecision.created_at, ReviewDecision.id
    )
    return list(db.scalars(query))


@router.post(
    "/{run_id}/findings/{finding_id}/review-decisions",
    response_model=ReviewDecisionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_review_decision(
    project_id: UUID,
    run_id: UUID,
    finding_id: UUID,
    payload: ReviewDecisionCreate,
    db: Session = Depends(get_db),
) -> ReviewDecision:
    get_run_or_404(db, project_id, run_id)
    finding = get_finding_or_404(db, run_id, finding_id)
    decision = ReviewDecision(
        finding_id=finding.id,
        decision=payload.decision,
        reviewer=payload.reviewer,
        comment=payload.comment,
        created_at=datetime.now(timezone.utc),
    )
    finding.review_status = payload.decision
    if payload.decision in {"accepted", "rejected", "needs_clarification"}:
        finding.updated_at = datetime.now(timezone.utc)
    db.add(decision)
    db.commit()
    db.refresh(decision)
    return decision