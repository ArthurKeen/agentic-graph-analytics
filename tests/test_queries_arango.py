"""Database-backed tests for graph_analytics_ai.queries.

The mocked tests in ``test_queries.py`` cannot catch invalid AQL: the mock
never parses the query, so a ``LIMIT`` placed after the top-level ``RETURN``
(a syntax error on every ArangoDB version) passed them for as long as it
existed. These tests run the generated queries on a real server.

They skip when ``ARANGO_TEST_URL`` is unset; CI sets it and fails the build if
they skip (see ``.github/workflows/ci.yml``).
"""

import os
import uuid

import pytest
from arango import ArangoClient

from graph_analytics_ai.queries import (
    cross_reference_results,
    get_results_with_details,
    get_top_influential_connected,
)

pytestmark = pytest.mark.skipif(
    not os.getenv("ARANGO_TEST_URL"), reason="ArangoDB test instance not configured"
)

# Five joined rows, so a limit of 2 is distinguishable from "no limit".
ROWS = 5


@pytest.fixture(scope="module")
def arango_db():
    client = ArangoClient(hosts=os.getenv("ARANGO_TEST_URL", "http://localhost:8529"))
    db = client.db(
        os.getenv("ARANGO_TEST_DB", "_system"),
        username=os.getenv("ARANGO_TEST_USERNAME", "root"),
        password=os.getenv("ARANGO_TEST_PASSWORD", "test"),
    )
    yield db
    client.close()


@pytest.fixture(scope="module")
def collections(arango_db):
    """Vertex, PageRank and WCC result collections with ROWS joined entries.

    Names are unique per run so a shared test database is never clobbered.
    """
    suffix = uuid.uuid4().hex[:8]
    names = {
        "vertices": f"qt_persons_{suffix}",
        "pagerank": f"qt_pagerank_{suffix}",
        "wcc": f"qt_wcc_{suffix}",
    }
    for name in names.values():
        arango_db.create_collection(name)

    for i in range(ROWS):
        vertex_id = f"{names['vertices']}/{i}"
        arango_db.collection(names["vertices"]).insert(
            {"_key": str(i), "name": f"person-{i}"}
        )
        arango_db.collection(names["pagerank"]).insert(
            {"id": vertex_id, "pagerank_influence": (i + 1) / 10}
        )
        arango_db.collection(names["wcc"]).insert(
            {"id": vertex_id, "component_id": "comp-a"}
        )

    yield names

    for name in names.values():
        arango_db.delete_collection(name, ignore_missing=True)


class TestCrossReferenceResultsLimit:
    def test_limit_is_applied(self, arango_db, collections):
        results = cross_reference_results(
            arango_db, collections["pagerank"], collections["wcc"], limit=2
        )
        assert len(results) == 2

    def test_no_limit_returns_every_joined_row(self, arango_db, collections):
        results = cross_reference_results(
            arango_db, collections["pagerank"], collections["wcc"]
        )
        assert len(results) == ROWS

    def test_limit_combines_with_filters(self, arango_db, collections):
        # Four rows have influence >= 0.2; the limit must cut that to 3.
        results = cross_reference_results(
            arango_db,
            collections["pagerank"],
            collections["wcc"],
            filter1="r1.pagerank_influence >= 0.2",
            filter2="r2_inner.component_id == 'comp-a'",
            limit=3,
        )
        assert len(results) == 3
        assert all(r["result1"]["pagerank_influence"] >= 0.2 for r in results)


class TestGetResultsWithDetailsLimit:
    def test_limit_is_applied(self, arango_db, collections):
        results = get_results_with_details(
            arango_db,
            collections["pagerank"],
            vertex_collection=collections["vertices"],
            fields=["name"],
            limit=2,
        )
        assert len(results) == 2
        assert all(r["name"].startswith("person-") for r in results)

    def test_no_limit_returns_every_row(self, arango_db, collections):
        results = get_results_with_details(
            arango_db,
            collections["pagerank"],
            vertex_collection=collections["vertices"],
            fields=["name"],
        )
        assert len(results) == ROWS


class TestGetTopInfluentialConnectedLimit:
    """Already correct; pinned so the three helpers stay consistent."""

    def test_limit_is_applied_in_rank_order(self, arango_db, collections):
        results = get_top_influential_connected(
            arango_db,
            pagerank_collection=collections["pagerank"],
            wcc_collection=collections["wcc"],
            component_id="comp-a",
            limit=2,
        )
        assert [r["pagerank_influence"] for r in results] == [0.5, 0.4]
