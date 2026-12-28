"""Tests for the OASIS token helper and its wiring into GAEManager.

``oasisctl`` is replaced by a shell script placed first on PATH, so the real
subprocess call runs without credentials or a network. The autouse fixture
in ``tests/conftest.py`` points the cache at a temporary directory.
"""

import base64
import io
import json
import os
import stat
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
import requests

from graph_analytics_ai.auth import oasis_token_helper as helper_mod
from graph_analytics_ai.auth.oasis_token_helper import TokenError, TokenHelper
from graph_analytics_ai.config import GAEConfig
from graph_analytics_ai.gae_connection import GAEManager

REPO_ROOT = Path(__file__).resolve().parent.parent
TOKEN_VARS = (
    "ARANGO_GRAPH_TOKEN",
    "OASIS_TOKEN",
    "ARANGO_GRAPH_API_KEY_ID",
    "ARANGO_GRAPH_API_KEY_SECRET",
    "OASIS_KEY_ID",
    "OASIS_KEY_SECRET",
)


def make_jwt(exp: float) -> str:
    def part(obj):
        raw = json.dumps(obj).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    return f"{part({'alg': 'none'})}.{part({'exp': exp})}.sig"


class FakeOasisctl:
    """A shell-script oasisctl that records its arguments."""

    def __init__(self, bin_dir: Path, monkeypatch):
        self.log = bin_dir / "calls.log"
        script = bin_dir / "oasisctl"
        script.write_text(
            "#!/bin/sh\n"
            'echo "$@" >> "$FAKE_OASISCTL_LOG"\n'
            'if [ -n "$FAKE_OASISCTL_STDERR" ]; then echo "$FAKE_OASISCTL_STDERR" >&2; fi\n'
            'if [ "${FAKE_OASISCTL_EXIT:-0}" != "0" ]; then exit "$FAKE_OASISCTL_EXIT"; fi\n'
            'echo "$FAKE_OASISCTL_TOKEN"\n'
        )
        script.chmod(0o755)
        self._mp = monkeypatch
        monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.setenv("FAKE_OASISCTL_LOG", str(self.log))
        self.set(token="minted-token")

    def set(self, token: str = "", exit_code: int = 0, stderr: str = "") -> None:
        self._mp.setenv("FAKE_OASISCTL_TOKEN", token)
        self._mp.setenv("FAKE_OASISCTL_EXIT", str(exit_code))
        self._mp.setenv("FAKE_OASISCTL_STDERR", stderr)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []


@pytest.fixture
def clean_env(monkeypatch):
    for name in TOKEN_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(helper_mod, "_warned_legacy", set())
    return monkeypatch


@pytest.fixture
def keys(clean_env):
    clean_env.setenv("ARANGO_GRAPH_API_KEY_ID", "kid")
    clean_env.setenv("ARANGO_GRAPH_API_KEY_SECRET", "ksecret")


@pytest.fixture
def fake(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    return FakeOasisctl(bin_dir, monkeypatch)


@pytest.fixture
def cache_dir():
    return Path(os.environ["OASIS_TOKEN_CACHE_DIR"])


def write_cache(cache_dir: Path, **data) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "token.json").write_text(json.dumps(data))


# --- --quiet must print the token and nothing else ------------------------------


def run_cli(args, tmp_path, extra_env=None, script=None):
    env = dict(os.environ)
    # Empty, not unset: load_dotenv never overrides a variable that is present,
    # so a developer's .env cannot leak a real token or key into the run.
    env.update({name: "" for name in TOKEN_VARS})
    env.update(
        {
            "ARANGO_GRAPH_API_KEY_ID": "kid",
            "ARANGO_GRAPH_API_KEY_SECRET": "ksecret",
            "PYTHONPATH": str(REPO_ROOT),
        }
    )
    env.update(extra_env or {})
    cmd = [sys.executable]
    cmd += (
        [str(script)]
        if script
        else ["-m", "graph_analytics_ai.auth.oasis_token_helper"]
    )
    return subprocess.run(
        cmd + args,
        cwd=tmp_path,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
    )


