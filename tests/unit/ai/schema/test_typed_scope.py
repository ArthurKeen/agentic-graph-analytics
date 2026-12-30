"""FR-71: an analysis of one type loads that type, and a sound graph around it.

The bundles come from the installed analyzer, since what it can and cannot say
about a relationship's endpoints decides what may be left out.
"""

import asyncio
from types import SimpleNamespace

import pytest

from graph_analytics_ai.ai.agents.base import AgentMessage, AgentState
from graph_analytics_ai.ai.agents.specialized import (
    ReportingAgent,
    TemplateAgent,
    UseCaseAgent,
)
from graph_analytics_ai.ai.documents.models import ExtractedRequirements, Priority
from graph_analytics_ai.ai.generation.autonomous_plan import (
    build_planning_prompt,
    summarize_graph,
)
from graph_analytics_ai.ai.generation.use_cases import UseCase, UseCaseType
from graph_analytics_ai.ai.schema.acquire import acquire_schema, reset_default_cache
from graph_analytics_ai.ai.schema.models import (
    CollectionSchema,
    CollectionType,
    GraphSchema,
    SchemaAnalysis,
)
from graph_analytics_ai.ai.schema.typed_scope import resolve_typed_scope
from graph_analytics_ai.gae_orchestrator import build_aql_load_phases

from .test_escalation import _db

