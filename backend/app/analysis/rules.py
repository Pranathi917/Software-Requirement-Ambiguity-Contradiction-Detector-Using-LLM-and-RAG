from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable
from uuid import UUID


@dataclass(frozen=True)
class RequirementText:
    id: UUID
    text: str


@dataclass(frozen=True)
class RuleConfig:
    vague_terms: tuple[tuple[str, str], ...] = (
        ("fast", r"\bfast\b"),
        ("quickly", r"\bquickly\b"),
        ("easy", r"\beasy\b"),
        ("user-friendly", r"\buser[ -]friendly\b"),
        ("appropriate", r"\bappropriate(?:ly)?\b"),
        ("adequate", r"\badequate(?:ly)?\b"),
        ("simple", r"\bsimple\b"),
        ("reliable", r"\breliable\b"),
        ("secure", r"\bsecure(?:ly)?\b"),
        ("scalable", r"\bscalable\b"),
        ("robust", r"\brobust\b"),
        ("as soon as possible", r"\bas soon as possible\b"),
        ("etc.", r"\betc\.?\b"),
    )
    quality_terms: tuple[tuple[str, str], ...] = (
        ("response time", r"\bresponse[ -]times?\b|\brespond\b|\bresponse\b"),
        ("throughput", r"\bthroughput\b|\brequests per second\b"),
        ("performance", r"\bperformance\b|\blatency\b|\bload time\b"),
        ("availability", r"\bavailability\b|\buptime\b"),
        ("accuracy", r"\baccur(?:acy|ate)\b|\bprecision\b"),
        ("capacity", r"\bcapacity\b|\bconcurrent users\b"),
    )
    terminology_groups: tuple[tuple[str, ...], ...] = (
        ("customer", "client"),
        ("user", "operator"),
    )


@dataclass(frozen=True)
class FindingCandidate:
    requirement_id: UUID
    related_requirement_ids: tuple[UUID, ...]
    category: str
    evidence: str
    explanation: str
    severity: str
    confidence: float
    clarification_question: str


@dataclass(frozen=True)
class ConstraintFact:
    requirement: RequirementText
    signature: str
    value: str
    evidence: str
    kind: str


