"""A run starts no engine that cannot help it (FR-30, FR-31a).

The agents, the executor, the orchestrator and the connection classes are the
real ones. Only the platform is a stand-in, and it counts the engines started.
"""

import asyncio
import os
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from graph_analytics_ai import gae_orchestrator
from graph_analytics_ai.ai.agents.base import AgentState
from graph_analytics_ai.ai.agents.cancellation import WorkflowCancelled
from graph_analytics_ai.ai.agents.constants import AgentNames, WorkflowSteps
from graph_analytics_ai.ai.agents.orchestrator import OrchestratorAgent
from graph_analytics_ai.ai.agents.specialized import ExecutionAgent
from graph_analytics_ai.ai.templates.models import (
    AlgorithmParameters,
    AlgorithmType,
    AnalysisTemplate,
    TemplateConfig,
)
from graph_analytics_ai.ai.tracing import TraceEventType
from graph_analytics_ai.gae_orchestrator import (
    AnalysisConfig,
    AnalysisStatus,
    GAEOrchestrator,
)
from tests.engine_platform_fake import EnginePlatform

CONNECTED = [{"id": "v/1", "component": "v/1"}, {"id": "v/2", "component": "v/1"}]
ALL_ALONE = [{"id": "v/1", "component": "v/1"}, {"id": "v/2", "component": "v/2"}]


@pytest.fixture
def stored():
    """What the engine is found to have stored; a test may replace it."""
    return SimpleNamespace(documents=CONNECTED)


@pytest.fixture
def platform(monkeypatch, mock_env_self_managed, stored):
    real_sleep = time.sleep
    monkeypatch.setattr(time, "sleep", lambda s: real_sleep(min(s, 0.001)))
    db = MagicMock()
    db.collection.return_value.count.return_value = 2
    db.collection.return_value.all.side_effect = lambda **_: iter(stored.documents)
    monkeypatch.setattr(gae_orchestrator, "get_db_connection", lambda: db)
    # patch.dict, because it is undone before mock_env_self_managed is.
    with patch.dict(os.environ, {"ARANGO_VERIFY_SSL": "true"}):
        yield EnginePlatform().install(monkeypatch)


def _config():
    return AnalysisConfig(
        name="components",
        algorithm="wcc",
        vertex_collections=["v"],
        edge_collections=["e"],
        target_collection="components",
    )


class TestRetries:
    def test_rejected_results_are_not_computed_again(self, platform, stored):
        stored.documents = ALL_ALONE

        result = GAEOrchestrator().run_analysis(_config())

        assert result.status is AnalysisStatus.FAILED
        assert "Every vertex is its own component" in result.error_message
        assert len(platform.started) == 1
        assert platform.deleted == platform.started

    def test_a_busy_engine_is_still_retried(self, platform):
        platform.fail_loads = 2

        result = GAEOrchestrator().run_analysis(_config())

        assert result.status is AnalysisStatus.COMPLETED
        assert len(platform.started) == 3

    def test_a_cancel_stops_the_retries(self, platform):
        platform.fail_loads = 99

        result = GAEOrchestrator().run_analysis(
            _config(), cancel_requested=lambda: len(platform.started) == 2
        )

        assert result.status is AnalysisStatus.FAILED
        assert result.error_message and result.retry_count == 1
        assert len(platform.started) == 2
        assert platform.deleted == platform.started


def _template(name):
    return AnalysisTemplate(
        name=name,
        description="",
        algorithm=AlgorithmParameters(algorithm=AlgorithmType.WCC),
        config=TemplateConfig(
            graph_name="g",
            vertex_collections=["v"],
            edge_collections=["e"],
            result_collection=f"{name}_results",
        ),
    )


def _run_execution_step(platform, asynchronous, cancel_after, monkeypatch):
    """The execution step as the workflow runs it, cancelled once
    ``cancel_after`` engines have been started."""
    monkeypatch.setenv("GAE_MAX_CONCURRENT_ANALYSES", "1")
    agent = ExecutionAgent(llm_provider=None)
    agent.executor.config.auto_collect_results = False
    orchestrator = OrchestratorAgent(
        llm_provider=None,
        agents={
            AgentNames.EXECUTION_SPECIALIST: agent,
            AgentNames.REPORTING_SPECIALIST: None,  # never reached
        },
    )
    events = []
    monkeypatch.setattr(
        orchestrator, "_emit_step_event", lambda kind, step, **_: events.append(kind)
    )
    state = AgentState(input_documents=[], database_config={})
    state.templates = [_template(n) for n in ("one", "two", "three")]
    state.metadata["_cancel_token"] = lambda: len(platform.started) >= cancel_after
    for step in orchestrator.workflow_steps:
        if step == WorkflowSteps.EXECUTION:
            break
        state.mark_step_complete(step)
    with pytest.raises(WorkflowCancelled) as caught:
        if asynchronous:
            asyncio.run(
                orchestrator._execute_step_async(WorkflowSteps.EXECUTION, state)
            )
            # A cancel during the last analysis is seen before the next step.
            raise WorkflowCancelled(WorkflowSteps.REPORTING)
        orchestrator._delegate_to_agent(WorkflowSteps.EXECUTION, None, state)
    return caught.value, events, state


@pytest.mark.parametrize("asynchronous", [False, True], ids=["run", "run_async"])
class TestCancellingTheExecutionStep:
    def test_no_further_analysis_starts(self, platform, asynchronous, monkeypatch):
        cancelled, events, state = _run_execution_step(
            platform, asynchronous, 1, monkeypatch
        )

        assert len(platform.started) == 1
        assert platform.engines == {}
        # Neither finished nor failed: the supervisor marks it cancelled.
        assert events == [TraceEventType.STEP_START]
        assert WorkflowSteps.EXECUTION not in state.completed_steps
        assert state.errors == []
        assert cancelled.observed_at_step == WorkflowSteps.EXECUTION
        assert "1 of 3 analyses run, results in one_results" in str(cancelled)

    def test_a_cancel_after_the_last_analysis_leaves_the_step_complete(
        self, platform, asynchronous, monkeypatch
    ):
        cancelled, events, state = _run_execution_step(
            platform, asynchronous, 3, monkeypatch
        )

        assert len(state.execution_results) == 3
        assert events == [TraceEventType.STEP_START, TraceEventType.STEP_END]
        assert cancelled.observed_at_step == WorkflowSteps.REPORTING

    def test_a_failing_analysis_is_not_retried(
        self, platform, asynchronous, monkeypatch
    ):
        platform.fail_loads = 99

        cancelled, _, _ = _run_execution_step(platform, asynchronous, 2, monkeypatch)

        assert len(platform.started) == 2
        assert platform.engines == {}
        assert str(cancelled).endswith("1 of 3 analyses run)")
