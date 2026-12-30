"""PRD FR-58: the LLM is called when the baseline had to guess, or on request.

These run the installed analyzer. Only its LLM provider is replaced, at the
point where it would open a connection, so what is asserted about the prompt is
what would have left the process.
"""

import json
from unittest.mock import MagicMock

import pytest

import graph_analytics_ai.ai.schema.acquire as acquire_mod
from graph_analytics_ai.ai.schema.acquire import acquire_schema, reset_default_cache

schema_analyzer = pytest.importorskip("schema_analyzer")

PEOPLE = ["Alice Smith", "Bob Jones", "Carol White", "Dan Brown", "Eve Black"]


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    reset_default_cache()
    for name in ("OPENROUTER_API_KEY", "LLM_API_KEY", "OPENROUTER_MODEL", "LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    yield
    reset_default_cache()


def _db(collections):
    """A database holding ``{name: documents}``; a document with ``_from`` makes
    its collection an edge collection."""
    db = MagicMock()
    db.name = "demo"
    db.graphs.return_value = []
    db.properties.return_value = {}
    edges = {n for n, docs in collections.items() if docs and "_from" in docs[0]}
    db.collections.return_value = [
        {"name": n, "type": "edge" if n in edges else "document"} for n in collections
    ]

    def collection(name):
        handle = MagicMock()
        handle.count.return_value = len(collections[name])
        handle.properties.return_value = {"type": 3 if name in edges else 2}
        handle.indexes.return_value = []
        return handle

    def execute(query, bind_vars=None, **_):
        docs = collections.get((bind_vars or {}).get("@c") or bind_vars.get("@col"), [])
        if "COLLECT val" in query:
            values = [d.get(bind_vars["field"]) for d in docs]
            return iter(
                {"value": v, "count": values.count(v)}
                for v in sorted({v for v in values if isinstance(v, str)})
            )
        if "ATTRIBUTES" in query:
            return iter([list(d) for d in docs])
        if "RETURN d" in query:
            return iter(docs)
        return iter([])

    db.collection.side_effect = collection
    db.aql.execute.side_effect = execute
    return db


class _LLM:
    """Stands in for the analyzer's OpenRouter provider."""

    def __init__(self, reply=None, error=None):
        self.prompts = []
        self.models = []
        self._reply = reply
        self._error = error

    def generate(self, *, model, system, prompt, timeout_ms):
        from schema_analyzer.providers.base import LLMResponse

        self.prompts.append(prompt)
        self.models.append(model)
        if self._error:
            raise self._error
        return LLMResponse(text=json.dumps(self._reply), raw={})


def _mapping(**entities):
    return {
        "conceptualSchema": {
            "entities": [
                {"name": n, "labels": [n], "properties": []} for n in entities
            ],
            "relationships": [],
            "properties": [],
        },
        "physicalMapping": {
            "entities": {
                n: {"style": "COLLECTION", "collectionName": c}
                for n, c in entities.items()
            },
            "relationships": {},
        },
        "metadata": {
            "confidence": 0.9,
            "timestamp": "2026-12-29T00:00:00Z",
            "analyzedCollectionCounts": {
                "documentCollections": 1,
                "edgeCollections": 0,
            },
            "detectedPatterns": [],
        },
    }


@pytest.fixture
def llm(monkeypatch):
    def install(reply=None, error=None):
        fake = _LLM(reply, error)
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
        monkeypatch.setenv("OPENROUTER_MODEL", "vendor/model-x")
        monkeypatch.setattr(
            schema_analyzer.analyzer, "create_provider", lambda *a, **k: fake
        )
        return fake

    return install


CLEAR = {"Person": [{"name": n} for n in PEOPLE]}
FREE_TEXT_LABEL = {"Person": [{"label": n} for n in PEOPLE], "City": [{"zip": "1"}]}


def test_a_clear_schema_never_reaches_the_llm(llm):
    """Even though the baseline always reports confidence 0.1."""
    fake = llm(_mapping(Person="Person"))

    bundle = acquire_schema(_db(CLEAR), strategy="analyzer")

    assert fake.prompts == []
    assert bundle.analyzer_metadata["confidence"] == 0.1
    assert bundle.analyzer_metadata["escalation"] == {
        "status": "not_needed",
        "triggers": [],
    }


@pytest.mark.parametrize(
    "collections, trigger",
    [
        (
            FREE_TEXT_LABEL,
            {
                "reason": "rejected_type_field",
                "collection": "Person",
                "fields": ["label"],
            },
        ),
        (
            {
                "Node": [
                    {"type": "A", "entityType": "B"},
                    {"type": "C", "entityType": "D"},
                ]
            },
            {
                "reason": "competing_type_fields",
                "collection": "Node",
                "fields": ["type", "entityType"],
            },
        ),
        (
            {
                "Node": [{"type": "Person"}, {"type": "City"}],
                "rel": [
                    {"_from": "Node/1", "_to": "Node/2", "type": "KNOWS"},
                    {"_from": "Node/1", "_to": "Node/2", "type": "LIVES_IN"},
                ],
            },
            {
                "reason": "unresolved_endpoints",
                "collection": "rel",
                "relationships": ["KNOWS", "LIVES_IN"],
            },
        ),
    ],
)
def test_each_sign_of_difficulty_calls_the_llm(llm, collections, trigger):
    fake = llm(_mapping(Thing=next(iter(collections))))

    bundle = acquire_schema(_db(collections), strategy="analyzer")

    assert bundle.analyzer_metadata["escalation"] == {
        "status": "llm_used",
        "triggers": [trigger],
    }
    assert bundle.analyzer_metadata["source"] == "analyzer_llm"
    assert "Thing" in bundle.physical_mapping["entities"]
    assert fake.models == ["vendor/model-x"]


def test_a_collection_the_llm_omits_is_put_back_and_reported(llm):
    llm(_mapping(Human="Person"))

    bundle = acquire_schema(_db(FREE_TEXT_LABEL), strategy="analyzer")

    assert set(bundle.physical_mapping["entities"]) == {"Human", "City"}
    reconciliation = bundle.analyzer_metadata["reconciliation"]
    assert reconciliation["backfilled_collections"] == ["City"]


def test_the_baselines_relationships_are_kept_beside_the_repaired_ones(llm):
    llm(_mapping(Human="Person"))
    edges = [{"_key": "1", "_from": "Node/1", "_to": "City/1"}]

    bundle = acquire_schema(_db({**FREE_TEXT_LABEL, "lives_in": edges}))

    assert bundle.analyzer_metadata["escalation"]["status"] == "llm_used"
    observed = bundle.analyzer_metadata["observed_relationships"]
    assert len(observed) == 1
    assert {"type", "fromEntity", "toEntity"} <= set(observed[0])


def test_document_values_are_not_sent(llm):
    """The rejected field is the one likely to hold people's names."""
    from schema_analyzer.snapshot import snapshot_physical_schema

    fake = llm(_mapping(Human="Person"))
    db = _db({**FREE_TEXT_LABEL, "Node": [{"type": "Org"}, {"type": "Site"}]})

    acquire_schema(db, strategy="analyzer")

    assert not [name for name in PEOPLE if name in fake.prompts[0]]
    # Not vacuous: the analyzer's own snapshot does carry them, and type names
    # still go.
    assert "Alice Smith" in json.dumps(snapshot_physical_schema(db))
    assert '"Org"' in fake.prompts[0]


def test_request_calls_the_llm_on_a_clear_schema_even_when_cached(llm):
    fake = llm(_mapping(Human="Person"))
    db = _db(CLEAR)
    acquire_schema(db, strategy="analyzer")

    bundle = acquire_schema(db, strategy="analyzer", force_llm=True)

    assert len(fake.prompts) == 1
    assert bundle.analyzer_metadata["escalation"]["triggers"] == [
        {"reason": "requested"}
    ]
    # And the repaired mapping is what later callers get, with no second call.
    again = acquire_schema(db, strategy="analyzer")
    assert "Human" in again.physical_mapping["entities"]
    assert len(fake.prompts) == 1


def test_a_hard_schema_without_an_llm_keeps_the_baseline_and_says_so(llm):
    db = _db(FREE_TEXT_LABEL)

    bundle = acquire_schema(db, strategy="analyzer")

    assert set(bundle.physical_mapping["entities"]) == {"Person", "City"}
    assert bundle.analyzer_metadata["escalation"]["status"] == "no_llm_configured"

    # Configuring one later is enough: the cached guess is not kept.
    llm(_mapping(Human="Person"))
    assert (
        acquire_schema(db, strategy="analyzer").analyzer_metadata["escalation"][
            "status"
        ]
        == "llm_used"
    )


@pytest.mark.parametrize("error_type", ["analyzer", "unexpected"])
def test_a_failed_call_does_not_fail_discovery(llm, error_type):
    from schema_analyzer.errors import SchemaAnalyzerError

    error = {
        "analyzer": SchemaAnalyzerError("HTTP 500", code="PROVIDER_ERROR"),
        "unexpected": OSError("connection reset"),
    }[error_type]
    llm(error=error)

    bundle = acquire_schema(_db(FREE_TEXT_LABEL), strategy="analyzer")

    assert set(bundle.physical_mapping["entities"]) == {"Person", "City"}
    assert bundle.analyzer_metadata["escalation"]["status"] == "llm_failed"
    assert bundle.analyzer_metadata["source"] == "analyzer_baseline"


def test_a_bundle_cached_before_escalation_existed_is_checked(llm):
    fake = llm(_mapping(Human="Person"))
    db = _db(FREE_TEXT_LABEL)
    acquire_schema(db, strategy="analyzer")
    key = acquire_mod.cache_key(database="demo")
    acquire_mod._DEFAULT_L1_CACHE.get(key).analyzer_metadata.pop("escalation")

    acquire_schema(db, strategy="analyzer")

    assert len(fake.prompts) == 2
