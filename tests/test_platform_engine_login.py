"""Graph engine jobs act as a named platform user (NFR-24 (d)).

Nothing here patches the login: the connection talks HTTP to the fake platform,
which records whose token each request carried. No password is configured, so a
path that still needs one fails.
"""

import pytest

from graph_analytics_ai import gae_connection as gae_module
from graph_analytics_ai.ai.agents.constants import AgentNames
from graph_analytics_ai.ai.agents.runner import AgenticWorkflowRunner
from graph_analytics_ai.ai.llm.base import LLMProvider
from graph_analytics_ai.ai.templates.models import (
    AlgorithmParameters,
    AlgorithmType,
    AnalysisTemplate,
    TemplateConfig,
)
from graph_analytics_ai.gae_connection import (
    GenAIGAEConnection,
    get_platform_gae_connection,
)
from graph_analytics_ai.platform_auth import SidecarError
from graph_analytics_ai.product.agentic_run_supervisor import AgenticRunSupervisor
from graph_analytics_ai.product.models import WorkflowRunStatus
from graph_analytics_ai.product.profile_connection import on_same_cluster

from .test_platform_profiles import (  # noqa: F401 - fixtures
    PLATFORM_REFS,
    _seed,
    _seed_run,
    as_user,
    clean_env,
    fake,
)

PASSWORD_REFS = {"password": {"kind": "env", "ref": "PW"}}


@pytest.fixture(autouse=True)
def no_password(monkeypatch):
    """Neither the environment nor a developer's .env may supply a login."""

    def _refuse():
        raise AssertionError("read the deployment's password login")

    monkeypatch.setattr(gae_module, "get_arango_config", _refuse)


class TestConnection:
    def test_requests_carry_the_named_users_token(self, fake):  # noqa: F811
        get_platform_gae_connection("sales", "alice").list_services(raise_on_error=True)

        assert fake.engine_users == ["alice"]
        assert {"lifetime": "3600s", "user": "alice"} in fake.minted

    def test_a_rejected_token_is_replaced_once(self, fake):  # noqa: F811
        connection = get_platform_gae_connection("sales", "alice")
        connection.list_services(raise_on_error=True)
        fake.reject_next = True

        connection.list_services(raise_on_error=True)

        assert fake.engine_users == ["alice", "alice"]
        assert len(fake.minted) == 2

    def test_a_token_is_renewed_before_it_expires(self, fake):  # noqa: F811
        """A long analysis outlives its first token without ever being refused."""
        fake.expire_after = 200  # inside the renewal margin
        connection = get_platform_gae_connection("sales", "alice")
        connection.list_services(raise_on_error=True)
        connection.list_services(raise_on_error=True)

        assert len(fake.minted) == 2

    def test_its_database_is_opened_as_the_same_user(self, fake):  # noqa: F811
        db = get_platform_gae_connection("sales", "alice").get_db()
        db.properties()

        assert db.name == "sales"
        assert fake.user_of_last_request() == "alice"

    def test_the_injected_ca_is_used_and_the_env_cannot_turn_it_off(
        self, fake, monkeypatch, tmp_path  # noqa: F811
    ):
        ca = tmp_path / "ca.pem"
        ca.write_text("not read here")
        monkeypatch.setenv("ARANGO_DEPLOYMENT_CA", str(ca))
        monkeypatch.setenv("ARANGO_VERIFY_SSL", "false")

        assert get_platform_gae_connection("sales", "alice").verify_ssl == str(ca)

    def test_off_the_platform_or_without_a_user_it_is_refused(
        self, fake, monkeypatch  # noqa: F811
    ):
        with pytest.raises(SidecarError, match="without a user"):
            get_platform_gae_connection("sales", "")
        monkeypatch.delenv("ARANGO_DEPLOYMENT_ENDPOINT")
        with pytest.raises(SidecarError, match="not available"):
            get_platform_gae_connection("sales", "alice")
        assert fake.minted == []

    def test_connection_test_fails_when_engines_cannot_be_listed(
        self, fake  # noqa: F811
    ):
        fake.serves_engines = False

        assert get_platform_gae_connection("sales", "alice").test_connection() is False


