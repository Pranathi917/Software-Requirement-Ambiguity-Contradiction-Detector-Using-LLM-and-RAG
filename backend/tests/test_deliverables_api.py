from io import BytesIO
import sys
from types import SimpleNamespace
from docx import Document
from pypdf import PdfReader
import pytest

from backend.app.api.routes import deliverables
from backend.app.services.rag_llm import LLMFinding, LLMFindingSet, StructuredLLMService


def create_project(client):
    response = client.post("/api/projects", json={"name": "SRS deliverables", "description": "Project for deliverable verification."})
    assert response.status_code == 201
    return response.json()


def add_requirement(client, project_id, key, text):
    response = client.post(f"/api/projects/{project_id}/requirements", json={"requirement_key": key, "text": text})
    assert response.status_code == 201
    return response.json()


def test_ollama_revision_uses_local_default_endpoint_without_api_key(monkeypatch):
    calls = {}

    class FakeOpenAI:
        def __init__(self, **kwargs):
            calls["client"] = kwargs
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        def create(self, **kwargs):
            calls["request"] = kwargs
            content = '{"revision":"The service shall respond within the agreed target.","reasoning":"Clarifies the response objective.","assumptions":"The project owner must provide the 5-second target.","criteria":"The agreed target is met."}'
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    service = StructuredLLMService("ollama", None, None, None)

    result = service.revise("The service shall respond quickly.", "req-1", [], [])

    assert service.available()
    assert result.revised_text == "The service shall respond within the agreed target."
    assert result.assumptions[0] == "The project owner must provide the [stakeholder-defined value] target."
    assert result.acceptance_criteria == ["The agreed target is met."]
    assert calls["client"]["api_key"] == "ollama"
    assert calls["client"]["base_url"] == "http://127.0.0.1:11434/v1"
    assert calls["request"]["model"] == "qwen2.5:1.5b"
    assert calls["request"]["max_tokens"] == 512


def test_ollama_revision_replaces_unsourced_numeric_values_with_placeholders(monkeypatch):
    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        def create(self, **kwargs):
            content = '{"revised_text":"The service shall respond within 5 seconds.","rationale":"Clarifies timing.","assumptions":[],"acceptance_criteria":[]}'
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    service = StructuredLLMService("ollama", None, None, None)

    result = service.revise(
        "The service shall respond quickly.",
        "req-1",
        [],
        [{"text": "The dashboard shall display within 2 seconds."}, {"text": "The dashboard shall display within 10 seconds."}],
    )
    assert "within [stakeholder-defined value]" in result.revised_text
    assert "5" not in result.revised_text
    assert all("5" not in value for value in [result.rationale, *result.assumptions, *result.acceptance_criteria])
    assert any("unsupported numeric value" in assumption for assumption in result.assumptions)


def test_traceability_uses_latest_completed_analysis_without_history_duplicates(client):
    project = create_project(client)
    requirement = add_requirement(client, project["id"], "UI-01", "The interface shall respond quickly.")

    first_run = client.post(f"/api/projects/{project['id']}/analysis-runs/run-rule-analysis")
    second_run = client.post(f"/api/projects/{project['id']}/analysis-runs/run-rule-analysis")
    assert first_run.status_code == second_run.status_code == 201

    response = client.get(f"/api/projects/{project['id']}/traceability")
    assert response.status_code == 200
    row = next(item for item in response.json() if item["requirement_id"] == requirement["requirement_key"])
    finding_ids = row["finding_ids"].split(" | ")
    latest_run_findings = client.get(
        f"/api/projects/{project['id']}/analysis-runs/{second_run.json()['id']}/findings"
    ).json()
    assert len(finding_ids) == len(latest_run_findings)
    assert row["detected_issues"].count("ambiguity: quickly") == 1


