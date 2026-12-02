from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.db.models import AnalysisRun, Finding, Project, Requirement


def get_project_or_404(db: Session, project_id: UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def get_requirement_or_404(db: Session, project_id: UUID, requirement_id: UUID) -> Requirement:
    requirement = db.get(Requirement, requirement_id)
    if requirement is None or requirement.project_id != project_id:
        raise HTTPException(status_code=404, detail="Requirement not found")
    return requirement


def get_run_or_404(db: Session, project_id: UUID, run_id: UUID) -> AnalysisRun:
    run = db.get(AnalysisRun, run_id)
    if run is None or run.project_id != project_id:
        raise HTTPException(status_code=404, detail="Analysis run not found")
    return run


def get_finding_or_404(db: Session, run_id: UUID, finding_id: UUID) -> Finding:
    finding = db.get(Finding, finding_id)
    if finding is None or finding.analysis_run_id != run_id:
        raise HTTPException(status_code=404, detail="Finding not found")
    return finding