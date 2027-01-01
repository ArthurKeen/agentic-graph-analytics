"""FR-18a: a run uses the algorithm it was asked for, or says that it did not.

A prompt asking only for WCC ran PageRank on a live deployment and reported
success, because the planner knew no name for WCC and defaulted in silence.
"""

from datetime import datetime

import pytest

from graph_analytics_ai.ai.agents.base import AgentState
from graph_analytics_ai.ai.agents.specialized import ReportingAgent
from graph_analytics_ai.ai.documents.models import (
    Document,
    DocumentMetadata,
    DocumentType,
    ExtractedRequirements,
    Objective,
    Priority,
    Requirement,
    RequirementType,
)
from graph_analytics_ai.ai.execution.models import (
    AnalysisJob,
    ExecutionResult,
    ExecutionStatus,
)
from graph_analytics_ai.ai.generation.algorithm_wording import _NAMES, named_algorithms
from graph_analytics_ai.ai.generation.use_cases import UseCaseGenerator
from graph_analytics_ai.ai.reporting.generator import ReportGenerator
from graph_analytics_ai.ai.schema.models import GraphSchema, SchemaAnalysis
from graph_analytics_ai.ai.templates.generator import (
    TemplateGenerator,
    resolve_algorithm_name,
)
from graph_analytics_ai.ai.templates.models import AlgorithmType

THE_PROMPT = """# Objective
Find the connected components of this small graph (weakly connected components, WCC).

This is a single check. There is exactly one objective, one use case and one analysis: \
WCC over the whole graph. There are no other requirements. Do not plan any other \
analysis or algorithm."""


def _plan(objectives, requirements=(), source="", suggestions=()):
    """Use cases for ``(text, linked ids)`` objectives and requirement texts."""
    extracted = ExtractedRequirements(
        documents=[
            Document(DocumentMetadata("brd", "brd", DocumentType.TEXT), content=source)
        ],
        requirements=[
            Requirement(f"REQ-00{i}", text, RequirementType.FUNCTIONAL, Priority.HIGH)
            for i, text in enumerate(requirements, 1)
        ],
        objectives=[
            Objective(f"OBJ-00{i}", text, "", related_requirements=linked)
            for i, (text, linked) in enumerate(objectives, 1)
        ],
    )
    analysis = SchemaAnalysis(
        schema=GraphSchema(database_name="demo"),
        description="",
        suggested_analyses=list(suggestions),
    )
    return UseCaseGenerator().generate(extracted, analysis)


def _runs(use_cases):
    templates = TemplateGenerator(graph_name="g").generate_templates(
        use_cases, GraphSchema(database_name="demo")
    )
    return [t.algorithm.algorithm.value for t in templates]


@pytest.mark.parametrize(
    "text, names",
    [
        ("Run WCC over the whole graph", ["wcc"]),
        ("Find the connected components", ["wcc"]),
        ("weakly-connected component analysis", ["wcc"]),
        ("strongly connected components", ["scc"]),
        ("strongly and weakly connected components", ["scc", "wcc"]),
        ("Page Rank, then betweenness centrality", ["pagerank", "betweenness"]),
        ("label propagation", ["label_propagation"]),
        ("Use Louvain", ["louvain"]),
        ("Find the shortest paths", ["shortest path"]),
        ("Do not use PageRank or betweenness; use WCC", ["wcc"]),
        ("Use WCC instead of PageRank", ["wcc"]),
        ("not only WCC but also PageRank", ["wcc", "pagerank"]),
        ("Do not wait, run WCC", ["wcc"]),
        ("Neither PageRank nor SCC. Run WCC.", ["wcc"]),
        ("Skip PageRank and run label propagation", ["label_propagation"]),
        ("PageRank isn't suitable; use WCC", ["wcc"]),
        ("PageRank is not enough. Run PageRank and WCC", ["pagerank", "wcc"]),
        ("weakly or strongly connected components", ["wcc", "scc"]),
        ("Reduce weakly performing connected devices", []),
        ("Rank accounts within the largest strongly connected component", []),
        ("Find the largest strongly connected component", ["scc"]),
        ("Rank the most connected customers", []),
        ("", []),
    ],
)
def test_names_are_read_as_people_write_them(text, names):
    assert named_algorithms(text) == names


def test_every_engine_algorithm_has_a_name_to_look_for():
    known = {resolve_algorithm_name(name) for name, _ in _NAMES} - {None}

    assert known == set(AlgorithmType)


@pytest.mark.parametrize(
    "text, algorithm",
    [
        ("Run WCC over the whole graph", "wcc"),
        ("Find strongly connected components", "scc"),
        ("Run label propagation", "label_propagation"),
        ("Use label propagation to detect communities", "label_propagation"),
        ("Compute betweenness centrality", "betweenness"),
        ("Rank connected components by size", "wcc"),
        ("Use PageRank to find communities of risk", "pagerank"),
        ("Graph Connectivity Analysis", "wcc"),
        ("Which groups belong together?", "wcc"),
        ("Which of these belong together?", "wcc"),
        ("Are any parts cut off from the rest?", "wcc"),
        ("Which accounts are connected?", "wcc"),
        ("Who are the most connected customers?", "pagerank"),
        ("Rank customer groups by importance", "pagerank"),
        ("Find influential vertices in specific connected component", "pagerank"),
    ],
)
@pytest.mark.parametrize("asked_as", ["objective", "requirement"])
def test_what_was_asked_for_is_what_runs(text, algorithm, asked_as):
    if asked_as == "objective":
        use_cases = _plan([(text, [])])
    else:
        use_cases = _plan([], [text])

    assert _runs(use_cases) == [algorithm]
    assert use_cases[0].algorithm_note == ""
    assert use_cases[0].requested_algorithms == []


