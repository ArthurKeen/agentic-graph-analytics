"""Database-backed tests for the MCP graph and catalog tools.

Mocked tests passed while most of these tools failed on every call, because the
mocks returned the shapes the tools expected and not the ones python-arango and
the catalog return. These call each tool through the MCP server, against a real
database.

They skip when ``ARANGO_TEST_URL`` is unset or the optional ``mcp`` extra is
missing; CI has both when it runs them (see ``.github/workflows/ci.yml``).
"""

import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import create_autospec, patch

import pytest
from arango import ArangoClient

from graph_analytics_ai.ai.llm.base import LLMProvider
from graph_analytics_ai.catalog import AnalysisCatalog, ExecutionStatus
from graph_analytics_ai.catalog.models import (
    AnalysisExecution,
    AnalysisTemplate,
    ExtractedRequirements,
    GeneratedUseCase,
    GraphConfig,
    PerformanceMetrics,
)
from graph_analytics_ai.catalog.storage import ArangoDBStorage

pytest.importorskip("mcp", reason="optional 'mcp' extra is not installed")
pytestmark = pytest.mark.skipif(
    not os.getenv("ARANGO_TEST_URL"), reason="ArangoDB test instance not configured"
)

NOW = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def db():
    """A database of our own, so counts are exact."""
    client = ArangoClient(hosts=os.getenv("ARANGO_TEST_URL", "http://localhost:8529"))
    login = {
        "username": os.getenv("ARANGO_TEST_USERNAME", "root"),
        "password": os.getenv("ARANGO_TEST_PASSWORD", "test"),
    }
    system = client.db("_system", **login)
    name = f"mcp_test_{uuid.uuid4().hex[:8]}"
    system.create_database(name)
    try:
        database = client.db(name, **login)
        _create_shop(database)
        yield database
    finally:
        system.delete_database(name)
        client.close()


def _create_shop(database):
    graph = database.create_graph("shop")
    for collection in ("people", "products", "unused"):
        graph.create_vertex_collection(collection)
    graph.create_edge_definition("bought", ["people"], ["products"])
    graph.create_edge_definition("knows", ["people"], ["people"])
    database.collection("people").insert({"_key": "ann", "name": "Ann"})
    database.collection("products").insert({"_key": "tea", "price": 3})
    database.collection("bought").insert({"_from": "people/ann", "_to": "products/tea"})
    database.create_collection("not_in_graph").insert({"x": 1})


@pytest.fixture(scope="module")
def epoch(db):
    """An epoch with three runs, one of them failed."""
    storage = ArangoDBStorage(db)
    epoch = AnalysisCatalog(storage).create_epoch(name="january", tags=["monthly"])
    eid = epoch.epoch_id
    graph = GraphConfig(
        graph_name="shop",
        graph_type="named",
        vertex_collections=["people"],
        edge_collections=["knows"],
        vertex_count=1,
        edge_count=0,
    )
    storage.insert_requirements(
        ExtractedRequirements("req", NOW, [], "retail", "Find buyers", [], [], [], eid)
    )
    storage.insert_use_case(
        GeneratedUseCase(
            "uc", "req", NOW, "Buyers", "", "pagerank", "", "high", [], [], eid
        )
    )
    storage.insert_template(
        AnalysisTemplate("tp", "uc", "req", NOW, "Rank", "pagerank", {}, graph, eid)
    )
    runs = [
        ("newest", "pagerank", ExecutionStatus.COMPLETED, None, "tp"),
        ("middle", "wcc", ExecutionStatus.COMPLETED, None, "missing"),
        ("oldest", "pagerank", ExecutionStatus.FAILED, "out of memory", "tp"),
    ]
    for age, (key, algorithm, status, error, template) in enumerate(runs):
        storage.insert_execution(
            AnalysisExecution(
                execution_id=key,
                timestamp=NOW - timedelta(days=age),
                algorithm=algorithm,
                algorithm_version="1",
                parameters={},
                template_id=template,
                template_name="Rank",
                graph_config=graph,
                results_location="ranks",
                result_count=5,
                performance_metrics=PerformanceMetrics(execution_time_seconds=1.5),
                status=status,
                error_message=error,
                requirements_id="req",
                use_case_id="uc",
                epoch_id=eid,
            )
        )
    return eid


@pytest.fixture
def call(db):
    """Call a tool by name through the server, as an MCP host does."""
    from graph_analytics_ai.mcp.server import mcp

    def _call(tool, **arguments):
        with patch(
            "graph_analytics_ai.mcp.tools.graph.get_db_connection", return_value=db
        ), patch("graph_analytics_ai.db_connection.get_db_connection", return_value=db):
            result = asyncio.run(mcp.call_tool(tool, arguments))
        # Newer mcp 1.x releases also return the structured value.
        content = result[0] if isinstance(result, tuple) else result
        return [json.loads(block.text) for block in content]

    return _call


