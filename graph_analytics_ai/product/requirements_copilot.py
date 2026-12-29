"""What the Requirements Copilot knows about a graph, and how it says so (FR-72).

:func:`observe_types` reads a graph profile, :func:`schema_facts` turns the
result into labelled statements, and the draft, the provenance list and the
questions are all built from those statements, so a label shown in the draft
cannot disagree with the one recorded beside it.

These are plain functions over stored records. Nothing here opens a connection.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any, Dict, Iterable, List, NamedTuple

from .models import GraphProfile, GraphProfileStatus, RequirementInterview

OBSERVED = "observed_from_schema"
INFERRED = "inferred_from_schema"
ANALYZER_ASSUMPTION = "analyzer_assumption"
USER_PROVIDED = "user_provided"
NEEDS_CONFIRMATION = "assumption_requires_confirmation"

NEEDS_INPUT = "[Needs user input]"
SCHEMA_ASSUMPTIONS_QUESTION = "schema_assumptions"

_UNRESOLVED = "Any"
_MAX_SUGGESTIONS = 6
_MAX_LISTED = 8

_ANSWER_SECTIONS = (
    ("Business Goal", "business_goal"),
    ("Analytics Questions", "analytics_questions"),
    ("Reporting Audience", "audience"),
    ("Constraints", "constraints"),
)


class Fact(NamedTuple):
    """One statement about the graph and where it came from."""

    path: str
    text: str
    label: str


# --- Reading a graph profile -------------------------------------------------


def observe_types(profile: GraphProfile) -> Dict[str, Any]:
    """Entity types, relationship types, counts, suggestions and assumptions.

    Empty when the profile has no conceptual schema, which is how profiles
    discovered before v0.6 look. A count that is not known is left out rather
    than reported as zero.
    """

    conceptual = profile.conceptual_schema or {}
    metadata = profile.analyzer_metadata or {}
    statistics = metadata.get("statistics") or {}
    entity_types = _entity_types_in_graph(profile)
    relationship_types = [
        {
            "type": rel["type"],
            "from": rel.get("fromEntity") or _UNRESOLVED,
            "to": rel.get("toEntity") or _UNRESOLVED,
            **_known_count(
                "count", statistics.get("relationships"), rel["type"], "edge_count"
            ),
        }
        for rel in conceptual.get("relationships") or []
        if isinstance(rel, dict)
        and rel.get("type")
        and _is_in_graph(
            profile, "relationships", rel["type"], profile.edge_collections
        )
    ]
    if not entity_types and not relationship_types:
        return {}

    # Counts are per type. Where one type joins several pairs of entity types,
    # none of the pairs can claim the whole count.
    times_listed = Counter(rel["type"] for rel in relationship_types)
    for rel in relationship_types:
        if times_listed[rel["type"]] > 1:
            rel.pop("count", None)

    observed: Dict[str, Any] = {
        "entity_types": entity_types,
        "relationship_types": relationship_types,
        "entity_type_count": len(entity_types),
        "relationship_type_count": len(relationship_types),
        "type_provenance": _type_provenance(profile),
    }
    entity_counts = _entity_counts(profile, entity_types)
    if entity_counts:
        observed["entity_counts"] = entity_counts
    suggestions = suggest_algorithms(relationship_types)
    if suggestions:
        observed["suggested_algorithms"] = suggestions
    assumptions = _assumptions(profile, relationship_types)
    if assumptions:
        observed["assumptions"] = assumptions
    return observed


def purpose_provenance(profile: GraphProfile) -> str:
    """Who decided the graph's purpose: the classifier, or a user override."""

    return USER_PROVIDED if _overridden(profile, "graph_purpose") else INFERRED


