"""FR-18a: a run says which planned analyses its limit left out.

A request naming four algorithms planned four analyses and ran three. Nothing
told the reader that the fourth had been asked for and dropped.
"""

import asyncio
from datetime import datetime
from unittest.mock import create_autospec

import pytest

from graph_analytics_ai.ai.agents.base import AgentMessage, AgentState
from graph_analytics_ai.ai.agents.runner import AgenticWorkflowRunner
from graph_analytics_ai.ai.agents.specialized import ExecutionAgent, ReportingAgent
from graph_analytics_ai.ai.documents.models import (
    Document,
    DocumentMetadata,
    DocumentType,
    ExtractedRequirements,
    Objective,
)
from graph_analytics_ai.ai.execution import AnalysisExecutor
from graph_analytics_ai.ai.execution.models import (
    AnalysisJob,
    ExecutionResult,
    ExecutionStatus,
)
from graph_analytics_ai.ai.generation.use_cases import UseCaseGenerator
from graph_analytics_ai.ai.reporting.generator import ReportGenerator
from graph_analytics_ai.ai.reporting.models import ReportFormat
from graph_analytics_ai.ai.schema.models import GraphSchema, SchemaAnalysis
from graph_analytics_ai.ai.templates.generator import TemplateGenerator

FOUR = "Run WCC, SCC, PageRank and label propagation"
HEADING = "Planned but not run"


def _state(request):
    """A run that has been planned from ``request`` but not executed."""
    schema = GraphSchema(database_name="demo")
    requirements = ExtractedRequirements(
        documents=[
            Document(DocumentMetadata("brd", "brd", DocumentType.TEXT), content=request)
        ],
        objectives=[Objective("OBJ-001", request, "")],
    )
    state = AgentState()
    state.use_cases = UseCaseGenerator().generate(
        requirements, SchemaAnalysis(schema=schema, description="")
    )
    state.templates = TemplateGenerator(graph_name="g").generate_templates(
        state.use_cases, schema
    )
    return state


def _execute_template(failing=()):
    def execute(template, *args, **kwargs):
        algorithm = template.algorithm.algorithm.value
        success = algorithm not in failing
        job = AnalysisJob(
            job_id="1",
            template_name=template.name,
            algorithm=algorithm,
            status=ExecutionStatus.COMPLETED if success else ExecutionStatus.FAILED,
            submitted_at=datetime(2026, 12, 31),
            completed_at=datetime(2026, 12, 31),
            execution_time_seconds=1.0,
            result_count=1,
        )
        return ExecutionResult(
            job=job, success=success, error=None if success else "engine error"
        )

    return execute


def _overviews(state, content, asynchronous, failing=()):
    """Execute and report through the real agents; only the engine is stubbed."""
    execution = ExecutionAgent(llm_provider=object())
    execution.executor = create_autospec(AnalysisExecutor, instance=True)
    execution.executor.execute_template.side_effect = _execute_template(failing)
    reporting = ReportingAgent(llm_provider=object())
    reporting.generator.use_llm_interpretation = False

    for agent in (execution, reporting):
        message = AgentMessage("orchestrator", agent.name, "task", dict(content))
        if asynchronous:
            asyncio.run(agent.process_async(message, state))
        else:
            agent.process(message, state)
    assert not state.errors
    return [
        next(s.content for s in report.sections if s.title.endswith("Overview"))
        for report in state.reports
    ]


@pytest.fixture(params=[False, True], ids=["sync", "async"])
def asynchronous(request):
    return request.param


def test_every_report_names_what_the_limit_left_out(asynchronous):
    state = _state(FOUR)

    overviews = _overviews(state, {"max_executions": 2}, asynchronous)

    assert len(overviews) == 2
    for overview in overviews:
        _, note = overview.split(HEADING)
        listed = [line for line in note.splitlines() if line.startswith("- UC-")]
        assert [line.rsplit("algorithm: ", 1)[1] for line in listed] == [
            "pagerank)",
            "label_propagation)",
        ]


def test_the_default_limit_is_reported_too(asynchronous):
    overviews = _overviews(_state(FOUR), {}, asynchronous)

    assert len(overviews) == 3
    assert all("algorithm: label_propagation)" in o for o in overviews)


@pytest.mark.parametrize("limit", [4, 5, None])
def test_nothing_is_said_when_everything_ran(asynchronous, limit):
    overviews = _overviews(_state(FOUR), {"max_executions": limit}, asynchronous)

    assert len(overviews) == 4
    assert not any(HEADING in o for o in overviews)


def test_a_failed_analysis_is_not_called_left_out(asynchronous):
    """It ran and failed, which the run records; the limit did not drop it."""
    overviews = _overviews(
        _state(FOUR), {"max_executions": 3}, asynchronous, failing={"scc"}
    )

    assert len(overviews) == 2
    for overview in overviews:
        assert "algorithm: label_propagation)" in overview
        assert "algorithm: scc)" not in overview


def test_the_run_log_says_it_as_well(asynchronous, capsys):
    _overviews(_state(FOUR), {"max_executions": 3}, asynchronous)

    assert "WARNING: Run limit is 3; not running: UC-001-4" in capsys.readouterr().out


def test_a_title_with_line_breaks_stays_one_list_item(asynchronous):
    state = _state("Run WCC and PageRank\n- for the whole graph")

    overview = _overviews(state, {"max_executions": 1}, asynchronous)[0]

    note = overview.split(HEADING)[1]
    assert [line for line in note.splitlines() if line.startswith("- ")] == [
        "- UC-001-2: Run WCC and PageRank - for the whole graph (pagerank) "
        "(algorithm: pagerank)"
    ]


@pytest.mark.parametrize("output", list(ReportFormat))
def test_every_format_shows_it(output):
    state = _state("Run WCC and PageRank for <b>all</b>")
    _overviews(state, {"max_executions": 1}, asynchronous=False)
    generator = ReportGenerator(use_llm_interpretation=False, enable_charts=False)

    text = generator.format_report(state.reports[0], output)

    assert HEADING in text
    listed = text[text.index(HEADING) :]
    assert "UC-001-2" in listed and "algorithm: pagerank" in listed
    if output is ReportFormat.HTML:
        assert "&lt;b&gt;all&lt;/b&gt;" in listed


def test_html_says_nothing_when_everything_ran():
    state = _state(FOUR)
    _overviews(state, {"max_executions": 4}, asynchronous=False)
    generator = ReportGenerator(use_llm_interpretation=False, enable_charts=False)

    assert HEADING not in generator.format_report(state.reports[0], ReportFormat.HTML)


@pytest.mark.parametrize("limit, shown", [(3, True), (4, False)])
def test_exported_files_show_it(tmp_path, limit, shown):
    state = _state(FOUR)
    _overviews(state, {"max_executions": limit}, asynchronous=False)
    runner = AgenticWorkflowRunner.__new__(AgenticWorkflowRunner)  # needs no database

    runner.export_reports(state, str(tmp_path))

    files = list(tmp_path.glob("*.md"))
    assert len(files) == limit
    for file in files:
        text = file.read_text()
        assert (HEADING in text) is shown
        assert ("- UC-001-4: " in text) is shown