pytest.importorskip("schema_analyzer")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    reset_default_cache()
    for name in ("OPENROUTER_API_KEY", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    yield
    reset_default_cache()


def _nodes(collection, **types):
    return [
        {"_key": f"{t}{i}", "_id": f"{collection}/{t}{i}", "type": t}
        for t, count in types.items()
        for i in range(count)
    ]


def _edges(rel, source, target, count=5):
    return [
        {
            "_key": f"{rel}{source}{target}{i}".replace("/", ""),
            "_from": f"{source}{i}",
            "_to": f"{target}{i}",
            "relType": rel,
        }
        for i in range(count)
    ]


LPG = {
    "Node": _nodes("Node", Person=5, Company=5, Event=5),
    "relations": _edges("KNOWS", "Node/Person", "Node/Person")
    + _edges("WORKS_FOR", "Node/Person", "Node/Company")
    # Two target types, so the analyzer cannot name one.
    + _edges("MENTIONS", "Node/Event", "Node/Person")
    + _edges("MENTIONS", "Node/Event", "Node/Company"),
}


def _bundle(collections):
    """What the analyzer makes of ``collections``, with the endpoint query,
    which the shared fake answers with nothing, answered from the edges."""
    db = _db(collections)
    answer = db.aql.execute.side_effect
    type_of = {
        doc["_id"]: doc.get("type")
        for docs in collections.values()
        for doc in docs
        if "_id" in doc
    }

    def execute(query, bind_vars=None, **kwargs):
        if "COLLECT" in query and "_from" in query:
            rows = []
            for edge in collections[bind_vars.get("@ec") or bind_vars.get("@c")]:
                source, target = edge["_from"], edge["_to"]
                rows.append(
                    {
                        "relType": edge.get("relType"),
                        "fromType": type_of.get(source),
                        "toType": type_of.get(target),
                        "fromCol": source.split("/")[0],
                        "toCol": target.split("/")[0],
                        "fromCollection": source.split("/")[0],
                        "toCollection": target.split("/")[0],
                    }
                )
            return iter(rows)
        return answer(query, bind_vars=bind_vars, **kwargs)

    db.aql.execute.side_effect = execute
    return acquire_schema(db)


def _schema(collections):
    def described(is_edge):
        kind = CollectionType.EDGE if is_edge else CollectionType.DOCUMENT
        return {
            name: CollectionSchema(name=name, type=kind, document_count=len(docs))
            for name, docs in collections.items()
            if ("_from" in docs[0]) == is_edge
        }

    return GraphSchema(
        database_name="demo",
        vertex_collections=described(False),
        edge_collections=described(True),
    )


def _use_case(*needs, title="Key people", description="Who matters?"):
    return UseCase(
        id="UC-1",
        title=title,
        description=description,
        use_case_type=UseCaseType.CENTRALITY,
        priority=Priority.HIGH,
        graph_algorithms=["pagerank"],
        data_needs=list(needs),
    )


def _template(collections, use_case, bundle=None):
    """The template an agent in a run produces."""
    state = AgentState()
    state.use_cases = [use_case]
    state.schema = _schema(collections)
    state.schema_analysis = SchemaAnalysis(state.schema, description="", domain="d")
    state.schema_bundle = bundle or _bundle(collections)
    agent = TemplateAgent(llm_provider=None, graph_name="g")
    agent.process(
        AgentMessage(from_agent="o", to_agent="t", message_type="task", content={}),
        state,
    )
    return state.templates[0]


def _loaded(collections, template):
    """The documents the engine would receive, by running the load queries."""
    phases = build_aql_load_phases(
        [p.to_dict() for p in template.config.lpg_projections],
        template.config.vertex_collections,
        template.config.edge_collections,
    )
    vertices, edges = set(), []
    for query in (q for phase in phases for q in phase["queries"]):
        text = query["query"]
        docs = collections[text.split("`")[1]]
        if "FILTER" in text:
            field = text.split("doc.`")[1].split("`")[0]
            docs = [d for d in docs if d[field] == query["bind_vars"]["value"]]
        if "edges:" in text:
            edges += docs
        else:
            vertices |= {d["_id"] for d in docs}
    return vertices, edges


def _types(vertices):
    return {v.split("/")[1].rstrip("0123456789") for v in vertices}


def _assert_no_dangling(vertices, edges):
    assert edges
    assert all(e["_from"] in vertices and e["_to"] in vertices for e in edges)


@pytest.mark.parametrize(
    "use_case, vertex_types, edge_types",
    [
        # Only KNOWS stays within Person.
        (_use_case("Person"), {"Person"}, {"KNOWS"}),
        (_use_case("Person, Company"), {"Person", "Company"}, {"KNOWS", "WORKS_FOR"}),
        # The other end of WORKS_FOR has to come along.
        (_use_case("Person", "Edges: WORKS_FOR"), {"Person", "Company"}, {"WORKS_FOR"}),
        # The copilot's wording, which reaches a run only as prose.
        (
            _use_case(title="PageRank on Person via KNOWS"),
            {"Person"},
            {"KNOWS"},
        ),
        # Endpoints unknown: every vertex is loaded.
        (_use_case("Event", "MENTIONS"), {"Person", "Company", "Event"}, {"MENTIONS"}),
    ],
)
def test_a_run_loads_the_types_the_use_case_names(use_case, vertex_types, edge_types):
    vertices, edges = _loaded(LPG, _template(LPG, use_case))

    assert _types(vertices) == vertex_types
    assert {e["relType"] for e in edges} == edge_types
    _assert_no_dangling(vertices, edges)


@pytest.mark.parametrize(
    "use_case",
    [
        _use_case(),
        _use_case("Node", "relations"),
        _use_case("Domain: Person"),
        # No relationship is known to stay within Event.
        _use_case("Event"),
        _use_case(description="Which person in the company matters?"),
        _use_case(description="Report on Person via email"),
    ],
)
def test_other_use_cases_load_whole_collections(use_case):
    config = _template(LPG, use_case).config

    assert config.lpg_projections == []
    assert config.vertex_collections == ["Node"]
    assert config.edge_collections == ["relations"]


def test_plain_collections_next_to_typed_ones_are_not_dropped():
    hybrid = {
        "Node": _nodes("Node", Person=5, Event=5),
        "Office": [{"_key": str(i), "_id": f"Office/{i}"} for i in range(5)],
        "relations": _edges("SITS_IN", "Node/Person", "Office/")
        + _edges("ATTENDS", "Node/Person", "Node/Event"),
    }
    vertices, edges = _loaded(hybrid, _template(hybrid, _use_case("SITS_IN")))

    assert {v.split("/")[0] for v in vertices} == {"Node", "Office"}
    assert {e["relType"] for e in edges} == {"SITS_IN"}
    _assert_no_dangling(vertices, edges)


def test_endpoints_guessed_by_an_llm_are_not_trusted():
    bundle = _bundle(LPG)
    observed = bundle.conceptual_schema["relationships"]
    bundle.conceptual_schema["relationships"] = [
        {"type": "MENTIONS", "fromEntity": "Event", "toEntity": "Person"}
    ]
    bundle.analyzer_metadata["escalation"] = {"status": "llm_used"}
    use_case = _use_case("Event", "MENTIONS")
    schema = _schema(LPG)

    def entity_types():
        return resolve_typed_scope(use_case, schema, bundle, ["Node"]).entity_types

    assert entity_types() == frozenset()
    bundle.analyzer_metadata["observed_relationships"] = observed
    assert entity_types() == frozenset()


def test_types_outside_the_graph_are_ignored():
    schema = _schema({k: v for k, v in LPG.items() if k != "Node"})

    assert resolve_typed_scope(_use_case("Person"), schema, _bundle(LPG), []) is None


def test_the_planner_is_told_the_types_and_what_naming_them_does():
    prompt = build_planning_prompt(
        summarize_graph(_schema(LPG), None, _bundle(LPG)), max_use_cases=3
    )

    assert "- Person (in Node)" in prompt
    assert "- WORKS_FOR (in relations, connects Person and Company)" in prompt
    assert "- MENTIONS (in relations)" in prompt
    assert "target_entities limits the analysis" in prompt


def test_the_async_agents_pass_the_types_on_too():
    asked = []

    class _Planner:
        def generate_structured(self, prompt, _schema):
            asked.append(prompt)
            plan = {"title": "Key people", "algorithm": "pagerank"}
            return {"use_cases": [{**plan, "target_entities": ["Person"]}]}

    async def run():
        state = AgentState()
        state.requirements = ExtractedRequirements(documents=[])
        state.schema = _schema(LPG)
        state.schema_analysis = SchemaAnalysis(state.schema, description="", domain="d")
        state.schema_bundle = _bundle(LPG)
        state.metadata["discovery_mode"] = True
        message = AgentMessage(
            from_agent="o", to_agent="t", message_type="task", content={}
        )
        await UseCaseAgent(llm_provider=_Planner()).process_async(message, state)
        await TemplateAgent(llm_provider=None, graph_name="g").process_async(
            message, state
        )
        return state

    state = asyncio.run(run())

    assert "- Person (in Node)" in asked[0]
    vertices, edges = _loaded(LPG, state.templates[0])
    assert _types(vertices) == {"Person"}
    _assert_no_dangling(vertices, edges)


@pytest.mark.parametrize(
    "strategy, scope",
    [("inline_aql", ["Person", "KNOWS"]), ("collections_fallback", ["Node"])],
)
def test_a_report_states_the_types_only_if_they_were_loaded(strategy, scope):
    job = SimpleNamespace(
        template_name="T", metadata={"projection": {"strategy": strategy}}
    )
    entry = {"applied_collections": ["Node"], "typed_scope": ["Person", "KNOWS"]}
    resolved = ReportingAgent._use_case_for_result(
        SimpleNamespace(job=job), 0, [], AgentState(), {"T": entry}, {}
    )

    assert resolved["applied_collections"] == scope