class TestQuietOutput:
    def test_cached_token_is_the_whole_of_stdout(self, tmp_path, cache_dir, fake):
        TokenHelper(key_id="kid").cache_token("cached-token")

        result = run_cli(["--quiet"], tmp_path)

        assert result.returncode == 0, result.stderr
        assert result.stdout == "cached-token\n"
        assert fake.calls() == []

    def test_minted_token_is_the_whole_of_stdout(self, tmp_path, cache_dir, fake):
        result = run_cli(["--quiet"], tmp_path)

        assert result.returncode == 0, result.stderr
        assert result.stdout == "minted-token\n"
        assert fake.calls() == ["login --key-id kid --key-secret ksecret"]
        assert TokenHelper(key_id="kid").get_cached_token() == "minted-token"

    def test_failure_leaves_stdout_empty_and_explains_on_stderr(self, tmp_path, fake):
        fake.set(exit_code=1, stderr="x509: certificate signed by unknown authority")

        result = run_cli(["--quiet"], tmp_path)

        assert result.returncode == 1
        assert result.stdout == ""
        assert "x509" in result.stderr
        assert "SSL_CERT_FILE" in result.stderr

    def test_old_script_path_runs_the_package_helper(self, tmp_path, cache_dir, fake):
        TokenHelper(key_id="kid").cache_token("cached-token")

        result = run_cli(
            ["--quiet"],
            tmp_path,
            script=REPO_ROOT / "scripts" / "oasis_token_helper.py",
        )

        assert result.returncode == 0, result.stderr
        assert result.stdout == "cached-token\n"


# --- names ------------------------------------------------------------------------


class TestEnvironmentNames:
    def test_mints_with_the_names_gaemanager_reads(self, keys, fake):
        assert TokenHelper().mint_token() == "minted-token"
        assert fake.calls() == ["login --key-id kid --key-secret ksecret"]

    def test_legacy_key_names_still_work_with_a_warning(self, clean_env, fake, caplog):
        clean_env.setenv("OASIS_KEY_ID", "old-id")
        clean_env.setenv("OASIS_KEY_SECRET", "old-secret")

        with caplog.at_level("WARNING", logger=helper_mod.__name__):
            TokenHelper().mint_token()

        assert fake.calls() == ["login --key-id old-id --key-secret old-secret"]
        assert "OASIS_KEY_ID is deprecated" in caplog.text

    def test_current_token_name_wins_over_the_legacy_one(self, keys, fake, monkeypatch):
        monkeypatch.setenv("OASIS_TOKEN", "old-token")
        monkeypatch.setenv("ARANGO_GRAPH_TOKEN", "new-token")

        assert TokenHelper().get_or_refresh_token() == "new-token"

    def test_legacy_token_name_is_read(self, keys, fake, monkeypatch):
        monkeypatch.setenv("OASIS_TOKEN", "old-token")

        assert TokenHelper().get_or_refresh_token() == "old-token"
        assert fake.calls() == []

    def test_expired_env_token_is_skipped(self, keys, fake, monkeypatch):
        monkeypatch.setenv("ARANGO_GRAPH_TOKEN", make_jwt(time.time() - 60))

        assert TokenHelper().get_or_refresh_token() == "minted-token"

    def test_missing_keys_name_the_variables(self, clean_env, fake):
        with pytest.raises(TokenError, match="ARANGO_GRAPH_API_KEY_ID"):
            TokenHelper().mint_token()

    def test_oasisctl_missing(self, keys, tmp_path, monkeypatch):
        empty = tmp_path / "empty-bin"
        empty.mkdir()
        monkeypatch.setenv("PATH", str(empty))

        with pytest.raises(TokenError, match="oasisctl not found"):
            TokenHelper().mint_token()


# --- the cache ----------------------------------------------------------------------


