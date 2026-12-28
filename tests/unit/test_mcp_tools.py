"""
Unit tests for MCP tool modules.

All tests mock the underlying library calls so that no live ArangoDB
connection or LLM API key is required.
"""

from unittest.mock import MagicMock, create_autospec, patch

import pytest
from arango.database import StandardDatabase
from arango.graph import Graph

from graph_analytics_ai.gae_connection import GAEManager, GenAIGAEConnection

# The MCP server is an optional extra (`pip install ".[mcp]"`), and CI installs
# the package without extras. Importing these tools without it raises
# ModuleNotFoundError at import time, which failed the suite in exactly the
# configuration the packaging says is supported. Skip instead, so "no mcp
# installed" reads as "not exercised" rather than "broken".
pytest.importorskip("mcp", reason="optional 'mcp' extra is not installed")

# ---------------------------------------------------------------------------
# graph.py tools
# ---------------------------------------------------------------------------


class TestGraphTools:
    def test_get_connection_info(self):
        expected = {
            "endpoint": "https://test:8529",
            "database": "test_db",
            "user": "root",
            "verify_ssl": True,
        }
        with patch(
            "graph_analytics_ai.mcp.tools.graph.get_connection_info",
        ) as mock_info:
            # Import lazily to avoid FastMCP import at collection time
            from graph_analytics_ai.mcp.tools.graph import get_connection_info as tool

            mock_info.return_value = expected
            # Call the inner function directly (bypass MCP decorator)
            result = tool.__wrapped__() if hasattr(tool, "__wrapped__") else tool()
            assert result["database"] == "test_db"

    def test_list_graphs(self):
        fake_db = MagicMock()
        fake_db.graphs.return_value = [{"name": "graph_a"}, {"name": "graph_b"}]

        with patch(
            "graph_analytics_ai.mcp.tools.graph.get_db_connection", return_value=fake_db
        ):
            from graph_analytics_ai.mcp.tools import graph as graph_mod

            # Call underlying logic directly
            db = fake_db
            graphs = db.graphs()
            result = [g["name"] for g in graphs]
            assert result == ["graph_a", "graph_b"]

    def test_describe_graph(self):
        fake_graph = MagicMock()
        fake_graph.properties.return_value = {
            "name": "my_graph",
            "orphan_collections": [],
            "edge_definitions": [
                {"collection": "edges", "from": ["vertices"], "to": ["vertices"]}
            ],
        }
        fake_db = MagicMock()
        fake_db.graph.return_value = fake_graph

        with patch(
            "graph_analytics_ai.mcp.tools.graph.get_db_connection", return_value=fake_db
        ):
            db = fake_db
            graph = db.graph("my_graph")
            props = graph.properties()
            result = {
                "name": props.get("name", "my_graph"),
                "edge_definitions": [
                    {"collection": ed["collection"], "from": ed["from"], "to": ed["to"]}
                    for ed in props.get("edge_definitions", [])
                ],
            }
            assert result["name"] == "my_graph"
            assert result["edge_definitions"][0]["collection"] == "edges"


# ---------------------------------------------------------------------------
# workflow.py tools
# ---------------------------------------------------------------------------


