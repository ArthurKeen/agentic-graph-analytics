"""A run deletes only the engine it started, and only once it is done with it.

The orchestrator and the connection classes are the real ones, for both
deployment types. Only the platform behind them is a stand-in, and it knows
which engines are up and which jobs each holds.
"""

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from graph_analytics_ai import gae_orchestrator
from graph_analytics_ai.engine_lease import EngineLease
from graph_analytics_ai.gae_connection import get_gae_connection
from graph_analytics_ai.gae_orchestrator import (
    AnalysisConfig,
    AnalysisStatus,
    GAEOrchestrator,
)
from tests.engine_platform_fake import EnginePlatform

COMPLETED = AnalysisStatus.COMPLETED


@pytest.fixture
def platform(monkeypatch):
    real_sleep = time.sleep
    monkeypatch.setattr(time, "sleep", lambda s: real_sleep(min(s, 0.001)))
    db = MagicMock()
    db.collection.return_value.count.return_value = 1
    db.collection.return_value.all.side_effect = lambda **_: iter(
        {
            "id": f"v/{n}",
            "rank": 0.5,
            "centrality": 0.5,
            "community": "v/1",
            "component": 1,
        }
        for n in range(2)
    )
    monkeypatch.setattr(gae_orchestrator, "get_db_connection", lambda: db)
    monkeypatch.delenv("GAE_AUTO_CLEANUP", raising=False)
    monkeypatch.delenv("GAE_AUTO_CLEANUP_EXISTING", raising=False)
    return EnginePlatform().install(monkeypatch)


# On top of the shared fixtures' settings, and undone before they are. With
# monkeypatch it would be undone after, which puts their values back for good.
SETTINGS = {"ARANGO_GRAPH_TOKEN": "token", "ARANGO_VERIFY_SSL": "true"}


@pytest.fixture
def amp(mock_env_amp):
    with patch.dict(os.environ, SETTINGS):
        yield


@pytest.fixture(params=["mock_env_amp", "mock_env_self_managed"])
def deployment(request):
    """Run the test against both deployment types."""
    request.getfixturevalue(request.param)
    with patch.dict(os.environ, SETTINGS):
        yield


def _config(name="ranks", algorithm="pagerank", **overrides):
    return AnalysisConfig(
        name=name,
        algorithm=algorithm,
        vertex_collections=["v"],
        edge_collections=["e"],
        target_collection="ranks",
        **overrides,
    )


@pytest.mark.usefixtures("deployment")
class TestOneAnalysisAtATime:
    @pytest.mark.parametrize("setting", [None, "true"])
    def test_an_engine_it_did_not_start_is_left_alone(
        self, platform, monkeypatch, capsys, setting
    ):
        if setting:  # the value the documentation used to recommend
            monkeypatch.setenv("GAE_AUTO_CLEANUP_EXISTING", setting)
        theirs = platform.add_engine("theirs")

        result = GAEOrchestrator().run_analysis(_config())

        assert result.status is COMPLETED
        assert result.engine_id in platform.started
        assert list(platform.engines) == [theirs]
        assert platform.engines[theirs] == {}  # no job of ours ran on it
        assert f"Engines already running: {theirs}" in capsys.readouterr().out

    def test_no_engine_can_be_started(self, platform):
        theirs = platform.add_engine("theirs")
        platform.refuse_start = True
        result = GAEOrchestrator().run_analysis(_config(max_retries=1))
        assert result.status is AnalysisStatus.FAILED
        assert list(platform.engines) == [theirs]
        assert platform.deleted == []

    def test_a_retry_gets_a_new_engine(self, platform):
        platform.fail_loads = 1
        result = GAEOrchestrator().run_analysis(_config())
        assert (result.status, result.retry_count) == (COMPLETED, 1)
        assert result.engine_id == platform.started[1]
        assert platform.deleted == platform.started

    def test_auto_cleanup_off_leaves_one_engine_not_one_per_analysis(self, platform):
        orchestrator = GAEOrchestrator()
        configs = [_config(auto_cleanup=False) for _ in range(3)]
        results = orchestrator.run_batch(configs)
        assert [r.status for r in results] == [COMPLETED] * 3
        assert list(platform.engines) == [results[-1].engine_id]

    def test_engines_that_cannot_be_listed_do_not_stop_the_run(
        self, platform, monkeypatch, capsys
    ):
        def unavailable(_gae):
            raise RuntimeError("503")

        monkeypatch.setattr(gae_orchestrator, "running_engines", unavailable)
        assert GAEOrchestrator().run_analysis(_config()).status is COMPLETED
        assert "Could not check for existing engines: 503" in capsys.readouterr().out