class TestWhenTheObjectiveLostTheName:
    """An LLM rewrites the request into objectives and may drop the name."""

    def test_the_only_request_is_read_in_the_source(self):
        assert _runs(_plan([("Assess the graph", [])], source=THE_PROMPT)) == ["wcc"]

    def test_even_when_the_rewrite_implies_something_else(self):
        use_cases = _plan([("Find what is important", [])], source=THE_PROMPT)

        assert _runs(use_cases) == ["wcc"]

    def test_the_only_requirement_is_read_in_the_source(self):
        assert _runs(_plan([], ["Assess the graph"], THE_PROMPT)) == ["wcc"]

    def test_not_when_a_requirement_already_asks_for_it(self):
        use_cases = _plan(
            [("Rank influential customers", ["REQ-001"])],
            ["Detect customer communities"],
            source="Rank influential customers. Use WCC for the communities.",
        )

        assert _runs(use_cases) == ["pagerank", "wcc"]

    def test_not_for_one_of_several_requests(self):
        use_cases = _plan(
            [("Assess the graph", []), ("Run WCC", [])], source="Assess it. Run WCC."
        )

        assert _runs(use_cases) == ["pagerank", "wcc"]
        assert use_cases[0].algorithm_note

    def test_not_when_the_source_names_several(self):
        use_cases = _plan([("Assess the graph", [])], source="Try WCC or PageRank")

        assert use_cases[0].algorithm_note

    def test_a_linked_requirement_supplies_it_and_is_then_covered(self):
        use_cases = _plan([("Assess the graph", ["REQ-001"])], ["Run SCC"])

        assert _runs(use_cases) == ["scc"]


def test_each_algorithm_named_together_gets_an_analysis():
    use_cases = _plan([("Run WCC and PageRank", ["REQ-001"])], ["Run PageRank"])

    assert _runs(use_cases) == ["wcc", "pagerank"]
    assert [uc.id for uc in use_cases] == ["UC-001", "UC-001-2"]
    assert len({uc.title for uc in use_cases}) == 2


def test_a_covered_algorithm_does_not_cover_a_different_one():
    use_cases = _plan([("Run WCC", ["REQ-001"])], ["Run label propagation"])

    assert _runs(use_cases) == ["wcc", "label_propagation"]


@pytest.mark.parametrize(
    "suggested, algorithm, replaced",
    [
        ("Weakly Connected Components", "wcc", []),
        ("strongly-connected-components", "scc", []),
        ("connectivity", "wcc", ["connectivity"]),
    ],
)
def test_a_suggestion_is_read_the_same_way(suggested, algorithm, replaced):
    use_cases = _plan([], suggestions=[{"type": suggested, "title": "S"}])

    assert _runs(use_cases) == [algorithm]
    assert use_cases[0].requested_algorithms == replaced


@pytest.mark.parametrize("suggestion", [{"title": "S"}, {"title": "S", "type": ""}])
def test_a_suggestion_that_names_no_algorithm_is_reported_as_a_default(suggestion):
    (use_case,) = _plan([], suggestions=[suggestion])

    assert _runs([use_case]) == ["pagerank"]
    assert use_case.requested_algorithms == []
    assert "the default ran" in use_case.algorithm_note


def _overview(objective, **kwargs):
    """Request -> use case -> template -> report; only the engine is stubbed."""
    use_cases = _plan([(objective, [])], **kwargs)
    state = AgentState()
    state.use_cases = use_cases
    state.templates = TemplateGenerator(graph_name="g").generate_templates(
        use_cases, GraphSchema(database_name="demo")
    )
    name = state.templates[0].name
    context = {
        "workflow": {"discovery_mode": False},
        "use_cases": [{"id": uc.id, "title": uc.title} for uc in use_cases],
    }
    context["use_case"] = ReportingAgent._use_case_lookup(state, context)[name]
    job = AnalysisJob(
        job_id="1",
        template_name=name,
        algorithm=state.templates[0].algorithm.algorithm.value,
        status=ExecutionStatus.COMPLETED,
        submitted_at=datetime(2026, 12, 31),
        completed_at=datetime(2026, 12, 31),
        result_count=1,
    )
    result = ExecutionResult(job=job, success=True, results=[{"id": "V/a", "rank": 1}])
    report = ReportGenerator(
        use_llm_interpretation=False, enable_charts=False
    ).generate_report(result, context)
    return next(s for s in report.sections if s.title.endswith("Overview")).content


@pytest.mark.parametrize(
    "objective, told",
    [
        ("Assess the graph", "did not make clear which algorithm to use"),
        ("Find routes between depots", "no algorithm for paths between vertices"),
        ("Run Louvain", "no algorithm named louvain. wcc ran instead"),
        ("Find the shortest path", "no algorithm named shortest path"),
    ],
)
def test_the_report_says_when_the_algorithm_was_not_the_one_asked_for(objective, told):
    assert told in _overview(objective)


def test_the_report_says_nothing_when_it_was():
    overview = _overview("Rank customers with PageRank")

    assert "Why this algorithm" not in overview
    assert "Planned algorithm" not in overview
