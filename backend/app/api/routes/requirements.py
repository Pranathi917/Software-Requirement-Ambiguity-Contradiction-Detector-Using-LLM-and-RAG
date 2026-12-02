from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from backend.app.api.routes.common import get_project_or_404, get_requirement_or_404
from backend.app.db.models import (
    Finding,
    Requirement,
    ReviewDecision,
    finding_related_requirements,
)
from backend.app.db.session import get_db
from backend.app.schemas import RequirementCreate, RequirementRead, RequirementUpdate

router = APIRouter(prefix="/projects/{project_id}/requirements", tags=["requirements"])


@router.delete("")
def clear_project_requirements(project_id: UUID, db: Session = Depends(get_db)) -> dict[str, int]:
    get_project_or_404(db, project_id)
    requirement_ids = list(
        db.scalars(select(Requirement.id).where(Requirement.project_id == project_id))
    )
    if not requirement_ids:
        return {"deleted_count": 0, "deleted_findings_count": 0}

    finding_ids = select(Finding.id).where(Finding.requirement_id.in_(requirement_ids))
    db.execute(delete(ReviewDecision).where(ReviewDecision.finding_id.in_(finding_ids)))
    db.execute(
        delete(finding_related_requirements).where(
            or_(
                finding_related_requirements.c.finding_id.in_(finding_ids),
                finding_related_requirements.c.requirement_id.in_(requirement_ids),
            )
        )
    )
    findings_result = db.execute(delete(Finding).where(Finding.requirement_id.in_(requirement_ids)))
    db.execute(delete(Requirement).where(Requirement.id.in_(requirement_ids)))
    db.commit()
    return {
        "deleted_count": len(requirement_ids),
        "deleted_findings_count": findings_result.rowcount or 0,
    }


@router.get("", response_model=list[RequirementRead])
def list_requirements(project_id: UUID, db: Session = Depends(get_db)) -> list[Requirement]:
    get_project_or_404(db, project_id)
    query = select(Requirement).where(Requirement.project_id == project_id).order_by(
        Requirement.created_at, Requirement.id
    )
    return list(db.scalars(query))


@router.post("", response_model=RequirementRead, status_code=status.HTTP_201_CREATED)
def create_requirement(
    project_id: UUID, payload: RequirementCreate, db: Session = Depends(get_db)
) -> Requirement:
    get_project_or_404(db, project_id)
    requirement = Requirement(
        project_id=project_id,
        requirement_key=payload.requirement_key,
        original_text=payload.text,
        current_text=payload.text,
        source_document=payload.source_document,
        source_page=payload.source_page,
        source_section=payload.source_section,
    )
    db.add(requirement)
    db.commit()
    db.refresh(requirement)
    return requirement


@router.get("/{requirement_id}", response_model=RequirementRead)
def read_requirement(project_id: UUID, requirement_id: UUID, db: Session = Depends(get_db)) -> Requirement:
    return get_requirement_or_404(db, project_id, requirement_id)


@router.patch("/{requirement_id}", response_model=RequirementRead)
def update_requirement(
    project_id: UUID,
    requirement_id: UUID,
    payload: RequirementUpdate,
    db: Session = Depends(get_db),
) -> Requirement:
    requirement = get_requirement_or_404(db, project_id, requirement_id)
    changes = payload.model_dump(exclude_unset=True)
    text = changes.pop("text", None)
    if text is not None:
        requirement.current_text = text
    for field, value in changes.items():
        setattr(requirement, field, value)
    db.commit()
    db.refresh(requirement)
    return requirement


@router.delete("/{requirement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_requirement(project_id: UUID, requirement_id: UUID, db: Session = Depends(get_db)) -> Response:
    requirement = get_requirement_or_404(db, project_id, requirement_id)
    db.delete(requirement)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)