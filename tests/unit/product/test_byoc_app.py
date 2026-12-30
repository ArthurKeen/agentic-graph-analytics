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

    from graph_analytics_ai.product.service import ProductService

    return TestClient(
        create_byoc_app(tmp_path, service=ProductService(FakeProductRepository()))
    )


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
