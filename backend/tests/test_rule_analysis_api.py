def create_project(client, name="Rule analysis project"):
    response = client.post("/api/projects", json={"name": name})
    assert response.status_code == 201
    return response.json()


def add_requirement(client, project_id, text, key):
    response = client.post(
        f"/api/projects/{project_id}/requirements",
        json={"text": text, "requirement_key": key},
    )
    assert response.status_code == 201
    return response.json()


def test_rule_analysis_saves_candidate_findings_with_source_evidence(client):
    project = create_project(client)
    vague = add_requirement(client, project["id"], "The interface shall be easy to use.", "UI-1")
    conflicting = add_requirement(
        client,
        project["id"],
        "The session timeout shall be exactly 20 minutes.",
        "SEC-2",
    )
    earlier = add_requirement(
        client,
        project["id"],
        "The session timeout shall be exactly 10 minutes.",
        "SEC-1",
    )

    run_response = client.post(f"/api/projects/{project['id']}/analysis-runs/run-rule-analysis")

    assert run_response.status_code == 201
    run = run_response.json()
    assert run["analysis_method"] == "rule_based"
    assert run["status"] == "completed"
    assert run["started_at"]
    assert run["completed_at"]

    findings_response = client.get(
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings"
    )
    assert findings_response.status_code == 200
    findings = findings_response.json()
    ambiguity = next(item for item in findings if item["category"] == "ambiguity")
    conflict = next(item for item in findings if item["category"] == "contradiction")

    assert ambiguity["requirement_id"] == vague["id"]
    assert ambiguity["evidence"] == "easy"
    assert ambiguity["analysis_method"] == "rule_based"
    assert ambiguity["review_status"] == "pending"
    assert ambiguity["suggested_rewrite"] is None
    assert "open to interpretation" in ambiguity["explanation"]
    assert ambiguity["clarification_question"]

    assert {conflict["requirement_id"], conflict["related_requirements"][0]["id"]} == {
        conflicting["id"],
        earlier["id"],
    }
    assert "potential conflict" in conflict["explanation"]
    assert conflict["severity"] == "high"


def test_rule_analysis_on_empty_project_saves_empty_run(client):
    project = create_project(client, "Empty rule analysis")

    run = client.post(f"/api/projects/{project['id']}/analysis-runs/run-rule-analysis")

    assert run.status_code == 201
    assert run.json()["status"] == "completed"
    findings = client.get(
        f"/api/projects/{project['id']}/analysis-runs/{run.json()['id']}/findings"
    )
    assert findings.status_code == 200
    assert findings.json() == []


def test_rule_analysis_missing_project_is_not_found(client):
    from uuid import uuid4

    response = client.post(f"/api/projects/{uuid4()}/analysis-runs/run-rule-analysis")

    assert response.status_code == 404


def test_rule_analysis_persists_performance_quota_and_internal_permission_conflicts(client):
    project = create_project(client, "Constraint conflict analysis")
    fast = add_requirement(
        client,
        project["id"],
        "REQ-1 The system shall display the student dashboard within 2 seconds under normal conditions.",
        "REQ-1",
    )
    slow = add_requirement(
        client,
        project["id"],
        "REQ-2 The system shall display the student dashboard within 10 seconds under normal conditions.",
        "REQ-2",
    )
    capped = add_requirement(
        client,
        project["id"],
        "REQ-3 Students shall be allowed to upload a maximum of 5 documents.",
        "REQ-3",
    )
    unlimited = add_requirement(
        client,
        project["id"],
        "REQ-4 Students shall be allowed to upload unlimited documents.",
        "REQ-4",
    )
    internally_conflicting = add_requirement(
        client,
        project["id"],
        "REQ-5 Students shall be allowed to edit attendance records.\n\n"
        "REQ-6 Students shall not be allowed to edit attendance records.",
        "REQ-5",
    )

    run = client.post(f"/api/projects/{project['id']}/analysis-runs/run-rule-analysis").json()
    findings = client.get(
        f"/api/projects/{project['id']}/analysis-runs/{run['id']}/findings"
    ).json()
    contradictions = [finding for finding in findings if finding["category"] == "contradiction"]

    assert len(contradictions) == 3
    linked_pairs = {
        frozenset([finding["requirement_id"], *(item["id"] for item in finding["related_requirements"])])
        for finding in contradictions
        if finding["related_requirements"]
    }
    assert frozenset([fast["id"], slow["id"]]) in linked_pairs
    assert frozenset([capped["id"], unlimited["id"]]) in linked_pairs
    internal = next(finding for finding in contradictions if finding["requirement_id"] == internally_conflicting["id"])
    assert internal["related_requirements"] == []
    assert all("potential" in finding["explanation"] or "may conflict" in finding["explanation"] for finding in contradictions)