class TestProfileVerification:
    def test_it_reaches_the_engines_as_the_signed_in_user(self, fake):  # noqa: F811
        service, _, _, _, profile = _seed(PLATFORM_REFS)
        result = as_user(
            "alice", service.verify_connection_profile, profile.connection_profile_id
        )

        assert result.gae_status == {"status": "success"}
        assert fake.engine_users == ["alice"]

    def test_an_endpoint_without_the_engine_api_is_reported(self, fake):  # noqa: F811
        """How a deployment whose injected endpoint does not route the engine API
        shows itself, without anyone starting a billable engine to find out."""
        fake.serves_engines = False
        service, _, _, _, profile = _seed(PLATFORM_REFS)
        result = as_user(
            "alice", service.verify_connection_profile, profile.connection_profile_id
        )

        assert result.status == "success"
        assert result.gae_status["status"] == "failed"
        assert "404" in result.gae_status["message"]


class _NoLLM(LLMProvider):
    def __init__(self):
        pass

    def generate(self, *args, **kwargs):
        raise AssertionError("no LLM call expected")

    generate_structured = chat = generate


def _template():
    return AnalysisTemplate(
        name="rank",
        description="",
        algorithm=AlgorithmParameters(algorithm=AlgorithmType.PAGERANK),
        config=TemplateConfig(
            graph_name="sales-graph",
            vertex_collections=["Customer"],
            edge_collections=["bought"],
            result_collection="rank_results",
        ),
    )


class _LLMFactory:
    def for_workspace(self, workspace_id):
        return _NoLLM()


def _executor_of_a_run(secret_refs):
    """The executor a real supervisor and a real runner build for a run."""
    service, repository, run = _seed_run(secret_refs)
    as_user("alice", service.start_workflow_run, run.run_id)
    built = []

    def factory(**kwargs):
        built.append(AgenticWorkflowRunner(**kwargs))
        raise RuntimeError("built; nothing to run")

    supervisor = AgenticRunSupervisor(
        service=service,
        runner_factory=factory,
        llm_provider_factory=_LLMFactory(),
        max_workers=1,
    )
    try:
        supervisor.submit(run.run_id)
        supervisor._handles[run.run_id].future.result(timeout=10)
    finally:
        supervisor.shutdown()
    assert built, "the supervisor never got as far as building the runner"
    return built[0].agents[AgentNames.EXECUTION_SPECIALIST].executor


class TestRun:
    def test_a_runs_analyses_use_its_starters_login_and_database(
        self, fake  # noqa: F811
    ):
        executor = _executor_of_a_run(PLATFORM_REFS)
        engine = executor.orchestrator.gae

        assert isinstance(engine, GenAIGAEConnection)
        assert (engine.db_user, engine.db_name) == ("alice", "sales")
        # What is loaded, where results are written, and where they are read from.
        assert executor._template_to_config(_template()).database == "sales"
        assert executor.orchestrator.db.name == "sales"
        assert executor.db.name == "sales"

    def test_a_password_profile_uses_the_deployments_engine_login_on_its_own_database(
        self, fake, monkeypatch  # noqa: F811
    ):
        monkeypatch.setenv("ARANGO_ENDPOINT", "https://platform.example:8529")
        monkeypatch.setenv("ARANGO_DATABASE", "aga_workspace")
        executor = _executor_of_a_run(PASSWORD_REFS)

        assert executor.orchestrator.gae is None
        # What is loaded, where results are written, and where they are read from.
        assert executor._template_to_config(_template()).database == "sales"
        assert executor.orchestrator.db.name == "sales"
        assert executor.db.name == "sales"

    def test_a_password_profile_for_another_cluster_is_refused(
        self, fake, monkeypatch  # noqa: F811
    ):
        """The engines would read a database of that name on the wrong cluster."""
        monkeypatch.setenv("ARANGO_ENDPOINT", "https://other.example")
        service, repository, run = _seed_run(PASSWORD_REFS)
        service.start_workflow_run(run.run_id)
        supervisor = AgenticRunSupervisor(
            service=service,
            runner_factory=lambda **_: pytest.fail("the run went ahead"),
            llm_provider_factory=_LLMFactory(),
            max_workers=1,
        )
        try:
            supervisor.submit(run.run_id)
            supervisor._handles[run.run_id].future.result(timeout=10)
        finally:
            supervisor.shutdown()

        failed = repository.get_workflow_run(run.run_id)
        assert failed.status is WorkflowRunStatus.FAILED
        assert "read https://other.example" in failed.errors[-1]
        assert "https://platform.example" in failed.errors[-1]


@pytest.mark.parametrize(
    "endpoint, same",
    [
        ("https://DB.example:8529", True),
        ("db.example", True),
        ("https://db.example/", True),
        ("https://db.example:8530", False),
        ("https://db2.example:8529", False),
    ],
)
def test_on_same_cluster(endpoint, same):
    assert on_same_cluster(endpoint, "http://db.example:8529") is same
    assert on_same_cluster("http://127.0.0.1:8529", "http://localhost:8529")