class TestCache:
    def test_cache_file_is_private(self, keys, cache_dir):
        TokenHelper().cache_token("t")

        mode = stat.S_IMODE((cache_dir / "token.json").stat().st_mode)
        assert mode == 0o600

    def test_token_for_another_api_key_is_ignored(self, keys, cache_dir):
        TokenHelper(key_id="someone-else").cache_token("theirs")

        assert TokenHelper().get_cached_token() is None

    def test_expiry_comes_from_the_token_not_the_cache_age(self, keys, cache_dir):
        old = (datetime.now() - timedelta(hours=30)).isoformat()
        good = make_jwt(time.time() + 10 * 3600)
        write_cache(cache_dir, token=good, created_at=old)
        assert TokenHelper().get_cached_token() == good

        nearly_dead = make_jwt(time.time() + 30 * 60)
        write_cache(cache_dir, token=nearly_dead, created_at=datetime.now().isoformat())
        assert TokenHelper().get_cached_token() is None

    def test_cache_written_by_the_old_helper_is_read(self, keys, cache_dir):
        created = datetime.now() - timedelta(hours=2)
        write_cache(
            cache_dir,
            token="legacy",
            created_at=created.isoformat(),
            expires_at=(created + timedelta(hours=24)).isoformat(),
        )
        assert TokenHelper().get_cached_token() == "legacy"

        created = datetime.now() - timedelta(hours=23, minutes=30)
        write_cache(cache_dir, token="legacy", created_at=created.isoformat())
        assert TokenHelper().get_cached_token() is None

    def test_corrupt_cache_is_ignored(self, keys, cache_dir):
        cache_dir.mkdir(parents=True)
        (cache_dir / "token.json").write_text("{not json")

        assert TokenHelper().get_cached_token() is None


# --- prompting ----------------------------------------------------------------------


class TestPrompting:
    def test_library_default_never_reads_stdin(self, keys, fake, monkeypatch):
        fake.set(exit_code=1, stderr="boom")

        class NoInput:
            def readline(self):
                raise AssertionError("library code read from stdin")

        monkeypatch.setattr(sys, "stdin", NoInput())

        assert TokenHelper().get_or_refresh_token() is None

    def test_pasted_token_is_cached_and_prompts_stay_off_stdout(
        self, keys, fake, monkeypatch, capsys
    ):
        fake.set(exit_code=1, stderr="boom")
        monkeypatch.setattr(sys, "stdin", io.StringIO("y\npasted-token\n"))

        token = TokenHelper().get_or_refresh_token(interactive=True)

        assert token == "pasted-token"
        assert TokenHelper().get_cached_token() == "pasted-token"
        out, err = capsys.readouterr()
        assert out == ""
        assert "Paste your token" in err


# --- GAEManager uses the helper -------------------------------------------------------


@pytest.fixture
def amp_config():
    config = {
        "deployment_mode": "amp",
        "api_key_id": "kid",
        "api_key_secret": "ksecret",
        "deployment_url": "https://test.arangodb.cloud",
        "gae_port": "8829",
        "access_token": "",
    }
    with patch("graph_analytics_ai.gae_connection.get_gae_config", return_value=config):
        yield config


class TestGAEManagerWiring:
    def test_uses_the_cached_token_without_running_oasisctl(
        self, keys, fake, amp_config
    ):
        TokenHelper().cache_token("cached-token")

        manager = GAEManager()

        assert manager.access_token == "cached-token"
        assert fake.calls() == []

    def test_mints_once_and_shares_it_through_the_cache(self, keys, fake, amp_config):
        first = GAEManager()
        second = GAEManager()

        assert first.access_token == second.access_token == "minted-token"
        assert len(fake.calls()) == 1

    def test_env_token_expiry_comes_from_the_token(self, keys, fake, amp_config):
        amp_config["access_token"] = make_jwt(time.time() - 60)
        assert GAEManager()._is_token_expired() is True

        amp_config["access_token"] = make_jwt(time.time() + 10 * 3600)
        manager = GAEManager()
        manager.token_created_at = datetime.now() - timedelta(hours=25)
        assert manager._is_token_expired() is False

    def test_refresh_adopts_a_newer_cached_token(self, keys, fake, amp_config):
        manager = GAEManager()
        assert fake.calls() == ["login --key-id kid --key-secret ksecret"]
        TokenHelper().cache_token("refreshed-elsewhere")

        manager._refresh_token()

        assert manager.access_token == "refreshed-elsewhere"
        assert len(fake.calls()) == 1

    def test_refresh_mints_when_the_cache_holds_the_current_token(
        self, keys, fake, amp_config
    ):
        manager = GAEManager()
        fake.set(token="second-token")

        manager._refresh_token()

        assert manager.access_token == "second-token"
        assert TokenHelper().get_cached_token() == "second-token"

    def test_oasisctl_failure_raises_with_its_message(self, keys, fake, amp_config):
        fake.set(exit_code=1, stderr="permission denied")

        with pytest.raises(RuntimeError, match="permission denied"):
            GAEManager()


