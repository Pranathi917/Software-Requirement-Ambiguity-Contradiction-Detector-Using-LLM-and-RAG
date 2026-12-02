from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.exceptions import RequestValidationError

from backend.app.api.errors import (
    database_error_handler,
    http_error_handler,
    integrity_error_handler,
    unexpected_error_handler,
    validation_error_handler,
)
from backend.app.api.routes.health import router as health_router
from backend.app.api.routes.analysis import router as analysis_router
from backend.app.api.routes.documents import router as documents_router
from backend.app.api.routes.deliverables import router as deliverables_router
from backend.app.api.routes.projects import router as projects_router
from backend.app.api.routes.requirements import router as requirements_router
from backend.app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title="ClearSpec API",
    description="Project, requirement, analysis-run, finding, and review record APIs for ClearSpec.",
    version="0.2.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)
app.add_exception_handler(StarletteHTTPException, http_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(IntegrityError, integrity_error_handler)
app.add_exception_handler(SQLAlchemyError, database_error_handler)
app.add_exception_handler(Exception, unexpected_error_handler)
app.include_router(health_router, prefix="/api")
app.include_router(projects_router, prefix="/api")
app.include_router(requirements_router, prefix="/api")
app.include_router(analysis_router, prefix="/api")
app.include_router(documents_router, prefix="/api")
app.include_router(deliverables_router, prefix="/api")