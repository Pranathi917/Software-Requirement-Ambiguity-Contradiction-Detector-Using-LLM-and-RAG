from uuid import uuid4

from backend.app.analysis.rules import RequirementText, RuleConfig, analyze_requirements


def req(text):
    return RequirementText(uuid4(), text)


def test_vague_phrases_are_candidates_with_exact_evidence_and_question():
    requirement = req("The interface shall be user-friendly and easy to navigate.")

    findings = analyze_requirements([requirement])

    ambiguity = [finding for finding in findings if finding.category == "ambiguity"]
    assert {finding.evidence for finding in ambiguity} == {"user-friendly", "easy"}
    assert all(finding.requirement_id == requirement.id for finding in ambiguity)
    assert all(finding.clarification_question and 0 <= finding.confidence <= 1 for finding in ambiguity)


def test_measurable_fast_and_quality_targets_are_not_flagged_as_vague_or_missing():
    requirement = req("The service shall respond fast, within 2 seconds, and maintain 99.9% availability.")

    findings = analyze_requirements([requirement])

    assert not [finding for finding in findings if finding.category in {"ambiguity", "missing_information"}]


def test_unmeasured_quality_attribute_is_a_candidate():
    requirement = req("The service shall provide reliable response times.")

    findings = analyze_requirements([requirement])

    assert any(
        finding.category == "missing_information" and finding.evidence == "response times"
        for finding in findings
    )


def test_missing_actor_and_event_trigger_are_candidates():
    requirement = req("Shall send a receipt.")

    findings = analyze_requirements([requirement])

    assert any(finding.evidence == "Shall" for finding in findings)
    assert any(finding.evidence == "send" and "trigger" in finding.explanation for finding in findings)


def test_explicit_actor_and_trigger_avoid_actor_or_trigger_candidates():
    requirement = req("When a payment is approved, the billing service shall send a receipt.")

    findings = analyze_requirements([requirement])

    assert not any(finding.evidence.lower() in {"shall", "send"} for finding in findings)


def test_sensitive_action_and_generic_outcome_are_uncertain_candidates():
    requirement = req("The system shall delete an account and process the request.")

    findings = analyze_requirements([requirement])

    assert any(finding.evidence == "delete" for finding in findings)
    assert any(finding.evidence.lower().startswith("process") for finding in findings)
    assert all(finding.severity in {"low", "medium", "high", "critical"} for finding in findings)


def test_precondition_and_observable_outcome_suppress_candidates():
    requirement = req("If the administrator is authorized, the system shall delete the account and return its audit ID.")

    findings = analyze_requirements([requirement])

    assert not any(finding.evidence.lower() == "delete" for finding in findings)
    assert not any(finding.evidence.lower().startswith("return") for finding in findings)


def test_failure_condition_without_response_is_flagged_but_retry_is_not():
    no_response = req("If payment processing fails, the system shall stop.")
    with_response = req("If payment processing fails, the system shall retry once and notify the operator.")

    flagged = analyze_requirements([no_response])
    clear = analyze_requirements([with_response])

    assert any(finding.evidence == "fails" for finding in flagged)
    assert not any(finding.evidence == "fails" for finding in clear)


def test_related_actor_aliases_are_potential_terminology_findings():
    first = req("The customer shall view the account balance.")
    second = req("The client shall view the account balance.")

    findings = analyze_requirements([first, second])

    terminology = [finding for finding in findings if finding.category == "terminology"]
    assert len(terminology) == 1
    assert terminology[0].requirement_id == second.id
    assert terminology[0].related_requirement_ids == (first.id,)
    assert terminology[0].evidence == "client"


def test_actor_words_in_unrelated_context_are_not_compared():
    first = req("The customer shall log in using a verified account.")
    second = req("The API client shall upload an image file.")

    findings = analyze_requirements([first, second])

    assert not any(finding.category == "terminology" for finding in findings)


