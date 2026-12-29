"""PRD FR-72: the copilot reasons over types, counts and stated sources."""

import re

import pytest

from graph_analytics_ai.ai.generation.autonomous_plan import SUPPORTED_ALGORITHMS
from graph_analytics_ai.product import ProductService, create_graph_profile
from graph_analytics_ai.product.models import GraphProfileStatus
from graph_analytics_ai.product.requirements_copilot import suggest_algorithms

from test_service import FakeProductRepository

LABELS = {
    "observed_from_schema",
    "inferred_from_schema",
    "analyzer_assumption",
    "user_provided",
    "assumption_requires_confirmation",
}


def _entity(name, collection="Entities"):
    return name, {
        "style": "LABEL",
        "collectionName": collection,
        "typeField": "type",
        "typeValue": name,
    }


def _relationship(name, collection="Relationships"):
    return name, {
        "style": "GENERIC_WITH_TYPE",
        "edgeCollectionName": collection,
        "typeField": "type",
        "typeValue": name,
    }


def _knowledge_graph(**overrides):
    """An LPG graph in a database that also holds a document corpus."""

    fields = {
        "workspace_id": "workspace-1",
        "connection_profile_id": "connection-1",
        "graph_name": "acme_kg",
        "vertex_collections": ["Entities"],
        "edge_collections": ["Relationships"],
        "graph_purpose": "knowledge_graph",
        "schema_kind": "lpg",
        "conceptual_schema": {
            "entities": [{"name": "Person"}, {"name": "Org"}, {"name": "Chunk"}],
            "relationships": [
                {"type": "WORKS_AT", "fromEntity": "Person", "toEntity": "Org"},
                {"type": "KNOWS", "fromEntity": "Person", "toEntity": "Person"},
                {"type": "MENTIONS", "fromEntity": "Any", "toEntity": "Any"},
                {"type": "PART_OF", "fromEntity": "Chunk", "toEntity": "Chunk"},
            ],
        },
        "physical_mapping": {
            "entities": dict(
                [_entity("Person"), _entity("Org"), _entity("Chunk", "Chunks")]
            ),
            "relationships": dict(
                [
                    _relationship("WORKS_AT"),
                    _relationship("KNOWS"),
                    _relationship("MENTIONS"),
                    _relationship("PART_OF", "ChunkLinks"),
                ]
            ),
        },
        "analyzer_metadata": {
            "statistics": {
                "entities": {
                    "Person": {"estimated_count": 1204},
                    "Org": {"estimated_count": 31},
                    "Chunk": {"estimated_count": 9000},
                },
                "relationships": {
                    "WORKS_AT": {"edge_count": 1300},
                    "KNOWS": {"edge_count": 5000},
                },
            }
        },
    }
    fields.update(overrides)
    return create_graph_profile(**fields)


def _start(*profiles, answers=None, domain=None):
    repository = FakeProductRepository()
    repository.graph_profiles.extend(profiles)
    service = ProductService(repository)
    interview = service.start_requirements_copilot(
        profiles[0].graph_profile_id, domain=domain
    )
    for question_id, answer in (answers or {}).items():
        service.answer_requirements_copilot_question(
            interview.requirement_interview_id, question_id, answer
        )
    draft = service.generate_requirements_copilot_draft(
        interview.requirement_interview_id
    )
    return interview, draft


def _label(draft, path):
    return {item["path"]: item["label"] for item in draft.provenance_labels}[path]


def test_types_carry_their_own_counts():
    _, draft = _start(_knowledge_graph())

    assert "Entity types (2): Person (1,204), Org (31)" in draft.draft_brd
    assert "WORKS_AT (Person→Org, 1,300)" in draft.draft_brd
    # Not counted is not the same as none.
    assert "MENTIONS (Any→Any)" in draft.draft_brd


def test_types_stored_outside_the_graph_are_left_out():
    """The schema is acquired per database, so the corpus beside this graph is
    in the profile too, and an analysis of this graph cannot reach it."""

    interview, draft = _start(_knowledge_graph())

    assert interview.schema_observations["entity_types"] == ["Person", "Org"]
    assert "PART_OF" not in draft.draft_brd


def test_a_type_joining_several_pairs_gives_none_of_them_the_whole_count():
    profile = _knowledge_graph()
    profile.conceptual_schema["relationships"].append(
        {"type": "KNOWS", "fromEntity": "Person", "toEntity": "Org"}
    )

    _, draft = _start(profile)

    assert "KNOWS (Person→Person), " in draft.draft_brd
    assert "KNOWS (Person→Org) " in draft.draft_brd
    assert "WORKS_AT (Person→Org, 1,300)" in draft.draft_brd


def test_suggestions_name_the_type_and_the_relationship():
    interview, draft = _start(_knowledge_graph())

    texts = [
        item["text"] for item in interview.schema_observations["suggested_algorithms"]
    ]
    assert texts == [
        "PageRank on Person via KNOWS",
        "Label Propagation on Person via KNOWS",
        "PageRank on Org via WORKS_AT",
        "WCC on Person and Org via WORKS_AT",
    ]
    assert "- PageRank on Person via KNOWS [inferred_from_schema]" in draft.draft_brd


def test_suggestions_are_algorithms_the_engine_has():
    suggested = suggest_algorithms(
        [
            {"type": "KNOWS", "from": "Person", "to": "Person"},
            {"type": "WORKS_AT", "from": "Person", "to": "Org"},
        ]
    )

    assert {item["algorithm"] for item in suggested} <= set(SUPPORTED_ALGORITHMS)