_MEASUREMENT_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:ms|milliseconds?|s|sec(?:ond)?s?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?|%|percent|requests?\s*/\s*second)",
    re.IGNORECASE,
)
_SENTENCE_RE = re.compile(r"[^.!?\n]+(?:[.!?]+|$)")
_TRIGGER_RE = re.compile(r"\b(when|whenever|upon|after|before|if|once|on receipt of|in response to)\b", re.IGNORECASE)
_ACTION_RE = re.compile(r"\b(send|notify|generate|start|stop|submit|delete|trigger|create|update|process)\b", re.IGNORECASE)
_ACTORLESS_RE = re.compile(r"^\s*(shall|must|should|will|may)\b", re.IGNORECASE)
_SENSITIVE_ACTION_RE = re.compile(r"\b(delete|modify|approve|transfer|access|purchase|change|update)\b", re.IGNORECASE)
_PRECONDITION_RE = re.compile(r"\b(if|when|only|provided|authorized|authenticated|before|after|unless)\b", re.IGNORECASE)
_GENERIC_OUTCOME_RE = re.compile(r"\b(process|handle|manage|support)\s+(?:the|a|an|each)?\s*([\w-]+(?:\s+[\w-]+)?)", re.IGNORECASE)
_OUTCOME_DETAIL_RE = re.compile(r"\b(return|display|store|notify|produce|result|status|record|send|create|update|reject)\b", re.IGNORECASE)
_FAILURE_RE = re.compile(r"\b(fail(?:ure|s|ed)?|error|timed out|unavailable|invalid|exception)\b", re.IGNORECASE)
_FAILURE_HANDLING_RE = re.compile(r"\b(retry|reject|return|notify|log|fallback|display|recover|alert|report|respond|shall not|must not|status code)\b", re.IGNORECASE)
_EXACT_VALUE_RE = re.compile(
    r"(?P<subject>[A-Za-z][A-Za-z0-9 _-]{1,60}?)\s+(?:(?:shall|must|will)\s+be|is|equals?)\s+(?:exactly\s+)?(?P<value>\d+(?:\.\d+)?\s*(?:milliseconds?|ms|seconds?|secs?|s|minutes?|mins?|hours?|hrs?|days?|%|percent)?|enabled|disabled|true|false|on|off)\b",
    re.IGNORECASE,
)
_ACTOR = r"(?:the\s+)?(?:system|service|application|platform|student|students|user|users|administrator|administrators|client|customer|operator)"
_PERMISSION_RE = re.compile(
    rf"\b(?P<actor>{_ACTOR})\s+(?:(?:shall|must|should|will|may|can)\s+)?(?P<negative>not\s+)?(?:be\s+)?(?:allowed|permitted|authorized)\s+to\s+(?P<action>[a-z-]+)\s+(?P<object>[^.;\n]+)",
    re.IGNORECASE,
)
_QUOTA_RE = re.compile(
    r"\b(?P<action>upload|submit|create|store|attach)\s+(?:(?:a|an)\s+)?(?:maximum\s+of|up\s+to|no\s+more\s+than|at\s+most)\s+(?P<value>\d+)\s+(?P<object>[a-z][a-z -]{0,40})",
    re.IGNORECASE,
)
_UNLIMITED_QUOTA_RE = re.compile(
    r"\b(?P<action>upload|submit|create|store|attach)\s+(?:an?\s+)?(?P<value>unlimited|any number of)\s+(?P<object>[a-z][a-z -]{0,40})",
    re.IGNORECASE,
)
_PERFORMANCE_LIMIT_RE = re.compile(
    r"\b(?P<action>respond|display|load|process|complete|return)\s+(?P<object>[a-z][a-z -]{0,55}?)\s+within\s+(?P<value>\d+(?:\.\d+)?\s*(?:milliseconds?|ms|seconds?|secs?|s|minutes?|mins?|hours?|hrs?))\b",
    re.IGNORECASE,
)
_PERFORMANCE_ACTION_ONLY_RE = re.compile(
    r"\b(?P<action>respond|display|load|process|complete|return)\s+within\s+(?P<value>\d+(?:\.\d+)?\s*(?:milliseconds?|ms|seconds?|secs?|s|minutes?|mins?|hours?|hrs?))\b",
    re.IGNORECASE,
)
_STOPWORDS = {"the", "a", "an", "system", "shall", "must", "will", "be", "is", "to", "of", "for", "and", "or", "with", "within"}
_UNIT_ALIASES = {
    "milliseconds": "ms", "millisecond": "ms", "ms": "ms",
    "seconds": "s", "second": "s", "secs": "s", "sec": "s", "s": "s",
    "minutes": "min", "minute": "min", "mins": "min", "min": "min",
    "hours": "h", "hour": "h", "hrs": "h", "hr": "h",
    "days": "d", "day": "d", "percent": "%",
}


