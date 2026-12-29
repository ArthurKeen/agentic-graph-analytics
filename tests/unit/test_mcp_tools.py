"""
Unit tests for the MCP server and its tools.

No live ArangoDB connection, engine or LLM API key is required. Stand-ins for
library classes are autospecced, so a call the real class would reject fails.
"""

import json
import os
import subprocess
import sys
import textwrap
import threading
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

# describe_graph, analyze_schema and the catalog tools are tested against a real
# database in tests/test_mcp_arango.py: with mocks, tools that failed on every
# call passed their tests.


class TestServer:
    @pytest.mark.parametrize("unbuffered", ["", "1"])
    def test_print_does_not_reach_the_protocol(self, unbuffered):
        """Library progress output must not land between protocol messages.

        Prints more than the stdout buffer holds, from the tool and from a
        background thread as start_workflow does.
        """
        script = textwrap.dedent("""
            import threading
            from graph_analytics_ai.mcp.server import main, mcp

            @mcp.tool()
            def noisy() -> str:
                def shout():
                    print("STRAY " * 5000, flush=False)
                thread = threading.Thread(target=shout)
                thread.start()
                thread.join()
                shout()
                return "done"

            main()
            """)
        messages = [
            {
                "id": 0,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            },
            {"method": "notifications/initialized"},
            {
                "id": 1,
                "method": "tools/call",
                "params": {"name": "noisy", "arguments": {}},
            },
        ]
        server = subprocess.Popen(
            [sys.executable, "-c", script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONUNBUFFERED": unbuffered},
        )
        watchdog = threading.Timer(60, server.kill)
        watchdog.start()
        try:
            for message in messages:
                line = json.dumps({"jsonrpc": "2.0", **message})
                server.stdin.write(line + "\n")
            server.stdin.flush()
            stderr = []
            reader = threading.Thread(
                target=lambda: stderr.append(server.stderr.read())
            )
            reader.start()
            replies = [json.loads(server.stdout.readline()) for _ in range(2)]
            server.stdin.close()
            leftover = server.stdout.read()
            reader.join()
        finally:
            watchdog.cancel()
            server.kill()
            server.wait()
        assert [reply["id"] for reply in replies] == [0, 1]
        assert replies[1]["result"]["content"][0]["text"] == "done"
        assert leftover == ""
        assert "STRAY" in stderr[0]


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
# gae.py tools
# ---------------------------------------------------------------------------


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

    @pytest.mark.parametrize(
        "graph, expected",
        [("shop", "shop_wcc_results"), ("1 shop", "g1_shop_wcc_results")],
    )
    def test_default_result_collection_is_a_valid_name(self, graph, expected):
        from graph_analytics_ai.mcp.tools.gae import _default_result_collection

        assert _default_result_collection(graph, "wcc") == expected


def _self_managed(services):
    gae = create_autospec(GenAIGAEConnection, instance=True)
    gae.list_services.return_value = services
    return gae


SERVICES = [
    {"serviceId": "arangodb-graphrag-abc", "status": "DEPLOYED"},
    {"serviceId": "arangodb-gral-xyz", "status": "DEPLOYED"},
    {"serviceId": "by-type", "type": "gral", "status": "FAILED"},
]


class TestEngineTools:
    def _amp_engines(self):
        gae = create_autospec(GAEManager, instance=True)
        # The status AMP returns; there is no "idle".
        up = {"is_started": True, "succeeded": True}
        gae.list_engines.return_value = [
            {"id": "eng-1", "status": up},
            {"id": "eng-2", "status": up},
        ]
        return gae

    def _call(self, tool, gae, **kwargs):
        from graph_analytics_ai.mcp.tools import gae as tools

        with patch(f"{GAE_TOOL}.get_gae_connection", return_value=gae):
            return getattr(tools, tool)(**kwargs)

    def test_lists_managed_engines(self):
        engines = self._call("list_gae_engines", self._amp_engines())
        assert [e["id"] for e in engines] == ["eng-1", "eng-2"]

    def test_lists_only_graph_engines_when_self_managed(self):
        engines = self._call("list_gae_engines", _self_managed(SERVICES))
        assert [e["id"] for e in engines] == ["arangodb-gral-xyz", "by-type"]

    def test_failing_to_list_is_not_reported_as_no_engines(self):
        gae = GenAIGAEConnection.__new__(GenAIGAEConnection)
        gae.db_endpoint, gae.timeout, gae.verify_ssl = "https://db", 1, True
        gae._get_headers = lambda: {}
        with patch(
            "graph_analytics_ai.gae_connection.requests.post",
            side_effect=ConnectionError("platform down"),
        ):
            with pytest.raises(ConnectionError, match="platform down"):
                self._call("list_gae_engines", gae)
            assert gae.list_services() == []  # other callers are unaffected

    def test_dry_run_deletes_nothing(self):
        gae = self._amp_engines()
        result = self._call("cleanup_engines", gae, engine_ids=["eng-1"])
        assert result == {
            "engines": ["eng-1", "eng-2"],
            "cleaned_up": ["eng-1"],
            "failed": {},
            "dry_run": True,
        }
        gae.delete_engine.assert_not_called()

    def test_deletes_only_the_named_engine(self):
        gae = self._amp_engines()
        self._call("cleanup_engines", gae, dry_run=False, engine_ids=["eng-2"])
        gae.delete_engine.assert_called_once_with("eng-2")

    def test_never_chooses_engines_itself(self):
        gae = self._amp_engines()
        assert self._call("cleanup_engines", gae)["cleaned_up"] == []
        with pytest.raises(ValueError, match="name the engines"):
            self._call("cleanup_engines", gae, dry_run=False)
        gae.delete_engine.assert_not_called()

    def test_refuses_a_service_that_is_not_a_graph_engine(self):
        gae = _self_managed(SERVICES)
        with pytest.raises(ValueError, match="no such graph engine"):
            self._call(
                "cleanup_engines",
                gae,
                dry_run=False,
                engine_ids=["arangodb-gral-xyz", "arangodb-graphrag-abc"],
            )
        gae.delete_engine.assert_not_called()

    def test_a_failed_delete_is_reported_and_the_rest_continue(self):
        gae = self._amp_engines()
        gae.delete_engine.side_effect = [RuntimeError("503"), {}]
        result = self._call(
            "cleanup_engines", gae, dry_run=False, engine_ids=["eng-1", "eng-2"]
        )
        assert result["cleaned_up"] == ["eng-2"]
        assert result["failed"] == {"eng-1": "503"}


def _no_sleep(_seconds):
    return None
