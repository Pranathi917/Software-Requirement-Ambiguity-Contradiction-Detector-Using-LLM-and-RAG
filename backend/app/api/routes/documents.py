from collections import defaultdict
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.routes.common import get_project_or_404
from backend.app.db.models import Requirement
from backend.app.db.session import get_db
from backend.app.schemas import (
    DocumentImportCreate,
    DocumentImportRead,
    DocumentPreviewItem,
    DocumentPreviewRead,
    DocumentTextPreview,
    RequirementRead,
)
from backend.app.services.document_parser import (
    MAX_DOCUMENT_BYTES,
    DocumentInputError,
    extract_statements,
    safe_filename,
)

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["documents"])


def _normalize_statement(text: str) -> str:
    return " ".join(text.split()).casefold()


def _create_preview(
    project_id: UUID,
    filename: str,
    content: bytes,
    content_type: str | None,
    db: Session,
) -> DocumentPreviewRead:
    get_project_or_404(db, project_id)
    try:
        extracted = extract_statements(filename, content, content_type)
    except DocumentInputError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    existing = list(db.scalars(select(Requirement).where(Requirement.project_id == project_id)))
    existing_by_text: dict[str, list[Requirement]] = defaultdict(list)
    existing_by_key: dict[str, list[Requirement]] = defaultdict(list)
    for requirement in existing:
        existing_by_text[_normalize_statement(requirement.current_text)].append(requirement)
        if requirement.requirement_key:
            existing_by_key[requirement.requirement_key.casefold()].append(requirement)

    seen_text: dict[str, int] = {}
    seen_key: dict[str, int] = {}
    items: list[DocumentPreviewItem] = []
    duplicate_count = 0
    for index, statement in enumerate(extracted, start=1):
        matches: list[str] = []
        normalized_text = _normalize_statement(statement.text)
        for requirement in existing_by_text.get(normalized_text, []):
            matches.append(f"Existing requirement {requirement.requirement_key or str(requirement.id)[:8]}")
        if normalized_text in seen_text:
            matches.append(f"Earlier preview segment {seen_text[normalized_text]}")
        if statement.requirement_key:
            normalized_key = statement.requirement_key.casefold()
            for requirement in existing_by_key.get(normalized_key, []):
                label = requirement.requirement_key or str(requirement.id)[:8]
                match = f"Requirement key {label} is already in this project"
                if match not in matches:
                    matches.append(match)
            if normalized_key in seen_key:
                matches.append(f"Requirement key repeats in preview segment {seen_key[normalized_key]}")
            seen_key.setdefault(normalized_key, index)
        seen_text.setdefault(normalized_text, index)
        if matches:
            duplicate_count += 1
        items.append(
            DocumentPreviewItem(
                draft_id=uuid4(),
                text=statement.text,
                requirement_key=statement.requirement_key,
                source_page=statement.source_page,
                source_section=statement.source_section,
                duplicate_matches=matches,
            )
        )

    return DocumentPreviewRead(source_document=filename, items=items, duplicate_count=duplicate_count)


@router.post("/preview", response_model=DocumentPreviewRead)
async def preview_document(
    project_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> DocumentPreviewRead:
    filename = safe_filename(file.filename)
    content = await file.read(MAX_DOCUMENT_BYTES + 1)
    return _create_preview(project_id, filename, content, file.content_type, db)


@router.post("/preview-text", response_model=DocumentPreviewRead)
def preview_manual_text(
    project_id: UUID,
    payload: DocumentTextPreview,
    db: Session = Depends(get_db),
) -> DocumentPreviewRead:
    filename = safe_filename(payload.filename)
    content = payload.text.encode("utf-8")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=422, detail="Text exceeds the 10 MB processing limit")
    return _create_preview(project_id, filename, content, "text/plain", db)


@router.post("/import", response_model=DocumentImportRead, status_code=status.HTTP_201_CREATED)
def confirm_document_import(
    project_id: UUID,
    payload: DocumentImportCreate,
    db: Session = Depends(get_db),
) -> DocumentImportRead:
    get_project_or_404(db, project_id)
    filename = safe_filename(payload.source_document)
    existing = list(db.scalars(select(Requirement).where(Requirement.project_id == project_id)))
    used_keys = {item.requirement_key.casefold() for item in existing if item.requirement_key}
    existing_texts = {_normalize_statement(item.current_text) for item in existing}
    incoming_texts: set[str] = set()
    duplicate_count = 0
    warnings: list[str] = []
    imported: list[Requirement] = []

    for item_index, item in enumerate(payload.items, start=1):
        normalized_text = _normalize_statement(item.text)
        if normalized_text in existing_texts or normalized_text in incoming_texts:
            duplicate_count += 1
            warnings.append(f"Segment {item_index} duplicates saved or earlier imported text; it was retained.")
        incoming_texts.add(normalized_text)

        key = item.requirement_key
        if key and key.casefold() in used_keys:
            warnings.append(
                f"Segment {item_index} repeats requirement key {key}; imported without that key. The source text is unchanged."
            )
            key = None
        if key:
            used_keys.add(key.casefold())

        imported.append(
            Requirement(
                project_id=project_id,
                requirement_key=key,
                original_text=item.text,
                current_text=item.text,
                source_document=filename,
                source_page=item.source_page,
                source_section=item.source_section,
            )
        )

    db.add_all(imported)
    db.commit()
    for requirement in imported:
        db.refresh(requirement)
    return DocumentImportRead(
        source_document=filename,
        imported_count=len(imported),
        duplicate_count=duplicate_count,
        warnings=warnings,
        requirements=[RequirementRead.model_validate(item) for item in imported],
    )