def analyze_requirements(
    requirements: Iterable[RequirementText],
    config: RuleConfig | None = None,
) -> list[FindingCandidate]:
    config = config or RuleConfig()
    items = list(requirements)
    findings: list[FindingCandidate] = []
    seen: set[tuple[UUID, str, str, tuple[UUID, ...]]] = set()

    def add(
        requirement_id: UUID,
        category: str,
        evidence: str,
        explanation: str,
        severity: str,
        confidence: float,
        question: str,
        related: tuple[UUID, ...] = (),
    ) -> None:
        key = (requirement_id, category, evidence.casefold(), tuple(sorted(related, key=str)))
        if key in seen:
            return
        seen.add(key)
        findings.append(
            FindingCandidate(
                requirement_id=requirement_id,
                related_requirement_ids=related,
                category=category,
                evidence=evidence,
                explanation=explanation,
                severity=severity,
                confidence=confidence,
                clarification_question=question,
            )
        )

    for requirement in items:
        text = requirement.text
        sentences = [match.group(0) for match in _SENTENCE_RE.finditer(text)] or [text]

        for label, pattern in config.vague_terms:
            matcher = re.compile(pattern, re.IGNORECASE)
            match = matcher.search(text)
            if match is None:
                continue
            sentence = next((part for part in sentences if match.group(0) in part), text)
            if _MEASUREMENT_RE.search(sentence):
                continue
            add(
                requirement.id,
                "ambiguity",
                match.group(0),
                f"The expression “{label}” is open to interpretation without a measurable or otherwise agreed definition.",
                "medium",
                0.72,
                f"What measurable or agreed criterion defines “{label}” for this requirement?",
            )

        for label, pattern in config.quality_terms:
            match = re.search(pattern, text, re.IGNORECASE)
            if match is None:
                continue
            sentence = next((part for part in sentences if match.group(0) in part), text)
            if _MEASUREMENT_RE.search(sentence):
                continue
            add(
                requirement.id,
                "missing_information",
                match.group(0),
                f"The quality attribute “{label}” is relevant here, but the statement does not give a measurable threshold or named criterion.",
                "medium",
                0.66,
                f"What measurable target or standard should apply to “{label}”?",
            )

        actorless = _ACTORLESS_RE.match(text)
        if actorless:
            add(
                requirement.id,
                "missing_information",
                actorless.group(0).strip(),
                "The statement begins with an obligation but does not identify the actor responsible for performing it.",
                "medium",
                0.68,
                "Which actor or system component is responsible for this behavior?",
            )

        action = _ACTION_RE.search(text)
        if action and not _TRIGGER_RE.search(text):
            add(
                requirement.id,
                "missing_information",
                action.group(0),
                "This event-oriented behavior may need an explicit trigger or initiating condition.",
                "low",
                0.48,
                "What event or condition initiates this behavior, if one is required?",
            )

        sensitive_action = _SENSITIVE_ACTION_RE.search(text)
        if sensitive_action and not _PRECONDITION_RE.search(text):
            add(
                requirement.id,
                "missing_information",
                sensitive_action.group(0),
                "This state-changing or access-related action may require an explicit precondition or authorization condition.",
                "low",
                0.46,
                "Are there authorization, state, or other preconditions for this action?",
            )

        generic_outcome = _GENERIC_OUTCOME_RE.search(text)
        if generic_outcome and not _OUTCOME_DETAIL_RE.search(text[generic_outcome.end():]):
            add(
                requirement.id,
                "missing_information",
                generic_outcome.group(0),
                "The broad action verb may not specify the observable result or completion behavior.",
                "low",
                0.5,
                "What observable result should follow this behavior?",
            )

        failure = _FAILURE_RE.search(text)
        if failure and not _FAILURE_HANDLING_RE.search(text[failure.end():]):
            add(
                requirement.id,
                "missing_information",
                failure.group(0),
                "A failure or invalid condition is mentioned without an explicit system response.",
                "medium",
                0.62,
                "How should the system respond when this failure condition occurs?",
            )

    _add_terminology_candidates(items, config, add)
    _add_exact_value_candidates(items, add)
    _add_explicit_constraint_conflicts(items, add)
    return findings


def _add_terminology_candidates(items, config, add) -> None:
    for group in config.terminology_groups:
        for left_index, left in enumerate(items):
            for right in items[left_index + 1:]:
                shared_context = _content_tokens(left.text) & _content_tokens(right.text)
                if not shared_context:
                    continue
                for left_term in group:
                    left_match = re.search(rf"\b{re.escape(left_term)}s?\b", left.text, re.IGNORECASE)
                    if not left_match:
                        continue
                    for right_term in group:
                        if left_term == right_term:
                            continue
                        right_match = re.search(rf"\b{re.escape(right_term)}s?\b", right.text, re.IGNORECASE)
                        if not right_match:
                            continue
                        add(
                            right.id,
                            "terminology",
                            right_match.group(0),
                            f"Related requirement {left.id} uses “{left_match.group(0)}” for a potentially similar actor or concept; confirm whether these terms are intended to differ.",
                            "low",
                            0.42,
                            f"Should “{right_match.group(0)}” use the same defined term as “{left_match.group(0)}” in the related requirement?",
                            (left.id,),
                        )
                        break
                    else:
                        continue
                    break


def _content_tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.casefold())
        if len(token) >= 4 and token not in _STOPWORDS
    }


def _add_exact_value_candidates(items, add) -> None:
    values_by_subject: dict[str, list[tuple[RequirementText, str, str]]] = {}
    for requirement in items:
        for match in _EXACT_VALUE_RE.finditer(requirement.text):
            subject = _normalize_subject(match.group("subject"))
            value = _normalize_value(match.group("value"))
            if subject and value:
                values_by_subject.setdefault(subject, []).append((requirement, match.group(0), value))

    for clauses in values_by_subject.values():
        for index, (left, left_evidence, left_value) in enumerate(clauses):
            for right, right_evidence, right_value in clauses[index + 1:]:
                if left.id == right.id or left_value == right_value:
                    continue
                add(
                    right.id,
                    "contradiction",
                    right_evidence,
                    f"This requirement states “{right_evidence}”, while related requirement {left.id} states “{left_evidence}” for the same attribute. The values differ ({right_value} versus {left_value}); this is a potential conflict needing scope/context review, not proof of contradiction.",
                    "high",
                    0.64,
                    "Are these exact values intended for the same scope, mode, and operating condition?",
                    (left.id,),
                )


