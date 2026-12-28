"""Database-backed tests for graph_analytics_ai.export.

The mocked tests in ``test_export.py`` cannot catch invalid AQL: the mock never
parses the query. Every default export query was invalid for as long as those
tests passed: ``RETURN *``, ``{vertex_id: r.id, *, , FullName: ...}`` and a
doubled comma in the JSON join. These tests run the generated queries on a
real server and read back the files written.

They skip when ``ARANGO_TEST_URL`` is unset; CI sets it and fails the build if
they skip (see ``.github/workflows/ci.yml``).
"""

import csv
import json
import os
import uuid

import pytest
from arango import ArangoClient

from graph_analytics_ai.export import export_results_to_csv, export_results_to_json

pytestmark = pytest.mark.skipif(
    not os.getenv("ARANGO_TEST_URL"), reason="ArangoDB test instance not configured"
)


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
    """A vertex collection and a PageRank-style result collection.

    Rows: two results keyed by full ``_id``, one by bare key (resolved through
    ``vertex_collection``), and one whose vertex does not exist. The last also
    carries a field the others lack, so CSV rows do not share keys.

    ``others`` holds a vertex under the same key ``a`` as ``vertices``, so a
    full ``_id`` resolved through the wrong collection is visible.
    """
    suffix = uuid.uuid4().hex[:8]
    names = {
        "vertices": f"xt_persons_{suffix}",
        "others": f"xt_others_{suffix}",
        "results": f"xt_pagerank_{suffix}",
    }
    for name in names.values():
        arango_db.create_collection(name)

    v = arango_db.collection(names["vertices"])
    for key, full_name, count in (("a", "Ada", 3), ("b", "Bob", 5), ("c", "Cy", 7)):
        v.insert(
            {
                "_key": key,
                "NameEx": {"GdValue": {"FullName": full_name}},
                "stats": {"count": count},
            }
        )
    arango_db.collection(names["others"]).insert(
        {"_key": "a", "NameEx": {"GdValue": {"FullName": "Other-A"}}}
    )
    r = arango_db.collection(names["results"])
    r.insert({"_key": "1", "id": f"{names['vertices']}/a", "rank": 0.4})
    r.insert({"_key": "2", "id": f"{names['vertices']}/b", "rank": 0.3})
    r.insert({"_key": "3", "id": "c", "rank": 0.2})
    r.insert({"_key": "4", "id": f"{names['vertices']}/gone", "rank": 0.1, "note": "x"})

    yield names

    for name in names.values():
        arango_db.delete_collection(name, ignore_missing=True)


def _read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        return header, [dict(zip(header, row)) for row in reader]


def _by_rank(rows):
    return {row["rank"]: row for row in rows}