def test_describe_graph(call):
    (graph,) = call("describe_graph", graph_name="shop")
    assert graph["name"] == "shop"
    assert graph["vertex_collections"] == ["people", "products", "unused"]
    assert sorted(graph["edge_definitions"], key=lambda e: e["collection"]) == [
        {"collection": "bought", "from": ["people"], "to": ["products"]},
        {"collection": "knows", "from": ["people"], "to": ["people"]},
    ]


@pytest.mark.parametrize("tool", ["describe_graph", "analyze_schema"])
def test_an_unknown_graph_is_an_error(call, tool):
    with pytest.raises(Exception, match="No graph named 'nope'"):
        call(tool, graph_name="nope")


def _analyze(call, provider, **arguments):
    with patch("graph_analytics_ai.ai.llm.create_llm_provider", return_value=provider):
        return call("analyze_schema", **arguments)[0]


def test_analyze_schema_covers_only_the_named_graph(call):
    provider = create_autospec(LLMProvider, instance=True)
    provider.generate_structured.return_value = {
        "description": "A shop",
        "domain": "retail",
        "suggested_analyses": [{"type": "pagerank"}],
    }
    result = _analyze(call, provider, graph_name="shop")
    collections = {c["name"]: c for c in result["collections"]}
    assert set(collections) == {"people", "products", "unused", "bought", "knows"}
    assert collections["bought"]["type"] == "edge"
    assert collections["people"]["document_count"] == 1
    assert "name" in collections["people"]["attributes"]
    assert {
        "edge_collection": "bought",
        "from_collection": "people",
        "to_collection": "products",
    } in result["relationships"]
    assert result["analysis"] == "A shop"
    assert result["domain"] == "retail"

    everything = _analyze(call, provider)
    assert "not_in_graph" in {c["name"] for c in everything["collections"]}


def test_analyze_schema_says_when_the_llm_failed(call):
    provider = create_autospec(LLMProvider, instance=True)
    provider.generate_structured.side_effect = RuntimeError("quota exceeded")
    result = _analyze(call, provider, graph_name="shop")
    assert "LLM analysis failed: quota exceeded" in result["analysis"]


def test_epochs(call, epoch):
    (listed,) = call("list_epochs")
    assert (listed["id"], listed["name"]) == (epoch, "january")
    assert listed["status"] == "active"

    (found,) = call("get_epoch", epoch_id=epoch)
    assert found["tags"] == ["monthly"]
    assert found["status"] == "active"
    with pytest.raises(Exception, match="not found: nope"):
        call("get_epoch", epoch_id="nope")


def test_query_executions(call, epoch):
    (first,) = call("query_executions", page_size=1)
    assert first["total"] == 3  # every match, not the page
    assert first["items"] == [
        {
            "id": "newest",
            "algorithm": "pagerank",
            "status": "completed",
            "epoch_id": epoch,
            "started_at": NOW.isoformat(),
            "duration_ms": 1500,
            "result_count": 5,
            "error": None,
        }
    ]


@pytest.mark.parametrize(
    "filters, expected",
    [
        ({"status": "completed"}, ["newest", "middle"]),
        ({"status": "FAILED"}, ["oldest"]),
        ({"algorithm": "wcc"}, ["middle"]),
        ({"algorithm": "wcc", "status": "failed"}, []),
        ({"epoch_id": "nope"}, []),
    ],
)
def test_query_executions_filters(call, epoch, filters, expected):
    (result,) = call("query_executions", **filters)
    assert [item["id"] for item in result["items"]] == expected
    assert result["total"] == len(expected)


def test_query_executions_rejects_an_unknown_status(call):
    with pytest.raises(Exception, match="Unknown status 'done'"):
        call("query_executions", status="done")


def test_get_lineage(call, epoch):
    (lineage,) = call("get_lineage", execution_id="newest")
    assert lineage["execution"]["execution_id"] == "newest"
    assert lineage["template"]["name"] == "Rank"
    assert lineage["use_case"]["title"] == "Buyers"
    assert lineage["requirements"]["summary"] == "Find buyers"
    assert lineage["epoch"]["name"] == "january"

    (partial,) = call("get_lineage", execution_id="middle")
    assert partial["template"] is None
    with pytest.raises(Exception, match="not found: nope"):
        call("get_lineage", execution_id="nope")


def test_get_catalog_stats(call, epoch):
    assert call("get_catalog_stats") == [
        {
            "total_executions": 3,
            "total_epochs": 1,
            "execution_count_by_algorithm": {"pagerank": 2, "wcc": 1},
            "execution_count_by_status": {"completed": 2, "failed": 1},
        }
    ]
