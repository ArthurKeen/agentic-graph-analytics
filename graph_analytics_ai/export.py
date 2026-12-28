"""
Result Export Utilities

Provides utilities for exporting GAE result collections to CSV and JSON formats.
"""

import csv
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Tuple, Union
from arango.database import StandardDatabase

logger = logging.getLogger(__name__)


class _Columns(NamedTuple):
    """CSV column order: ``leading``, then ``middle``, then ``trailing``.

    ``middle`` is ``None`` when the caller did not fix it (no ``fields``): it
    is then every other key the rows carry, in first-seen order. The order is
    set here rather than in the query because AQL ``MERGE`` sorts keys.
    """

    leading: List[str]
    middle: Optional[List[str]]
    trailing: List[str]

    def resolve(self, rows: List[Dict[str, Any]]) -> List[str]:
        if self.middle is not None:
            middle = self.middle
        else:
            fixed = set(self.leading) | set(self.trailing)
            seen = dict.fromkeys(k for row in rows for k in row)
            middle = [k for k in seen if k not in fixed]
        return [*self.leading, *middle, *self.trailing]


_FREE_COLUMNS = _Columns([], None, [])

# The joined vertex. A GAE result's ``id`` is the vertex ``_id``; a bare key is
# resolved against ``vertex_collection``.
_VERTEX_LET = (
    'LET v = DOCUMENT(CONTAINS(r.id, "/") ? r.id '
    ': CONCAT(@vertex_collection, "/", r.id))'
)


def _vertex_projection(
    vertex_fields: Optional[List[str]], bind_vars: Dict[str, Any]
) -> Tuple[str, List[str]]:
    """AQL object of the requested vertex fields, and its keys in order.

    Each dotted path (``"NameEx.GdValue.FullName"``) is read segment by segment
    and named after its last segment (``FullName``). Segments and names are
    bind parameters, so a field name can neither break the query nor inject
    into it, and reserved words such as ``count`` need no quoting.
    """
    entries, aliases = [], []
    for i, field in enumerate(vertex_fields or []):
        segments = field.split(".") if isinstance(field, str) else []
        if not segments or not all(segments):
            raise ValueError(f"invalid vertex field path: {field!r}")
        alias = segments[-1]
        if alias in aliases:
            raise ValueError(
                f"vertex fields {field!r} and an earlier field both export as "
                f"{alias!r}; each field's last segment must be unique"
            )
        aliases.append(alias)
        bind_vars[f"vk{i}"] = alias
        path = ""
        for j, segment in enumerate(segments):
            bind_vars[f"vf{i}_{j}"] = segment
            path += f"[@vf{i}_{j}]"
        entries.append(f"[@vk{i}]: v{path}")
    return "{" + ", ".join(entries) + "}", aliases


def _build_export_query(
    result_collection: str,
    *,
    fields: Optional[List[str]],
    join_vertex: bool,
    vertex_collection: str,
    vertex_fields: Optional[List[str]],
    nest_result: bool,
) -> Tuple[str, Dict[str, Any], _Columns]:
    """Build the default export query.

    Returns the query, its bind parameters, and the CSV column order.

    ``nest_result`` is the JSON shape: each row is ``{vertex_id, result,
    <vertex fields>}``. Otherwise (CSV) rows are flat: the result's fields
    (all of them, or ``fields``), ``vertex_id``, and the vertex fields.
    """
    bind_vars: Dict[str, Any] = {"@collection": result_collection}
    base = "r"
    if fields:
        bind_vars["fields"] = list(fields)
        base = "KEEP(r, @fields)"

    if not join_vertex:
        query = f"FOR r IN @@collection RETURN {base}"
        return query, bind_vars, _Columns([], list(fields) if fields else None, [])

    bind_vars["vertex_collection"] = vertex_collection
    vertex_obj, aliases = _vertex_projection(vertex_fields, bind_vars)
    reserved = {"vertex_id", "result"} if nest_result else {"vertex_id"}
    clashes = [a for a in aliases if a in reserved or a in (fields or [])]
    if clashes:
        raise ValueError(
            f"vertex field name(s) {clashes} collide with exported result "
            "columns; rename by exporting with a custom query"
        )

    if nest_result:
        row = f"MERGE({{vertex_id: r.id, result: r}}, {vertex_obj})"
    else:
        row = f"MERGE({base}, {vertex_obj}, {{vertex_id: r.id}})"
    query = f"FOR r IN @@collection {_VERTEX_LET} RETURN {row}"
    columns = _Columns(["vertex_id"], list(fields) if fields else None, aliases)
    return query, bind_vars, columns