def test_an_empty_relationship_gets_no_suggestion():
    assert not suggest_algorithms(
        [{"type": "KNOWS", "from": "Person", "to": "Person", "count": 0}]
    )


def test_the_draft_names_every_graph_in_the_workspace():
    corpus = _knowledge_graph(
        graph_name="acme_corpus",
        vertex_collections=["Chunks"],
        edge_collections=["ChunkLinks"],
        graph_purpose="corpus",
    )
    superseded = _knowledge_graph(version=0, graph_purpose="unknown")
    archived = _knowledge_graph(graph_name="old_kg", status=GraphProfileStatus.ARCHIVED)

    _, draft = _start(_knowledge_graph(), corpus, superseded, archived)

    assert (
        "This workspace has 2 graphs: "
        "acme_corpus (purpose: corpus, lpg, 1 entity type: Chunk 9,000); "
        "acme_kg (purpose: knowledge_graph, lpg, 2 entity types: "
        "Person 1,204, Org 31)"
    ) in draft.draft_brd


def test_a_lone_graph_is_not_described_twice():
    _, draft = _start(_knowledge_graph())

    assert "This workspace has" not in draft.draft_brd


def test_questions_are_about_this_graphs_types():
    interview, _ = _start(_knowledge_graph())

    questions = {q["id"]: q for q in interview.questions}
    text = questions["analytics_questions"]["text"]
    assert "about Person, Org?" in text
    assert "PageRank on Person via KNOWS" in text


def test_unknown_endpoints_are_put_to_the_user():
    interview, draft = _start(
        _knowledge_graph(), answers={"schema_assumptions": "Chunk to Person"}
    )

    question = interview.questions[-1]
    assert question["id"] == "schema_assumptions"
    assert question["provenance"] == "assumption_requires_confirmation"
    assert "MENTIONS" in question["text"]
    assert "- Answer: Chunk to Person [user_provided]" in draft.draft_brd


@pytest.mark.parametrize(
    "status, asked",
    [("no_llm_configured", True), ("llm_failed", True), ("llm_used", False)],
)
def test_a_guessed_type_field_is_asked_about_until_something_settles_it(status, asked):
    profile = _knowledge_graph()
    profile.analyzer_metadata["escalation"] = {
        "status": status,
        "triggers": [
            {
                "reason": "competing_type_fields",
                "collection": "Entities",
                "fields": ["type", "entityType"],
            },
            {
                "reason": "competing_type_fields",
                "collection": "Chunks",
                "fields": ["type", "_type"],
            },
        ],
    }

    interview, _ = _start(profile)

    text = interview.questions[-1]["text"]
    assert ("type and entityType" in text) is asked
    # Another graph's collection is not this interview's business.
    assert "Chunks" not in text


def test_nothing_is_asked_when_nothing_is_open():
    profile = _knowledge_graph()
    profile.conceptual_schema["relationships"].pop(2)

    interview, _ = _start(profile)

    assert [q["id"] for q in interview.questions] == [
        "business_goal",
        "analytics_questions",
        "audience",
        "constraints",
    ]


def test_every_statement_in_the_draft_has_a_label():
    profile = _knowledge_graph()
    profile.analyzer_metadata["assumptions"] = ["Sampled 20 documents."]

    _, draft = _start(
        profile,
        domain="HR",
        answers={
            "business_goal": "Find key people",
            "analytics_questions": "Who matters?",
            "audience": "HR",
            "constraints": "None",
            "schema_assumptions": "Chunk to Person",
        },
    )

    statements = [
        line for line in draft.draft_brd.splitlines() if line and line[0] != "#"
    ]
    shown = [re.search(r"\[(\w+)\]$", line) for line in statements]
    assert all(shown), statements
    assert {match.group(1) for match in shown} == LABELS
    assert {item["label"] for item in draft.provenance_labels} == LABELS


def test_an_unanswered_question_is_not_attributed_to_the_user():
    _, draft = _start(_knowledge_graph(), answers={"business_goal": ""})

    assert "## Business Goal\n[Needs user input]\n" in draft.draft_brd
    assert "user_provided" not in draft.draft_brd
    assert all(item["label"] != "user_provided" for item in draft.provenance_labels)


def test_types_read_from_a_field_are_inferred_and_collections_are_observed():
    _, inferred = _start(_knowledge_graph())
    _, observed = _start(
        _knowledge_graph(
            vertex_collections=["Person"],
            edge_collections=[],
            conceptual_schema={"entities": [{"name": "Person"}]},
            physical_mapping={
                "entities": {
                    "Person": {"style": "COLLECTION", "collectionName": "Person"}
                }
            },
        )
    )

    path = "observed_schema.entity_types"
    assert _label(inferred, path) == "inferred_from_schema"
    assert _label(observed, path) == "observed_from_schema"


@pytest.mark.parametrize(
    "field, path",
    [
        ("graph_purpose", "observed_schema.graph_purpose"),
        ("conceptual_schema", "observed_schema.entity_types"),
    ],
)
def test_what_a_user_overrode_is_theirs(field, path):
    _, before = _start(_knowledge_graph())
    profile = _knowledge_graph()
    profile.analyzer_metadata["manual_override"] = {"field": field}

    _, after = _start(profile)

    assert _label(before, path) == "inferred_from_schema"
    assert _label(after, path) == "user_provided"