def suggest_algorithms(
    relationship_types: Iterable[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Analyses that suit each relationship type, largest first.

    A relationship within one entity type gives a ranking and communities of
    that type. One between two types ranks the type it points at and groups
    both. Relationships that are empty, or whose endpoints are unknown, get
    no suggestion, because there would be no entity type to scope it to.
    """

    suggestions: List[Dict[str, Any]] = []
    for rel in sorted(relationship_types, key=lambda r: -(r.get("count") or 0)):
        source, target, via = rel["from"], rel["to"], rel["type"]
        if _UNRESOLVED in (source, target) or rel.get("count") == 0:
            continue
        suggestions.append(
            {
                "algorithm": "pagerank",
                "entity_types": [target],
                "relationship_type": via,
                "text": f"PageRank on {target} via {via}",
            }
        )
        if source == target:
            suggestions.append(
                {
                    "algorithm": "label_propagation",
                    "entity_types": [target],
                    "relationship_type": via,
                    "text": f"Label Propagation on {target} via {via}",
                }
            )
        else:
            suggestions.append(
                {
                    "algorithm": "wcc",
                    "entity_types": [source, target],
                    "relationship_type": via,
                    "text": f"WCC on {source} and {target} via {via}",
                }
            )
    return suggestions[:_MAX_SUGGESTIONS]


def summarize_workspace_graphs(
    profiles: Iterable[GraphProfile],
) -> List[Dict[str, Any]]:
    """One entry per named graph, from the latest profile that is not archived."""

    latest: Dict[tuple[str, str], GraphProfile] = {}
    for profile in profiles:
        if profile.status is GraphProfileStatus.ARCHIVED:
            continue
        key = (profile.connection_profile_id, profile.graph_name)
        if key not in latest or profile.version > latest[key].version:
            latest[key] = profile

    summary = []
    for _, profile in sorted(latest.items()):
        entity_types = _entity_types_in_graph(profile)
        summary.append(
            {
                "graph_name": profile.graph_name,
                "graph_purpose": profile.graph_purpose,
                "schema_kind": profile.schema_kind,
                "entity_types": entity_types,
                "entity_counts": _entity_counts(profile, entity_types),
            }
        )
    return summary


def _entity_types_in_graph(profile: GraphProfile) -> List[str]:
    return [
        entity["name"]
        for entity in (profile.conceptual_schema or {}).get("entities") or []
        if isinstance(entity, dict)
        and entity.get("name")
        and _is_in_graph(
            profile, "entities", entity["name"], profile.vertex_collections
        )
    ]


def _is_in_graph(
    profile: GraphProfile, section: str, name: str, collections: List[str]
) -> bool:
    """Whether a type is stored in one of the graph's own collections.

    The schema is acquired for the whole database, so a profile also carries
    the types of the graphs beside it. A type whose collection is unknown is
    kept: dropping it would hide it with nothing to show for it.
    """

    spec = ((profile.physical_mapping or {}).get(section) or {}).get(name) or {}
    collection = spec.get("edgeCollectionName") or spec.get("collectionName")
    return not collections or not collection or collection in collections


def _known_count(key: str, block: Any, name: str, field: str) -> Dict[str, int]:
    entry = block.get(name) if isinstance(block, dict) else None
    count = entry.get(field) if isinstance(entry, dict) else None
    return {key: count} if isinstance(count, int) else {}


def _entity_counts(profile: GraphProfile, entity_types: List[str]) -> Dict[str, int]:
    statistics = (profile.analyzer_metadata or {}).get("statistics") or {}
    counts: Dict[str, int] = {}
    for name in entity_types:
        counts.update(
            _known_count(name, statistics.get("entities"), name, "estimated_count")
        )
    return counts


def _overridden(profile: GraphProfile, field: str) -> bool:
    override = (profile.analyzer_metadata or {}).get("manual_override") or {}
    return override.get("field") == field


def _type_provenance(profile: GraphProfile) -> str:
    """Observed only if every type is a collection of its own.

    A type read out of a discriminator field was inferred from sampled
    documents, and so was anything whose storage is not recorded.
    """

    if _overridden(profile, "conceptual_schema"):
        return USER_PROVIDED
    mapping = profile.physical_mapping or {}
    styles = {
        spec.get("style")
        for section in ("entities", "relationships")
        for spec in (mapping.get(section) or {}).values()
        if isinstance(spec, dict)
    }
    if styles and styles <= {"COLLECTION", "DEDICATED_COLLECTION"}:
        return OBSERVED
    return INFERRED


def _assumptions(
    profile: GraphProfile, relationship_types: List[Dict[str, Any]]
) -> List[Dict[str, str]]:
    metadata = profile.analyzer_metadata or {}
    assumptions = [
        {"text": str(text), "label": ANALYZER_ASSUMPTION}
        for text in metadata.get("assumptions") or []
        if text
    ]
    unresolved = [
        rel["type"]
        for rel in relationship_types
        if _UNRESOLVED in (rel["from"], rel["to"])
    ]
    if unresolved:
        assumptions.append(
            {
                "text": "Which entity types these relationships connect is not "
                f"known: {_listed(unresolved)}.",
                "label": NEEDS_CONFIRMATION,
            }
        )

    # An LLM that ran has already settled the type fields, and so has a user
    # who edited the schema by hand.
    escalation = metadata.get("escalation") or {}
    if escalation.get("status") not in ("llm_failed", "no_llm_configured"):
        return assumptions
    if _overridden(profile, "conceptual_schema"):
        return assumptions
    for trigger in escalation.get("triggers") or []:
        collection = trigger.get("collection")
        if profile.vertex_collections and collection not in profile.vertex_collections:
            continue
        fields = " and ".join(trigger.get("fields") or [])
        if trigger.get("reason") == "competing_type_fields":
            text = (
                f"More than one field of {collection} could name the entity "
                f"type: {fields}."
            )
        elif trigger.get("reason") == "rejected_type_field":
            text = (
                f"{fields} in {collection} looked like an entity type but has "
                "too many different values, so it was not used."
            )
        else:
            continue
        assumptions.append({"text": text, "label": NEEDS_CONFIRMATION})
    return assumptions


# --- Saying it ---------------------------------------------------------------


def describe_entity_types(observations: Dict[str, Any]) -> str:
    """``Person (1,204), Org``: each type, with its count when it is known."""

    counts = observations.get("entity_counts") or {}
    return ", ".join(
        f"{name} ({counts[name]:,})" if name in counts else name
        for name in observations.get("entity_types") or []
    )


def describe_relationship_types(observations: Dict[str, Any], arrow: str) -> str:
    """Each relationship type with its endpoints, and its count when known."""

    return ", ".join(
        f"{rel['type']} ({rel['from']}{arrow}{rel['to']}"
        + (f", {rel['count']:,})" if "count" in rel else ")")
        for rel in observations.get("relationship_types") or []
    )


def schema_facts(observations: Dict[str, Any], graph_profile_id: str) -> List[Fact]:
    """Every statement the draft makes about the graph, with its label."""

    type_label = observations.get("type_provenance", INFERRED)
    entity_types = observations.get("entity_types") or []
    relationship_types = observations.get("relationship_types") or []
    links = observations.get("cross_graph_links") or []
    graphs = observations.get("workspace_graphs") or []

    facts = [
        Fact(
            "graph_name",
            f"Graph: {observations.get('graph_name', graph_profile_id)}",
            OBSERVED,
        )
    ]
    if observations.get("graph_purpose"):
        facts.append(
            Fact(
                "graph_purpose",
                f"Graph purpose: {observations['graph_purpose']}",
                observations.get("purpose_provenance", INFERRED),
            )
        )
    if observations.get("schema_kind"):
        facts.append(
            Fact("schema_kind", f"Schema kind: {observations['schema_kind']}", INFERRED)
        )
    if len(graphs) > 1:
        facts.append(
            Fact(
                "workspace_graphs",
                f"This workspace has {len(graphs)} graphs: "
                + "; ".join(_describe_graph(graph) for graph in graphs),
                INFERRED,
            )
        )
    if entity_types:
        facts.append(
            Fact(
                "entity_types",
                f"Entity types ({len(entity_types)}): "
                f"{describe_entity_types(observations)}",
                type_label,
            )
        )
    if relationship_types:
        facts.append(
            Fact(
                "relationship_types",
                f"Relationship types ({len(relationship_types)}): "
                f"{describe_relationship_types(observations, '→')}",
                type_label,
            )
        )
    for section, title in (
        ("vertex_collections", "Vertex collections"),
        ("edge_collections", "Edge collections"),
    ):
        names = ", ".join(observations.get(section) or []) or "None observed"
        facts.append(Fact(section, f"{title}: {names}", OBSERVED))
    facts.append(
        Fact(
            "counts",
            f"Counts: {json.dumps(observations.get('counts', {}), sort_keys=True)}",
            OBSERVED,
        )
    )
    if links:
        facts.append(
            Fact(
                "cross_graph_links",
                f"Cross-graph links ({len(links)}): "
                + ", ".join(
                    f"{link['from_field']}→{link['to_field']} "
                    f"(via {link['graph_set']})"
                    for link in links
                ),
                # A curated link scores 1.0 by convention; see CrossGraphLink.
                (
                    USER_PROVIDED
                    if all(link.get("confidence") == 1.0 for link in links)
                    else INFERRED
                ),
            )
        )
    return facts


def copilot_questions(observations: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The interview questions, worded for this graph's own types."""

    graph_name = observations.get("graph_name", "the graph")
    entity_types = observations.get("entity_types") or []
    suggestions = observations.get("suggested_algorithms") or []

    about = f" about {_listed(entity_types)}" if entity_types else ""
    analytics = f"What graph analytics questions should the system answer{about}?"
    if suggestions:
        analytics += (
            " This graph could support, for example: "
            + "; ".join(suggestion["text"] for suggestion in suggestions[:3])
            + "."
        )

    questions = [
        ("business_goal", f"What business decision should {graph_name} support?"),
        ("analytics_questions", analytics),
        (
            "audience",
            "Who will consume the report and what level of detail do they need?",
        ),
        (
            "constraints",
            "What runtime, cost, freshness, sensitivity, or evidence "
            "constraints apply?",
        ),
    ]
    rendered = [
        {"id": question_id, "text": text, "provenance": USER_PROVIDED}
        for question_id, text in questions
    ]
    open_points = _open_assumptions(observations)
    if open_points:
        rendered.append(
            {
                "id": SCHEMA_ASSUMPTIONS_QUESTION,
                "text": "The schema analysis could not settle these points. What "
                "is correct? " + " ".join(open_points),
                "provenance": NEEDS_CONFIRMATION,
            }
        )
    return rendered


def build_draft(interview: RequirementInterview, answers: Dict[str, str]) -> str:
    """The requirements draft, with the source of every statement beside it."""

    observations = interview.schema_observations
    domain = interview.domain
    lines = [
        "# Business Requirements Draft",
        "",
        "## Domain",
        _labelled(domain, USER_PROVIDED) if domain else "Unspecified domain",
        "",
        "## Observed Graph Schema",
        *(
            f"- {_labelled(fact.text, fact.label)}"
            for fact in schema_facts(observations, interview.graph_profile_id)
        ),
        "",
    ]
    suggestions = observations.get("suggested_algorithms") or []
    if suggestions:
        lines += [
            "## Suggested Analyses",
            *(f"- {_labelled(item['text'], INFERRED)}" for item in suggestions),
            "",
        ]
    for title, question_id in _ANSWER_SECTIONS:
        answer = answers.get(question_id)
        lines += [
            f"## {title}",
            _labelled(answer, USER_PROVIDED) if answer else NEEDS_INPUT,
            "",
        ]
    lines += [
        "## Assumptions To Confirm",
        *(
            f"- {_labelled(text, label)}"
            for text, label in _assumption_statements(observations)
        ),
    ]
    confirmation = answers.get(SCHEMA_ASSUMPTIONS_QUESTION)
    if confirmation:
        lines.append(f"- Answer: {_labelled(confirmation, USER_PROVIDED)}")
    return "\n".join(lines)


def build_provenance(
    interview: RequirementInterview, answers: Dict[str, str]
) -> List[Dict[str, Any]]:
    """The label of every statement in the draft, by path."""

    observations = interview.schema_observations
    labels = [
        {"path": f"observed_schema.{fact.path}", "label": fact.label}
        for fact in schema_facts(observations, interview.graph_profile_id)
    ]
    if observations.get("suggested_algorithms"):
        labels.append({"path": "suggested_algorithms", "label": INFERRED})
    labels += [
        {"path": f"assumptions.{index}", "label": label}
        for index, (_, label) in enumerate(_assumption_statements(observations))
    ]
    labels += [
        {"path": f"answers.{question_id}", "label": USER_PROVIDED}
        for question_id in sorted(answers)
        if answers[question_id]
    ]
    if interview.domain:
        labels.append({"path": "domain", "label": USER_PROVIDED})
    return labels


def _assumption_statements(observations: Dict[str, Any]) -> List[tuple[str, str]]:
    return [
        (
            "Generated requirements should be reviewed before use-case or "
            "template generation.",
            NEEDS_CONFIRMATION,
        ),
        (
            "Graph schema observations may need business terminology refinement.",
            NEEDS_CONFIRMATION,
        ),
        *(
            (assumption["text"], assumption["label"])
            for assumption in observations.get("assumptions") or []
        ),
    ]


def _open_assumptions(observations: Dict[str, Any]) -> List[str]:
    return [
        assumption["text"]
        for assumption in observations.get("assumptions") or []
        if assumption["label"] == NEEDS_CONFIRMATION
    ]


def _describe_graph(graph: Dict[str, Any]) -> str:
    details = [f"purpose: {graph.get('graph_purpose') or 'unknown'}"]
    if graph.get("schema_kind"):
        details.append(graph["schema_kind"])
    entity_types = graph.get("entity_types") or []
    if entity_types:
        counts = graph.get("entity_counts") or {}
        noun = "entity type" if len(entity_types) == 1 else "entity types"
        details.append(
            f"{len(entity_types)} {noun}: "
            + _listed(
                [
                    f"{name} {counts[name]:,}" if name in counts else name
                    for name in entity_types
                ]
            )
        )
    return f"{graph['graph_name']} ({', '.join(details)})"


def _listed(names: List[str]) -> str:
    shown = ", ".join(names[:_MAX_LISTED])
    hidden = len(names) - _MAX_LISTED
    return f"{shown} and {hidden} more" if hidden > 0 else shown


def _labelled(text: str, label: str) -> str:
    return f"{text} [{label}]"
