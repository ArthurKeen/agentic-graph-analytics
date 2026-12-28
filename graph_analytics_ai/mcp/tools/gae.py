"""
GAE (Graph Analytics Engine) tools.

Tools:
  - list_gae_engines  – list actively running GAE engines
  - run_analysis      – run a single named algorithm directly via GAEOrchestrator
  - cleanup_engines   – stop and remove idle/stale GAE engines
"""

import contextlib
import inspect
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

from graph_analytics_ai import GAEManager  # noqa: F401 – imported for patching
from graph_analytics_ai.config import (
    get_gae_config,
)  # noqa: F401 – imported for patching
from graph_analytics_ai.db_connection import get_db_connection
from graph_analytics_ai.gae_connection import get_gae_connection
from graph_analytics_ai.gae_orchestrator import (
    ALGORITHM_RESULT_FIELDS,
    AnalysisConfig,
    AnalysisStatus,
    GAEOrchestrator,
)
from ..server import mcp


# ---------------------------------------------------------------------------
# list_gae_engines
# ---------------------------------------------------------------------------
@mcp.tool()
def list_gae_engines() -> list:
    """List currently active Graph Analytics Engine (GAE) instances.

    Returns a list of engine summary dicts (id, status, algorithm, created_at).
    """
    gae_config = get_gae_config()
    manager = GAEManager(gae_config)

    try:
        engines = manager.list_engines()
    except Exception as exc:
        return [{"error": str(exc)}]

    out = []
    for eng in engines or []:
        if isinstance(eng, dict):
            out.append(eng)
        else:
            out.append(
                {
                    "id": getattr(eng, "id", None) or getattr(eng, "engine_id", None),
                    "status": str(getattr(eng, "status", "")),
                    "algorithm": getattr(eng, "algorithm", None),
                    "created_at": str(getattr(eng, "created_at", "")),
                }
            )
    return out


# ---------------------------------------------------------------------------
# run_analysis
# ---------------------------------------------------------------------------
_ALGORITHM_ALIASES = {"betweenness_centrality": "betweenness"}


def _running_engine_ids(gae: Any) -> List[str]:
    """Ids of the engines already up, on either deployment type."""
    if hasattr(gae, "list_engines"):  # Arango Managed Platform
        return [str(e.get("id")) for e in gae.list_engines() or []]
    services = gae.list_services() or []  # self-managed
    ids = [(str(s.get("serviceId") or ""), s.get("type")) for s in services]
    return [i for i, kind in ids if kind == "gral" or i.startswith("arangodb-gral-")]


def _resolve_collections(
    db: Any,
    graph_name: str,
    vertex_collections: Optional[List[str]],
    edge_collections: Optional[List[str]],
) -> Tuple[List[str], List[str]]:
    """The collections to load, checked against the named graph.

    The engine ignores collection lists when it is given a graph name, so a
    request to narrow the graph only works if the lists are sent instead.
    """
    if not db.has_graph(graph_name):
        raise ValueError(f"No graph named {graph_name!r} in database {db.name!r}")

    graph = db.graph(graph_name)
    all_vertices = list(graph.vertex_collections())
    definitions = graph.edge_definitions()
    all_edges = [d["edge_collection"] for d in definitions]

    unknown = sorted(
        (set(vertex_collections or []) - set(all_vertices))
        | (set(edge_collections or []) - set(all_edges))
    )
    if unknown:
        raise ValueError(
            f"Not in graph {graph_name!r}: {', '.join(unknown)}. "
            f"Vertex collections: {', '.join(sorted(all_vertices))}. "
            f"Edge collections: {', '.join(sorted(all_edges))}."
        )

    vertices = list(vertex_collections or all_vertices)
    # When only the vertices were narrowed, keep the edges that stay inside them.
    edges = edge_collections or [
        d["edge_collection"]
        for d in definitions
        if set(d["from_vertex_collections"]) | set(d["to_vertex_collections"])
        <= set(vertices)
    ]
    if not edges:
        raise ValueError(
            f"No edge collection of {graph_name!r} connects only "
            f"{', '.join(vertices)}; add vertex collections or name the edges."
        )
    return vertices, list(edges)


def _default_result_collection(graph_name: str, algorithm: str) -> str:
    """One collection per graph and algorithm, so runs do not mix results."""
    name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{graph_name}_{algorithm}_results")
    return name if name[0].isalpha() else f"g{name}"  # must start with a letter


def _check_parameters(gae: Any, algorithm: str, parameters: Dict[str, Any]) -> None:
    """Reject parameters the engine would otherwise ignore without saying so."""
    accepted = set(inspect.signature(getattr(gae, f"run_{algorithm}")).parameters)
    accepted.discard("graph_id")
    unknown = sorted(set(parameters) - accepted)
    if unknown:
        raise ValueError(
            f"{algorithm} does not take {', '.join(unknown)}. "
            f"Accepted: {', '.join(sorted(accepted)) or 'no parameters'}."
        )


