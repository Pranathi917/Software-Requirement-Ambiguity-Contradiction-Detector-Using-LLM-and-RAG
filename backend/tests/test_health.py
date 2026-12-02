import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

from backend.app.api.routes.health import get_db
from backend.app.main import app


class HealthySession:
    def get_bind(self):
        return create_engine("sqlite+pysqlite:///:memory:")

    def execute(self, statement):
        assert str(statement) == "SELECT 1"
        return 1

    def close(self):
        pass


class UnavailableSession(HealthySession):
    def execute(self, statement):
        raise SQLAlchemyError(f"database is unavailable while executing {statement}")


@pytest.fixture
def client():
    app.dependency_overrides[get_db] = lambda: HealthySession()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_health_reports_api_and_database_ready(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "available",
        "database": "connected",
        "database_backend": "sqlite",
    }


def test_health_reports_database_unavailable():
    app.dependency_overrides[get_db] = lambda: UnavailableSession()
    try:
        with TestClient(app) as test_client:
            response = test_client.get("/api/health")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "service": "available",
        "database": "unavailable",
        "database_backend": "sqlite",
    }