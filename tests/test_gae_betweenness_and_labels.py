"""Betweenness and Label Propagation, as the engine really accepts them.

Both failed on every platform run: betweenness was posted to a path the engine
does not have, and Label Propagation started from `_key`, which was never
loaded. The payloads asserted here were checked against engine 0.2.0.
"""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from graph_analytics_ai.ai.templates.generator import TemplateGenerator
from graph_analytics_ai.ai.templates.models import AlgorithmType
from graph_analytics_ai.gae_connection import (
    GAEConnectionBase,
    GAEManager,
    GenAIGAEConnection,
)
from graph_analytics_ai.gae_orchestrator import (
    AnalysisConfig,
    AnalysisResult,
    AnalysisStatus,
    GAEOrchestrator,
)


def _sent(cls, transport, call):
    """The (path, payload) `call` makes a connection of class `cls` send."""
    gae = cls.__new__(cls)
    with patch.object(cls, transport, return_value={"job_id": 7}) as send:
        call(gae)
    kwargs = send.call_args.kwargs
    path = send.call_args.args[0] if send.call_args.args else kwargs["endpoint"]
    return path, kwargs.get("payload") or kwargs.get("data")


CONNECTIONS = [(GenAIGAEConnection, "_make_request"), (GAEManager, "_engine_api_call")]


@pytest.mark.parametrize("cls,transport", CONNECTIONS)
def test_betweenness_uses_the_path_and_parameters_the_engine_has(cls, transport):
    path, payload = _sent(cls, transport, lambda g: g.run_betweenness("3", k=64))

    assert path == "v1/betweennesscentrality"
    assert payload == {
        "graph_id": "3",
        "k": 64,
        "undirected": False,
        "normalized": True,
        "parallelism": 1,
    }


@pytest.mark.parametrize("cls,transport", CONNECTIONS)
def test_betweenness_samples_unless_told_otherwise(cls, transport):
    """Exact betweenness on a large graph never finishes, so it is opt-in."""
    _, payload = _sent(cls, transport, lambda g: g.run_betweenness("3"))
    assert payload["k"] == 1000

    _, payload = _sent(cls, transport, lambda g: g.run_betweenness("3", k=0))
    assert payload["k"] == 0


@pytest.mark.parametrize(
    "nodes,k", [(500, 0), (10_000, 0), (10_001, 1000), (3_099_773, 1000)]
)
def test_only_small_graphs_get_exact_betweenness(nodes, k):
    gen = TemplateGenerator.__new__(TemplateGenerator)
    schema = SimpleNamespace(total_documents=nodes, total_edges=nodes * 5)

    params = gen._optimize_parameters(AlgorithmType.BETWEENNESS_CENTRALITY, {}, schema)

    assert params["k"] == k
    seconds = gen._estimate_runtime(AlgorithmType.BETWEENNESS_CENTRALITY, schema)
    assert 5.0 <= seconds < 3600


def _config(algorithm, **kwargs):
    return AnalysisConfig(
        name=algorithm,
        database="db",
        algorithm=algorithm,
        vertex_collections=["Node"],
        edge_collections=["relations"],
        **kwargs,
    )


def _load(orchestrator, config):
    result = AnalysisResult(
        config=config, status=AnalysisStatus.PENDING, start_time=datetime.now()
    )
    orchestrator._load_graph(result)
    return result


@pytest.fixture
def orchestrator():
    gae = MagicMock(spec=GAEConnectionBase)
    gae.supports_aql_load.return_value = True
    gae.load_graph.side_effect = [{"graph_id": n} for n in ("g1", "g2", "g3")]
    gae.load_graph_aql.return_value = {"graph_id": "g-aql"}
    gae.get_graph.return_value = {
        "graph": {"number_of_vertices": 11, "number_of_edges": 22}
    }
    orch = GAEOrchestrator(gae_connection=gae, verbose=False)
    orch.reuse_engine = True
    return orch


def test_label_propagation_loads_the_label_it_starts_from(orchestrator):
    config = _config("label_propagation")
    assert config.algorithm_params["start_label_attribute"] == "_id"

    _load(orchestrator, config)
    assert orchestrator.gae.load_graph.call_args.kwargs["vertex_attributes"] == ["_id"]


def test_a_chosen_label_is_loaded_with_the_other_attributes(orchestrator):
    config = _config(
        "label_propagation",
        algorithm_params={"start_label_attribute": "sector"},
        vertex_attributes=["name"],
    )
    _load(orchestrator, config)
    loaded = orchestrator.gae.load_graph.call_args.kwargs["vertex_attributes"]
    assert loaded == ["name", "sector"]
    assert config.vertex_attributes == ["name"]


def test_other_algorithms_load_only_the_topology(orchestrator):
    _load(orchestrator, _config("pagerank"))
    assert orchestrator.gae.load_graph.call_args.kwargs["vertex_attributes"] is None


def test_a_graph_without_the_label_is_not_used_for_label_propagation(orchestrator):
    assert _load(orchestrator, _config("pagerank")).graph_id == "g1"
    assert _load(orchestrator, _config("label_propagation")).graph_id == "g2"
    shared = _load(orchestrator, _config("wcc"))
    assert shared.graph_id == "g1"
    assert (shared.vertex_count, shared.edge_count) == (11, 22)


@pytest.mark.parametrize(
    "algorithm,attributes",
    [
        ("label_propagation", [{"name": "_id", "data_type": "String"}]),
        ("pagerank", None),
    ],
)
def test_a_typed_load_carries_the_label_too(orchestrator, algorithm, attributes):
    projection = {
        "kind": "node",
        "source_collection": "Node",
        "discriminator_field": "type",
        "discriminator_value": "Company",
    }
    _load(orchestrator, _config(algorithm, lpg_projections=[projection]))
    sent = orchestrator.gae.load_graph_aql.call_args.kwargs
    assert sent["vertex_attributes"] == attributes