@mcp.tool()
def run_analysis(
    graph_name: str,
    algorithm: str,
    vertex_collections: Optional[List[str]] = None,
    edge_collections: Optional[List[str]] = None,
    parameters: Optional[Dict[str, Any]] = None,
    result_collection: Optional[str] = None,
) -> dict:
    """Run a single graph algorithm directly via the GAE orchestrator.

    THIS STARTS A BILLABLE ENGINE. It deploys one, loads the graph, runs the
    algorithm, stores the results in the database and deletes the engine again.
    The call blocks until all of that is done, usually for several minutes.
    It refuses to start while another engine is running, so it never disturbs
    or deletes an engine it did not start.

    Use start_workflow instead for the full AI planning pipeline.

    Args:
        graph_name: Name of the ArangoDB named graph.
        algorithm: Algorithm to run. Supported: pagerank, wcc, scc,
            label_propagation, betweenness.
        vertex_collections: Optional subset of the graph's vertex collections.
        edge_collections: Optional subset of the graph's edge collections.
            Defaults to those that connect only the chosen vertex collections.
        parameters: Optional algorithm-specific parameter overrides (dict),
            e.g. {"damping_factor": 0.9, "maximum_supersteps": 50} for pagerank.
        result_collection: Collection to store results in. Defaults to
            "<graph_name>_<algorithm>_results".

    Returns a dict with keys: status, algorithm, result_collection,
        result_field, result_count, vertex_count, edge_count, duration_seconds,
        estimated_cost_usd, engine_id, engine_still_running, error.
        status is "completed", "failed", or "unverified" when the engine
        reported success but no results were found. If engine_still_running is
        true the engine is still billing and must be deleted by hand.
    """
    name = algorithm.strip().lower()
    name = _ALGORITHM_ALIASES.get(name, name)
    if name not in ALGORITHM_RESULT_FIELDS:
        raise ValueError(
            f"Unsupported algorithm {algorithm!r}. "
            f"Supported: {', '.join(ALGORITHM_RESULT_FIELDS)}."
        )

    # stdout carries the MCP protocol on the stdio transport, and the library
    # reports progress with print(). Send that to stderr, which hosts log.
    with contextlib.redirect_stdout(sys.stderr):
        # Everything that can be rejected is rejected before an engine starts.
        vertices, edges = _resolve_collections(
            get_db_connection(), graph_name, vertex_collections, edge_collections
        )
        gae = get_gae_connection()
        _check_parameters(gae, name, parameters or {})

        running = _running_engine_ids(gae)
        if running:
            raise RuntimeError(
                f"Not started: engine(s) already running: {', '.join(running)}. "
                "They may be in use, so this tool will not reuse or delete them. "
                "Wait for them to finish, or ask their owner to remove them."
            )

        target = result_collection or _default_result_collection(graph_name, name)
        config = AnalysisConfig(
            name=f"mcp:{graph_name}:{name}",
            algorithm=name,
            vertex_collections=vertices,
            edge_collections=edges,
            algorithm_params=parameters or {},
            target_collection=target,
            # Not left to GAE_AUTO_CLEANUP*: this tool always removes the engine
            # it started, and never one it did not.
            auto_cleanup=True,
            auto_cleanup_existing=False,
        )
        result = GAEOrchestrator(gae_connection=gae).run_analysis(config)

    # Both connections forget their engine only once it has been deleted.
    leftover = getattr(gae, "current_engine_id", None) or getattr(
        gae, "engine_id", None
    )
    error = result.error_message
    if result.status == AnalysisStatus.FAILED:
        status = "failed"
    elif not result.documents_updated:
        status = "unverified"
        error = f"The engine reported success, but {target!r} holds no results."
    else:
        # A finished run reads CLEANING_UP, because cleanup comes last.
        status, error = "completed", None

    return {
        "status": status,
        "algorithm": name,
        "result_collection": target,
        "result_field": config.result_field,
        "result_count": result.documents_updated,
        "vertex_count": result.vertex_count,
        "edge_count": result.edge_count,
        "duration_seconds": result.duration_seconds,
        "estimated_cost_usd": result.estimated_cost_usd,
        "engine_id": result.engine_id or leftover,
        "engine_still_running": bool(leftover),
        "error": error,
    }


# ---------------------------------------------------------------------------
# cleanup_engines
# ---------------------------------------------------------------------------
@mcp.tool()
def cleanup_engines(dry_run: bool = True) -> dict:
    """Stop and remove idle or stale GAE engine instances.

    Args:
        dry_run: If True (default), report what would be cleaned up without
            actually deleting anything. Set to False to perform the cleanup.

    Returns a dict with keys: cleaned_up (list of engine ids), dry_run.
    """
    gae_config = get_gae_config()
    manager = GAEManager(gae_config)

    try:
        engines = manager.list_engines() or []
        idle_ids = []
        for eng in engines:
            eid = eng.get("id") if isinstance(eng, dict) else getattr(eng, "id", None)
            status = (
                eng.get("status")
                if isinstance(eng, dict)
                else str(getattr(eng, "status", ""))
            ).lower()
            if status in ("idle", "stopped", "error"):
                idle_ids.append(eid)

        if not dry_run:
            for eid in idle_ids:
                try:
                    manager.delete_engine(eid)
                except Exception:
                    pass

        return {"cleaned_up": idle_ids, "dry_run": dry_run}
    except Exception as exc:
        return {"error": str(exc), "dry_run": dry_run}