@pytest.mark.usefixtures("deployment")
class TestSharedEngineMode:
    def test_one_engine_until_shutdown(self, platform):
        orchestrator = GAEOrchestrator(reuse_engine=True)
        for config in (_config("a"), _config("b", engine_size="e32")):
            assert orchestrator.run_analysis(config).status is COMPLETED
        assert len(platform.started) == 1
        assert platform.deleted == []

        assert orchestrator.shutdown() is True
        assert platform.deleted == platform.started

    def test_a_retry_gets_a_new_engine_and_loads_the_graph_again(self, platform):
        orchestrator = GAEOrchestrator(reuse_engine=True)
        orchestrator.run_analysis(_config("a"))
        platform.fail_loads = 1
        # Other collections, so this one has to load a graph and hits the 503.
        other = _config("b")
        other.edge_collections = ["f"]
        assert orchestrator.run_analysis(other).status is COMPLETED
        # The first graph went with the first engine.
        again = orchestrator.run_analysis(_config("c"))
        assert (again.status, again.retry_count) == (COMPLETED, 0)
        assert list(platform.engines) == [platform.started[1]]


@pytest.mark.usefixtures("deployment")
class TestAnalysesRunningAtOnce:
    """What a workflow does by default: two analyses, one orchestrator."""

    def test_the_first_to_finish_leaves_the_engine_to_the_other(
        self, platform, monkeypatch
    ):
        theirs = platform.add_engine("theirs")
        connections = []

        def connect():
            time.sleep(0.001)  # long enough for the other thread to get here
            connections.append(get_gae_connection())
            return connections[-1]

        monkeypatch.setattr(gae_orchestrator, "get_gae_connection", connect)
        orchestrator = GAEOrchestrator()
        both_have_an_engine = threading.Barrier(2, timeout=10)
        first_is_done = threading.Event()
        load, run = orchestrator._load_graph, orchestrator._run_algorithm

        def load_together(result):
            both_have_an_engine.wait()
            load(result)

        def run_in_turn(result):
            if result.config.name == "second":
                assert first_is_done.wait(10)
            run(result)

        monkeypatch.setattr(orchestrator, "_load_graph", load_together)
        monkeypatch.setattr(orchestrator, "_run_algorithm", run_in_turn)

        # A retry would wait at the barrier for a partner that never comes.
        with ThreadPoolExecutor(2) as pool:
            second = pool.submit(
                orchestrator.run_analysis, _config("second", retry_on_failure=False)
            )
            first = pool.submit(
                orchestrator.run_analysis, _config("first", retry_on_failure=False)
            )
            assert first.result(30).status is COMPLETED, first.result().error_message
            assert platform.deleted == []
            first_is_done.set()
            assert second.result(30).status is COMPLETED, second.result().error_message

        assert len(connections) == 1
        assert len(platform.started) == 1
        assert list(platform.engines) == [theirs]