def _normalize_subject(value: str) -> str:
    without_requirement_key = re.sub(
        r"^\s*[A-Za-z][A-Za-z0-9_-]*[-_]\d+[A-Za-z0-9_-]*\s*[:.)-]?\s*",
        "",
        value,
    )
    tokens = [token for token in re.findall(r"[a-z0-9]+", without_requirement_key.casefold()) if token not in _STOPWORDS]
    return " ".join(tokens)


def _add_explicit_constraint_conflicts(items, add) -> None:
    facts: list[ConstraintFact] = []
    for requirement in items:
        for match in _PERMISSION_RE.finditer(requirement.text):
            signature = _normalize_subject(f"{match.group('actor')} {match.group('action')} {match.group('object')}")
            facts.append(
                ConstraintFact(
                    requirement,
                    f"permission:{signature}",
                    "prohibited" if match.group("negative") else "permitted",
                    match.group(0).strip(),
                    "permission",
                )
            )

        for pattern in (_QUOTA_RE, _UNLIMITED_QUOTA_RE):
            for match in pattern.finditer(requirement.text):
                signature = _normalize_subject(f"{match.group('action')} {match.group('object')}")
                facts.append(
                    ConstraintFact(
                        requirement,
                        f"quota:{signature}",
                        _normalize_value(match.group("value")),
                        match.group(0).strip(),
                        "quota",
                    )
                )

        performance_matches = list(_PERFORMANCE_LIMIT_RE.finditer(requirement.text))
        for match in performance_matches:
            signature = _normalize_subject(f"{match.group('action')} {match.group('object')}")
            facts.append(
                ConstraintFact(
                    requirement,
                    f"performance:{signature}",
                    _normalize_value(match.group("value")),
                    match.group(0).strip(),
                    "performance",
                )
            )
        for match in _PERFORMANCE_ACTION_ONLY_RE.finditer(requirement.text):
            if any(match.start() >= existing.start() and match.end() <= existing.end() for existing in performance_matches):
                continue
            signature = _normalize_subject(match.group("action"))
            facts.append(
                ConstraintFact(
                    requirement,
                    f"performance:{signature}",
                    _normalize_value(match.group("value")),
                    match.group(0).strip(),
                    "performance",
                )
            )

    facts_by_signature: dict[str, list[ConstraintFact]] = {}
    for fact in facts:
        if fact.signature.split(":", maxsplit=1)[-1]:
            facts_by_signature.setdefault(fact.signature, []).append(fact)

    for matching_facts in facts_by_signature.values():
        for index, left in enumerate(matching_facts):
            for right in matching_facts[index + 1:]:
                if left.value == right.value:
                    continue
                if left.kind != right.kind:
                    continue
                same_requirement = left.requirement.id == right.requirement.id
                related_ids = () if same_requirement else (left.requirement.id,)
                explanation = (
                    f"This requirement contains both “{left.evidence}” and “{right.evidence}” for the same {right.kind} condition. These clauses may conflict ({left.value} versus {right.value}); confirm the intended scope and resolve the wording."
                    if same_requirement
                    else f"This statement says “{right.evidence}”, while related requirement {left.requirement.id} says “{left.evidence}” for the same {right.kind} condition. These may conflict ({left.value} versus {right.value}); verify scope, role, and operating conditions before treating them as contradictory."
                )
                add(
                    right.requirement.id,
                    "contradiction",
                    right.evidence,
                    explanation,
                    "high" if right.kind == "permission" else "medium",
                    0.62,
                    "Do both requirements apply to the same role, resource, mode, and operating conditions?",
                    related_ids,
                )


def _normalize_value(value: str) -> str:
    normalized = " ".join(value.casefold().split())
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([a-z%]+)?", normalized)
    if not match:
        return normalized
    unit = _UNIT_ALIASES.get(match.group(2) or "", match.group(2) or "")
    return f"{match.group(1)} {unit}".strip()