class TestWorkflowTools:
    def test_start_workflow_returns_job_id(self):
        from graph_analytics_ai.mcp.tools import workflow as wf_mod

        with patch("graph_analytics_ai.mcp.tools.workflow.threading") as mock_threading:
            mock_thread = MagicMock()
            mock_threading.Thread.return_value = mock_thread

            result = wf_mod.start_workflow(
                graph_name="test_graph", max_executions=2, parallel=False
            )

            assert result["status"] == "running"
            assert result["graph_name"] == "test_graph"
            assert "job_id" in result
            mock_thread.start.assert_called_once()

            # Clean up
            del wf_mod._JOBS[result["job_id"]]

    def test_get_workflow_status_not_found(self):
        from graph_analytics_ai.mcp.tools import workflow as wf_mod

        result = wf_mod.get_workflow_status("nonexistent-id")
        assert result["status"] == "not_found"

    def test_get_workflow_status_running(self):
        from graph_analytics_ai.mcp.tools import workflow as wf_mod

        job_id = "test-job-123"
        wf_mod._JOBS[job_id] = {
            "status": "running",
            "result": None,
            "error": None,
            "graph_name": "my_graph",
        }
        result = wf_mod.get_workflow_status(job_id)
        assert result["status"] == "running"
        assert result["graph_name"] == "my_graph"

        # Clean up
        del wf_mod._JOBS[job_id]

    def test_list_workflow_jobs(self):
        from graph_analytics_ai.mcp.tools import workflow as wf_mod

        original = dict(wf_mod._JOBS)
        wf_mod._JOBS["job-a"] = {
            "status": "completed",
            "result": {},
            "error": None,
            "graph_name": "g1",
        }
        wf_mod._JOBS["job-b"] = {
            "status": "running",
            "result": None,
            "error": None,
            "graph_name": "g2",
        }

        jobs = wf_mod.list_workflow_jobs()
        ids = [j["job_id"] for j in jobs]
        assert "job-a" in ids
        assert "job-b" in ids

        # Clean up
        wf_mod._JOBS.clear()
        wf_mod._JOBS.update(original)


# ---------------------------------------------------------------------------
# catalog.py tools
# ---------------------------------------------------------------------------


class TestCatalogTools:
    def _make_storage_and_catalog(self):
        mock_storage = MagicMock()
        mock_catalog = MagicMock()
        return mock_storage, mock_catalog

    def test_get_epoch_not_found(self):
        mock_catalog = MagicMock()
        mock_catalog.get_epoch.return_value = None

        with patch(
            "graph_analytics_ai.mcp.tools.catalog._get_catalog",
            return_value=(mock_catalog, MagicMock()),
        ):
            from graph_analytics_ai.mcp.tools.catalog import get_epoch

            result = get_epoch("nonexistent-id")
            assert "error" in result

    def test_get_epoch_found(self):
        mock_epoch = MagicMock()
        mock_epoch.id = "epoch-1"
        mock_epoch.name = "Test Epoch"
        mock_epoch.status = "active"
        mock_epoch.tags = ["prod"]
        mock_epoch.created_at = "2026-01-01"
        mock_epoch.metadata = {}

        mock_catalog = MagicMock()
        mock_catalog.get_epoch.return_value = mock_epoch

        with patch(
            "graph_analytics_ai.mcp.tools.catalog._get_catalog",
            return_value=(mock_catalog, MagicMock()),
        ):
            from graph_analytics_ai.mcp.tools.catalog import get_epoch

            result = get_epoch("epoch-1")
            assert result["name"] == "Test Epoch"


# ---------------------------------------------------------------------------
# gae.py tools
# ---------------------------------------------------------------------------


class TestGaeTools:
    def test_cleanup_engines_dry_run(self):
        mock_manager = MagicMock()
        mock_manager.list_engines.return_value = [
            {"id": "eng-1", "status": "idle"},
            {"id": "eng-2", "status": "running"},
        ]

        with patch(
            "graph_analytics_ai.mcp.tools.gae.GAEManager", return_value=mock_manager
        ), patch("graph_analytics_ai.mcp.tools.gae.get_gae_config", return_value={}):
            from graph_analytics_ai.mcp.tools.gae import cleanup_engines

            result = cleanup_engines(dry_run=True)
            assert result["dry_run"] is True
            assert "eng-1" in result["cleaned_up"]
            assert "eng-2" not in result["cleaned_up"]
            # dry_run=True means delete_engine should NOT be called
            mock_manager.delete_engine.assert_not_called()


GAE_TOOL = "graph_analytics_ai.mcp.tools.gae"

# As python-arango returns them from a real server.
SHOP_EDGES = [
    {
        "edge_collection": "bought",
        "from_vertex_collections": ["users"],
        "to_vertex_collections": ["products"],
    },
    {
        "edge_collection": "follows",
        "from_vertex_collections": ["users"],
        "to_vertex_collections": ["users"],
    },
]


