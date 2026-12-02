from uuid import uuid4


def create_project(client, name="Checkout service"):
    response = client.post("/api/projects", json={"name": name, "description": "Payment requirements"})
    assert response.status_code == 201
    return response.json()


def create_requirement(client, project_id, text, **metadata):
    response = client.post(
        f"/api/projects/{project_id}/requirements",
        json={"text": text, **metadata},
    )
    assert response.status_code == 201
    return response.json()


def test_project_crud_and_persistence_across_requests(client):
    project = create_project(client)

    listed = client.get("/api/projects")
    reopened = client.get(f"/api/projects/{project['id']}")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [project["id"]]
    assert reopened.json()["name"] == "Checkout service"

    updated = client.patch(f"/api/projects/{project['id']}", json={"name": "Checkout API"})
    assert updated.status_code == 200
    assert updated.json()["description"] == "Payment requirements"

    deleted = client.delete(f"/api/projects/{project['id']}")
    assert deleted.status_code == 204
    missing = client.get(f"/api/projects/{project['id']}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_project_validation_uses_consistent_error_envelope(client):
    response = client.post("/api/projects", json={"name": "   "})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["details"]


def test_requirement_edit_preserves_source_and_project_scope(client):
    project = create_project(client)
    other_project = create_project(client, "Other project")
    original = "  The service shall respond within 2 seconds.  "
    requirement = create_requirement(
        client,
        project["id"],
        original,
        requirement_key="PAY-01",
        source_document="payment-spec.txt",
        source_page=2,
        source_section="Latency",
    )

    assert requirement["original_text"] == original
    assert requirement["current_text"] == original
    assert requirement["source_document"] == "payment-spec.txt"

    edited = client.patch(
        f"/api/projects/{project['id']}/requirements/{requirement['id']}",
        json={"text": "The service shall respond within 1 second."},
    )
    assert edited.status_code == 200
    assert edited.json()["original_text"] == original
    assert edited.json()["current_text"] == "The service shall respond within 1 second."

    cleared_source = client.patch(
        f"/api/projects/{project['id']}/requirements/{requirement['id']}",
        json={"source_document": None, "source_page": None, "source_section": None},
    )
    assert cleared_source.status_code == 200
    assert cleared_source.json()["source_document"] is None
    assert cleared_source.json()["source_page"] is None
    assert cleared_source.json()["source_section"] is None

    hidden = client.get(f"/api/projects/{other_project['id']}/requirements/{requirement['id']}")
    assert hidden.status_code == 404
    assert client.get(f"/api/projects/{project['id']}/requirements").json()[0]["id"] == requirement["id"]


def test_requirement_invalid_source_page_and_key_conflict(client):
    project = create_project(client)
    invalid_page = client.post(
        f"/api/projects/{project['id']}/requirements",
        json={"text": "Must accept payment", "source_page": 0},
    )
    assert invalid_page.status_code == 422
    assert invalid_page.json()["error"]["code"] == "validation_error"

    first = create_requirement(client, project["id"], "Requirement one", requirement_key="REQ-1")
    assert first["requirement_key"] == "REQ-1"
    duplicate = client.post(
        f"/api/projects/{project['id']}/requirements",
        json={"text": "Requirement two", "requirement_key": "REQ-1"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"


def test_analysis_finding_relationships_and_separate_review_history(client):
    project = create_project(client)
    first = create_requirement(client, project["id"], "The client may retry the request.")
    related = create_requirement(client, project["id"], "The server shall process each request once.")
    run_response = client.post(
        f"/api/projects/{project['id']}/analysis-runs",
        json={"analysis_method": "manual", "model_provider": "reviewer-entry"},
    )
    assert run_response.status_code == 201
    run = run_response.json()
    assert run["status"] == "queued"

    finding_response = client.post(
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings",
        json={
            "requirement_id": first["id"],
            "related_requirement_ids": [related["id"]],
            "category": "ambiguity",
            "evidence": "may retry",
            "explanation": "Retry behavior is not constrained.",
            "severity": "medium",
            "confidence": 0.6,
            "suggested_rewrite": "The client shall retry at most once.",
            "analysis_method": "manual",
        },
    )
    assert finding_response.status_code == 201
    finding = finding_response.json()
    assert finding["related_requirements"][0]["id"] == related["id"]

    decision_response = client.post(
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings/{finding['id']}/review-decisions",
        json={"decision": "accepted", "reviewer": "Engineer", "comment": "Rewrite approved."},
    )
    assert decision_response.status_code == 201
    assert decision_response.json()["decision"] == "accepted"

    saved_finding = client.get(
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings/{finding['id']}"
    ).json()
    assert saved_finding["review_status"] == "accepted"
    source_after_review = client.get(
        f"/api/projects/{project['id']}/requirements/{first['id']}"
    ).json()
    assert source_after_review["original_text"] == "The client may retry the request."
    assert source_after_review["current_text"] == source_after_review["original_text"]

    history = client.get(
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings/{finding['id']}/review-decisions"
    )
    assert [decision["decision"] for decision in history.json()] == ["accepted"]

    run_list = client.get(f"/api/projects/{project['id']}/analysis-runs")
    finding_list = client.get(f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings")
    assert run_list.json()[0]["id"] == run["id"]
    assert finding_list.json()[0]["id"] == finding["id"]


def test_findings_reject_cross_project_and_nonexistent_relationships(client):
    project = create_project(client)
    other_project = create_project(client, "Separate workspace")
    requirement = create_requirement(client, project["id"], "The service shall send a receipt.")
    other_requirement = create_requirement(client, other_project["id"], "The service shall store a receipt.")
    run = client.post(
        f"/api/projects/{project['id']}/analysis-runs", json={"analysis_method": "manual"}
    ).json()
    payload = {
        "requirement_id": requirement["id"],
        "related_requirement_ids": [other_requirement["id"]],
        "category": "missing_information",
        "evidence": "send a receipt",
        "explanation": "The destination is unspecified.",
        "severity": "low",
        "analysis_method": "manual",
    }
    cross_project = client.post(
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings", json=payload
    )
    assert cross_project.status_code == 422

    payload["related_requirement_ids"] = [str(uuid4())]
    nonexistent = client.post(
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings", json=payload
    )
    assert nonexistent.status_code == 422


def test_analysis_and_finding_invalid_values_and_missing_records(client):
    project = create_project(client)
    invalid_run = client.post(
        f"/api/projects/{project['id']}/analysis-runs", json={"analysis_method": "imaginary"}
    )
    assert invalid_run.status_code == 422

    missing_run = client.get(f"/api/projects/{project['id']}/analysis-runs/{uuid4()}")
    assert missing_run.status_code == 404
    missing_requirement = client.get(f"/api/projects/{project['id']}/requirements/{uuid4()}")
    assert missing_requirement.status_code == 404

    requirement = create_requirement(client, project["id"], "The system shall issue an invoice.")
    run = client.post(
        f"/api/projects/{project['id']}/analysis-runs", json={"analysis_method": "manual"}
    ).json()
    invalid_finding = client.post(
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings",
        json={
            "requirement_id": requirement["id"],
            "category": "ambiguity",
            "evidence": "invoice",
            "explanation": "unclear",
            "severity": "high",
            "confidence": 1.5,
            "analysis_method": "manual",
        },
    )
    assert invalid_finding.status_code == 422
    assert invalid_finding.json()["error"]["code"] == "validation_error"


def test_project_deletion_cascades_through_project_data(client):
    project = create_project(client)
    requirement = create_requirement(client, project["id"], "The system shall preserve records.")
    run = client.post(
        f"/api/projects/{project['id']}/analysis-runs", json={"analysis_method": "manual"}
    ).json()
    finding = client.post(
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings",
        json={
            "requirement_id": requirement["id"],
            "category": "ambiguity",
            "evidence": "preserve records",
            "explanation": "Retention duration is absent.",
            "severity": "low",
            "analysis_method": "manual",
        },
    ).json()
    decision_path = (
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings/{finding['id']}/review-decisions"
    )
    client.post(decision_path, json={"decision": "needs_clarification"})

    assert client.delete(f"/api/projects/{project['id']}").status_code == 204
    assert client.get(f"/api/projects/{project['id']}").status_code == 404


def test_analysis_and_finding_updates_and_deletes(client):
    project = create_project(client)
    requirement = create_requirement(client, project["id"], "The system shall save each event.")
    run = client.post(
        f"/api/projects/{project['id']}/analysis-runs", json={"analysis_method": "manual"}
    ).json()
    run_path = f"/api/projects/{project['id']}/analysis-runs/{run['id']}"
    updated_run = client.patch(run_path, json={"status": "completed"})
    assert updated_run.status_code == 200
    assert updated_run.json()["status"] == "completed"

    finding = client.post(
        f"{run_path}/findings",
        json={
            "requirement_id": requirement["id"],
            "category": "missing_information",
            "evidence": "save each event",
            "explanation": "The retention period is not stated.",
            "severity": "low",
            "analysis_method": "manual",
        },
    ).json()
    finding_path = f"{run_path}/findings/{finding['id']}"
    updated_finding = client.patch(
        finding_path,
        json={"severity": "medium", "suggested_rewrite": "The system shall retain events for 30 days."},
    )
    assert updated_finding.status_code == 200
    assert updated_finding.json()["severity"] == "medium"
    assert updated_finding.json()["review_status"] == "pending"
    assert "review_status" not in client.get("/openapi.json").json()["components"]["schemas"]["FindingUpdate"]["properties"]

    decision_path = f"{finding_path}/review-decisions"
    accepted = client.post(decision_path, json={"decision": "accepted"})
    rejected = client.post(decision_path, json={"decision": "rejected"})
    assert accepted.status_code == 201
    assert rejected.status_code == 201
    history = client.get(decision_path).json()
    assert [item["decision"] for item in history] == ["accepted", "rejected"]
    assert client.get(finding_path).json()["review_status"] == "rejected"

    assert client.delete(finding_path).status_code == 204
    assert client.get(finding_path).status_code == 404
    assert client.delete(run_path).status_code == 204
    assert client.get(run_path).status_code == 404


def test_clear_project_requirements_removes_findings_and_reviews_but_keeps_runs(client):
    project = create_project(client, "Clear requirements project")
    primary = create_requirement(client, project["id"], "The system shall keep the original receipt.")
    related = create_requirement(client, project["id"], "The service shall store the receipt status.")
    run = client.post(
        f"/api/projects/{project['id']}/analysis-runs", json={"analysis_method": "manual"}
    ).json()
    finding = client.post(
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings",
        json={
            "requirement_id": primary["id"],
            "related_requirement_ids": [related["id"]],
            "category": "ambiguity",
            "evidence": "original receipt",
            "explanation": "The retention detail is unclear.",
            "severity": "low",
            "analysis_method": "manual",
        },
    ).json()
    review_path = (
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings/{finding['id']}/review-decisions"
    )
    assert client.post(review_path, json={"decision": "accepted"}).status_code == 201

    response = client.delete(f"/api/projects/{project['id']}/requirements")

    assert response.status_code == 200
    assert response.json() == {"deleted_count": 2, "deleted_findings_count": 1}
    assert client.get(f"/api/projects/{project['id']}/requirements").json() == []
    assert client.get(f"/api/projects/{project['id']}/analysis-runs").json()[0]["id"] == run["id"]
    assert client.get(f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings").json() == []


def test_clear_empty_project_requirements_is_harmless(client):
    project = create_project(client, "Empty clear project")

    response = client.delete(f"/api/projects/{project['id']}/requirements")

    assert response.status_code == 200
    assert response.json() == {"deleted_count": 0, "deleted_findings_count": 0}