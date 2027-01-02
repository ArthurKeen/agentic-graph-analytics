"""What a job says about its run: how long it took and how much it stored."""

import time
from datetime import datetime
from unittest.mock import create_autospec

from arango.aql import AQL
from arango.collection import StandardCollection
from arango.database import StandardDatabase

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

TEMPLATE = AnalysisTemplate(
    name="t",
    description="",
    algorithm=AlgorithmParameters(algorithm=AlgorithmType.PAGERANK),
    config=TemplateConfig(
        graph_name="g",
        vertex_collections=["v"],
        edge_collections=["e"],
        result_collection="t_results",
    ),
)


def _run(seconds=0.0):
    def run_analysis(config, cancel_requested=None):
        time.sleep(seconds)
        return AnalysisResult(
            config=config,
            start_time=datetime.now(),
            job_id="1",
            status=AnalysisStatus.COMPLETED,
        )

    orchestrator = create_autospec(GAEOrchestrator, instance=True)
    orchestrator.run_analysis.side_effect = run_analysis
    db = create_autospec(StandardDatabase, instance=True)
    db.has_collection.return_value = True
    db.collection.return_value = create_autospec(StandardCollection, instance=True)
    db.collection.return_value.count.return_value = 5000
    db.aql = create_autospec(AQL, instance=True)
    db.aql.execute.side_effect = lambda *_, **__: iter([])
    return AnalysisExecutor(
        orchestrator=orchestrator, db_connection=db
    ).execute_template(TEMPLATE)


def test_the_time_covers_the_analysis():
    """The clock started when the analysis was over, so reports said 0.00s."""
    assert _run(seconds=0.05).job.execution_time_seconds >= 0.05


def test_the_stored_results_are_counted_when_the_engine_does_not_say():
    """Or 1,000 fetched rows would pass for all there are."""
    assert _run().job.result_count == 5000
