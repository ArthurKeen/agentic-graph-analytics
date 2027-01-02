"""A run's reports reach the workspace (FR-31, FR-40, FR-41)."""

from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from graph_analytics_ai.ai.execution.models import (
    AnalysisJob,
    ExecutionResult,
    ExecutionStatus,
)
from graph_analytics_ai.ai.reporting.generator import ReportGenerator
from graph_analytics_ai.ai.reporting.models import (
    AnalysisReport,
    Insight,
    InsightType,
    Recommendation,
    RecommendationType,
    ReportSection,
)
from graph_analytics_ai.product.agentic_run_supervisor import (
    AgenticRunSupervisor,
    LLMProviderFactory,
)
from graph_analytics_ai.product.models import (
    AnalysisExecution,
    WorkflowRunStatus,
    WorkflowStepStatus,
)

from test_agentic_run_supervisor import _FakeRunner, _seed_workspace_and_run

FINISHED = datetime(2026, 12, 30, 9, 30, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def engines_on_the_profiles_cluster(monkeypatch):
    """Runs on a connection to another cluster than the engines' are refused."""
    monkeypatch.setenv("ARANGO_ENDPOINT", "http://arango")


def _report(job_id="gae-job-1", title="Analysis Report: Influence"):
    return AnalysisReport(
        title=title,
        summary="Five companies hold most of the influence.",
        generated_at=datetime(2026, 12, 30, tzinfo=timezone.utc),
        algorithm="pagerank",
        dataset_info={"job_id": job_id, "completed_at": FINISHED.isoformat()},
        insights=[
            Insight(
                title="Five companies hold 61% of the influence",
                description="PageRank is concentrated in five nodes.",
                insight_type=InsightType.KEY_FINDING,
                confidence=0.92,
                business_impact="Watch these five first.",
            )
        ],
        recommendations=[
            Recommendation(
                title="Review the top five",
                description="Check their filings.",
                recommendation_type=RecommendationType.ACTION,
                priority="high",
            )
        ],
        sections=[
            ReportSection(title="0. Discovery Summary", content="Why this ran."),
            ReportSection(title="1. Overview", content="412 companies."),
            ReportSection(title="3. Key Insights", content="duplicate"),
            ReportSection(title="4. Recommendations", content="duplicate"),
        ],
        metadata={
            "template_name": "Influence",
            "risk_level": "HIGH",
            "charts": {"top_influencers": "<div>chart</div>", "distribution": ""},
        },
    )


def _state(*reports):
    job = SimpleNamespace(
        job_id="gae-job-1",
        template_name="Influence",
        algorithm="pagerank",
        result_collection="pagerank_results",
        result_count=412,
        execution_time_seconds=3.2,
        submitted_at=datetime.now(timezone.utc),
        started_at=None,
        completed_at=FINISHED,
        error_message=None,
        metadata={},
    )
    result = SimpleNamespace(
        job=job, success=True, results=[], error=None, warnings=[], metrics={}
    )
    return SimpleNamespace(
        execution_results=[result], templates=[], reports=list(reports)
    )


class _RunnerWithState(_FakeRunner):
    def __init__(self, state):
        super().__init__(events=[])
        self._state = state

    def run(self, **kwargs):
        super().run(**kwargs)
        return self._state


def _run_to_completion(service, run, state):
    supervisor = AgenticRunSupervisor(
        service=service,
        runner_factory=lambda **_: _RunnerWithState(state),
        llm_provider_factory=LLMProviderFactory(loader=lambda: object()),
    )
    supervisor.submit(run.run_id).future.result(timeout=10)


def test_a_finished_run_leaves_its_reports_in_the_workspace():
    """The end-to-end path: before this, the reports were dropped here."""

    service, repository, run = _seed_workspace_and_run()

    _run_to_completion(service, run, _state(_report()))

    stored = repository.get_workflow_run(run.run_id)
    assert stored.status is WorkflowRunStatus.COMPLETED
    assert len(stored.report_ids) == 1

    bundle = service.get_report_bundle(stored.report_ids[0])
    assert bundle.manifest["run_id"] == run.run_id
    assert bundle.manifest["result_collections"] == ["pagerank_results"]
    assert bundle.manifest["analysis_execution_ids"] == stored.analysis_execution_ids
    catalog = next(s for s in stored.steps if s.step_id == "catalog_persistence")
    assert catalog.outputs["reports_saved"] == 1


def test_findings_are_structured_and_come_before_the_detail():
    service, repository, run = _seed_workspace_and_run()

    (manifest,) = service.record_workflow_reports(run.run_id, _state(_report()))
    bundle = service.get_report_bundle(manifest.report_id)
    sections = sorted(bundle.sections, key=lambda item: item["order"])

    assert [(s["type"], s["title"]) for s in sections] == [
        ("summary", "Discovery Summary"),
        ("insight", "Five companies hold 61% of the influence"),
        ("recommendation", "Review the top five"),
        ("text", "Overview"),
    ]
    insight = sections[1]["content"]
    assert insight["confidence"] == 0.92
    assert insight["insight_type"] == "key_finding"
    # Exports render `text` alone, so nothing may live only in the other keys.
    assert "Watch these five first." in insight["text"]
    assert [chart["title"] for chart in bundle.charts] == ["Top entities"]


def test_saving_twice_does_not_duplicate_a_report():
    service, repository, run = _seed_workspace_and_run()
    state = _state(_report())

    assert len(service.record_workflow_reports(run.run_id, state)) == 1
    assert service.record_workflow_reports(run.run_id, state) == []


def _finished_analysis(algorithm, template_name, minute, job_id="1"):
    """An analysis as the executor returns it; engines number jobs from 1."""

    # The executor stamps local time without a zone.
    finished = datetime(2026, 12, 31, 10, minute)
    return ExecutionResult(
        job=AnalysisJob(
            job_id=job_id,
            template_name=template_name,
            algorithm=algorithm,
            status=ExecutionStatus.COMPLETED,
            submitted_at=finished,
            completed_at=finished,
            result_collection=f"{template_name[:6]}_{algorithm}_{minute}",
            result_count=1,
        ),
        success=True,
        results=[{"_key": "a", "result": 0.5}],
    )


def _real_state(*results):
    """Reports written by the real generator, as a run leaves them."""

    generator = ReportGenerator(use_llm_interpretation=False, enable_charts=False)
    return SimpleNamespace(
        execution_results=list(results),
        templates=[],
        reports=[generator.generate_report(result) for result in results],
    )


def _linked_collections(service, run_id):
    """Each saved report's title, and the results of the analysis it links to."""

    run = service.repository.get_workflow_run(run_id)
    linked = []
    for report_id in run.report_ids:
        manifest = service.get_report_bundle(report_id).manifest
        (execution_id,) = manifest["analysis_execution_ids"]
        execution = service.get_analysis_execution(execution_id)
        assert manifest["result_collections"] == [execution.results_location]
        linked.append((manifest["title"], execution.results_location))
    return linked


def test_analyses_with_the_same_job_number_each_keep_their_report():
    """Each engine numbers its own jobs, so two can both be job "1"."""

    service, repository, run = _seed_workspace_and_run()

    _run_to_completion(
        service,
        run,
        _real_state(
            _finished_analysis("pagerank", "UC-001: Influence", 1),
            _finished_analysis("betweenness", "UC-002: Bridges", 2),
            # Finished at the same moment: one algorithm asked for twice, and
            # one question with two algorithms.
            _finished_analysis("betweenness", "UC-003: Brokers", 2),
            _finished_analysis("label_propagation", "UC-003: Brokers", 2),
        ),
    )

    assert _linked_collections(service, run.run_id) == [
        ("Analysis Report: UC-001: Influence", "UC-001_pagerank_1"),
        ("Analysis Report: UC-002: Bridges", "UC-002_betweenness_2"),
        ("Analysis Report: UC-003: Brokers", "UC-003_betweenness_2"),
        ("Analysis Report: UC-003: Brokers", "UC-003_label_propagation_2"),
    ]
    stored = repository.get_workflow_run(run.run_id)
    catalog = next(s for s in stored.steps if s.step_id == "catalog_persistence")
    assert catalog.outputs["reports_saved"] == 4


def test_a_run_started_again_keeps_the_new_attempts_report():
    """A new engine counts from 1 again, under the same analysis names."""

    service, repository, run = _seed_workspace_and_run()
    first = _real_state(_finished_analysis("pagerank", "UC-001: Influence", 1))
    second = _real_state(_finished_analysis("pagerank", "UC-001: Influence", 9))

    _run_to_completion(service, run, first)
    service.start_workflow_run(run.run_id)
    _run_to_completion(service, run, second)

    assert _linked_collections(service, run.run_id) == [
        ("Analysis Report: UC-001: Influence", "UC-001_pagerank_1"),
        ("Analysis Report: UC-001: Influence", "UC-001_pagerank_9"),
    ]


def test_another_runs_records_are_left_alone():
    """Two runs of a workspace can match on everything but the run."""

    service, repository, run = _seed_workspace_and_run()
    other = replace(run, run_id="run-other", report_ids=[], analysis_execution_ids=[])
    repository.create_workflow_run(other)
    state = _real_state(_finished_analysis("pagerank", "UC-001: Influence", 1))

    (execution,) = service.record_workflow_analysis_executions(run.run_id, state)
    (first,) = service.record_workflow_reports(run.run_id, state)
    (second,) = service.record_workflow_reports(other.run_id, state)

    assert first.analysis_execution_ids == [execution.analysis_execution_id]
    # Its own analysis was never recorded, and the first run's is not its own.
    assert second.analysis_execution_ids == []


def test_saving_again_after_the_records_were_stored_does_not_duplicate():
    """Rows come back from the database through to_dict and from_dict."""

    service, repository, run = _seed_workspace_and_run()
    state = _real_state(
        _finished_analysis("pagerank", "UC-001: Influence", 1),
        _finished_analysis("betweenness", "UC-002: Bridges", 2),
    )
    service.record_workflow_analysis_executions(run.run_id, state)
    stored = [
        AnalysisExecution.from_dict(execution.to_dict())
        for execution in repository.list_analysis_executions(run.workspace_id)
    ]
    repository.list_analysis_executions = lambda workspace_id: stored

    saved = service.record_workflow_reports(run.run_id, state)

    assert [len(manifest.analysis_execution_ids) for manifest in saved] == [1, 1]
    assert service.record_workflow_reports(run.run_id, state) == []
    assert service.record_workflow_analysis_executions(run.run_id, state) == []


def test_reports_without_a_job_number_are_all_saved():
    """Nothing identifies them, so none may be taken for another."""

    service, repository, run = _seed_workspace_and_run()
    state = _state(_report(job_id=None), _report(job_id=None))

    saved = service.record_workflow_reports(run.run_id, state)

    assert len(saved) == 2
    assert [manifest.analysis_execution_ids for manifest in saved] == [[], []]


def test_a_failed_save_is_a_warning_and_leaves_no_partial_report():
    service, repository, run = _seed_workspace_and_run()

    def _boom(section):
        raise RuntimeError("disk full")

    repository.create_report_section = _boom
    _run_to_completion(service, run, _state(_report()))

    stored = repository.get_workflow_run(run.run_id)
    assert stored.status is WorkflowRunStatus.COMPLETED
    assert any("disk full" in warning for warning in stored.warnings)
    assert repository.list_report_manifests(run.workspace_id) == []


@pytest.mark.parametrize("export_format", ["html", "markdown"])
def test_a_saved_report_with_charts_can_be_exported(export_format):
    """HTML export raised on every chart: it escaped the data source dict."""

    service, repository, run = _seed_workspace_and_run()
    (manifest,) = service.record_workflow_reports(run.run_id, _state(_report()))

    result = service.export_report(manifest.report_id, format=export_format)

    assert "Top entities" in str(result.content)


@pytest.mark.parametrize(
    "export_format, expected",
    [
        (
            "html",
            "<strong>Algorithm:</strong> pagerank<br/>"
            "<strong>Why this algorithm:</strong> {note}",
        ),
        ("markdown", "**Algorithm:** pagerank\n**Why this algorithm:** {note}"),
    ],
)
def test_a_downloaded_report_says_why_its_algorithm_ran(export_format, expected):
    """FR-18a: the download takes the note from the Overview saved with it."""

    service, repository, run = _seed_workspace_and_run()
    note = "The request did not make clear which algorithm to use."
    result = _finished_analysis("pagerank", "Assess the graph", minute=5)
    state = _real_state(result)
    state.reports = [
        ReportGenerator(
            use_llm_interpretation=False, enable_charts=False
        ).generate_report(result, {"use_case": {"algorithm_note": note}})
    ]

    (manifest,) = service.record_workflow_reports(run.run_id, state)
    content = service.export_report(manifest.report_id, format=export_format).content

    assert expected.format(note=note) in content
    if export_format == "html":
        # No section of a generated report shows its Markdown marks.
        assert "**" not in content
        assert "|--" not in content
        assert "<th>Rank</th><th>Node</th><th>Score</th>" in content


def test_starting_a_finished_run_again_clears_the_last_attempt():
    service, repository, run = _seed_workspace_and_run()
    stored = repository.get_workflow_run(run.run_id)
    stored.status = WorkflowRunStatus.FAILED
    stored.started_at = stored.completed_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    stored.errors = ["engine ran out of memory"]
    stored.steps[0].status = WorkflowStepStatus.FAILED
    stored.steps[0].errors = ["engine ran out of memory"]
    repository.update_workflow_run(stored)

    restarted = service.start_workflow_run(run.run_id)

    assert restarted.status is WorkflowRunStatus.RUNNING
    assert restarted.completed_at is None
    assert restarted.started_at > datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert restarted.errors == []
    assert {step.status for step in restarted.steps} == {WorkflowStepStatus.PENDING}


def test_a_run_whose_analyses_all_failed_is_a_failed_run():
    """It used to be marked completed, with no errors or warnings."""

    service, repository, run = _seed_workspace_and_run()
    state = _state()
    state.execution_results[0].success = False
    state.execution_results[0].error = "not supported"

    _run_to_completion(service, run, state)

    stored = repository.get_workflow_run(run.run_id)
    assert stored.status is WorkflowRunStatus.FAILED
    assert stored.errors == ["No analysis succeeded: not supported"]
