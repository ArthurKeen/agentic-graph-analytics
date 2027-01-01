"""Tests for GAE orchestrator module."""

import threading
import time
from unittest.mock import create_autospec, patch, MagicMock
from datetime import datetime

import pytest

from graph_analytics_ai.gae_connection import GAEManager
from graph_analytics_ai.gae_orchestrator import (
    GAEOrchestrator,
    AnalysisConfig,
    AnalysisResult,
    AnalysisStatus,
)


class TestAnalysisConfig:
    """Tests for AnalysisConfig dataclass."""

    def test_init_minimal(self, mock_env_amp):
        """Test initialization with minimal parameters."""
        config = AnalysisConfig(
            name="test_analysis",
            algorithm="pagerank",  # Now required (no default after Fix #1)
            vertex_collections=["v1"],
            edge_collections=["e1"],
        )

        assert config.name == "test_analysis"
        assert config.algorithm == "pagerank"
        assert config.engine_size == "e16"  # Default
        assert config.database is not None  # Set in __post_init__

    def test_init_with_params(self, mock_env_amp):
        """Test initialization with all parameters."""
        config = AnalysisConfig(
            name="test_analysis",
            description="Test description",
            vertex_collections=["v1", "v2"],
            edge_collections=["e1"],
            algorithm="wcc",
            engine_size="e32",
            algorithm_params={"custom": "param"},
            target_collection="results",
        )

        assert config.name == "test_analysis"
        assert config.description == "Test description"
        assert config.algorithm == "wcc"
        assert config.engine_size == "e32"
        assert config.algorithm_params == {"custom": "param"}

    def test_default_algorithm_params(self, mock_env_amp):
        """Test that default algorithm parameters are set."""
        config = AnalysisConfig(
            name="test",
            vertex_collections=["v1"],
            edge_collections=["e1"],
            algorithm="pagerank",
        )

        assert "damping_factor" in config.algorithm_params
        assert config.algorithm_params["damping_factor"] == 0.85


class TestGAEOrchestrator:
    """Tests for GAEOrchestrator class."""

    @patch("graph_analytics_ai.gae_orchestrator.get_gae_connection")
    @patch("graph_analytics_ai.gae_orchestrator.get_db_connection")
    def test_init(self, mock_db, mock_gae, mock_env_amp):
        """Test orchestrator initialization."""
        mock_gae_conn = MagicMock()
        mock_gae.return_value = mock_gae_conn
        mock_db_conn = MagicMock()
        mock_db.return_value = mock_db_conn

        orchestrator = GAEOrchestrator()

        # Connections should be lazy loaded
        assert orchestrator.gae is None
        assert orchestrator.db is None
        assert orchestrator.verbose is True

        # Initialize
        orchestrator._initialize_connections()
        assert orchestrator.gae is not None
        assert orchestrator.db is not None

    @patch("graph_analytics_ai.gae_orchestrator.get_gae_connection")
    @patch("graph_analytics_ai.gae_orchestrator.get_db_connection")
    def test_is_retryable_error(self, mock_db, mock_gae, mock_env_amp):
        """Test retryable error detection."""
        orchestrator = GAEOrchestrator()

        # Non-retryable errors
        assert orchestrator._is_retryable_error("ARANGO_GRAPH_TOKEN not set") is False
        assert orchestrator._is_retryable_error("Configuration error") is False

        # Retryable errors
        assert orchestrator._is_retryable_error("Connection timeout") is True
        assert orchestrator._is_retryable_error("Network error") is True

    @patch("graph_analytics_ai.gae_orchestrator.get_gae_connection")
    @patch("graph_analytics_ai.gae_orchestrator.get_db_connection")
    def test_estimate_cost(self, mock_db, mock_gae, mock_env_amp):
        """Test cost estimation."""
        orchestrator = GAEOrchestrator()

        config = AnalysisConfig(
            name="test",
            algorithm="pagerank",  # Now required (no default after Fix #1)
            vertex_collections=["v1"],
            edge_collections=["e1"],
            engine_size="e16",
        )

        cost = orchestrator.estimate_cost(config, estimated_runtime_minutes=30)

        # e16 costs $0.40/hour, 30 minutes = 0.5 hours = $0.20
        assert cost == 0.20

    @patch("graph_analytics_ai.gae_orchestrator.get_gae_connection")
    @patch("graph_analytics_ai.gae_orchestrator.get_db_connection")
    def test_get_summary(self, mock_db, mock_gae, mock_env_amp):
        """Test getting analysis summary."""
        orchestrator = GAEOrchestrator()

        config = AnalysisConfig(
            name="test_analysis",
            algorithm="wcc",  # Now required (no default after Fix #1)
            vertex_collections=["v1"],
            edge_collections=["e1"],
        )

        result = AnalysisResult(
            config=config,
            status=AnalysisStatus.COMPLETED,
            start_time=datetime.now(),
            vertex_count=1000,
            edge_count=5000,
            documents_updated=1000,
            estimated_cost_usd=0.10,
            duration_seconds=60.0,
        )

        summary = orchestrator.get_summary(result)

        assert "test_analysis" in summary
        assert "1,000" in summary
        assert "5,000" in summary
        assert "0.10" in summary