def test_gae_config_accepts_the_legacy_key_names(clean_env):
    clean_env.setenv("GAE_DEPLOYMENT_MODE", "amp")
    clean_env.setenv("ARANGO_ENDPOINT", "https://test.arangodb.cloud:8529")
    clean_env.setenv("OASIS_KEY_ID", "old-id")
    clean_env.setenv("OASIS_KEY_SECRET", "old-secret")

    with patch("graph_analytics_ai.config.load_env_vars"):
        config = GAEConfig()

    assert (config.api_key_id, config.api_key_secret) == ("old-id", "old-secret")


class TestTokenOnlyMode:
    """AMP mode with a token and no API key.

    ``GAEManager()`` runs unpatched except for ``.env``, so ``GAEConfig``, which
    is what used to refuse, is covered too.
    """

    @pytest.fixture(autouse=True)
    def amp_env(self, clean_env, fake):
        clean_env.setenv("GAE_DEPLOYMENT_MODE", "amp")
        clean_env.setenv("ARANGO_ENDPOINT", "https://test.arangodb.cloud:8529")
        with patch("graph_analytics_ai.config.load_env_vars"):
            yield

    def _manager(self, monkeypatch, expires_in):
        token = make_jwt(time.time() + expires_in)
        monkeypatch.setenv("ARANGO_GRAPH_TOKEN", token)
        return GAEManager(), token

    def test_env_token_is_enough(self, monkeypatch, fake):
        manager, token = self._manager(monkeypatch, 10 * 3600)
        manager._ensure_token_valid()
        assert manager.access_token == token
        assert fake.calls() == []

    def test_cached_token_is_enough(self, fake):
        # Pasted into the CLI helper on a machine where oasisctl fails.
        TokenHelper().cache_token("pasted")
        assert GAEManager().access_token == "pasted"
        assert fake.calls() == []

    def test_no_token_source_names_the_options(self):
        with pytest.raises(ValueError) as e:
            GAEManager()
        for name in TOKEN_VARS[0], TOKEN_VARS[2], TOKEN_VARS[3]:
            assert name in str(e.value)

    def test_half_a_key_pair_names_only_the_missing_half(self, monkeypatch):
        monkeypatch.setenv("ARANGO_GRAPH_API_KEY_ID", "kid")
        with pytest.raises(ValueError) as e:
            GAEManager()
        assert "not set: ARANGO_GRAPH_API_KEY_SECRET." in str(e.value)

    def test_token_is_used_through_its_last_hour_with_one_warning(
        self, monkeypatch, capsys
    ):
        # Inside the renewal window, where a renewable token would be replaced.
        manager, token = self._manager(monkeypatch, 1800)
        manager._ensure_token_valid()
        manager._ensure_token_valid()
        assert manager.access_token == token
        assert capsys.readouterr().out.count("no API key to renew it with") == 1

    def test_expired_token_explains_what_to_do(self, monkeypatch):
        manager, _ = self._manager(monkeypatch, -60)
        with pytest.raises(TokenError, match="Set a new ARANGO_GRAPH_TOKEN"):
            manager._ensure_token_valid()

    def test_token_of_unknown_age_is_left_to_the_server(self, monkeypatch):
        monkeypatch.setenv("ARANGO_GRAPH_TOKEN", "opaque")
        manager = GAEManager()
        manager.token_created_at = datetime.now() - timedelta(hours=25)
        manager._ensure_token_valid()
        assert manager.access_token == "opaque"

    def test_newer_cached_token_replaces_one_about_to_expire(self, monkeypatch):
        manager, _ = self._manager(monkeypatch, 1800)
        TokenHelper().cache_token("newer")
        manager._ensure_token_valid()
        assert manager.access_token == "newer"

    def test_refused_token_explains_what_to_do(self, monkeypatch):
        manager, _ = self._manager(monkeypatch, 10 * 3600)
        response = requests.Response()
        response.status_code = 401
        with patch("graph_analytics_ai.gae_connection.requests.get") as get:
            get.return_value = response
            with pytest.raises(TokenError, match="was refused"):
                manager.list_engines()

    def test_absent_keys_are_not_shown_as_masked(self, monkeypatch):
        monkeypatch.setenv("ARANGO_GRAPH_TOKEN", "t")
        shown = GAEConfig().to_dict()
        assert (shown["api_key_id"], shown["access_token"]) == ("", "***MASKED***")