@pytest.mark.usefixtures("deployment")
class TestGraphsSharedByAnalysesRunningAtOnce:
    """A copy each ran the engine of a large graph out of memory."""

    def _run(self, orchestrator, configs, workers=2):
        with ThreadPoolExecutor(workers) as pool:
            results = list(pool.map(orchestrator.run_analysis, configs))
        assert [r.status for r in results] == [COMPLETED] * len(configs), [
            r.error_message for r in results
        ]
        return results

    def _hold_until(self, monkeypatch, orchestrator, name, event):
        """Keep the named analysis, and so its engine, until the event."""
        run = orchestrator._run_algorithm

        def held(result):
            if result.config.name == name:
                assert event.wait(10)
            run(result)

        monkeypatch.setattr(orchestrator, "_run_algorithm", held)

    def test_three_analyses_of_one_graph_load_it_once(self, platform, monkeypatch):
        platform.copies_that_fit = 2
        orchestrator = GAEOrchestrator()
        others_done = threading.Event()
        self._hold_until(monkeypatch, orchestrator, "pagerank", others_done)
        names = ("pagerank", "wcc", "scc")
        configs = [_config(n, algorithm=n, retry_on_failure=False) for n in names]
        with ThreadPoolExecutor(2) as pool:
            first, *others = [
                pool.submit(orchestrator.run_analysis, c) for c in configs
            ]
            results = [f.result(30) for f in others]
            others_done.set()
            results.append(first.result(30))

        assert [r.status for r in results] == [COMPLETED] * 3, [
            r.error_message for r in results
        ]
        assert len(platform.loads) == len(platform.started) == 1
        assert {r.graph_id for r in results} == {results[0].graph_id}
        assert {(r.vertex_count, r.edge_count) for r in results} == {(3, 4)}
        assert platform.engines == {}

    def test_no_job_is_started_while_an_algorithm_runs(self, platform):
        configs = [_config(str(n), retry_on_failure=False) for n in range(6)]
        self._run(GAEOrchestrator(), configs, workers=6)
        assert not platform.hung

    def test_no_engine_gets_more_than_two_different_graphs(self, platform, monkeypatch):
        platform.copies_that_fit = 2
        configs = []
        for name in "abcd":
            configs.append(_config(name, retry_on_failure=False))
            configs[-1].edge_collections = [name]

        self._run(GAEOrchestrator(), configs, workers=4)

        engines = [engine for engine, _ in platform.loads]
        assert len(engines) == 4
        assert max(engines.count(e) for e in platform.started) <= 2
        assert platform.engines == {}

    def test_shared_engine_mode_replaces_a_full_engine(self, platform):
        platform.copies_that_fit = 2
        orchestrator = GAEOrchestrator(reuse_engine=True)
        for name in ("a", "b", "a", "c"):
            config = _config(name, retry_on_failure=False)
            config.edge_collections = [name]
            assert orchestrator.run_analysis(config).status is COMPLETED
        first, second = platform.started
        assert platform.loads == [(first, ("a",)), (first, ("b",)), (second, ("c",))]
        assert platform.deleted == [first]
        orchestrator.shutdown()

    def test_after_a_failed_load_both_retry_on_one_new_engine(
        self, platform, monkeypatch
    ):
        platform.fail_loads = 1
        orchestrator = GAEOrchestrator()
        load, other_is_waiting = orchestrator._load_new_graph, threading.Semaphore(0)

        def log(message, *_):
            if "waiting for it" in message:
                other_is_waiting.release()

        def load_when_the_other_waits(result):
            assert other_is_waiting.acquire(timeout=10)
            return load(result)

        monkeypatch.setattr(orchestrator._engine, "_log", log)
        monkeypatch.setattr(orchestrator, "_load_new_graph", load_when_the_other_waits)
        results = self._run(orchestrator, [_config("a"), _config("b")])
        assert len(platform.started) == 2
        assert results[0].engine_id == results[1].engine_id == platform.started[-1]
        assert platform.loads == [(platform.started[-1], ("e",))]
        assert platform.engines == {}


@pytest.mark.usefixtures("deployment")
@pytest.mark.parametrize("heavy", ["betweenness", "label_propagation"])
class TestAlgorithmsThatNeedTheirOwnEngine:
    """Next to a second copy of a large graph, either one restarts the engine."""

    def test_it_runs(self, platform, heavy):
        config = _config(retry_on_failure=False, algorithm=heavy)
        result = GAEOrchestrator().run_analysis(config)
        assert result.status is COMPLETED, result.error_message
        assert platform.deleted == platform.started

    def test_at_once_with_others_each_heavy_one_is_alone(self, platform, heavy):
        orchestrator = GAEOrchestrator()
        names = ["pagerank", heavy, "pagerank", heavy]
        with ThreadPoolExecutor(4) as pool:
            results = list(
                pool.map(
                    lambda name: orchestrator.run_analysis(
                        _config(name, algorithm=name, retry_on_failure=False)
                    ),
                    names,
                )
            )

        assert [r.status for r in results] == [COMPLETED] * 4, [
            r.error_message for r in results
        ]
        used = [r.engine_id for r in results]
        assert used.count(used[1]) == used.count(used[3]) == 1
        assert platform.engines == {}

    def test_shared_engine_mode_replaces_the_engine_before_and_after(
        self, platform, heavy
    ):
        orchestrator = GAEOrchestrator(reuse_engine=True)
        used = []
        for name in ("pagerank", heavy, "pagerank", "pagerank"):
            result = orchestrator.run_analysis(
                _config(name, algorithm=name, retry_on_failure=False)
            )
            assert result.status is COMPLETED, result.error_message
            used.append(result.engine_id)

        assert used == [*platform.started, platform.started[2]]
        assert platform.deleted == platform.started[:2]
        assert orchestrator.shutdown() is True
        assert platform.engines == {}


