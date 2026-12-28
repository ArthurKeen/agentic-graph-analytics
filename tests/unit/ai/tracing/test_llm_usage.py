"""LLM calls made during a workflow must reach the trace.

They did not: only ``Agent.reason()`` recorded calls, no workflow agent uses it,
and it read ``input_tokens``/``output_tokens``, which ``LLMResponse`` lacks. So
these tests go through the runner's own agents and a real provider with only
HTTP replaced; a hand-built agent calling ``reason()`` would have hidden both.
"""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock

import pytest
import responses

from graph_analytics_ai.ai.agents.constants import AgentNames
from graph_analytics_ai.ai.agents.runner import AgenticWorkflowRunner
from graph_analytics_ai.ai.llm import LLMConfig, LLMProviderError, OpenRouterProvider
from graph_analytics_ai.ai.llm.base import LLMProvider, LLMResponse
from graph_analytics_ai.ai.llm.traced import TracedLLMProvider, trace_llm_calls
from graph_analytics_ai.ai.tracing import TraceCollector, TraceEventType
from graph_analytics_ai.ai.tracing.export import TraceExporter
from graph_analytics_ai.ai.tracing.replay import TraceReplayer

URL = "https://openrouter.ai/api/v1/chat/completions"
PRICED_MODEL = "openai/gpt-4o"  # 2.50 / 10.00 per 1M tokens


def _reply(content="ok", cost=None, usage=True):
    body = {
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "model": "m",
    }
    if usage:
        body["usage"] = {
            "prompt_tokens": 100,
            "completion_tokens": 20,
            "total_tokens": 120,
        }
        if cost is not None:
            body["usage"]["cost"] = cost
    responses.add(responses.POST, URL, json=body, status=200)


def _provider(model=PRICED_MODEL):
    return OpenRouterProvider(LLMConfig(api_key="k", model=model, max_retries=1))


@pytest.fixture
def runner():
    return AgenticWorkflowRunner(
        db_connection=MagicMock(), llm_provider=_provider(), graph_name="g"
    )


def _end_events(collector):
    return [
        e for e in collector.trace.events if e.event_type == TraceEventType.LLM_CALL_END
    ]


class TestWorkflowAgentsAreTraced:
    @pytest.mark.parametrize(
        "agent_name, helper",
        [
            (AgentNames.SCHEMA_ANALYST, "analyzer"),
            (AgentNames.REQUIREMENTS_ANALYST, "extractor"),
            (AgentNames.REPORTING_SPECIALIST, "generator"),
        ],
    )
    @responses.activate
    def test_helper_calls_are_recorded_under_the_agent(
        self, runner, agent_name, helper
    ):
        # The helper object is what calls the provider in a real run.
        _reply(json.dumps({"a": 1}))
        provider = getattr(runner.agents[agent_name], helper).llm_provider
        provider.generate_structured("prompt", {"type": "object"})

        perf = runner.trace_collector.performance
        assert perf.total_llm_calls == 1
        assert perf.total_llm_tokens == 120
        metrics = perf.agent_metrics[runner.agents[agent_name].name]
        assert (metrics.llm_tokens_input, metrics.llm_tokens_output) == (100, 20)

    def test_every_runner_agent_has_a_traced_provider(self, runner):
        agents = [*runner.agents.values(), runner.orchestrator]
        assert all(isinstance(a.llm_provider, TracedLLMProvider) for a in agents)

    def test_no_wrapper_without_tracing(self):
        provider = _provider()
        runner = AgenticWorkflowRunner(
            db_connection=MagicMock(), llm_provider=provider, enable_tracing=False
        )
        assert all(a.llm_provider is provider for a in runner.agents.values())

    @responses.activate
    def test_reason_is_counted_once(self, runner):
        _reply("hello")
        agent = runner.agents[AgentNames.SCHEMA_ANALYST]
        assert agent.reason("prompt") == "hello"
        assert runner.trace_collector.performance.total_llm_calls == 1

    @responses.activate
    def test_reattaching_a_collector_does_not_double_count(self, runner):
        _reply()
        agent = runner.agents[AgentNames.SCHEMA_ANALYST]
        second = TraceCollector("second")
        agent.trace_collector = second
        agent.reason("prompt")
        assert second.performance.total_llm_calls == 1
        assert runner.trace_collector.performance.total_llm_calls == 0