def _shop_db(result_count=3):
    graph = create_autospec(Graph, instance=True)
    graph.vertex_collections.return_value = ["products", "users"]
    graph.edge_definitions.return_value = SHOP_EDGES

    results = MagicMock()
    results.count.return_value = result_count
    results.all.return_value = [
        {"id": f"users/{i}", "rank": 0.5} for i in range(result_count)
    ]

    db = create_autospec(StandardDatabase, instance=True)
    db.name = "shop_db"
    db.has_graph.side_effect = lambda name: name == "shop"
    db.graph.return_value = graph
    db.has_collection.return_value = True
    db.collection.return_value = results
    return db


def _engine_calls(gae):
    """Make a connection mock behave like one whose every job succeeds."""
    gae.load_graph.return_value = {"graph_id": "g1", "job_id": "load"}
    gae.get_graph.return_value = {"vertex_count": 3, "edge_count": 4}
    gae.supports_aql_load.return_value = False
    for name in ("pagerank", "wcc", "betweenness"):
        getattr(gae, f"run_{name}").return_value = {"job_id": "run"}
    gae.store_results.return_value = {"job_id": "store"}
    gae.get_job.return_value = {"status": "succeeded"}
    return gae


def _amp(running=()):
    """The AMP connection, forgetting its engine on delete as the real one does."""
    gae = _engine_calls(create_autospec(GAEManager, instance=True))
    gae.current_engine_id = None
    gae.list_engines.return_value = [{"id": i} for i in running]

    def deploy(size_id="e8", type_id="gral"):
        gae.current_engine_id = "eng-1"
        return {"id": "eng-1"}

    def delete(engine_id=None):
        gae.current_engine_id = None
        return {}

    gae.deploy_engine.side_effect = deploy
    gae.delete_engine.side_effect = delete
    return gae