def test_explicit_different_exact_values_create_potential_conflict_with_link():
    first = req("SEC-1 The session timeout shall be exactly 10 minutes.")
    second = req("SEC-2 The session timeout shall be exactly 20 minutes.")

    findings = analyze_requirements([first, second])

    conflict = next(finding for finding in findings if finding.category == "contradiction")
    assert conflict.requirement_id == second.id
    assert conflict.related_requirement_ids == (first.id,)
    assert conflict.evidence == "SEC-2 The session timeout shall be exactly 20 minutes"
    assert "potential conflict" in conflict.explanation
    assert "SEC-1 The session timeout shall be exactly 10 minutes" in conflict.explanation


def test_timeout_attribute_is_not_mistaken_for_failure_behavior():
    requirement = req("SEC-1 The session timeout shall be exactly 10 minutes.")

    findings = analyze_requirements([requirement])

    assert not any("failure" in finding.explanation for finding in findings)


def test_different_attributes_or_nonexact_ranges_are_not_called_contradictions():
    requirements = [
        req("The session timeout shall be exactly 10 minutes."),
        req("The cache timeout shall be exactly 20 minutes."),
        req("The session timeout should be under 20 minutes."),
    ]

    findings = analyze_requirements(requirements)

    assert not any(finding.category == "contradiction" for finding in findings)


def test_different_response_time_limits_for_same_action_are_potential_conflict():
    fast = req("The system shall display the student dashboard within 2 seconds under normal conditions.")
    slow = req("The system shall display the student dashboard within 10 seconds under normal conditions.")

    findings = analyze_requirements([fast, slow])

    conflict = next(finding for finding in findings if finding.category == "contradiction")
    assert conflict.requirement_id == slow.id
    assert conflict.related_requirement_ids == (fast.id,)
    assert "2 s versus 10 s" in conflict.explanation
    assert "potentially" in conflict.explanation or "may conflict" in conflict.explanation


def test_finite_and_unlimited_quota_for_same_action_are_potential_conflict():
    limited = req("Students shall be allowed to upload a maximum of 5 documents.")
    unlimited = req("Students shall be allowed to upload unlimited documents.")

    findings = analyze_requirements([limited, unlimited])

    conflict = next(finding for finding in findings if finding.category == "contradiction")
    assert conflict.requirement_id == unlimited.id
    assert conflict.related_requirement_ids == (limited.id,)
    assert "5" in conflict.explanation and "unlimited" in conflict.explanation


def test_opposing_permission_clauses_inside_one_requirement_are_flagged_without_self_link():
    requirement = req(
        "REQ-01: Students shall be allowed to edit their attendance records.\n\n"
        "REQ-02: Students shall not be allowed to edit their attendance records."
    )

    findings = analyze_requirements([requirement])

    conflict = next(finding for finding in findings if finding.category == "contradiction")
    assert conflict.requirement_id == requirement.id
    assert conflict.related_requirement_ids == ()
    assert "contains both" in conflict.explanation
    assert "allowed" in conflict.explanation


def test_different_permission_subjects_are_not_reported_as_contradictions():
    student = req("Students shall be allowed to edit attendance records.")
    administrator = req("Administrators shall not be allowed to edit attendance records.")

    findings = analyze_requirements([student, administrator])

    assert not any(finding.category == "contradiction" for finding in findings)


def test_rule_configuration_can_disable_a_vague_term():
    requirement = req("The system shall be effortless for operators.")
    config = RuleConfig(vague_terms=())

    findings = analyze_requirements([requirement], config)

    assert not any(finding.category == "ambiguity" for finding in findings)


def test_rule_candidates_are_deduplicated():
    requirement = req("The system shall be fast and fast.")

    findings = analyze_requirements([requirement])

    fast_findings = [finding for finding in findings if finding.category == "ambiguity" and finding.evidence == "fast"]
    assert len(fast_findings) == 1