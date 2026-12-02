from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.db.session import get_db

router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    service: str
    database: str
    database_backend: str


@router.get("/health", response_model=HealthResponse, tags=["health"])
def health_check(db: Session = Depends(get_db)) -> HealthResponse | JSONResponse:
    database_backend = db.get_bind().dialect.name
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={
                "status": "degraded",
                "service": "available",
                "database": "unavailable",
                "database_backend": database_backend,
            },
        )

    return HealthResponse(
        status="ok",
        service="available",
        database="connected",
        database_backend=database_backend,
    )