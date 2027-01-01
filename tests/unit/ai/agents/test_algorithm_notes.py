"""FR-18a: every output says when the algorithm is not one the request asked for.

The note was written only in the Overview. HTML output, exported files and the
MCP tool do not use the Overview, so their readers were not told.
"""

import html
from unittest.mock import create_autospec

import pytest

from graph_analytics_ai.ai.agents.runner import AgenticWorkflowRunner
from graph_analytics_ai.ai.reporting.generator import ReportGenerator
from graph_analytics_ai.ai.reporting.models import ReportFormat

from .test_analyses_left_out import _overviews, _state

DEFAULT = (
    "Why this algorithm",
    "The request did not make clear which algorithm to use, so the default ran. "
    "To choose one, name it in the request.",
)
CLOSEST = (
    "Why this algorithm",
    "The Graph Analytics Engine has no algorithm for paths between vertices, so "
    "the closest available one was used.",
)
REPLACED = (
    "Planned algorithm",
    "louvain. The Graph Analytics Engine has no algorithm named louvain. "
    "wcc ran instead.",
)
REQUESTS = [
    ("Assess the graph", "pagerank", DEFAULT),
    ("Find routes between depots", "pagerank", CLOSEST),
    ("Run Louvain", "wcc", REPLACED),
    ("Rank customers with PageRank", "pagerank", None),
]
LABELS = ("Why this algorithm", "Planned algorithm")


def _finished(request_text):
    """A finished run of ``request_text``; only the engine is stubbed."""
    state = _state(request_text)
    _overviews(state, {}, asynchronous=False)
    return state


def _as_html(report):
    generator = ReportGenerator(use_llm_interpretation=False, enable_charts=False)
    return generator.format_report(report, ReportFormat.HTML)


@pytest.mark.parametrize("request_text, algorithm, note", REQUESTS)
def test_html_says_why(request_text, algorithm, note):
    text = _as_html(_finished(request_text).reports[0])

    assert f'<div class="stat-value">{algorithm.upper()}</div>' in text
    if note:
        assert text.count(f"<p><strong>{note[0]}:</strong> {note[1]}</p>") == 1
    else:
        assert not any(label in text for label in LABELS)


@pytest.mark.parametrize("request_text, algorithm, note", REQUESTS)
def test_exported_files_say_what_ran_and_why(tmp_path, request_text, algorithm, note):
    runner = AgenticWorkflowRunner.__new__(AgenticWorkflowRunner)  # needs no database

    runner.export_reports(_finished(request_text), str(tmp_path))

    (file,) = tmp_path.glob("*.md")
    paragraphs = file.read_text().split("\n\n")
    ran = paragraphs.index(f"**Algorithm:** {algorithm}")
    if note:
        assert paragraphs[ran + 1] == f"**{note[0]}:** {note[1]}"
    else:
        assert not any(label in file.read_text() for label in LABELS)


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("request_text, algorithm, note", REQUESTS)
def test_the_mcp_result_says_what_ran_and_why(
    monkeypatch, parallel, request_text, algorithm, note
):
    pytest.importorskip("mcp")
    from graph_analytics_ai.mcp.tools import workflow

    runner = create_autospec(AgenticWorkflowRunner, instance=True)
    runner.run.return_value = runner.run_async.return_value = _finished(request_text)
    monkeypatch.setattr(
        "graph_analytics_ai.ai.agents.AgenticWorkflowRunner", lambda **_: runner
    )
    monkeypatch.setitem(workflow._JOBS, "job", {"status": "running"})

    workflow._run_workflow_background("job", "g", None, 3, parallel)

    status = workflow.get_workflow_status("job")
    assert status["status"] == "completed", status["error"]
    (report,) = status["result"]["reports"]
    assert report["algorithm"] == algorithm
    assert report["algorithm_note"] == (": ".join(note) if note else "")
    assert report["analyses_left_out"] == []


def test_the_mcp_result_lists_what_the_limit_left_out(monkeypatch):
    pytest.importorskip("mcp")
    from graph_analytics_ai.mcp.tools import workflow

    state = _state("Run WCC and PageRank")
    _overviews(state, {"max_executions": 1}, asynchronous=False)
    runner = create_autospec(AgenticWorkflowRunner, instance=True)
    runner.run.return_value = state
    monkeypatch.setattr(
        "graph_analytics_ai.ai.agents.AgenticWorkflowRunner", lambda **_: runner
    )
    monkeypatch.setitem(workflow._JOBS, "job", {"status": "running"})

    workflow._run_workflow_background("job", "g", None, 1, False)

    (report,) = workflow.get_workflow_status("job")["result"]["reports"]
    assert [a["algorithm"] for a in report["analyses_left_out"]] == ["pagerank"]


def test_a_name_with_line_breaks_stays_one_paragraph(tmp_path):
    state = _finished("Run Louvain")
    selected = state.reports[0].metadata["selected_analysis"]
    selected["algorithm_substituted_from"] = ["k\n\n# core"]
    selected["algorithm_unrunnable_names"] = ["k\n\n# core"]
    runner = AgenticWorkflowRunner.__new__(AgenticWorkflowRunner)

    runner.export_reports(state, str(tmp_path))

    assert (
        "**Planned algorithm:** k # core. The Graph Analytics Engine has no "
        "algorithm named k # core. wcc ran instead."
    ) in next(tmp_path.glob("*.md")).read_text().splitlines()


def test_a_name_from_the_request_cannot_add_markup_to_the_page():
    """A planned name can be free text that an LLM wrote."""
    report = _finished("Run Louvain").reports[0]
    name = "<img src=x onerror=alert(1)>"
    report.metadata["selected_analysis"]["algorithm_substituted_from"] = [name]

    text = _as_html(report)

    assert name not in text
    assert html.escape(name) in text