def test_approved_revision_criteria_test_cases_traceability_and_srs_exports(client):
    project = create_project(client)
    approved = add_requirement(client, project["id"], "PAY-01", "The system shall process payments quickly.")
    unresolved = add_requirement(client, project["id"], "PAY-02", "The system shall refund a payment.")

    revision_response = client.post(
        f"/api/projects/{project['id']}/requirements/{approved['id']}/revisions",
        json={
            "revised_text": "The payment service shall return the payment status within 2 seconds.",
            "rationale": "Replaced vague speed language with the stakeholder-provided target.",
            "assumptions": "The 2 second target was supplied by the project owner.",
            "acceptance_criteria": ["Given a valid payment, when submitted, then the service returns a status within 2 seconds."],
        },
    )
    assert revision_response.status_code == 201
    revision = revision_response.json()
    assert revision["review_status"] == "draft"

    accepted = client.post(
        f"/api/projects/{project['id']}/revisions/{revision['id']}/decision",
        json={"decision": "accepted"},
    )
    assert accepted.status_code == 200
    assert accepted.json()["review_status"] == "accepted"
    unchanged = client.get(f"/api/projects/{project['id']}/requirements/{approved['id']}").json()
    assert unchanged["original_text"] == "The system shall process payments quickly."
    assert unchanged["current_text"] == unchanged["original_text"]

    criteria = client.get(f"/api/projects/{project['id']}/acceptance-criteria").json()
    assert len(criteria) == 1
    assert criteria[0]["revised_requirement_id"] == revision["id"]
    criterion_update = client.patch(
        f"/api/projects/{project['id']}/acceptance-criteria/{criteria[0]['id']}",
        json={"status": "accepted"},
    )
    assert criterion_update.status_code == 200

    generated_cases = client.post(f"/api/projects/{project['id']}/test-cases/generate")
    assert generated_cases.status_code == 200
    assert generated_cases.json()["generated_count"] == 1
    case = generated_cases.json()["test_cases"][0]
    assert case["requirement_id"] == approved["id"]
    assert case["revised_requirement_id"] == revision["id"]
    assert case["expected_result"] == criteria[0]["criterion_text"]
    assert client.post(f"/api/projects/{project['id']}/test-cases/generate").json()["generated_count"] == 0

    matrix = client.get(f"/api/projects/{project['id']}/traceability")
    assert matrix.status_code == 200
    approved_row = next(row for row in matrix.json() if row["requirement_id"] == "PAY-01")
    unresolved_row = next(row for row in matrix.json() if row["requirement_id"] == "PAY-02")
    assert approved_row["revision_id"] == revision["id"]
    assert approved_row["test_case_ids"] == case["test_case_key"]
    assert unresolved_row["review_status"] == "unresolved"
    csv_response = client.get(f"/api/projects/{project['id']}/traceability.csv")
    assert csv_response.status_code == 200
    assert "PAY-01" in csv_response.text and case["test_case_key"] in csv_response.text

    metrics = client.get(f"/api/projects/{project['id']}/quality-report")
    assert metrics.status_code == 200
    assert metrics.json()["quality_score"] == 50
    assert "accepted revised version / total project requirements" in metrics.json()["quality_score_formula"]
    assert metrics.json()["unresolved_requirements"] == 1

    for file_format, expected_type in (
        ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("pdf", "application/pdf"),
    ):
        generated = client.post(f"/api/projects/{project['id']}/srs/generate?format={file_format}")
        assert generated.status_code == 201
        artifact = generated.json()
        downloaded = client.get(f"/api/projects/{project['id']}/srs/artifacts/{artifact['id']}/download")
        assert downloaded.status_code == 200
        assert downloaded.headers["content-type"].startswith(expected_type)
        assert downloaded.content.startswith(b"PK" if file_format == "docx" else b"%PDF")
        if file_format == "docx":
            document = Document(BytesIO(downloaded.content))
            full_text = "\n".join(paragraph.text for paragraph in document.paragraphs)
            assert "return the payment status within 2 seconds" in full_text
            assert "PAY-02" in full_text
            assert "refund a payment" in full_text
            assert "The system shall process payments quickly." not in full_text
        else:
            pdf_text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(downloaded.content)).pages)
            assert "return the payment status within 2 seconds" in pdf_text
            assert "PAY-02" in pdf_text
            assert "refund a payment" in pdf_text
            assert "The system shall process payments quickly." not in pdf_text

    quality_pdf = client.get(f"/api/projects/{project['id']}/quality-report.pdf")
    assert quality_pdf.status_code == 200
    assert quality_pdf.content.startswith(b"%PDF")


def test_disabled_llm_explicitly_falls_back_to_real_rule_analysis(client, monkeypatch):
    project = create_project(client)
    add_requirement(client, project["id"], "UX-01", "The interface shall be easy to use.")
    monkeypatch.setattr(deliverables, "_llm_service", lambda: StructuredLLMService("disabled", None, None, None))

    response = client.post(f"/api/projects/{project['id']}/assistant/run")

    assert response.status_code == 201
    body = response.json()
    assert body["mode"] == "rule_based_fallback"
    assert "credentials are not configured" in body["fallback_reason"]
    assert body["run"]["analysis_method"] == "rule_based"
    assert any(item["category"] == "ambiguity" for item in body["findings"])


def test_project_scoped_index_and_related_results_use_only_local_requirements(client, monkeypatch):
    project = create_project(client)
    requirement = add_requirement(client, project["id"], "AUTH-01", "The service shall authenticate a staff user.")
    neighbor = add_requirement(client, project["id"], "AUTH-02", "The service shall verify a staff account.")

    class FakeEmbeddingIndex:
        def sync_project(self, project_id, requirements):
            assert str(project_id) == project["id"]
            assert {str(item.id) for item in requirements} == {requirement["id"], neighbor["id"]}
            return {"indexed": len(requirements)}

        def retrieve(self, project_id, requirement_id, requirements, limit, threshold):
            from uuid import UUID

            assert str(project_id) == project["id"]
            assert requirement_id == UUID(requirement["id"])
            return [{
                "requirement_id": neighbor["id"],
                "requirement_key": neighbor["requirement_key"],
                "text": neighbor["current_text"],
                "source_document": None,
                "source_page": None,
                "source_section": None,
                "score": 0.81,
            }]

    monkeypatch.setattr(deliverables, "_embedding_index", lambda: FakeEmbeddingIndex())
    indexed = client.post(f"/api/projects/{project['id']}/assistant/index")
    related = client.get(f"/api/projects/{project['id']}/requirements/{requirement['id']}/related")
    assert indexed.status_code == 200
    assert indexed.json()["indexed"] == 2
    assert related.status_code == 200
    assert related.json()[0]["requirement_id"] == neighbor["id"]
    assert related.json()[0]["cosine_similarity"] == 0.81


