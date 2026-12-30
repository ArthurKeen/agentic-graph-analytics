"""Which entity and relationship types a use case is about (FR-70, FR-71).

An LPG schema keeps many types in one collection, so the collections a use case
names say little about its scope: "PageRank on Person" over a ``nodes``
collection ranks everything in it. This module finds the types a use case names
in the schema bundle and works out what has to be loaded to analyze just those.

One rule keeps the narrowed graph sound: never leave out a vertex that a loaded
edge may point to. Where the bundle does not know a relationship's endpoints,
the vertices are therefore not narrowed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from .models import GraphSchema

# The Requirements Copilot words its suggestions this way: "PageRank on Person
# via KNOWS", "WCC on Person and Company via WORKS_FOR" (FR-72).
_ON_VIA_RE = re.compile(
    r"\bon\s+([\w-]+)(?:\s+and\s+([\w-]+))?\s+via\s+([\w-]+)", re.IGNORECASE
)


@dataclass(frozen=True)
class TypedScope:
    """What to load for a use case that names types."""

    vertex_collections: List[str]
    edge_collections: List[str]
    entity_types: FrozenSet[str]
    """Types to filter on. A vertex collection with none is loaded whole."""
    relationship_types: FrozenSet[str]
    """Types to filter on. An edge collection with none is loaded whole."""
    names: List[str]
    """The scope in the graph's own terms, for reports."""


@dataclass(frozen=True)
class SchemaTypes:
    """The bundle's types that live in the collections of one graph."""

    entities: Dict[str, Dict[str, Any]]
    relationships: Dict[str, Dict[str, Any]]
    endpoints: Dict[str, List[Tuple[str, str]]]

    @classmethod
    def of(cls, bundle: Any, schema: Optional[GraphSchema]) -> "SchemaTypes":
        # The bundle covers the whole database, the schema only the graph.
        vertex_names = set(getattr(schema, "vertex_collections", None) or {})
        edge_names = set(getattr(schema, "edge_collections", None) or {})
        physical = getattr(bundle, "physical_mapping", None) or {}
        entities = {
            str(name): spec
            for name, spec in (physical.get("entities") or {}).items()
            if isinstance(spec, dict)
            and spec.get("style") in ("COLLECTION", "LABEL")
            and spec.get("collectionName") in vertex_names
        }
        relationships = {
            str(name): spec
            for name, spec in (physical.get("relationships") or {}).items()
            if isinstance(spec, dict)
            and spec.get("style") in ("DEDICATED_COLLECTION", "GENERIC_WITH_TYPE")
            and spec.get("edgeCollectionName") in edge_names
        }
        endpoints: Dict[str, List[Tuple[str, str]]] = {}
        for rel in _observed_relationships(bundle):
            if isinstance(rel, dict) and rel.get("type") in relationships:
                endpoints.setdefault(rel["type"], []).append(
                    (str(rel.get("fromEntity")), str(rel.get("toEntity")))
                )
        return cls(entities, relationships, endpoints)

    def is_filtered(self, name: str) -> bool:
        """Whether the type shares its collection with others."""
        spec = self.entities.get(name) or self.relationships.get(name) or {}
        return spec.get("style") in ("LABEL", "GENERIC_WITH_TYPE")

    def known_endpoints(self, relationship: str) -> Optional[List[str]]:
        """Every entity type the relationship connects, or None if unsure."""
        pairs = self.endpoints.get(relationship)
        if not pairs:
            return None
        names = list(dict.fromkeys(name for pair in pairs for name in pair))
        return names if all(name in self.entities for name in names) else None


def _observed_relationships(bundle: Any) -> List[Any]:
    """Relationships whose endpoints were read from the edges themselves.

    The analyzer reads every edge, so an endpoint it names is a fact. An LLM
    repair fills in the ones it could not name, and those are guesses.
    """
    metadata = getattr(bundle, "analyzer_metadata", None) or {}
    if (metadata.get("escalation") or {}).get("status") == "llm_used":
        return metadata.get("observed_relationships") or []
    conceptual = getattr(bundle, "conceptual_schema", None) or {}
    return conceptual.get("relationships") or []