class TestOutcomeAfterCleanup:
    """What a caller reads once run_analysis() or run_batch() has returned.

    Only the engine and the database are stand-ins.
    """

    @pytest.fixture
    def orchestrator(self, mock_env_amp, monkeypatch):
        monkeypatch.setattr("graph_analytics_ai.gae_orchestrator.time.sleep", _no_wait)
        gae = create_autospec(GAEManager, instance=True)
        gae.current_engine_id = None
        gae.list_engines.return_value = []
        gae.deploy_engine.return_value = {"id": "eng-1"}
        gae.load_graph.return_value = LOADED
        gae.get_graph.return_value = {"vertex_count": 3, "edge_count": 4}
        gae.supports_aql_load.return_value = False
        gae.run_pagerank.return_value = {"job_id": "run"}
        gae.store_results.return_value = {"job_id": "store"}
        gae.get_job.return_value = {"status": "succeeded"}

        db = MagicMock()
        db.collection.return_value.count.return_value = 3
        db.collection.return_value.all.return_value = [
            {"id": f"v/{i}", "rank": 0.5} for i in range(3)
        ]
        with patch(
            "graph_analytics_ai.gae_orchestrator.get_db_connection", return_value=db
        ):
            yield GAEOrchestrator(gae_connection=gae)

    def _config(self):
        return AnalysisConfig(
            name="ranks",
            algorithm="pagerank",
            vertex_collections=["v"],
            edge_collections=["e"],
            target_collection="ranks",
            auto_cleanup=True,
        )

    def test_batch_counts_successes_and_failures(self, orchestrator, capsys):
        permanent = RuntimeError("Invalid configuration")  # not retried
        orchestrator.gae.load_graph.side_effect = [LOADED, permanent, LOADED]
        results = orchestrator.run_batch([self._config() for _ in range(3)])
        assert [r.status for r in results] == [
            AnalysisStatus.COMPLETED,
            AnalysisStatus.FAILED,
            AnalysisStatus.COMPLETED,
        ]
        output = capsys.readouterr().out
        assert "Completed: 2/3" in output
        assert "Failed: 1/3" in output
        assert orchestrator.gae.delete_engine.call_count == 3

    def test_success_after_a_retry_is_a_success(self, orchestrator):
        from graph_analytics_ai.ai.execution.executor import AnalysisExecutor

        orchestrator.gae.load_graph.side_effect = [RuntimeError("503"), LOADED]
        result = orchestrator.run_analysis(self._config())
        assert result.status is AnalysisStatus.COMPLETED
        assert result.retry_count == 1
        assert result.error_message is None

        executor = AnalysisExecutor.__new__(AnalysisExecutor)
        assert executor._wait_for_completion(MagicMock(), result) is True

    @pytest.mark.parametrize("stuck", ["load", "run", "store"])
    def test_a_stuck_job_times_out_whatever_another_analysis_does(
        self, orchestrator, stuck
    ):
        """The limit used to live on the orchestrator, and whichever analysis
        finished first cleared it. The other then waited on its engine for ever.

        The other finishes first, except when an algorithm is stuck: then it waits
        for its turn, and gets it.
        """
        gave_up = time.monotonic() + 2
        beside = []
        other_config = self._config()
        other_config.edge_collections = ["f"]  # the same graph would be one load
        other = threading.Thread(
            target=lambda: beside.append(orchestrator.run_analysis(other_config))
        )

        def get_job(job_id):
            in_other = threading.current_thread() is other
            if in_other or job_id != stuck:
                return {"status": "succeeded"}
            if other.ident is None:
                other.start()
                other.join(timeout=0 if stuck == "run" else 10)
            if time.monotonic() > gave_up:
                raise RuntimeError("still waiting")
            return {"status": "running"}

        orchestrator.gae.get_job.side_effect = get_job
        config = self._config()
        config.timeout_seconds = 0.05
        config.retry_on_failure = False

        result = orchestrator.run_analysis(config)
        other.join(timeout=10)

        assert beside[0].status is AnalysisStatus.COMPLETED, beside[0].error_message
        assert result.status is AnalysisStatus.FAILED
        assert "timed out" in result.error_message

    def test_completed_even_if_the_engine_could_not_be_deleted(
        self, orchestrator, capsys
    ):
        orchestrator.gae.delete_engine.side_effect = RuntimeError("503")
        result = orchestrator.run_analysis(self._config())
        assert result.status is AnalysisStatus.COMPLETED
        assert "MUST manually delete engine: eng-1" in capsys.readouterr().out


LOADED = {"graph_id": "g1", "job_id": "load"}


def _no_wait(_seconds):
    return None
