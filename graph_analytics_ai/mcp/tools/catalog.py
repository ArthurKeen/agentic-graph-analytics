"""
Analytics Catalog tools.

Tools:
  - list_epochs         – recent AnalysisEpoch records
  - get_epoch           – full detail for one epoch
  - query_executions    – paginated execution search with filters
  - get_lineage         – complete lineage for an execution
  - get_catalog_stats   – summary statistics
"""

from typing import Optional

from ..server import mcp


def _get_catalog():
    """Build an AnalysisCatalog connected to the current database."""
    from graph_analytics_ai.db_connection import get_db_connection
    from graph_analytics_ai.catalog import AnalysisCatalog
    from graph_analytics_ai.catalog.storage import ArangoDBStorage

    db = get_db_connection()
    storage = ArangoDBStorage(db)
    return AnalysisCatalog(storage), storage


def _epoch_summary(epoch) -> dict:
    return {
        "id": epoch.epoch_id,
        "name": epoch.name,
        "status": epoch.status.value,
        "created_at": epoch.created_at.isoformat(),
    }


# ---------------------------------------------------------------------------
# list_epochs
# ---------------------------------------------------------------------------
@mcp.tool()
def list_epochs(limit: int = 20) -> list:
    """List the most recent analysis epochs tracked in the catalog.

    Args:
        limit: Maximum number of epochs to return (default 20).

    Returns a list of epoch summary dicts (id, name, status, created_at),
    newest first. Use query_executions(epoch_id=...) for the runs in one.
    """
    catalog, _ = _get_catalog()
    return [_epoch_summary(epoch) for epoch in catalog.query_epochs(limit=limit)]


# ---------------------------------------------------------------------------
# get_epoch
# ---------------------------------------------------------------------------
@mcp.tool()
def get_epoch(epoch_id: str) -> dict:
    """Get full details for a single analysis epoch.

    Args:
        epoch_id: The ID of the epoch to retrieve. Fails if there is none.

    Returns a dict with keys: id, name, status, created_at, description, tags,
        metadata.
    """
    catalog, _ = _get_catalog()
    epoch = catalog.get_epoch(epoch_id)
    return {
        **_epoch_summary(epoch),
        "description": epoch.description,
        "tags": epoch.tags,
        "metadata": epoch.metadata,
    }


# ---------------------------------------------------------------------------
# query_executions
# ---------------------------------------------------------------------------
@mcp.tool()
def query_executions(
    algorithm: Optional[str] = None,
    epoch_id: Optional[str] = None,
    status: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    """Search execution records in the analytics catalog.

    Args:
        algorithm: Filter by algorithm name (e.g. 'pagerank', 'wcc').
        epoch_id: Filter by epoch ID.
        status: Filter by status: completed, failed, partial or running.
        page: Page number (1-indexed, default 1).
        page_size: Results per page (default 20).

    Returns a dict with keys: items, total, page, page_size. Items are newest
        first. total counts every match, up to 10,000.
    """
    from graph_analytics_ai.catalog import (
        CatalogQueries,
        ExecutionFilter,
        ExecutionStatus,
    )

    wanted = None
    if status:
        known = [s.value for s in ExecutionStatus]
        if status.lower() not in known:
            raise ValueError(f"Unknown status {status!r}. Use: {', '.join(known)}.")
        wanted = ExecutionStatus(status.lower())

    _, storage = _get_catalog()
    result = CatalogQueries(storage).query_with_pagination(
        filter=ExecutionFilter(algorithm=algorithm, epoch_id=epoch_id, status=wanted),
        page=page,
        page_size=page_size,
    )
    return {
        "items": [
            {
                "id": e.execution_id,
                "algorithm": e.algorithm,
                "status": e.status.value,
                "epoch_id": e.epoch_id,
                "started_at": e.timestamp.isoformat(),
                "duration_ms": round(
                    e.performance_metrics.execution_time_seconds * 1000
                ),
                "result_count": e.result_count,
                "error": e.error_message,
            }
            for e in result.items
        ],
        "total": result.total_count,
        "page": page,
        "page_size": page_size,
    }


# ---------------------------------------------------------------------------
# get_lineage
# ---------------------------------------------------------------------------
@mcp.tool()
def get_lineage(execution_id: str) -> dict:
    """Get the complete lineage chain for an execution.

    Traces backwards through: Execution → Template → Use Case → Requirements.

    Args:
        execution_id: The ID of the execution to trace. Fails if there is none.

    Returns a dict with keys: execution, template, use_case, requirements,
        epoch. A step that was not tracked is null.
    """
    from graph_analytics_ai.catalog import LineageTracker

    _, storage = _get_catalog()
    lineage = LineageTracker(storage).get_complete_lineage(execution_id)
    steps = ("execution", "template", "use_case", "requirements", "epoch")
    records = {step: getattr(lineage, step) for step in steps}
    return {step: r.to_dict() if r else None for step, r in records.items()}


# ---------------------------------------------------------------------------
# get_catalog_stats
# ---------------------------------------------------------------------------
@mcp.tool()
def get_catalog_stats() -> dict:
    """Return summary statistics for the analytics catalog.

    Returns a dict with keys: total_executions, total_epochs,
        execution_count_by_algorithm, execution_count_by_status.
    """
    _, storage = _get_catalog()
    return storage.get_statistics()
