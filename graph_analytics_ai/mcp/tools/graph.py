"""
Graph & connection tools.

Tools:
  - get_connection_info   – return current ArangoDB connection details
  - list_graphs           – list named graphs in the configured database
  - describe_graph        – vertex + edge collections for a named graph
  - analyze_schema        – full SchemaExtractor + SchemaAnalyzer run
"""

from typing import Any, Optional

from graph_analytics_ai.db_connection import (
    get_db_connection,
)  # noqa: F401 – imported for patching
from ..server import mcp


def _require_graph(db: Any, graph_name: str) -> None:
    if not db.has_graph(graph_name):
        raise ValueError(f"No graph named {graph_name!r} in database {db.name!r}")


# ---------------------------------------------------------------------------
# get_connection_info
# ---------------------------------------------------------------------------
@mcp.tool()
def get_connection_info() -> dict:
    """Return ArangoDB connection details (endpoint, database, user).

    Does NOT return the password. Useful for confirming which cluster the
    server is connected to.
    """
    from graph_analytics_ai.db_connection import get_connection_info as _get_info

    return _get_info()


# ---------------------------------------------------------------------------
# list_graphs
# ---------------------------------------------------------------------------
@mcp.tool()
def list_graphs() -> list:
    """List all named graphs in the configured ArangoDB database.

    Returns a list of graph names as strings.
    """
    db = get_db_connection()
    graphs = db.graphs()
    return [g["name"] for g in graphs]


# ---------------------------------------------------------------------------
# describe_graph
# ---------------------------------------------------------------------------
@mcp.tool()
def describe_graph(graph_name: str) -> dict:
    """Return the vertex and edge collection definitions for a named graph.

    Args:
        graph_name: Name of the ArangoDB named graph to describe.

    Returns a dict with keys:
      - name: graph name
      - vertex_collections: list of vertex collection names, including those
        that no edge collection uses
      - edge_definitions: list of {collection, from, to} dicts, where from and
        to are lists of vertex collection names
    """
    db = get_db_connection()
    _require_graph(db, graph_name)
    graph = db.graph(graph_name)

    return {
        "name": graph_name,
        "vertex_collections": sorted(graph.vertex_collections()),
        "edge_definitions": [
            {
                "collection": definition["edge_collection"],
                "from": definition["from_vertex_collections"],
                "to": definition["to_vertex_collections"],
            }
            for definition in graph.edge_definitions()
        ],
    }


# ---------------------------------------------------------------------------
# analyze_schema
# ---------------------------------------------------------------------------
@mcp.tool()
def analyze_schema(
    graph_name: Optional[str] = None,
    max_sample_size: int = 100,
) -> dict:
    """Extract and LLM-analyse the graph schema.

    Runs SchemaExtractor to gather structural information from ArangoDB,
    then SchemaAnalyzer to produce LLM-generated insights.

    Args:
        graph_name: Optional graph to limit the analysis to. If omitted,
            analyses every collection in the database.
        max_sample_size: Max documents to sample per collection (default 100).

    Returns a dict with keys:
      - collections: list of {name, type, document_count, attributes} dicts
      - relationships: list of edge relationships
      - analysis: LLM-generated description of the graph. If the LLM call fails
        this is a basic description that says so
      - domain: what the graph appears to be about
      - suggested_analyses: analyses the LLM suggests
    """
    from graph_analytics_ai.ai.schema import SchemaExtractor, SchemaAnalyzer
    from graph_analytics_ai.ai.llm import create_llm_provider

    db = get_db_connection()
    if graph_name:
        # The extractor would otherwise fall back to the whole database.
        _require_graph(db, graph_name)
    provider = create_llm_provider()  # fails here, before sampling, if unset

    schema = SchemaExtractor(db, sample_size=max_sample_size).extract(graph_name)
    analysis = SchemaAnalyzer(provider).analyze(schema)
    collections = {
        **schema.vertex_collections,
        **schema.edge_collections,
        **schema.document_collections,
    }

    return {
        "collections": [
            {
                "name": c.name,
                "type": c.type.value,
                "document_count": c.document_count,
                "attributes": sorted(c.attributes),
            }
            for c in collections.values()
        ],
        "relationships": [
            {
                "edge_collection": r.edge_collection,
                "from_collection": r.from_collection,
                "to_collection": r.to_collection,
            }
            for r in schema.relationships
        ],
        "analysis": analysis.description,
        "domain": analysis.domain,
        "suggested_analyses": analysis.suggested_analyses,
    }
