"""Analyses that run side by side never take each other's outcome (NFR-19).

Each engine numbers its own jobs, so two analyses on two engines can both be
job "1". The executor used to look results up by that number, and a successful
analysis could be reported with the error of the one beside it.

The second analysis is run at the exact moment the first is exposed, so these
tests do not depend on how threads happen to be scheduled.
"""

from datetime import datetime
from unittest.mock import MagicMock, create_autospec

import pytest

from graph_analytics_ai.ai.execution.executor import AnalysisExecutor
from graph_analytics_ai.ai.templates.models import (
    AlgorithmParameters,
    AlgorithmType,
    AnalysisTemplate,
    TemplateConfig,
)
from graph_analytics_ai.gae_orchestrator import (
    AnalysisResult,
    AnalysisStatus,
    GAEOrchestrator,
)


def _template(name):
    return AnalysisTemplate(
        name=name,
        description="",
        algorithm=AlgorithmParameters(algorithm=AlgorithmType.PAGERANK),
        config=TemplateConfig(
            graph_name="g",
            vertex_collections=["v"],
            edge_collections=["e"],
            result_collection=f"{name}_results",
        ),
    )


def _executor(outcomes, db=None):
    """An executor whose engines all call their job "1".

    ``outcomes`` maps a template name to what differs in its AnalysisResult.
    """

    def run_analysis(config, cancel_requested=None):
        return AnalysisResult(
            config=config,
            start_time=datetime(2026, 12, 31),
            job_id="1",
            **outcomes[config.name],
        )

    orchestrator = create_autospec(GAEOrchestrator, instance=True)
    orchestrator.run_analysis.side_effect = run_analysis
    if db is None:
        db = MagicMock()
        db.has_collection.return_value = False
    return AnalysisExecutor(orchestrator=orchestrator, db_connection=db)


class _Once:
    """Runs the second analysis the first time it is called."""

    def __init__(self):
        self.executor = None
        self.result = None
        self._called = False

    def __call__(self):
        if not self._called:
            self._called = True
            self.result = self.executor.execute_template(_template("second"))


class _HistoryThatInterrupts(list):
    """The job history is written after a job returns and before it is judged."""

    def __init__(self, interrupt):
        super().__init__()
        self._interrupt = interrupt

    def append(self, job):
        super().append(job)
        self._interrupt()


SUCCEEDED = {"status": AnalysisStatus.COMPLETED, "duration_seconds": 7.0}
FAILED = {"status": AnalysisStatus.FAILED, "error_message": "engine ran out of memory"}


@pytest.mark.parametrize(
    "first, second", [(SUCCEEDED, FAILED), (FAILED, SUCCEEDED)], ids=["ok", "failed"]
)
def test_an_analysis_keeps_its_own_outcome(first, second):
    interrupt = _Once()
    executor = _executor({"first": first, "second": second})
    executor.job_history = _HistoryThatInterrupts(interrupt)
    interrupt.executor = executor

    result = executor.execute_template(_template("first"))

    for actual, expected in ((result, first), (interrupt.result, second)):
        assert actual.job.job_id == "1"
        assert actual.success is (expected is SUCCEEDED)
        assert actual.error == expected.get("error_message")


def test_an_analysis_keeps_its_own_projection():
    """It is copied after the results are read, which can take seconds."""

    interrupt = _Once()
    db = MagicMock()

    def has_collection(_name):
        interrupt()
        return False

    db.has_collection.side_effect = has_collection
    executor = _executor(
        {
            "first": {**SUCCEEDED, "projection": {"logical_types": ["Person"]}},
            "second": {**SUCCEEDED, "projection": {"logical_types": ["Company"]}},
        },
        db,
    )
    interrupt.executor = executor

    result = executor.execute_template(_template("first"))

    assert result.job.metadata["projection"] == {"logical_types": ["Person"]}
    assert interrupt.result.job.metadata["projection"] == {"logical_types": ["Company"]}


def test_a_job_without_a_number_is_given_one():
    executor = _executor({"first": SUCCEEDED, "second": SUCCEEDED})
    run = executor.orchestrator.run_analysis.side_effect

    def without_job_id(config, cancel_requested=None):
        result = run(config)
        result.job_id = None
        return result

    executor.orchestrator.run_analysis.side_effect = without_job_id

    ids = [
        executor.execute_template(_template(name)).job.job_id
        for name in ("first", "second")
    ]

    assert all(ids) and ids[0] != ids[1]


def test_a_failure_without_a_reason_is_still_a_failure():
    executor = _executor({"first": {"status": AnalysisStatus.FAILED}})

    result = executor.execute_template(_template("first"))

    assert not result.success
    assert result.error == "Analysis failed"