class TestCSVExport:
    def test_default_exports_every_row_and_field(
        self, arango_db, collections, tmp_path
    ):
        out = tmp_path / "all.csv"
        assert export_results_to_csv(arango_db, collections["results"], out) == 4

        header, rows = _read_csv(out)
        assert {"_key", "id", "rank", "note"} <= set(header)
        # A row without "note" leaves the cell empty instead of failing.
        assert _by_rank(rows)["0.4"]["note"] == ""
        assert _by_rank(rows)["0.1"]["note"] == "x"

    def test_fields_select_columns_in_the_order_given(
        self, arango_db, collections, tmp_path
    ):
        out = tmp_path / "fields.csv"
        export_results_to_csv(
            arango_db, collections["results"], out, fields=["rank", "id"]
        )

        header, rows = _read_csv(out)
        assert header == ["rank", "id"]
        assert len(rows) == 4

    def test_join_adds_vertex_fields_by_last_segment(
        self, arango_db, collections, tmp_path
    ):
        out = tmp_path / "join.csv"
        export_results_to_csv(
            arango_db,
            collections["results"],
            out,
            fields=["rank"],
            join_vertex=True,
            vertex_collection=collections["vertices"],
            # "count" is an AQL keyword: as an unquoted object key it would be
            # a syntax error, so this pins that names are bound, not pasted.
            vertex_fields=["NameEx.GdValue.FullName", "stats.count"],
        )

        header, rows = _read_csv(out)
        assert header == ["vertex_id", "rank", "FullName", "count"]
        rows = _by_rank(rows)
        assert rows["0.4"]["FullName"] == "Ada"
        assert rows["0.4"]["count"] == "3"
        assert rows["0.4"]["vertex_id"] == f"{collections['vertices']}/a"
        # A bare-key id is resolved in vertex_collection.
        assert rows["0.2"]["FullName"] == "Cy"
        # A missing vertex yields empty cells, not a failed export.
        assert rows["0.1"]["FullName"] == ""

    def test_full_id_wins_over_vertex_collection(
        self, arango_db, collections, tmp_path
    ):
        # vertex_collection is only for bare keys. A full _id must not be
        # re-rooted in it: ArangoDB resolves "others/xt_persons_.../a" to
        # others/a, which would silently join the wrong vertex.
        out = tmp_path / "other.csv"
        export_results_to_csv(
            arango_db,
            collections["results"],
            out,
            fields=["rank"],
            join_vertex=True,
            vertex_collection=collections["others"],
            vertex_fields=["NameEx.GdValue.FullName"],
        )

        rows = _by_rank(_read_csv(out)[1])
        assert rows["0.4"]["FullName"] == "Ada"
        assert rows["0.2"]["FullName"] == ""  # bare "c": not in others

    def test_join_without_fields_keeps_every_result_field(
        self, arango_db, collections, tmp_path
    ):
        out = tmp_path / "join_all.csv"
        export_results_to_csv(
            arango_db,
            collections["results"],
            out,
            join_vertex=True,
            vertex_collection=collections["vertices"],
            vertex_fields=["NameEx.GdValue.FullName"],
        )

        header, rows = _read_csv(out)
        assert header[0] == "vertex_id"
        assert header[-1] == "FullName"
        assert {"id", "rank", "note"} <= set(header)
        assert _by_rank(rows)["0.3"]["FullName"] == "Bob"

    def test_join_without_vertex_fields(self, arango_db, collections, tmp_path):
        out = tmp_path / "join_bare.csv"
        count = export_results_to_csv(
            arango_db, collections["results"], out, join_vertex=True
        )

        header, _ = _read_csv(out)
        assert count == 4
        assert header[0] == "vertex_id"

    def test_hostile_field_name_is_data_not_query(
        self, arango_db, collections, tmp_path
    ):
        out = tmp_path / "hostile.csv"
        export_results_to_csv(
            arango_db,
            collections["results"],
            out,
            fields=["rank"],
            join_vertex=True,
            vertex_collection=collections["vertices"],
            vertex_fields=['x"} RETURN 1 //'],
        )

        header, rows = _read_csv(out)
        assert header[-1] == 'x"} RETURN 1 //'
        assert len(rows) == 4


class TestJSONExport:
    def test_default_exports_documents(self, arango_db, collections, tmp_path):
        out = tmp_path / "all.json"
        assert export_results_to_json(arango_db, collections["results"], out) == 4
        docs = json.loads(out.read_text())
        assert {d["rank"] for d in docs} == {0.4, 0.3, 0.2, 0.1}

    def test_join_nests_result_and_adds_vertex_fields(
        self, arango_db, collections, tmp_path
    ):
        out = tmp_path / "join.json"
        export_results_to_json(
            arango_db,
            collections["results"],
            out,
            join_vertex=True,
            vertex_collection=collections["vertices"],
            vertex_fields=["NameEx.GdValue.FullName", "stats.count"],
        )

        docs = {d["result"]["rank"]: d for d in json.loads(out.read_text())}
        assert set(docs[0.4]) == {"vertex_id", "result", "FullName", "count"}
        assert docs[0.4]["FullName"] == "Ada"
        assert docs[0.4]["count"] == 3
        assert docs[0.2]["FullName"] == "Cy"
        assert docs[0.1]["FullName"] is None

    def test_join_without_vertex_fields(self, arango_db, collections, tmp_path):
        out = tmp_path / "join_bare.json"
        export_results_to_json(arango_db, collections["results"], out, join_vertex=True)

        docs = json.loads(out.read_text())
        assert len(docs) == 4
        assert all(set(d) == {"vertex_id", "result"} for d in docs)


class TestRejectedArguments:
    """Raised before any query runs, so no database is needed to reach them,
    but they sit here beside the behaviour they protect."""

    @pytest.mark.parametrize(
        "vertex_fields",
        [["a..b"], [""], ["a.name", "b.name"], ["x.vertex_id"], ["x.rank"]],
    )
    def test_csv_rejects(self, arango_db, collections, tmp_path, vertex_fields):
        with pytest.raises(ValueError):
            export_results_to_csv(
                arango_db,
                collections["results"],
                tmp_path / "x.csv",
                fields=["rank"],
                join_vertex=True,
                vertex_fields=vertex_fields,
            )

    def test_json_rejects_result_alias(self, arango_db, collections, tmp_path):
        with pytest.raises(ValueError):
            export_results_to_json(
                arango_db,
                collections["results"],
                tmp_path / "x.json",
                join_vertex=True,
                vertex_fields=["meta.result"],
            )
