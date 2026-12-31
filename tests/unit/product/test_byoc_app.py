"""The single-process app serves pages a browser will not hold on to (NFR-21)."""

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from graph_analytics_ai.product.byoc_app import create_byoc_app  # noqa: E402

from test_service import FakeProductRepository  # noqa: E402


@pytest.fixture
def client(tmp_path):
    (tmp_path / "workspace").mkdir()
    (tmp_path / "index.html").write_text("<p>home</p>")
    (tmp_path / "workspace" / "index.html").write_text("<p>workspace</p>")
    hashed = tmp_path / "_next" / "static" / "css"
    hashed.mkdir(parents=True)
    (hashed / "abc123.css").write_text("a{}")

    from graph_analytics_ai.product.models import Workspace
    from graph_analytics_ai.product.service import ProductService

    repository = FakeProductRepository()
    repository.create_workspace(
        Workspace(
            workspace_id="w1",
            customer_name="Demo",
            project_name="Graph",
            environment="dev",
        )
    )
    return TestClient(create_byoc_app(tmp_path, service=ProductService(repository)))


@pytest.mark.parametrize("path", ["/", "/workspace/", "/index.html"])
def test_pages_are_checked_on_every_load(client, path):
    response = client.get(path)

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"


def test_an_unchanged_page_costs_a_304_that_repeats_the_policy(client):
    etag = client.get("/workspace/").headers["etag"]
    response = client.get("/workspace/", headers={"If-None-Match": etag})

    assert response.status_code == 304
    assert response.headers["cache-control"] == "no-cache"


def test_hashed_assets_are_kept(client):
    response = client.get("/_next/static/css/abc123.css")

    assert "immutable" in response.headers["cache-control"]


OVERVIEW = "/api/workspaces/w1/overview"


def test_a_page_from_before_the_cache_policy_is_evicted(client):
    """It never asks for the page again, so its API call has to carry it."""
    response = client.get(OVERVIEW)

    assert response.status_code == 200
    assert response.headers["clear-site-data"] == '"cache"'


def test_current_pages_keep_their_cache(client):
    response = client.get(OVERVIEW, headers={"X-AGA-UI": "1"})

    assert "clear-site-data" not in response.headers


def test_no_other_reply_clears_the_cache(client):
    for path in ("/", "/api/workspaces/w1/health", "/healthz"):
        assert "clear-site-data" not in client.get(path).headers
