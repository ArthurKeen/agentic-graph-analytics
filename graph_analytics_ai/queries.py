"""
Result Query Helpers

Provides utilities for querying and cross-referencing GAE result collections.
"""

import logging
from typing import Dict, List, Optional, Any, Tuple
from arango.database import StandardDatabase

logger = logging.getLogger(__name__)

# Result fields to look for, in order: the name GAEOrchestrator writes by default
# (gae_orchestrator.ALGORITHM_RESULT_FIELDS), then the name older runs used.
_RANK_FIELDS = ("rank", "pagerank_influence")
_COMPONENT_FIELDS = ("component", "component_id")


def _result_field(
    db: StandardDatabase,
    collection: str,
    requested: Optional[str],
    candidates: Tuple[str, ...],
) -> str:
    """Return the field *collection* stores its result in.

    Raises ValueError when none of *candidates* is present: querying a field that
    does not exist matches nothing, which reads as "no results".
    """
    if requested:
        return requested
    sample = list(
        db.aql.execute(
            "FOR r IN @@collection LIMIT 1 RETURN ATTRIBUTES(r, true)",
            bind_vars={"@collection": collection},
        )
    )
    if not sample:
        return candidates[0]
    for name in candidates:
        if name in sample[0]:
            return name
    raise ValueError(
        f"'{collection}' has none of the result fields {list(candidates)}; it has "
        f"{sorted(sample[0])}. Pass the field name explicitly."
    )


def _limit_clause(limit: Optional[int]) -> Tuple[str, Dict[str, Any]]:
    """Return the ``LIMIT`` clause and its bind variables for an optional limit.

    The clause must be placed before the query's top-level ``RETURN``: AQL
    requires ``RETURN`` to be the last operation, so a trailing ``LIMIT`` is a
    syntax error (ERR 1501). The value is bound rather than interpolated so a
    non-integer cannot change the query text. A falsy limit (``None`` or ``0``)
    means no limit, as it always has.
    """
    if not limit:
        return "", {}
    return "LIMIT @limit", {"limit": limit}


