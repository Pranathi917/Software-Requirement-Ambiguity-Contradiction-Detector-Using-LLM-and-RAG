from __future__ import annotations

import csv
from io import BytesIO, StringIO
from typing import Any
from xml.sax.saxutils import escape

from docx import Document
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def classify_requirement(text: str) -> str:
    terms = (
        "performance", "response time", "within ", "availability", "uptime", "security",
        "secure", "encryption", "reliable", "capacity", "concurrent", "latency", "backup",
    )
    folded = text.casefold()
    return "Non-functional" if any(term in folded for term in terms) else "Functional"


def build_traceability_rows(requirements: list[Any], findings: list[Any], revisions: list[Any], criteria: list[Any], test_cases: list[Any]) -> list[dict[str, str]]:
    revision_by_requirement = {str(item.requirement_id): item for item in revisions if item.review_status == "accepted"}
    findings_by_requirement: dict[str, list[Any]] = {}
    criteria_by_requirement: dict[str, list[Any]] = {}
    tests_by_requirement: dict[str, list[Any]] = {}
    for finding in findings:
        findings_by_requirement.setdefault(str(finding.requirement_id), []).append(finding)
    for criterion in criteria:
        criteria_by_requirement.setdefault(str(criterion.requirement_id), []).append(criterion)
    for test_case in test_cases:
        tests_by_requirement.setdefault(str(test_case.requirement_id), []).append(test_case)

    rows = []
    for requirement in requirements:
        requirement_id = str(requirement.id)
        revision = revision_by_requirement.get(requirement_id)
        requirement_findings = findings_by_requirement.get(requirement_id, [])
        rows.append({
            "requirement_id": requirement.requirement_key or requirement_id,
            "original_requirement": requirement.original_text,
            "detected_issues": " | ".join(f"{item.category}: {item.evidence}" for item in requirement_findings),
            "finding_ids": " | ".join(str(item.id) for item in requirement_findings),
            "revised_requirement": revision.revised_text if revision else "",
            "revision_id": str(revision.id) if revision else "",
            "review_status": revision.review_status if revision else "unresolved",
            "acceptance_criteria": " | ".join(item.criterion_text for item in criteria_by_requirement.get(requirement_id, [])),
            "test_case_ids": " | ".join(item.test_case_key for item in tests_by_requirement.get(requirement_id, [])),
        })
    return rows


def build_quality_report(project: Any, requirements: list[Any], findings: list[Any], revisions: list[Any], criteria: list[Any], test_cases: list[Any], latest_run: Any | None) -> dict[str, Any]:
    approved_requirement_ids = {item.requirement_id for item in revisions if item.review_status == "accepted"}
    unresolved_count = sum(1 for requirement in requirements if requirement.id not in approved_requirement_ids)
    reviewed_findings = [item for item in findings if item.review_status in {"accepted", "rejected"}]
    contradiction_pairs: set[tuple[str, str]] = set()
    for finding in findings:
        if finding.category != "contradiction":
            continue
        for related in finding.related_requirements:
            contradiction_pairs.add(tuple(sorted((str(finding.requirement_id), str(related.id)))))
        if not finding.related_requirements:
            contradiction_pairs.add((str(finding.requirement_id), str(finding.requirement_id)))

    total_requirements = len(requirements)
    score = round(100 * len(approved_requirement_ids) / total_requirements) if total_requirements else 0
    return {
        "project_id": str(project.id),
        "project_title": project.name,
        "total_requirements": total_requirements,
        "requirements_analyzed": total_requirements if latest_run and latest_run.status == "completed" else 0,
        "ambiguous_requirements": len({finding.requirement_id for finding in findings if finding.category == "ambiguity"}),
        "contradictory_requirement_pairs": len(contradiction_pairs),
        "missing_information_findings": sum(1 for finding in findings if finding.category == "missing_information"),
        "accepted_findings": sum(1 for finding in findings if finding.review_status == "accepted"),
        "rejected_findings": sum(1 for finding in findings if finding.review_status == "rejected"),
        "unresolved_requirements": unresolved_count,
        "approved_revised_requirements": len(approved_requirement_ids),
        "generated_test_cases": len(test_cases),
        "acceptance_criteria": len(criteria),
        "quality_score": score,
        "quality_score_formula": "100 x (requirements with an accepted revised version / total project requirements), rounded to the nearest integer; zero when no requirements exist.",
        "quality_score_basis": "This measures approved-revision coverage only. It is not an AI confidence score or a claim that the SRS is defect-free.",
    }


