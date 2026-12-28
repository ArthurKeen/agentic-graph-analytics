"""The industry a run is given reaches the text sent to the LLM.

Checked on the prompt the provider receives. The industry prompt used to be stored on
the reporting agent and never sent, which no test of the agent's attributes would show.
"""

import json
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from graph_analytics_ai.ai.agents.constants import AgentNames
from graph_analytics_ai.ai.agents.runner import AgenticWorkflowRunner
from graph_analytics_ai.ai.execution.models import (
    AnalysisJob,
    ExecutionResult,
    ExecutionStatus,
)
from graph_analytics_ai.ai.llm.base import LLMConfig, LLMProvider, LLMResponse
from graph_analytics_ai.ai.reporting.custom_verticals import (
    get_industry_prompt_with_custom,
)
from graph_analytics_ai.ai.reporting.generator import ReportGenerator
from graph_analytics_ai.ai.reporting.prompts import ADTECH_PROMPT, GENERIC_PROMPT

VERTICAL = {
    "metadata": {"name": "Supply_Chain", "display_name": "Supply Chain"},
    "analysis_prompt": "Look for single points of failure among suppliers.",
}
INSIGHT = """- Title: Three suppliers hold 80% of rank
  Description: Three suppliers account for 80% of the total rank in the sample.
  Business Impact: Qualify a second source for each of the three.
  Confidence: 0.9
"""


class RecordingProvider(LLMProvider):
    def __init__(self):
        super().__init__(LLMConfig(api_key="k", model="m"))
        self.prompts = []

    def generate(self, prompt, **kwargs):
        self.prompts.append(prompt)
        return LLMResponse(content=INSIGHT, model="m")

    def generate_structured(self, prompt, schema, **kwargs):
        raise NotImplementedError

    def chat(self, messages, **kwargs):
        raise NotImplementedError


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch) -> Path:
    """An empty project directory, which is where custom verticals are looked up."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _write_vertical(project: Path, vertical=VERTICAL):
    (project / ".graph-analytics").mkdir()
    path = project / ".graph-analytics" / "industry_vertical.json"
    path.write_text(json.dumps(vertical))


def _result():
    now = datetime.now()
    job = AnalysisJob(
        job_id="j1",
        template_name="Influence",
        algorithm="pagerank",
        status=ExecutionStatus.COMPLETED,
        submitted_at=now,
        result_count=1,
    )
    return ExecutionResult(
        job=job, success=True, results=[{"id": "suppliers/1", "rank": 0.9}]
    )


def _prompt_sent(provider, generator):
    generator.enable_charts = False
    generator.generate_report(_result())
    assert len(provider.prompts) == 1
    return provider.prompts[0]


def _runner(provider, **kwargs):
    return AgenticWorkflowRunner(
        db_connection=MagicMock(), llm_provider=provider, enable_tracing=False, **kwargs
    )


def _prompt_from_run(provider, **kwargs):
    agent = _runner(provider, **kwargs).agents[AgentNames.REPORTING_SPECIALIST]
    return _prompt_sent(provider, agent.generator)


def test_runner_sends_a_built_in_industry():
    assert ADTECH_PROMPT.strip() in _prompt_from_run(
        RecordingProvider(), industry="adtech"
    )


def test_runner_sends_a_platform_vertical():
    prompt = _prompt_from_run(RecordingProvider(), industry="eda_ic_design")
    assert get_industry_prompt_with_custom("eda_ic_design").strip() in prompt


def test_runner_sends_the_projects_own_vertical(project):
    _write_vertical(project)
    prompt = _prompt_from_run(RecordingProvider(), industry="supply_chain")
    assert VERTICAL["analysis_prompt"] in prompt


def test_industry_comes_before_the_task_it_informs():
    prompt = _prompt_from_run(RecordingProvider(), industry="adtech")
    assert prompt.index("# Industry Context") < prompt.index("# Your Analysis Task")


@pytest.mark.parametrize("kwargs", [{}, {"industry": "generic"}])
def test_a_generic_run_sends_no_industry_section(kwargs):
    prompt = _prompt_from_run(RecordingProvider(), **kwargs)
    assert "# Industry Context" not in prompt
    assert GENERIC_PROMPT.strip() not in prompt


def test_changing_the_generators_industry_changes_the_prompt():
    """The reporting agent does this when it recognises a chip-design schema."""
    provider = RecordingProvider()
    generator = ReportGenerator(llm_provider=provider)
    generator.industry = "eda_ic_design"
    assert "# Industry Context" in _prompt_sent(provider, generator)


@pytest.mark.parametrize("name", ["fintec", "auto", ""])
def test_runner_refuses_an_unknown_industry(name):
    with pytest.raises(ValueError) as error:
        _runner(RecordingProvider(), industry=name)
    message = str(error.value)
    assert f"Unknown industry {name!r}" in message
    assert "fintech" in message and "eda_ic_design" in message
    assert "generate_vertical" in message


def test_the_error_lists_the_projects_own_vertical(project):
    _write_vertical(project)
    with pytest.raises(ValueError, match="Supply_Chain"):
        get_industry_prompt_with_custom("suply_chain")


def test_the_projects_vertical_wins_over_a_built_in(project):
    mine = {**VERTICAL, "metadata": {"name": "adtech", "display_name": "Ours"}}
    _write_vertical(project, mine)
    assert get_industry_prompt_with_custom("adtech") == VERTICAL["analysis_prompt"]


def test_eda_is_accepted_as_the_detectors_spell_it():
    assert get_industry_prompt_with_custom("eda") == get_industry_prompt_with_custom(
        "eda_ic_design"
    )


def test_an_incomplete_vertical_only_matters_when_chosen(project):
    _write_vertical(project, {"metadata": {"name": "mine", "display_name": "Mine"}})
    assert get_industry_prompt_with_custom("generic") == GENERIC_PROMPT
    with pytest.raises(ValueError, match="has no analysis_prompt"):
        get_industry_prompt_with_custom("mine")


def test_catalog_discovery_refuses_an_unknown_industry():
    from graph_analytics_ai.ai.reporting.catalog_discovery import (
        CatalogDiscoveryConfig,
        generate_catalog_discovery_report,
    )

    with pytest.raises(ValueError, match="Unknown industry 'fintec'"):
        generate_catalog_discovery_report(
            catalog=MagicMock(),
            db=MagicMock(),
            cfg=CatalogDiscoveryConfig(industry="fintec"),
        )


def test_cli_passes_the_industry_on(project, monkeypatch):
    from click.testing import CliRunner

    from graph_analytics_ai.ai.cli import cli

    # The command exports its connection options; keep that out of other tests.
    for name in ("ENDPOINT", "DATABASE", "USER", "PASSWORD"):
        monkeypatch.setenv(f"ARANGO_{name}", "unused")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setattr(
        "graph_analytics_ai.ai.agents.runner.get_db_connection", MagicMock
    )
    (project / "needs.md").write_text("Find weak suppliers.")
    options = {
        "--requirements": "needs.md",
        "--database-endpoint": "http://127.0.0.1:1",
        "--database-name": "d",
        "--graph-name": "g",
        "--industry": "fintec",
    }
    args = [part for pair in options.items() for part in pair]
    result = CliRunner().invoke(cli, ["run-agentic", *args])
    assert result.exit_code != 0
    assert "Unknown industry 'fintec'" in result.output