class TestUsage:
    @responses.activate
    def test_failed_structured_call_still_counts_its_tokens(self):
        # The reply was billed even though it is not JSON.
        _reply("not json")
        collector = TraceCollector("w")
        traced = trace_llm_calls(_provider(), collector, "A")
        with pytest.raises(LLMProviderError):
            traced.generate_structured("p", {})

        (event,) = _end_events(collector)
        assert event.data["tokens_input"] == 100
        assert event.data["error"] == "LLMProviderError"
        assert "not json" not in json.dumps(event.data)

    def test_async_structured_call_through_the_default_executor(self):
        # LLMProvider's async defaults run the sync call in another thread,
        # where the response must still be attributed to this call.
        class Sync(LLMProvider):
            def generate(self, prompt, **kwargs):
                from graph_analytics_ai.ai.llm.base import report_response

                response = LLMResponse("{}", prompt_tokens=7, completion_tokens=3)
                report_response(response)
                return response

            def generate_structured(self, prompt, schema, **kwargs):
                return json.loads(self.generate(prompt).content)

            def chat(self, messages, **kwargs):
                return self.generate("")

        collector = TraceCollector("w")
        traced = trace_llm_calls(Sync(LLMConfig("k", "m")), collector, "A")
        assert asyncio.run(traced.generate_structured_async("p", {})) == {}
        assert collector.performance.total_llm_tokens == 10

    def test_provider_that_reports_nothing_uses_the_returned_response(self):
        inner = MagicMock()
        inner.generate.return_value = LLMResponse("x", 5, 6, 11)
        collector = TraceCollector("w")
        trace_llm_calls(inner, collector, "A").generate("p")
        assert collector.performance.total_llm_tokens == 11

    def test_parallel_calls_keep_their_own_tokens_and_lose_none(self):
        class Echo:
            def generate(self, prompt):
                return LLMResponse("x", prompt_tokens=int(prompt))

        collector = TraceCollector("w")
        providers = [trace_llm_calls(Echo(), collector, f"A{i}") for i in range(8)]
        with ThreadPoolExecutor(8) as pool:
            for i, p in enumerate(providers):
                for _ in range(50):
                    pool.submit(p.generate, str(i))
        metrics = collector.performance.agent_metrics
        assert [metrics[f"A{i}"].llm_tokens_input for i in range(8)] == [
            i * 50 for i in range(8)
        ]
        ids = [e.event_id for e in collector.trace.events]
        assert len(ids) == len(set(ids)) == 800


class TestCost:
    def _run(self, model, **reply):
        _reply(**reply)
        collector = TraceCollector("w")
        trace_llm_calls(_provider(model), collector, "A").generate("p")
        return collector

    @responses.activate
    def test_billed_charge_wins_over_the_price_table(self):
        perf = self._run(PRICED_MODEL, cost=0.0123).performance
        assert perf.llm_cost_estimate_usd == pytest.approx(0.0123)

    @responses.activate
    def test_price_table_when_no_charge_is_reported(self):
        perf = self._run(PRICED_MODEL).performance
        # 100 * 2.50/1M + 20 * 10.00/1M, not GPT-4's old 0.03/0.06 per 1K.
        assert perf.llm_cost_estimate_usd == pytest.approx(0.00045)
        assert perf.llm_unpriced_calls == 0

    @responses.activate
    def test_unknown_price_is_not_shown_as_free(self):
        collector = self._run("some/new-model")
        assert collector.performance.llm_unpriced_calls == 1
        assert "unknown" in collector.performance.llm_cost_label

    @responses.activate
    def test_partly_priced_total_says_so(self):
        _reply(cost=0.5)
        _reply()
        collector = TraceCollector("w")
        traced = trace_llm_calls(_provider("some/new-model"), collector, "A")
        traced.generate("p")
        traced.generate("p")
        label = collector.performance.llm_cost_label
        assert label == "$0.5000 USD (1 of 2 calls unpriced)"

    @responses.activate
    def test_cost_survives_export_and_replay(self, tmp_path):
        trace = self._run(PRICED_MODEL, cost=0.25).finalize()
        path = tmp_path / "trace.json"
        TraceExporter(trace).export_json(str(path))
        perf = TraceReplayer(str(path)).trace.performance
        assert perf.llm_cost_estimate_usd == pytest.approx(0.25)
        assert perf.total_llm_tokens == 120

        report = tmp_path / "trace.md"
        TraceExporter(trace).export_markdown_report(str(report))
        assert "$0.2500 USD" in report.read_text()