@pytest.mark.usefixtures("amp")
class TestRefusingToStart:
    """``auto_cleanup_existing=False`` on Arango Managed Platform."""

    def test_refuses_while_another_engine_is_up(self, platform):
        theirs = platform.add_engine("theirs")
        with pytest.raises(RuntimeError, match=f"{theirs}.*Not started"):
            GAEOrchestrator().run_analysis(_config(auto_cleanup_existing=False))
        assert platform.started == platform.deleted == []

    def test_its_own_engine_is_not_another_engine(self, platform):
        orchestrator = GAEOrchestrator(reuse_engine=True)
        for name in "ab":
            config = _config(name, auto_cleanup_existing=False)
            assert orchestrator.run_analysis(config).status is COMPLETED
        assert platform.deleted == []


class _Connection:
    """Just enough of an AMP connection for the lease on its own."""

    def __init__(self):
        self.current_engine_id = None
        self.deployed, self.deleted = [], []
        self.fail_delete = False

    def list_engines(self):
        return []

    def deploy_engine(self, size_id, type_id):
        self.current_engine_id = f"eng-{len(self.deployed) + 1}"
        self.deployed.append(size_id)
        return {"id": self.current_engine_id}

    def delete_engine(self, engine_id):
        if self.fail_delete:
            raise RuntimeError("503")
        self.deleted.append(engine_id)