def build_traceability_csv(rows: list[dict[str, str]]) -> bytes:
    output = StringIO(newline="")
    fields = [
        "requirement_id", "original_requirement", "detected_issues", "finding_ids",
        "revised_requirement", "revision_id", "review_status", "acceptance_criteria", "test_case_ids",
    ]
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8-sig")


def build_test_cases_csv(test_cases: list[Any]) -> bytes:
    output = StringIO(newline="")
    fields = ["test_case_id", "requirement_id", "scenario", "preconditions", "test_steps", "expected_result", "test_type", "review_status"]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for case in test_cases:
        writer.writerow({
            "test_case_id": case.test_case_key,
            "requirement_id": case.requirement.requirement_key or str(case.requirement_id),
            "scenario": case.scenario,
            "preconditions": case.preconditions,
            "test_steps": case.test_steps,
            "expected_result": case.expected_result,
            "test_type": case.test_type,
            "review_status": case.review_status,
        })
    return output.getvalue().encode("utf-8-sig")


def build_srs_content(project: Any, requirements: list[Any], revisions: list[Any], criteria: list[Any], findings: list[Any], latest_run: Any | None) -> dict[str, Any]:
    accepted = {item.requirement_id: item for item in revisions if item.review_status == "accepted"}
    criteria_by_requirement: dict[Any, list[Any]] = {}
    for criterion in criteria:
        criteria_by_requirement.setdefault(criterion.requirement_id, []).append(criterion)
    findings_by_requirement: dict[Any, list[Any]] = {}
    for finding in findings:
        findings_by_requirement.setdefault(finding.requirement_id, []).append(finding)

    sections: dict[str, list[dict[str, Any]]] = {"Functional": [], "Non-functional": []}
    unresolved = []
    for requirement in requirements:
        revision = accepted.get(requirement.id)
        if revision is None:
            unresolved.append({"requirement": requirement, "findings": findings_by_requirement.get(requirement.id, [])})
            continue
        section = classify_requirement(revision.revised_text)
        sections[section].append({
            "requirement": requirement,
            "revision": revision,
            "criteria": criteria_by_requirement.get(requirement.id, []),
        })
    return {
        "project": project,
        "sections": sections,
        "unresolved": unresolved,
        "latest_run": latest_run,
        "included_requirements": sum(len(items) for items in sections.values()),
        "excluded_unresolved": len(unresolved),
    }


def generate_srs_docx(data: dict[str, Any]) -> bytes:
    document = Document()
    project = data["project"]
    document.add_heading(f"Software Requirements Specification: {project.name}", 0)
    document.add_paragraph(project.description or "No project description provided.")
    document.add_heading("1. System overview", level=1)
    document.add_paragraph(f"This SRS was generated from project {project.name}. It includes only requirements with an accepted revised version.")
    document.add_heading("2. Functional requirements", level=1)
    _add_srs_requirement_sections(document, data["sections"]["Functional"], 2)
    document.add_heading("3. Non-functional requirements", level=1)
    _add_srs_requirement_sections(document, data["sections"]["Non-functional"], 3)
    document.add_heading("4. Unresolved requirements", level=1)
    document.add_paragraph("The following requirements are excluded from the approved specification baseline until a revision is approved.")
    for item in data["unresolved"]:
        requirement = item["requirement"]
        document.add_heading(requirement.requirement_key or str(requirement.id), level=2)
        document.add_paragraph(requirement.original_text)
        document.add_paragraph("Review status: unresolved (no accepted revision)")
        for finding in item["findings"]:
            document.add_paragraph(f"Open issue: {finding.category} — {finding.evidence}: {finding.explanation}", style="List Bullet")
    document.add_heading("5. Review status", level=1)
    document.add_paragraph(f"Approved revised requirements: {data['included_requirements']}; unresolved requirements: {data['excluded_unresolved']}.")
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _add_srs_requirement_sections(document: Document, items: list[dict[str, Any]], section_number: int) -> None:
    if not items:
        document.add_paragraph("No approved requirements in this section.")
        return
    for index, item in enumerate(items, start=1):
        requirement = item["requirement"]
        revision = item["revision"]
        document.add_heading(f"{section_number}.{index} {requirement.requirement_key or requirement.id}", level=2)
        document.add_paragraph(revision.revised_text)
        document.add_paragraph(f"Review status: {revision.review_status}")
        for criterion in item["criteria"]:
            document.add_paragraph(criterion.criterion_text, style="List Bullet")