def cross_reference_results(
    db: StandardDatabase,
    collection1: str,
    collection2: str,
    filter1: Optional[str] = None,
    filter2: Optional[str] = None,
    join_fields: Optional[Dict[str, str]] = None,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Cross-reference two result collections by 'id' field.

    Common use case: Join PageRank and WCC results to find influential
    vertices in connected components.

    Args:
        db: ArangoDB database connection
        collection1: First result collection name
        collection2: Second result collection name
        filter1: Optional AQL filter expression for collection1 ; its documents are
            bound to r1 (e.g., "r1.rank >= 0.000002")
        filter2: Optional AQL filter expression for collection2; its documents are
            bound to r2_inner (e.g., "r2_inner.component == 'persons/xxx'")
        join_fields: Optional dict mapping collection1 fields to collection2 fields
                    (defaults to {'id': 'id'})
        limit: Optional limit on number of results

    Returns:
        List of joined result documents

    Example:
        # Find top PageRank vertices in connected component
        results = cross_reference_results(
            db,
            'pagerank_results',
            'wcc_results',
            filter1='r1.rank >= 0.000002',
            filter2="r2_inner.component == 'persons/00Hj-5Cag'",
            limit=100
        )
    """
    if join_fields is None:
        join_fields = {"id": "id"}

    # Build query
    filter1_clause = f"FILTER {filter1}" if filter1 else ""
    filter2_clause = f"FILTER {filter2}" if filter2 else ""
    limit_clause, bind_vars = _limit_clause(limit)

    # Get join key fields
    key1, key2 = list(join_fields.items())[0]

    query = f"""
    FOR r1 IN {collection1}
      {filter1_clause}
      LET r2 = FIRST(
        FOR r2_inner IN {collection2}
          FILTER r2_inner.{key2} == r1.{key1}
          {filter2_clause}
          RETURN r2_inner
      )
      FILTER r2 != null
      {limit_clause}
      RETURN {{
        id: r1.{key1},
        result1: r1,
        result2: r2
      }}
    """

    return list(db.aql.execute(query, bind_vars=bind_vars))


def get_top_influential_connected(
    db: StandardDatabase,
    pagerank_collection: str = "pagerank_results",
    wcc_collection: str = "wcc_results",
    component_id: Optional[str] = None,
    min_influence: Optional[float] = None,
    limit: int = 100,
    include_vertex_details: bool = False,
    vertex_collection: str = "persons",
    vertex_fields: Optional[List[str]] = None,
    rank_field: Optional[str] = None,
    component_field: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Get top influential vertices who are in the connected component.

    This is a specialized helper for the common pattern of finding top PageRank
    vertices who are also in the main connected WCC component.

    Args:
        db: ArangoDB database connection
        pagerank_collection: PageRank results collection name
        wcc_collection: WCC results collection name
        component_id: Component ID to filter by (if None, uses largest component)
        min_influence: Minimum PageRank influence score (optional)
        limit: Number of top results to return
        include_vertex_details: Whether to join with vertex collection for details
        vertex_collection: Vertex collection name if including details
        vertex_fields: Optional list of vertex fields to include
        rank_field: Field holding the PageRank score, i.e. the run's
            ``result_field`` (if None, ``rank`` or else ``pagerank_influence``)
        component_field: Field holding the component ID (if None, ``component``
            or else ``component_id``)

    Returns:
        List of influential connected vertices. The score and component are
        returned as ``pagerank_influence`` and ``component_id`` whatever the
        fields are called in the collections.

    Raises:
        ValueError: If a collection has neither of the default fields
    """
    rank_field = _result_field(db, pagerank_collection, rank_field, _RANK_FIELDS)
    component_field = _result_field(
        db, wcc_collection, component_field, _COMPONENT_FIELDS
    )

    # If component_id not specified, find largest component
    if component_id is None:
        largest_component_query = f"""
        FOR r IN {wcc_collection}
          FILTER r[@component_field] != null
          COLLECT component = r[@component_field] WITH COUNT INTO size
          SORT size DESC
          LIMIT 1
          RETURN component
        """
        components = list(
            db.aql.execute(
                largest_component_query,
                bind_vars={"component_field": component_field},
            )
        )
        if not components:
            return []
        component_id = components[0]

    bind_vars = {
        "component_id": component_id,
        "rank_field": rank_field,
        "component_field": component_field,
    }

    # Build filter clauses
    influence_filter = ""
    if min_influence is not None:
        influence_filter = "AND pr[@rank_field] >= @min_influence"
        bind_vars["min_influence"] = min_influence

    # Build vertex join if requested
    if include_vertex_details:
        if vertex_fields is None:
            vertex_fields = ["NameEx.GdValue.FullName", "PrimarySpecialties", "Emails"]

        vertex_selects = []
        for field in vertex_fields:
            parts = field.split(".")
            vertex_selects.append(f"{parts[-1]}: person.{field}")

        person_join = "LET person = DOCUMENT(pr.id)"
        person_return = ", ".join(vertex_selects) + ","
    else:
        person_join = ""
        person_return = ""

    query = f"""
    FOR pr IN {pagerank_collection}
      SORT pr[@rank_field] DESC
      {person_join}
      LET wcc = FIRST(
        FOR w IN {wcc_collection}
          FILTER w.id == pr.id AND w[@component_field] == @component_id
          RETURN w
      )
      FILTER wcc != null {influence_filter}
      LIMIT {limit}
      RETURN {{
        vertex_id: pr.id,
        {person_return}
        pagerank_influence: pr[@rank_field],
        component_id: wcc[@component_field],
        in_connected_network: true
      }}
    """

    return list(db.aql.execute(query, bind_vars=bind_vars))


def get_results_with_details(
    db: StandardDatabase,
    result_collection: str,
    vertex_collection: str = "persons",
    result_filter: Optional[str] = None,
    fields: Optional[List[str]] = None,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Get result collection data joined with vertex details.

    Args:
        db: ArangoDB database connection
        result_collection: Result collection name (e.g., 'pagerank_results')
        vertex_collection: Vertex collection name (e.g., 'persons')
        result_filter: Optional AQL filter for results (e.g., "r.rank >= 0.000002")
        fields: Optional list of vertex fields to include (if None, includes common fields)
        limit: Optional limit on results

    Returns:
        List of result documents with vertex details

    Example:
        # Get top PageRank results with vertex names
        results = get_results_with_details(
            db,
            'pagerank_results',
            fields=['NameEx.GdValue.FullName', 'PrimarySpecialties'],
            result_filter='r.rank >= 0.000002',
            limit=100
        )
    """
    if fields is None:
        fields = ["NameEx.GdValue.FullName", "PrimarySpecialties", "Emails"]

    # Build field accessors
    field_returns = []
    for field in fields:
        parts = field.split(".")
        accessor = "person." + field
        field_returns.append(f"{parts[-1]}: {accessor}")

    field_join = ", ".join(field_returns)
    filter_clause = f"FILTER {result_filter}" if result_filter else ""
    limit_clause, bind_vars = _limit_clause(limit)

    query = f"""
    FOR r IN {result_collection}
      {filter_clause}
      LET person = DOCUMENT(r.id)
      FILTER person != null
      {limit_clause}
      RETURN {{
        result_id: r.id,
        {field_join},
        result_data: r
      }}
    """

    return list(db.aql.execute(query, bind_vars=bind_vars))