class TestEngineLease:
    @pytest.fixture
    def lease(self):
        self.messages = []
        return EngineLease(lambda message, level="INFO": self.messages.append(message))

    def _acquire_waits(self, lease, gae, size="e16", **kwargs):
        """Start acquire() in a thread and show that it is waiting."""
        got = SimpleNamespace(value=None)

        def acquire():
            got.value = lease.acquire(gae, size, "gral", **kwargs)

        thread = threading.Thread(target=acquire, daemon=True)
        thread.start()
        thread.join(0.2)
        assert thread.is_alive()
        return thread, got

    def test_a_retry_does_not_rejoin_the_engine_it_gave_up_on(self, lease):
        gae = _Connection()
        engine, _ = lease.acquire(gae, "e16", "gral")
        assert lease.acquire(gae, "e16", "gral") == (engine, False)

        lease.release(gae, engine, retire=True)
        thread, got = self._acquire_waits(lease, gae)
        assert gae.deleted == []  # the other analysis is still on it

        lease.release(gae, engine)
        thread.join(5)
        assert got.value == ("eng-2", True)
        assert gae.deleted == [engine]

    def test_an_analysis_that_needs_another_size_waits(self, lease):
        gae = _Connection()
        engine, _ = lease.acquire(gae, "e16", "gral")
        thread, got = self._acquire_waits(lease, gae, size="e64")
        lease.release(gae, engine)
        thread.join(5)
        assert got.value == ("eng-2", True)
        assert gae.deployed == ["e16", "e64"]

    def test_an_exclusive_analysis_waits_and_makes_others_wait(self, lease):
        gae = _Connection()
        engine, _ = lease.acquire(gae, "e16", "gral")
        thread, alone = self._acquire_waits(lease, gae, exclusive=True)
        lease.release(gae, engine, keep=True)
        thread.join(5)
        assert alone.value == ("eng-2", True)
        assert gae.deleted == [engine]  # used, so not good enough to keep

        thread, next_one = self._acquire_waits(lease, gae, reuse_idle=True)
        lease.release(gae, "eng-2")
        thread.join(5)
        assert next_one.value == ("eng-3", True)

    def test_only_its_own_engine_can_be_released(self, lease):
        gae = _Connection()
        lease.release(gae, "eng-other")
        lease.acquire(gae, "e16", "gral")
        lease.release(gae, "eng-other")
        assert gae.deleted == []

    def test_an_engine_that_never_became_ready_is_deleted(self, lease):
        gae = _Connection()
        deploy = gae.deploy_engine

        def time_out(**kwargs):
            deploy(**kwargs)
            raise TimeoutError("did not start")

        gae.deploy_engine = time_out
        with pytest.raises(TimeoutError):
            lease.acquire(gae, "e16", "gral")
        assert gae.deleted == ["eng-1"]

    def test_a_refused_start_does_not_delete_the_connections_last_engine(self, lease):
        gae = _Connection()
        gae.current_engine_id = "eng-other"
        gae.deploy_engine = MagicMock(side_effect=RuntimeError("503"))
        with pytest.raises(RuntimeError):
            lease.acquire(gae, "e16", "gral")
        assert gae.deleted == []

    def test_a_failed_delete_is_reported_and_does_not_block_the_next(self, lease):
        gae = _Connection()
        gae.fail_delete = True
        engine, _ = lease.acquire(gae, "e16", "gral")
        with pytest.raises(RuntimeError):
            lease.release(gae, engine)
        assert lease.acquire(gae, "e16", "gral") == ("eng-2", True)
        assert "MUST manually delete engine eng-1" in self.messages[-1]
        assert "gae_cleanup" in self.messages[-1]

    def test_a_graph_is_loaded_once_and_the_others_wait_for_it(self, lease):
        may_finish = threading.Event()
        loads = []

        def load():
            loads.append(1)
            assert may_finish.wait(5)
            return "g1"

        with ThreadPoolExecutor(3) as pool:
            futures = [pool.submit(lease.load_once, "graph", load, 5) for _ in range(3)]
            while sum("waiting for it" in m for m in self.messages) < 2:
                time.sleep(0.001)
            may_finish.set()
            assert [f.result(5) for f in futures] == ["g1"] * 3
        assert len(loads) == 1

    def test_a_failed_load_fails_those_waiting_and_the_next_tries_again(self, lease):
        may_fail = threading.Event()

        def fail():
            assert may_fail.wait(5)
            raise RuntimeError("503")

        never = MagicMock()
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(lease.load_once, "graph", fail, 5)
            while "graph" not in lease._graphs:
                time.sleep(0.001)
            second = pool.submit(lease.load_once, "graph", never, 5)
            while not self.messages:
                time.sleep(0.001)
            may_fail.set()
            for future in (first, second):
                with pytest.raises(RuntimeError, match="503"):
                    future.result(5)
        never.assert_not_called()
        assert lease.load_once("graph", lambda: "g2", 5) == "g2"

    def test_one_that_waited_too_long_does_not_disturb_the_load(self, lease):
        may_finish = threading.Event()
        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(
                lease.load_once, "graph", lambda: may_finish.wait(5) and "g1", 5
            )
            while "graph" not in lease._graphs:
                time.sleep(0.001)
            with pytest.raises(TimeoutError, match="timed out after 0.01s"):
                lease.load_once("graph", MagicMock(), 0.01)
            may_finish.set()
            assert first.result(5) == "g1"
        assert lease.load_once("graph", MagicMock(), 5) == "g1"

    def test_the_place_of_a_graph_is_taken_before_it_is_loaded(self, lease):
        gae = _Connection()
        engine, _ = lease.acquire(gae, "e16", "gral", graph="a")
        assert lease.acquire(gae, "e16", "gral", graph="b") == (engine, False)
        assert lease.acquire(gae, "e16", "gral", graph="a") == (engine, False)
        thread, got = self._acquire_waits(lease, gae, graph="c")
        for _ in range(3):
            lease.release(gae, engine)
        thread.join(5)
        assert got.value == ("eng-2", True)