def test_llm_rag_analysis_validates_project_references_and_exact_evidence(client, monkeypatch):
    project = create_project(client)
    primary = add_requirement(client, project["id"], "AUTH-11", "The service shall authenticate a staff user.")
    related = add_requirement(client, project["id"], "AUTH-12", "The service shall verify a staff account.")

    class FakeEmbeddingIndex:
        def sync_project(self, project_id, requirements):
            assert str(project_id) == project["id"]
            return {"indexed": len(requirements)}

        def retrieve(self, project_id, requirement_id, requirements, limit, threshold):
            if str(requirement_id) != primary["id"]:
                return []
            return [{
                "requirement_id": related["id"],
                "requirement_key": related["requirement_key"],
                "text": related["current_text"],
                "source_document": None,
                "source_page": None,
                "source_section": None,
                "score": 0.78,
            }]

    class FakeLLM:
        def available(self):
            return True

        def analyze(self, original, requirement_id, rules, related_items):
            if str(requirement_id) != primary["id"]:
                return LLMFindingSet(findings=[])
            assert original == primary["current_text"]
            assert related_items[0]["requirement_id"] == related["id"]
            return LLMFindingSet(findings=[LLMFinding(
                category="missing_information",
                affected_requirement_id=requirement_id,
                related_requirement_ids=[related["id"]],
                evidence="authenticate a staff user",
                explanation="The authentication method is not identified.",
                impact="Implementations may use incompatible authentication mechanisms.",
                severity="medium",
                confidence=0.7,
                clarification_question="Which authentication method is required?",
                suggested_rewrite=None,
                assumptions=["No identity provider was named."],
            )])

    monkeypatch.setattr(deliverables, "_embedding_index", lambda: FakeEmbeddingIndex())
    monkeypatch.setattr(deliverables, "_llm_service", lambda: FakeLLM())
    response = client.post(f"/api/projects/{project['id']}/assistant/run")

    assert response.status_code == 201
    result = response.json()
    assert result["mode"] == "llm_rag"
    finding = result["findings"][0]
    assert finding["analysis_method"] == "llm"
    assert finding["requirement"]["id"] == primary["id"]
    assert finding["related_requirements"][0]["id"] == related["id"]
    assert finding["evidence"] == "authenticate a staff user"
    assert finding["impact"]
    assert finding["assumptions"]


def test_llm_invalid_evidence_falls_back_to_real_rule_analysis(client, monkeypatch):
    project = create_project(client)
    requirement = add_requirement(client, project["id"], "UI-9", "The interface shall be easy to navigate.")

    class FakeEmbeddingIndex:
        def sync_project(self, project_id, requirements):
            return {"indexed": len(requirements)}

        def retrieve(self, project_id, requirement_id, requirements, limit, threshold):
            return []

    class InvalidEvidenceLLM:
        def available(self):
            return True

        def analyze(self, original, requirement_id, rules, related_items):
            return LLMFindingSet(findings=[LLMFinding(
                category="ambiguity",
                affected_requirement_id=requirement_id,
                evidence="This evidence does not exist in the source.",
                explanation="unsupported",
                impact="unsupported",
                severity="low",
                confidence=0.9,
                clarification_question="Which part?",
            )])

    monkeypatch.setattr(deliverables, "_embedding_index", lambda: FakeEmbeddingIndex())
    monkeypatch.setattr(deliverables, "_llm_service", lambda: InvalidEvidenceLLM())
    response = client.post(f"/api/projects/{project['id']}/assistant/run")

    assert response.status_code == 201
    assert response.json()["mode"] == "rule_based_fallback"
    assert "evidence did not match" in response.json()["fallback_reason"]
    assert any(item["requirement_id"] == requirement["id"] and item["analysis_method"] == "rule_based" for item in response.json()["findings"])


def test_unresolved_only_project_srs_marks_requirements_unresolved_not_approved(client):
    project = create_project(client)
    requirement = add_requirement(client, project["id"], "UNR-01", "The system shall do the requested operation.")

    generated = client.post(f"/api/projects/{project['id']}/srs/generate?format=docx")
    assert generated.status_code == 201
    artifact_id = generated.json()["id"]
    downloaded = client.get(f"/api/projects/{project['id']}/srs/artifacts/{artifact_id}/download")
    document = Document(BytesIO(downloaded.content))
    full_text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "UNR-01" in full_text
    assert "unresolved" in full_text.lower()
    assert "approved revised requirements: 0" in full_text.lower()
    assert requirement["original_text"] in full_text
