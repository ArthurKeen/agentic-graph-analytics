"""The check on stored WCC and SCC results rejects wrong ones, and only those."""

from datetime import datetime
from unittest.mock import Mock, create_autospec

import pytest
from arango.aql import AQL
from arango.collection import StandardCollection
from arango.exceptions import AQLQueryExecuteError
from arango.request import Request
from arango.response import Response

from graph_analytics_ai.constants import RESULT_CHECK_TIMEOUT_SECONDS
from graph_analytics_ai.gae_orchestrator import (
    AnalysisConfig,
    AnalysisResult,
    AnalysisStatus,
    GAEOrchestrator,
    ResultValidationError,
)

ALONE = [{"id": f"Node/{i}", "component": f"Node/{i}"} for i in range(100)]
PAIR = [{"id": f"Node/{i}", "component": "Node/0"} for i in range(2)]


def _check(algorithm, sample, shared_elsewhere=(), query_error=None):
    """Validate stored results, given the sample and what the full search finds."""
    orchestrator = GAEOrchestrator(verbose=False)
    collection = create_autospec(StandardCollection, instance=True)
    collection.all.return_value = iter(sample)
    aql = create_autospec(AQL, instance=True)
    aql.execute.return_value = iter(shared_elsewhere)
    aql.execute.side_effect = query_error
    orchestrator.db = Mock(aql=aql)
    orchestrator.db.collection.return_value = collection
    config = AnalysisConfig(
        name="Test",
        algorithm=algorithm,
        vertex_collections=["Node"],
        edge_collections=["relations"],
        target_collection="results",
    )
    orchestrator._validate_results(
        AnalysisResult(
            config=config,
            status=AnalysisStatus.COMPLETED,
            start_time=datetime.now(),
            results_stored=True,
            documents_updated=3_099_773,
        )
    )
    return aql.execute


def test_scc_may_put_every_vertex_in_a_component_of_its_own():
    search = _check("scc", ALONE)
    search.assert_not_called()


def test_wcc_is_kept_when_vertices_outside_the_sample_share_a_component():
    search = _check("wcc", ALONE, shared_elsewhere=[1])
    assert search.call_args.kwargs == {
        "bind_vars": {"@results": "results", "field": "component"},
        "max_runtime": RESULT_CHECK_TIMEOUT_SECONDS,
    }


def test_wcc_is_rejected_when_no_two_vertices_share_a_component():
    with pytest.raises(ResultValidationError, match="'relations'"):
        _check("wcc", ALONE)


def test_all_results_are_not_searched_when_the_sample_is_enough():
    _check("wcc", ALONE[:98] + PAIR).assert_not_called()


def test_a_component_numbered_zero_counts():
    sample = [{"id": f"Node/{i}", "component": 0} for i in range(2)]
    _check("wcc", sample).assert_not_called()


def test_results_are_kept_when_they_cannot_be_searched():
    request = Request(method="post", endpoint="/_api/cursor")
    response = Response("post", "", {}, 410, "Gone", '{"errorNum": 1500}')
    _check("wcc", ALONE, query_error=AQLQueryExecuteError(response, request))


@pytest.mark.parametrize("algorithm", ["wcc", "scc"])
def test_a_missing_component_field_is_still_rejected(algorithm):
    with pytest.raises(ResultValidationError, match="expected field 'component'"):
        _check(algorithm, [{"id": "Node/1", "other": 1}])