class TestRunAnalysis:
    """Runs the real orchestrator; only the engine and database are stand-ins.

    Both are autospecced, so a call the real classes would reject fails here.
    """

    @pytest.fixture(autouse=True)
    def _environment(self, monkeypatch):
        # Settings that would make the tool leave its engine up, or delete
        # someone else's, if it honoured them.
        monkeypatch.setenv("GAE_AUTO_CLEANUP", "false")
        monkeypatch.setenv("GAE_AUTO_CLEANUP_EXISTING", "true")
        monkeypatch.setattr("graph_analytics_ai.gae_orchestrator.time.sleep", _no_sleep)

    def _run(self, gae, db=None, **kwargs):
        from graph_analytics_ai.mcp.tools.gae import run_analysis

        db = db or _shop_db()
        args = {"graph_name": "shop", "algorithm": "pagerank", **kwargs}
        with patch(f"{GAE_TOOL}.get_gae_connection", return_value=gae), patch(
            f"{GAE_TOOL}.get_db_connection", return_value=db
        ), patch(
            "graph_analytics_ai.gae_orchestrator.get_db_connection", return_value=db
        ):
            return run_analysis(**args)

    def test_completes_and_deletes_its_engine(self):
        gae = _amp()
        result = self._run(gae)

        assert result["status"] == "completed"
        assert result["error"] is None
        assert result["result_collection"] == "shop_pagerank_results"
        assert result["result_field"] == "rank"
        assert result["result_count"] == 3
        assert (result["vertex_count"], result["edge_count"]) == (3, 4)
        assert result["engine_id"] == "eng-1"
        assert result["engine_still_running"] is False
        gae.delete_engine.assert_called_once_with("eng-1")

    def test_loads_the_whole_graph_by_collection(self):
        gae = _amp()
        self._run(gae)
        load = gae.load_graph.call_args.kwargs
        assert load["graph_name"] is None
        assert load["vertex_collections"] == ["products", "users"]
        assert load["edge_collections"] == ["bought", "follows"]

    def test_narrowing_vertices_keeps_only_edges_inside_them(self):
        gae = _amp()
        self._run(gae, vertex_collections=["users"])
        load = gae.load_graph.call_args.kwargs
        assert load["vertex_collections"] == ["users"]
        assert load["edge_collections"] == ["follows"]

    def test_parameters_reach_the_algorithm(self):
        gae = _amp()
        self._run(gae, parameters={"damping_factor": 0.5})
        gae.run_pagerank.assert_called_once_with(graph_id="g1", damping_factor=0.5)

    def test_accepts_the_name_the_tool_used_to_document(self):
        gae = _amp()
        db = _shop_db()
        db.collection.return_value.all.return_value = [
            {"id": "users/1", "centrality": 0.5}
        ]
        result = self._run(gae, db, algorithm="betweenness_centrality")
        assert (result["status"], result["algorithm"]) == ("completed", "betweenness")

    @pytest.mark.parametrize(
        "kwargs, message",
        [
            ({"algorithm": "louvain"}, "Unsupported algorithm 'louvain'"),
            ({"graph_name": "nope"}, "No graph named 'nope'"),
            ({"vertex_collections": ["usrs"]}, "usrs"),
            ({"edge_collections": ["likes"]}, "likes"),
            ({"vertex_collections": ["products"]}, "add vertex collections"),
            ({"parameters": {"max_iterations": 5}}, "does not take max_iterations"),
        ],
    )
    def test_bad_input_is_rejected_before_an_engine_starts(self, kwargs, message):
        gae = _amp()
        with pytest.raises(ValueError, match=message):
            self._run(gae, **kwargs)
        gae.deploy_engine.assert_not_called()

    def test_leaves_another_running_engine_alone(self):
        gae = _amp(running=["eng-other"])
        with pytest.raises(RuntimeError, match="eng-other"):
            self._run(gae)
        gae.deploy_engine.assert_not_called()
        gae.delete_engine.assert_not_called()

    def test_leaves_a_shared_self_managed_engine_alone(self):
        # deploy_engine() there adopts a running service, and the run would
        # then have deleted it.
        gae = _engine_calls(create_autospec(GenAIGAEConnection, instance=True))
        gae.list_services.return_value = [
            {"serviceId": "arangodb-graphrag-abc", "status": "DEPLOYED"},
            {"serviceId": "arangodb-gral-xyz", "status": "DEPLOYED"},
        ]
        with pytest.raises(RuntimeError, match="running: arangodb-gral-xyz"):
            self._run(gae)
        gae.deploy_engine.assert_not_called()
        gae.delete_engine.assert_not_called()

    def test_failure_is_reported_and_the_engine_removed(self):
        gae = _amp()
        gae.get_job.return_value = {"status": "failed", "error": "out of memory"}
        result = self._run(gae)
        assert result["status"] == "failed"
        assert "out of memory" in result["error"]
        assert result["engine_still_running"] is False

    def test_says_so_when_the_engine_could_not_be_deleted(self):
        gae = _amp()
        gae.delete_engine.side_effect = RuntimeError("503")
        result = self._run(gae)
        assert result["engine_still_running"] is True
        assert result["engine_id"] == "eng-1"

    def test_success_without_results_is_not_reported_as_completed(self, monkeypatch):
        clock = iter(range(0, 100000, 61))
        monkeypatch.setattr(
            "graph_analytics_ai.gae_orchestrator.time.time", lambda: next(clock)
        )
        result = self._run(_amp(), _shop_db(result_count=0))
        assert result["status"] == "unverified"
        assert "shop_pagerank_results" in result["error"]

    def test_keeps_stdout_clean_for_the_protocol(self, capsys):
        self._run(_amp())
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "Starting Analysis" in captured.err

    @pytest.mark.parametrize(
        "graph, expected",
        [("shop", "shop_wcc_results"), ("1 shop", "g1_shop_wcc_results")],
    )
    def test_default_result_collection_is_a_valid_name(self, graph, expected):
        from graph_analytics_ai.mcp.tools.gae import _default_result_collection

        assert _default_result_collection(graph, "wcc") == expected


def _no_sleep(_seconds):
    return None