def generate_srs_pdf(data: dict[str, Any]) -> bytes:
    buffer = BytesIO()
    styles = getSampleStyleSheet()
    story = [Paragraph(f"Software Requirements Specification: {escape(data['project'].name)}", styles["Title"]), Spacer(1, 0.2 * inch)]
    story.append(Paragraph(escape(data["project"].description or "No project description provided."), styles["BodyText"]))
    story.append(Spacer(1, 0.15 * inch))
    story.append(Paragraph("1. System overview", styles["Heading1"]))
    story.append(Paragraph(
        "This SRS was generated from the saved project. Only requirements with an accepted revised version are included in the approved baseline.",
        styles["BodyText"],
    ))
    for title, section in (("Functional requirements", "Functional"), ("Non-functional requirements", "Non-functional")):
        story.append(Paragraph(title, styles["Heading1"]))
        items = data["sections"][section]
        if not items:
            story.append(Paragraph("No approved requirements in this section.", styles["BodyText"]))
        for item in items:
            req = item["requirement"]
            revision = item["revision"]
            story.append(Paragraph(escape(f"{req.requirement_key or req.id}: {revision.revised_text}"), styles["BodyText"]))
            story.append(Paragraph(f"Review status: {revision.review_status}", styles["Italic"]))
            for criterion in item["criteria"]:
                story.append(Paragraph(escape(f"Acceptance criterion: {criterion.criterion_text}"), styles["Bullet"]))
            story.append(Spacer(1, 0.08 * inch))
    story.append(Paragraph("Unresolved requirements (excluded from approved baseline)", styles["Heading1"]))
    for item in data["unresolved"]:
        req = item["requirement"]
        story.append(Paragraph(escape(f"{req.requirement_key or req.id}: {req.original_text} [UNRESOLVED]"), styles["BodyText"]))
    story.append(Paragraph("Review status", styles["Heading1"]))
    story.append(Paragraph(
        f"Approved revised requirements: {data['included_requirements']}; unresolved requirements: {data['excluded_unresolved']}.",
        styles["BodyText"],
    ))
    SimpleDocTemplate(buffer, pagesize=letter, rightMargin=0.65 * inch, leftMargin=0.65 * inch, topMargin=0.65 * inch, bottomMargin=0.65 * inch).build(story)
    return buffer.getvalue()


def build_quality_report_pdf(project: Any, metrics: dict[str, Any]) -> bytes:
    buffer = BytesIO()
    styles = getSampleStyleSheet()
    story = [Paragraph(escape(f"Requirement Quality Report: {project.name}"), styles["Title"]), Spacer(1, 0.2 * inch)]
    rows = [["Metric", "Value"]]
    for key, value in metrics.items():
        if key in {"project_id", "project_title"}:
            continue
        rows.append([Paragraph(escape(key.replace("_", " ").title()), styles["BodyText"]), Paragraph(escape(str(value)), styles["BodyText"])])
    table = Table(rows, colWidths=[3.7 * inch, 2.4 * inch], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#203b2c")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d9dfd8")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([table, Spacer(1, 0.15 * inch), Paragraph(escape(metrics["quality_score_formula"]), styles["BodyText"]), Paragraph(escape(metrics["quality_score_basis"]), styles["BodyText"])])
    SimpleDocTemplate(buffer, pagesize=letter).build(story)
    return buffer.getvalue()
