"""Database-backed tests for graph_analytics_ai.queries and for reading results.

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

from graph_analytics_ai.ai.execution.result_selector import ResultSelector
from graph_analytics_ai.ai.execution.totals import read_totals, totals_of_rows
from graph_analytics_ai.gae_orchestrator import ALGORITHM_RESULT_FIELDS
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


class TestGetTopInfluentialConnectedFields:
    """The helper must read what GAEOrchestrator writes.

    It read only ``pagerank_influence`` and ``component_id``, so a run with the
    default field names came back as an empty list.
    """

    @pytest.fixture
    def make_results(self, arango_db):
        created = []

        def make(rank_field, component_field):
            suffix = uuid.uuid4().hex[:8]
            pagerank, wcc = f"qt_pr_{suffix}", f"qt_cc_{suffix}"
            for name in (pagerank, wcc):
                arango_db.create_collection(name)
                created.append(name)
            # Vertex 4 ranks highest but sits alone in a smaller component.
            for i in range(ROWS):
                vertex_id = f"persons/{i}"
                arango_db.collection(pagerank).insert(
                    {"id": vertex_id, rank_field: (i + 1) / 10}
                )
                arango_db.collection(wcc).insert(
                    {"id": vertex_id, component_field: "small" if i == 4 else "big"}
                )
            return {"pagerank_collection": pagerank, "wcc_collection": wcc}

        yield make
        for name in created:
            arango_db.delete_collection(name, ignore_missing=True)

    def test_orchestrator_default_fields(self, arango_db, make_results):
        names = make_results(
            ALGORITHM_RESULT_FIELDS["pagerank"], ALGORITHM_RESULT_FIELDS["wcc"]
        )
        results = get_top_influential_connected(arango_db, **names, limit=2)
        assert [r["vertex_id"] for r in results] == ["persons/3", "persons/2"]
        # Output keys do not depend on the collection's field names.
        assert [r["pagerank_influence"] for r in results] == [0.4, 0.3]
        assert {r["component_id"] for r in results} == {"big"}

    def test_older_fields_still_work(self, arango_db, make_results):
        names = make_results("pagerank_influence", "component_id")
        results = get_top_influential_connected(arango_db, **names, limit=1)
        assert results[0]["vertex_id"] == "persons/3"

    def test_custom_fields(self, arango_db, make_results):
        names = make_results("pagerank_product_demand", "my_component")
        results = get_top_influential_connected(
            arango_db,
            **names,
            rank_field="pagerank_product_demand",
            component_field="my_component",
            min_influence=0.3,
        )
        assert [r["pagerank_influence"] for r in results] == [0.4, 0.3]

    def test_unknown_fields_raise_instead_of_returning_nothing(
        self, arango_db, make_results
    ):
        names = make_results("score", "component")
        with pytest.raises(ValueError, match=r"none of the result fields.*score"):
            get_top_influential_connected(arango_db, **names)

    def test_empty_collections_return_nothing(self, arango_db, make_results):
        names = make_results("rank", "component")
        for name in names.values():
            arango_db.collection(name).truncate()
        assert get_top_influential_connected(arango_db, **names) == []


class TestReadingStoredResults:
    """What a report is given: some rows, and the figures about all of them."""

    SIZES = {"a": 40, "b": 30, "c": 3, "d": 2, "e": 1, "f": 1}

    @pytest.fixture
    def stored(self, arango_db):
        name = f"qt_stored_{uuid.uuid4().hex[:8]}"
        rows = [
            {"id": f"n/{group}{i}", "component": group, "rank": (i + 1) / 100}
            for group, size in self.SIZES.items()
            for i in range(size)
        ]
        arango_db.create_collection(name).insert_many(rows)
        yield name, rows
        arango_db.delete_collection(name, ignore_missing=True)

    def test_rows_come_from_every_large_group(self, arango_db, stored):
        """The limit per group was applied to all groups together."""
        rows, _ = ResultSelector.select_results(
            arango_db,
            collection_name=stored[0],
            algorithm="wcc",
            limit=100,
            selection=None,
        )
        # 100 rows over 10 groups is 10 a group
        assert [r["component"] for r in rows] == [*"a" * 10, *"b" * 10, *"cccddef"]

    @pytest.mark.parametrize("algorithm", ["wcc", "pagerank"])
    def test_the_database_and_the_rows_give_the_same_figures(
        self, arango_db, stored, algorithm
    ):
        name, rows = stored
        read = read_totals(arango_db, name, algorithm)
        counted = totals_of_rows(rows, algorithm)
        assert read.nodes == counted.nodes == 77
        if algorithm == "wcc":
            assert read.sizes == counted.sizes
            assert sorted(read.largest) == sorted(counted.largest)
            assert read.groups_of_one == 2
        else:
            assert read.total == pytest.approx(counted.total)
            assert (read.lowest, read.highest) == (counted.lowest, counted.highest)

    def test_rows_without_a_value_are_not_counted(self, arango_db, stored):
        name, _ = stored
        arango_db.collection(name).insert({"id": "n/other", "rank": None})
        assert read_totals(arango_db, name, "wcc").nodes == 77
        assert read_totals(arango_db, name, "betweenness") is None
