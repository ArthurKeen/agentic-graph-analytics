"""Each run stores its results apart, and schema analysis does not see them."""

from unittest.mock import create_autospec

import pytest
from arango.database import StandardDatabase

from graph_analytics_ai.ai.schema.acquire import acquire_schema, describe_schema_change
from graph_analytics_ai.ai.schema.extractor import SchemaExtractor
from graph_analytics_ai.result_collections import (
    WithoutResults,
    belongs_to_run,
    is_result_collection,
    result_collection_name,
)

RUN = "run-b454e34e-3eb0-4707-9d7e-e18f80641a22"
OTHER = "run-b7241098-38c3-4b10-85a4-1e541325f432"


def test_two_runs_of_one_use_case_do_not_share_a_collection():
    assert result_collection_name("UC-001", RUN) == "uc_001_results_b454e34e3eb0"
    assert result_collection_name("UC-001", RUN) != result_collection_name(
        "UC-001", OTHER
    )


def test_without_a_run_the_name_stays_as_it_was():
    assert result_collection_name("UC-R01") == "uc_r01_results"


@pytest.mark.parametrize("run_id", [RUN, "run-1", "imported run é"])
def test_a_run_recognises_its_own_collections(run_id):
    name = result_collection_name("UC-001", run_id)
    assert belongs_to_run(name, run_id)
    assert is_result_collection(name)
    assert not belongs_to_run(name, OTHER)


@pytest.mark.parametrize(
    "name",
    [
        "uc_001_results",  # shared by older runs
        "b454e34e3eb0",
        "customers_b454e34e3eb0",
        "uc_001_results_b454e34e3eb0_backup",
        "my_uc_001_results_b454e34e3eb0",
    ],
)
def test_a_run_claims_no_other_collection(name):
    assert not belongs_to_run(name, RUN)


@pytest.mark.parametrize("name", ["Node", "results", "exam_results", "uc_notes"])
def test_customer_collections_are_not_taken_for_results(name):
    assert not is_result_collection(name)


def _db(*names):
    db = create_autospec(StandardDatabase, instance=True)
    db.name = "shop"
    db.collections.return_value = [
        {"name": n, "type": "document", "system": False} for n in names
    ]
    db.collection.return_value.count.return_value = 3
    db.collection.return_value.indexes.return_value = []
    db.graphs.return_value = []
    return db


def test_only_the_list_of_collections_is_changed():
    db = _db("Node", "uc_001_results", "uc_001_results_b454e34e3eb0")
    seen = WithoutResults(db)
    assert [c["name"] for c in seen.collections()] == ["Node"]
    assert seen.collection is db.collection
    assert seen.name == "shop"


def test_a_schema_leaves_out_stored_results():
    db = _db("Node", result_collection_name("UC-001", RUN))
    schema = SchemaExtractor(db).extract()
    names = {*schema.vertex_collections, *schema.document_collections}
    assert names == {"Node"}


def test_a_new_run_does_not_make_the_known_schema_stale():
    acquire_schema(_db("Node"), strategy="heuristic", force_refresh=True)
    after_a_run = _db("Node", result_collection_name("UC-001", RUN))
    assert describe_schema_change(after_a_run).status == "unchanged"