def export_results_to_csv(
    db: StandardDatabase,
    result_collection: str,
    output_path: Union[str, Path],
    query: Optional[str] = None,
    fields: Optional[List[str]] = None,
    include_headers: bool = True,
    join_vertex: bool = False,
    vertex_collection: str = "persons",
    vertex_fields: Optional[List[str]] = None,
) -> int:
    """
    Export result collection to CSV file.

    Args:
        db: ArangoDB database connection
        result_collection: Result collection name
        output_path: Path to output CSV file
        query: Optional custom AQL query, run as given (if None, exports all
            results). ``fields`` and the vertex join apply only when it is None.
        fields: Optional list of top-level result fields to export, in column
            order (if None, exports all fields)
        include_headers: Whether to include CSV headers
        join_vertex: Whether to join each result to its vertex (``DOCUMENT(r.id)``)
            and add a leading ``vertex_id`` column
        vertex_collection: Collection a result's ``id`` is resolved in when it
            is a bare key rather than a full ``_id``
        vertex_fields: Optional list of vertex fields to include; a dotted path
            reads a nested value and becomes a column named after its last
            segment

    Returns:
        Number of rows exported

    Example:
        # Export PageRank scores with each person's name and specialties
        count = export_results_to_csv(
            db,
            'pagerank_results',
            'influencers.csv',
            fields=['id', 'pagerank_influence'],
            join_vertex=True,
            vertex_fields=['NameEx.GdValue.FullName', 'PrimarySpecialties']
        )
    """
    output_path = Path(output_path)

    # Build query if not provided
    bind_vars: Dict[str, Any] = {}
    columns = _FREE_COLUMNS
    if query is None:
        query, bind_vars, columns = _build_export_query(
            result_collection,
            fields=fields,
            join_vertex=join_vertex,
            vertex_collection=vertex_collection,
            vertex_fields=vertex_fields,
            nest_result=False,
        )

    # Execute query
    try:
        results = list(db.aql.execute(query, bind_vars=bind_vars))
    except Exception as e:
        logger.error(f"Failed to execute query: {e}")
        raise

    if not results:
        logger.warning(f"No results found for collection '{result_collection}'")
        return 0

    # Write to CSV
    try:
        with open(output_path, "w", newline="", encoding="utf-8") as f:
            # Handle case where results might be strings or dicts
            if isinstance(results[0], dict):
                # Rows need not share keys: a row lacking a column leaves it
                # empty rather than failing the export.
                writer = csv.DictWriter(f, fieldnames=columns.resolve(results))
                if include_headers:
                    writer.writeheader()
                writer.writerows(results)
            else:
                # If results are not dicts, write as-is
                writer = csv.writer(f)
                if include_headers and results:
                    writer.writerow(
                        results[0].keys() if isinstance(results[0], dict) else []
                    )
                writer.writerows(results)

        logger.info(f"Exported {len(results)} rows to {output_path}")
        return len(results)
    except Exception as e:
        logger.error(f"Failed to write CSV file: {e}")
        raise


def export_results_to_json(
    db: StandardDatabase,
    result_collection: str,
    output_path: Union[str, Path],
    query: Optional[str] = None,
    pretty: bool = True,
    join_vertex: bool = False,
    vertex_collection: str = "persons",
    vertex_fields: Optional[List[str]] = None,
) -> int:
    """
    Export result collection to JSON file.

    Args:
        db: ArangoDB database connection
        result_collection: Result collection name
        output_path: Path to output JSON file
        query: Optional custom AQL query, run as given; the vertex join
            applies only when it is None
        pretty: Whether to pretty-print JSON
        join_vertex: Whether to join each result to its vertex; each document
            is then ``{vertex_id, result, <vertex fields>}``
        vertex_collection: Collection a result's ``id`` is resolved in when it
            is a bare key rather than a full ``_id``
        vertex_fields: Optional list of vertex fields to include; a dotted path
            reads a nested value and is keyed by its last segment

    Returns:
        Number of documents exported

    Example:
        # Export WCC results to JSON
        count = export_results_to_json(
            db,
            'wcc_results',
            'components.json',
            query="FOR r IN wcc_results FILTER r.component_id != null RETURN r"
        )
    """
    output_path = Path(output_path)

    # Build query if not provided
    bind_vars: Dict[str, Any] = {}
    if query is None:
        query, bind_vars, _ = _build_export_query(
            result_collection,
            fields=None,
            join_vertex=join_vertex,
            vertex_collection=vertex_collection,
            vertex_fields=vertex_fields,
            nest_result=True,
        )

    # Execute query
    try:
        results = list(db.aql.execute(query, bind_vars=bind_vars))
    except Exception as e:
        logger.error(f"Failed to execute query: {e}")
        raise

    if not results:
        logger.warning(f"No results found for collection '{result_collection}'")
        return 0

    # Write to JSON
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2 if pretty else None, ensure_ascii=False)

        logger.info(f"Exported {len(results)} documents to {output_path}")
        return len(results)
    except Exception as e:
        logger.error(f"Failed to write JSON file: {e}")
        raise
