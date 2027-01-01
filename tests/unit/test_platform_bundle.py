"""The platform bundle carries everything a deployed run needs (FR-31a).

Builds a real bundle with ``scripts/platform/package.sh`` and reads its settings
back the way the container does. The platform injects nothing but PORT, so a
setting missing here is missing in production.
"""

import os
import re
import runpy
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from graph_analytics_ai.config import DeploymentMode, GAEConfig

pytest.importorskip("fastapi")

from graph_analytics_ai.product.fastapi_app import (  # noqa: E402
    _resolve_enable_supervisor,
)

REPO = Path(__file__).resolve().parents[2]
SETTINGS = ("AGA_ENABLE_AGENTIC_SUPERVISOR", "GAE_DEPLOYMENT_MODE")

pytestmark = pytest.mark.skipif(
    not (shutil.which("bash") and shutil.which("rsync")),
    reason="package.sh needs bash and rsync",
)


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    """An unpacked bundle, built from a tree with a stub package and frontend."""
    tree = tmp_path_factory.mktemp("tree")
    shutil.copytree(REPO / "scripts" / "platform", tree / "scripts" / "platform")
    shutil.copy(REPO / "arango-byoc.toml", tree)
    (tree / "graph_analytics_ai").mkdir()
    (tree / "graph_analytics_ai" / "__init__.py").touch()
    out = tree / "frontend" / "out"
    (out / "workspace").mkdir(parents=True)
    (out / "_next").mkdir()
    (out / "index.html").touch()
    (out / "workspace" / "index.html").touch()
    # A developer's machine, whose own settings must not reach the platform.
    (tree / ".env").write_text(
        "ARANGO_ENDPOINT=https://db.example.test:8529\n"
        "ARANGO_USER=someone\n"
        "ARANGO_PASSWORD=not-a-real-password\n"
        "GAE_DEPLOYMENT_MODE=amp\n"
        "AGA_ENABLE_AGENTIC_SUPERVISOR=0\n"
    )
    tarball = tree / "bundle.tar.gz"
    subprocess.run(
        ["bash", "scripts/platform/package.sh", str(tarball), "--skip-frontend"],
        cwd=tree,
        env={"PATH": os.environ["PATH"]},
        check=True,
        capture_output=True,
        text=True,
    )
    unpacked = tmp_path_factory.mktemp("bundle")
    with tarfile.open(tarball) as archive:
        archive.extractall(unpacked)
    return unpacked


@pytest.fixture
def container_env(bundle, monkeypatch):
    """The environment after the bundle's own entrypoint has loaded its .env."""
    for line in (bundle / ".env").read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            # setenv first, so monkeypatch removes what the entrypoint sets.
            key = line.partition("=")[0]
            monkeypatch.setenv(key, "")
            monkeypatch.delenv(key)
    for key in SETTINGS:
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)
    # Keep a developer's repo .env out of the check.
    monkeypatch.setattr("graph_analytics_ai.config.load_env_vars", lambda: None)
    entrypoint = runpy.run_path(str(bundle / "entrypoint"), run_name="entrypoint")
    entrypoint["_load_dotenv_into_environ"]()


def test_it_is_built_for_the_address_it_is_deployed_to(bundle):
    settings = (REPO / "arango-byoc.toml").read_text()
    name = re.search(r'^instance\s*=\s*"([^"]+)"', settings, re.M).group(1)
    prefix = f"SERVICE_URL_PATH_PREFIX=/_service/uds/_global/{name}"
    assert prefix in (bundle / ".env").read_text().splitlines()


def test_runs_are_executed(container_env):
    assert _resolve_enable_supervisor(None) is True


def test_the_engine_api_is_the_self_managed_one(container_env):
    assert GAEConfig().deployment_mode is DeploymentMode.SELF_MANAGED


def test_parallel_runs_can_call_openrouter_and_reports_have_charts(bundle):
    names = [
        line.split(">")[0].strip()
        for line in (bundle / "requirements.txt").read_text().splitlines()
    ]

    assert {"aiohttp", "plotly"} <= set(names)


def test_the_deploy_check_refuses_a_bundle_without_the_settings(bundle):
    tomllib = pytest.importorskip("tomllib")
    config = tomllib.loads((REPO / "arango-byoc.toml").read_text())
    required = {rule["key"]: rule["equals"] for rule in config["env-rules"]}
    baked = dict(
        line.split("=", 1)
        for line in (bundle / ".env").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )

    assert set(SETTINGS) <= set(required)
    assert {key: baked.get(key) for key in required} == required