def resolve_typed_scope(
    use_case: Any,
    schema: Optional[GraphSchema],
    bundle: Any,
    default_vertices: List[str],
) -> Optional[TypedScope]:
    """The scope for the types ``use_case`` names, or None to leave it as it is.

    None when it names no type that shares a collection with others, and when it
    names only entity types that no relationship is known to stay within: a graph
    without edges would answer nothing.
    """
    if bundle is None or schema is None:
        return None
    types = SchemaTypes.of(bundle, schema)
    entities, relationships, whole = _requested(use_case, types, schema)
    if not any(types.is_filtered(name) for name in entities + relationships):
        return None

    # An edge collection named as a whole can point anywhere.
    endpoints_known = not whole
    if relationships or whole:
        for name in relationships:
            known = types.known_endpoints(name)
            if known is None:
                endpoints_known = False
            else:
                entities += known
    else:
        relationships = [
            name
            for name in types.relationships
            if set(types.known_endpoints(name) or [""]) <= set(entities)
        ]
        if not relationships:
            return None
    entities = list(dict.fromkeys(entities))

    if endpoints_known:
        vertices = [types.entities[name]["collectionName"] for name in entities]
        vertex_names = entities
        entity_types = frozenset(filter(types.is_filtered, entities))
    else:
        vertices = default_vertices + [
            types.entities[name]["collectionName"] for name in entities
        ]
        vertex_names = list(dict.fromkeys(vertices))
        entity_types = frozenset()
    relationship_types = frozenset(filter(types.is_filtered, relationships))
    if not entity_types and not relationship_types:
        return None

    edges = [types.relationships[name]["edgeCollectionName"] for name in relationships]
    return TypedScope(
        vertex_collections=list(dict.fromkeys(vertices)),
        edge_collections=list(dict.fromkeys(edges + whole)),
        entity_types=entity_types,
        relationship_types=relationship_types,
        names=list(dict.fromkeys(vertex_names + relationships + whole)),
    )


def _requested(
    use_case: Any, types: SchemaTypes, schema: GraphSchema
) -> Tuple[List[str], List[str], List[str]]:
    """The entity types, relationship types and whole edge collections named.

    ``data_needs`` is free text, split as in
    ``TemplateGenerator._resolve_requested_collections``. Titles and
    descriptions are prose, where "person" is just a word, so only the
    copilot's own phrasing counts there.
    """
    tokens: List[str] = []
    for need in getattr(use_case, "data_needs", None) or []:
        label, _, rest = str(need).rpartition(":")
        if label.strip().lower() != "domain":
            tokens += rest.replace("/", ",").split(",")

    by_relationship = {name.lower(): name for name in types.relationships}
    prose = f"{use_case.title}\n{use_case.description}"
    for first, second, via in _ON_VIA_RE.findall(prose):
        if via.lower() in by_relationship:
            tokens += [first, second, via]

    by_entity = {name.lower(): name for name in types.entities}
    # A collection's own name wins over a type of the same name elsewhere.
    for name, spec in types.entities.items():
        if spec["style"] == "COLLECTION":
            by_entity[spec["collectionName"].lower()] = name
    for name, spec in types.relationships.items():
        if spec["style"] == "DEDICATED_COLLECTION":
            by_relationship[spec["edgeCollectionName"].lower()] = name
    edge_collections = {name.lower(): name for name in schema.edge_collections}

    entities: List[str] = []
    relationships: List[str] = []
    whole: List[str] = []
    for token in tokens:
        key = token.strip().lower()
        if key in by_entity:
            entities.append(by_entity[key])
        elif key in by_relationship:
            relationships.append(by_relationship[key])
        elif key in edge_collections:
            whole.append(edge_collections[key])
    # "relations" next to "KNOWS" is where KNOWS lives, not a wish for the rest.
    narrowed = {types.relationships[r]["edgeCollectionName"] for r in relationships}
    whole = [name for name in whole if name not in narrowed]
    return entities, relationships, whole
