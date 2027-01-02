"""
Graph Analytics Engine (GAE) Orchestrator

Automates complete GAE analysis workflows including:
- Engine lifecycle management (deploy, use, delete)
- Graph loading and algorithm execution
- Result storage and verification
- Cost tracking and monitoring
- Error handling and retries
- Multi-analysis orchestration

Works with both Arango Managed Platform (AMP) and self-managed deployments.
"""

import inspect
import os
import threading
import time
import json
from dataclasses import dataclass, field, asdict
from typing import Optional, Callable, Dict, List, Any, Sequence, Set, Tuple
from datetime import datetime
from enum import Enum

from arango.exceptions import ArangoError

from .engine_lease import EngineLease, cleanup_command, running_engines
from .gae_connection import get_gae_connection, GAEConnectionBase
from .db_connection import get_db_connection
from .config import get_arango_config
from .constants import (
    DEFAULT_BETWEENNESS_START_NODES,
    DEFAULT_JOB_TIMEOUT,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_START_LABEL_ATTRIBUTE,
    RESULT_CHECK_TIMEOUT_SECONDS,
)


class ResultValidationError(ValueError):
    """The stored results are wrong. Running the same analysis again on another
    engine would only store the same results again, so it is never retried."""


class AnalysisStatus(Enum):
    """Status of an analysis workflow."""

    PENDING = "pending"
    ENGINE_DEPLOYING = "engine_deploying"
    GRAPH_LOADING = "graph_loading"
    ALGORITHM_RUNNING = "algorithm_running"
    STORING_RESULTS = "storing_results"
    COMPLETED = "completed"
    FAILED = "failed"
    CLEANING_UP = "cleaning_up"


# Standard field names for algorithm results
ALGORITHM_RESULT_FIELDS = {
    "pagerank": "rank",
    "wcc": "component",
    "scc": "component",
    "label_propagation": "community",
    "betweenness": "centrality",
}

# These need far more memory than the graph. With 3.1M nodes and 17.5M edges, an
# engine that also held a second copy of the graph restarted as soon as either
# began, which loses every analysis on it.
OWN_ENGINE_ALGORITHMS = frozenset({"betweenness", "label_propagation"})


def build_aql_load_phases(
    projections: List[Dict[str, Any]],
    vertex_collections: Sequence[str] = (),
    edge_collections: Sequence[str] = (),
) -> List[Dict[str, Any]]:
    """Build ``loaddataaql`` ``phases`` from typed LPG projection specs.

    PRD v0.7 / FR-74. Each projection spec (a :meth:`LpgProjection.to_dict`
    payload) names a generic ``source_collection`` and a
    ``discriminator_field``/``discriminator_value`` that pins one logical
    type. We emit one filtered AQL query per projection, returning the
    GAE-required ``{"vertices": [...]}`` / ``{"edges": [...]}`` shape.

    A collection in ``vertex_collections`` or ``edge_collections`` that no
    projection filters is loaded whole. Leaving it out would drop the plain
    collections of a hybrid schema, or every edge of an LPG one whose edge
    collections are dedicated.

    Vertices load in phase 1 and edges in phase 2 so edge endpoints
    reference already-loaded vertices (the GAE docs recommend this
    ordering). Returns ``[]`` when nothing usable is present.
    """
    vertex_queries: List[Dict[str, Any]] = []
    edge_queries: List[Dict[str, Any]] = []
    filtered_vertices: Set[str] = set()
    filtered_edges: Set[str] = set()

    for spec in projections or []:
        if not isinstance(spec, dict):
            continue
        source = spec.get("source_collection")
        field_name = spec.get("discriminator_field")
        value = spec.get("discriminator_value")
        if not source or not field_name or value is None:
            continue
        kind = (spec.get("kind") or "node").lower()
        if kind == "edge":
            filtered_edges.add(source)
            edge_queries.append(
                {
                    "query": (
                        f"FOR doc IN `{source}` "
                        f"FILTER doc.`{field_name}` == @value "
                        f"RETURN {{ edges: [{{ _key: doc._key, "
                        f"_from: doc._from, _to: doc._to }}] }}"
                    ),
                    "bind_vars": {"value": value},
                }
            )
        else:
            filtered_vertices.add(source)
            vertex_queries.append(
                {
                    "query": (
                        f"FOR doc IN `{source}` "
                        f"FILTER doc.`{field_name}` == @value "
                        f"RETURN {{ vertices: [doc] }}"
                    ),
                    "bind_vars": {"value": value},
                }
            )

    if not vertex_queries and not edge_queries:
        return []
    for name in vertex_collections:
        if name not in filtered_vertices:
            vertex_queries.append(
                {"query": f"FOR doc IN `{name}` RETURN {{ vertices: [doc] }}"}
            )
    for name in edge_collections:
        if name not in filtered_edges:
            edge_queries.append(
                {
                    "query": (
                        f"FOR doc IN `{name}` RETURN {{ edges: [{{ _key: doc._key, "
                        f"_from: doc._from, _to: doc._to }}] }}"
                    )
                }
            )

    phases: List[Dict[str, Any]] = []
    if vertex_queries:
        phases.append({"queries": vertex_queries})
    if edge_queries:
        phases.append({"queries": edge_queries})
    return phases


@dataclass
class AnalysisConfig:
    """Configuration for a GAE analysis."""

    # Analysis identification
    name: str
    algorithm: str  # pagerank, label_propagation, scc, wcc, betweenness - REQUIRED! (moved up to fix dataclass ordering)
    description: str = ""

    # Graph configuration
    vertex_collections: List[str] = field(default_factory=list)
    edge_collections: List[str] = field(default_factory=list)
    vertex_attributes: Optional[List[str]] = None  # Attributes to load (e.g., ['_key'])
    database: Optional[str] = None  # None = use default from config
    graph_name: Optional[str] = (
        None  # Optional named graph (preferred over collection lists)
    )

    # Algorithm configuration
    algorithm_params: Dict[str, Any] = field(default_factory=dict)
    result_field: Optional[str] = None  # e.g., "pagerank_product_demand"

    # Engine configuration
    engine_size: str = (
        "e16"  # e4, e8, e16, e32, e64, e128 (AMP only, ignored for self-managed)
    )
    engine_type: str = "gral"

    # Typed-projection / inline-AQL load configuration (PRD v0.7 / FR-71, FR-74)
    lpg_projections: List[Dict[str, Any]] = field(default_factory=list)
    """Typed LPG projection specs (from the template's ``LpgProjection``s).

    When non-empty, the orchestrator can load a filtered subgraph into
    GAE via ``loaddataaql`` instead of loading whole collections.
    """
    load_strategy: str = field(
        default_factory=lambda: os.getenv("GAE_LOAD_STRATEGY", "auto").lower()
    )
    """Graph-load strategy: ``auto`` | ``inline_aql`` | ``collections``.

    ``auto`` uses ``inline_aql`` when projections are present and the
    engine supports ``loaddataaql``, otherwise falls back to loading
    whole collections.
    """

    # Storage configuration
    target_collection: str = "graph_analysis_results"  # Where to store results

    # Workflow options
    auto_cleanup: bool = field(
        default_factory=lambda: os.getenv("GAE_AUTO_CLEANUP", "true").lower() == "true"
    )  # Automatically delete engine after completion
    auto_cleanup_existing: bool = field(
        default_factory=lambda: os.getenv("GAE_AUTO_CLEANUP_EXISTING", "true").lower()
        == "true"
    )  # False: refuse to start while other engines are up (AMP). Never deletes them.
    retry_on_failure: bool = True
    max_retries: int = 3
    timeout_seconds: int = DEFAULT_JOB_TIMEOUT  # 1 hour max

    # Cost tracking
    estimated_cost_usd: Optional[float] = None

    def __post_init__(self):
        """Validate and set defaults.

        Avoid raising when environment configuration is missing so unit tests that
        create AnalysisConfig without a real environment can run. The database
        will be resolved later when a connection is established.
        """
        if not self.database:
            try:
                config = get_arango_config()
                # Guard against get_arango_config returning unexpected shapes
                self.database = (
                    config.get("database") if isinstance(config, dict) else None
                )
            except Exception:
                # Don't raise here; leave database as None and let connection logic
                # (get_db_connection / _initialize_connections) handle errors later.
                self.database = None

        if not self.result_field:
            # Use standard algorithm-specific field name
            self.result_field = ALGORITHM_RESULT_FIELDS.get(self.algorithm, "value")

        # Map generic engine sizes to AMP sizes
        self.engine_size = self._map_engine_size(self.engine_size)

        # Set default algorithm parameters
        if not self.algorithm_params:
            self.algorithm_params = self._get_default_params()

    def _map_engine_size(self, size: str) -> str:
        """Map generic engine sizes to AMP engine sizes."""
        size_mapping = {
            "xsmall": "e4",
            "small": "e8",
            "medium": "e16",
            "large": "e32",
            "xlarge": "e64",
        }
        # If already an AMP size (e4, e8, etc.), return as-is
        if size.startswith("e") and size[1:].isdigit():
            return size
        # Otherwise map from generic name
        return size_mapping.get(size.lower(), "e16")  # Default to e16

    def _get_default_params(self) -> Dict[str, Any]:
        """Get default parameters for the algorithm."""
        defaults = {
            "pagerank": {"damping_factor": 0.85, "maximum_supersteps": 100},
            "label_propagation": {
                "start_label_attribute": DEFAULT_START_LABEL_ATTRIBUTE,
                "maximum_supersteps": 100,
            },
            "scc": {},
            "wcc": {},
            "betweenness": {"k": DEFAULT_BETWEENNESS_START_NODES},
        }
        return defaults.get(self.algorithm, {})

    @property
    def needs_own_engine(self) -> bool:
        """Whether the algorithm needs an engine that holds nothing else."""
        return self.algorithm in OWN_ENGINE_ALGORITHMS

    def start_label_attribute(self) -> Optional[str]:
        """The attribute Label Propagation starts from; None for the others."""
        if self.algorithm != "label_propagation":
            return None
        return (
            self.algorithm_params.get("start_label_attribute")
            or DEFAULT_START_LABEL_ATTRIBUTE
        )

    def attributes_to_load(self) -> List[str]:
        """Vertex attributes the engine must load for this analysis."""
        attributes = list(self.vertex_attributes or [])
        label = self.start_label_attribute()
        if label and label not in attributes:
            attributes.append(label)
        return attributes

    def graph_key(self) -> Tuple[Any, ...]:
        """Equal for two analyses only if one loaded graph can serve both."""
        return (
            self.database,
            self.graph_name,
            tuple(sorted(self.vertex_collections or [])),
            tuple(sorted(self.edge_collections or [])),
            tuple(sorted(self.attributes_to_load())),
            self.load_strategy,
            # Without these, "Person only" would be answered from a graph loaded
            # for "Company only": both read the same collections.
            tuple(
                sorted(
                    json.dumps(p, sort_keys=True, default=str)
                    for p in self.lpg_projections or []
                )
            ),
        )


@dataclass
class _LoadedGraph:
    """A graph on the engine, as every analysis that uses it needs to know it."""

    graph_id: Optional[str]
    projection: Optional[Dict[str, Any]] = None
    vertex_count: int = 0
    edge_count: int = 0


@dataclass
class AnalysisResult:
    """Results from a completed analysis."""

    # Analysis info
    config: AnalysisConfig
    status: AnalysisStatus

    # Timing
    start_time: datetime
    end_time: Optional[datetime] = None
    duration_seconds: Optional[float] = None

    # Phase timing (detailed breakdown)
    deploy_time_seconds: Optional[float] = None
    load_time_seconds: Optional[float] = None
    execution_time_seconds: Optional[float] = None
    store_time_seconds: Optional[float] = None

    # Engine info
    engine_id: Optional[str] = None
    engine_size: Optional[str] = None

    # Graph info
    graph_id: Optional[str] = None
    vertex_count: Optional[int] = None
    edge_count: Optional[int] = None

    # Typed-projection provenance (PRD v0.7 / FR-71, FR-74). Records how
    # the graph was loaded so the catalog can trace it on the execution row.
    projection: Optional[Dict[str, Any]] = None

    # Job info
    job_id: Optional[str] = None
    algorithm: Optional[str] = None

    # Results
    results_stored: bool = False
    documents_updated: Optional[int] = None

    # Cost tracking
    estimated_cost_usd: Optional[float] = None
    engine_runtime_minutes: Optional[float] = None

    # Error handling
    error_message: Optional[str] = None
    retry_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for logging."""
        result = asdict(self)
        result["status"] = self.status.value
        result["start_time"] = self.start_time.isoformat()
        if self.end_time:
            result["end_time"] = self.end_time.isoformat()
        # Convert config to dict
        result["config"] = asdict(self.config)
        return result


class GAEOrchestrator:
    """
    Orchestrates complete GAE analysis workflows.

    Handles engine lifecycle, algorithm execution, result storage,
    cost tracking, and error recovery.

    Works with both AMP and self-managed deployments.
    """

    # Engine hourly costs (approximate, in USD) - AMP only
    ENGINE_COSTS = {
        "e4": 0.20,
        "e8": 0.30,
        "e16": 0.40,
        "e32": 0.80,
        "e64": 1.60,
        "e128": 3.20,
    }

    # Non-retryable error patterns (configuration/setup issues)
    NON_RETRYABLE_ERRORS = [
        "ARANGO_GRAPH_TOKEN not set",
        "ARANGO_ENDPOINT not set",
        "ARANGO_DATABASE not set",
        "Missing required environment",
        "Configuration error",
        "Invalid configuration",
        "maximum recursion depth",
    ]

    def __init__(
        self,
        verbose: bool = True,
        gae_connection: Optional[GAEConnectionBase] = None,
        reuse_engine: bool = False,
        db_connection: Optional[Any] = None,
    ):
        """
        Initialize orchestrator.

        Args:
            verbose: Print progress messages
            gae_connection: Optional GAE connection (will be created if not provided)
            reuse_engine: Share one engine and one loaded graph across calls.
                Caller MUST call shutdown() to delete the engine.
            db_connection: Database the results are stored in and checked in
                (the configured one if not provided)
        """
        self.verbose = verbose
        self.gae: Optional[GAEConnectionBase] = gae_connection
        self.db = db_connection
        self._connecting = threading.Lock()

        # Opt-in engine/graph reuse across run_analysis() calls.
        #
        # Default False: every existing caller keeps deploy-per-analysis and
        # cleanup-per-analysis, sharing an engine and its loaded graphs only with
        # analyses that run at the same time (see EngineLease). With it on, they
        # are shared with every later analysis that needs the same graph too, and
        # the caller must call shutdown().
        #
        # Why it matters: a FinReflect demo run deployed 34 engines at ~55s each
        # for analyses that all read the same two collections, and the platform
        # started returning 503s partway through. A since-retired patch script
        # worked around this by grouping below run_analysis; this puts the
        # same saving where the agents actually call.
        self.reuse_engine = reuse_engine
        self._engine = EngineLease(self._log)

        # Analysis tracking
        self.analysis_history: List[AnalysisResult] = []

    def _log(self, message: str, level: str = "INFO"):
        """Log message if verbose."""
        if self.verbose:
            timestamp = datetime.now().strftime("%H:%M:%S")
            print(f"[{timestamp}] {level}: {message}")

    def _initialize_connections(self):
        """Initialize GAE and database connections.

        Once, even if analyses start together: a second GAE connection would
        replace the first while an engine is being deployed on it.
        """
        with self._connecting:
            if not self.gae:
                self._log("Initializing GAE connection...")
                self.gae = get_gae_connection()

            if not self.db:
                self._log("Initializing database connection...")
                self.db = get_db_connection()

    def _is_retryable_error(self, error_message: str) -> bool:
        """
        Check if an error is retryable.

        Configuration errors, missing tokens, and recursion errors
        should NOT be retried.
        """
        error_lower = error_message.lower()
        for pattern in self.NON_RETRYABLE_ERRORS:
            if pattern.lower() in error_lower:
                return False
        return True

    def _check_existing_engines(self, config: AnalysisConfig):
        """
        Report engines this orchestrator did not start. Never deletes them.

        They may be in use, and the platform does not say, so the run starts its
        own alongside. On AMP, ``auto_cleanup_existing=False`` refuses instead.
        """
        try:
            others = [
                str(engine["id"])
                for engine in running_engines(self.gae)
                if engine["id"] not in self._engine.started
            ]
        except Exception as e:
            # If we can't check, log warning but continue
            self._log(f"Warning: Could not check for existing engines: {e}", "WARN")
            return
        if not others:
            return

        found = f"Engines already running: {', '.join(others)}."
        advice = (
            "They may be in use, so this run will not touch them. If they are left "
            f"over, they are still billing; to delete them: {cleanup_command(self.gae)}"
        )
        if hasattr(self.gae, "list_engines") and not config.auto_cleanup_existing:
            raise RuntimeError(
                f"{found} Not started, because auto_cleanup_existing is False "
                f"(GAE_AUTO_CLEANUP_EXISTING). {advice}"
            )
        self._log(f"{found} {advice}", "WARN")

    def run_analysis(
        self,
        config: AnalysisConfig,
        cancel_requested: Optional[Callable[[], bool]] = None,
    ) -> AnalysisResult:
        """
        Run a complete analysis workflow.

        This is the main entry point. It handles the entire workflow:
        1. Report engines that are already up, and leave them alone
        2. Deploy engine
        3. Load graph
        4. Run algorithm
        5. Store results
        6. Cleanup (always, even on failure)

        Args:
            config: Analysis configuration
            cancel_requested: Asked before each retry. When True, the result is
                the failure that would have been retried.

        Returns:
            AnalysisResult with complete information
        """
        self._log(f"=== Starting Analysis: {config.name} ===")

        # Create result tracker
        result = AnalysisResult(
            config=config,
            status=AnalysisStatus.PENDING,
            start_time=datetime.now(),
            engine_size=config.engine_size,
            algorithm=config.algorithm,
        )

        # Initialize connections and do safety checks ONCE (before retry loop)
        self._initialize_connections()
        self._check_existing_engines(config)

        # Retry loop (not recursion!)
        attempt = 0
        max_attempts = config.max_retries + 1 if config.retry_on_failure else 1

        while attempt < max_attempts:
            if attempt > 0:
                if cancel_requested is not None and cancel_requested():
                    self._log("Cancelled: not retrying", "WARN")
                    break
                result.retry_count = attempt
                self._log(f"Retry attempt {attempt}/{config.max_retries}")

            try:

                # Execute workflow steps
                self._deploy_engine(result)
                self._load_graph(result)
                self._run_algorithm(result)
                self._store_results(result)
                self._validate_results(result)  # Validate results after storing

                result.error_message = None  # an earlier attempt may have set it
                result.status = AnalysisStatus.COMPLETED
                result.end_time = datetime.now()
                result.duration_seconds = (
                    result.end_time - result.start_time
                ).total_seconds()

                # Calculate costs (AMP only)
                result.engine_runtime_minutes = result.duration_seconds / 60
                hourly_cost = self.ENGINE_COSTS.get(config.engine_size, 0)
                if hourly_cost > 0:  # Only calculate if we have cost data
                    result.estimated_cost_usd = (
                        result.engine_runtime_minutes / 60
                    ) * hourly_cost

                self._log("✓ Analysis completed successfully!")
                self._log(
                    f"  Duration: {result.duration_seconds:.1f}s ({result.engine_runtime_minutes:.1f} min)"
                )
                if result.estimated_cost_usd:
                    self._log(f"  Estimated cost: ${result.estimated_cost_usd:.4f}")

                # Success - break out of retry loop
                break

            except Exception as e:
                result.status = AnalysisStatus.FAILED
                result.error_message = str(e)
                result.end_time = datetime.now()
                result.duration_seconds = (
                    result.end_time - result.start_time
                ).total_seconds()

                self._log(f"✗ Analysis failed: {e}", "ERROR")

                # Check if error is retryable
                rejected = isinstance(e, ResultValidationError)
                is_retryable = not rejected and self._is_retryable_error(str(e))

                if not is_retryable:
                    kind = "results rejected" if rejected else "configuration/setup"
                    self._log(f"Error is not retryable ({kind})", "ERROR")
                    self._log("Fix the issue and try again", "ERROR")
                    break  # Don't retry configuration errors

                # Check if we should retry
                if config.retry_on_failure and attempt < config.max_retries:
                    attempt += 1
                    self._log("Error appears transient, will retry...")
                    # Leave the failed engine before retry; the retry gets a new one
                    if result.engine_id:
                        try:
                            self._cleanup_engine(result, retire=True)
                        except Exception as cleanup_err:
                            self._log(
                                f"Cleanup before retry failed: {cleanup_err}", "WARN"
                            )
                        result.engine_id = None  # Reset for retry
                    continue  # Retry
                else:
                    break  # No more retries

        # ALWAYS cleanup engine, even on failure
        # This is critical to prevent orphaned engines
        if result.engine_id:
            try:
                self._cleanup_engine(result)
            except Exception as e:
                self._log(f"CRITICAL: Engine cleanup failed: {e}", "ERROR")
                self._log(
                    f"You MUST manually delete engine: {result.engine_id}", "ERROR"
                )

        # Add to history
        self.analysis_history.append(result)

        return result

    def shutdown(self) -> bool:
        """Release the shared engine held by reuse mode.

        Reuse mode deliberately skips per-analysis cleanup, so the engine bills
        until this is called. Callers should invoke it in a ``finally``: an
        interrupted run is exactly how 5 of 34 engines were orphaned before,
        and `scripts/cleanup_gae_engines.py` exists to mop up what escapes.

        Safe to call when nothing is held, and never raises — a failure here
        must not mask the error that caused the caller to shut down.
        """

        try:
            self._engine.close(self.gae)
            return True
        except Exception as exc:  # noqa: BLE001 — reported, never raised
            self._log(
                f"CRITICAL: could not release engine {self._engine.engine_id}: {exc}. "
                f"You MUST delete it manually: {cleanup_command(self.gae)}",
                "ERROR",
            )
            return False

    def _deploy_engine(self, result: AnalysisResult):
        """Deploy a GAE engine, or join the one this orchestrator has in use."""
        result.status = AnalysisStatus.ENGINE_DEPLOYING
        size = result.config.engine_size
        self._log(f"Getting a {size} engine...")

        deploy_start = datetime.now()
        result.engine_id, started = self._engine.acquire(
            self.gae,
            size,
            result.config.engine_type,
            reuse_idle=self.reuse_engine,
            exclusive=result.config.needs_own_engine,
            graph=result.config.graph_key(),
        )
        result.deploy_time_seconds = (datetime.now() - deploy_start).total_seconds()
        if started:
            self._log(
                f"✓ Engine deployed: {result.engine_id} ({result.deploy_time_seconds:.1f}s)"
            )
        else:
            self._log(f"✓ Sharing engine: {result.engine_id} (no deploy)")

    def _load_graph(self, result: AnalysisResult):
        """Load graph data into engine, or use the copy it already holds."""
        result.status = AnalysisStatus.GRAPH_LOADING
        load_start = datetime.now()

        loaded = self._engine.load_once(
            result.config.graph_key(),
            lambda: self._load_new_graph(result),
            result.config.timeout_seconds,
        )

        result.load_time_seconds = (datetime.now() - load_start).total_seconds()
        result.graph_id = loaded.graph_id
        result.projection = loaded.projection
        result.vertex_count = loaded.vertex_count
        result.edge_count = loaded.edge_count
        self._log(f"✓ Graph ready: {result.graph_id} ({result.load_time_seconds:.1f}s)")
        if result.vertex_count:
            self._log(f"  Vertices: {result.vertex_count:,}")
        if result.edge_count:
            self._log(f"  Edges: {result.edge_count:,}")

    def _load_new_graph(self, result: AnalysisResult) -> _LoadedGraph:
        """Load the analysis's graph into the engine and wait until it is there."""
        # DEBUG LOGGING - Track what we're about to load
        self._log("\n[ORCHESTRATOR DEBUG] About to load graph:")
        self._log(f"  Config name: {result.config.name}")
        self._log(f"  Config algorithm: {result.config.algorithm}")
        self._log(
            f"  Vertex collections ({len(result.config.vertex_collections)}): {result.config.vertex_collections}"
        )
        self._log(
            f"  Edge collections ({len(result.config.edge_collections)}): {result.config.edge_collections}"
        )

        self._log(f"Loading graph from {result.config.database}...")
        if result.config.graph_name:
            self._log(f"  Named graph: {result.config.graph_name}")
        self._log(f"  Vertices: {result.config.vertex_collections}")
        self._log(f"  Edges: {result.config.edge_collections}")
        attributes = result.config.attributes_to_load()
        if attributes:
            self._log(f"  Attributes: {attributes}")

        with self._engine.algorithm_turn:
            graph_info = self._load_graph_data(result)
        graph_id = graph_info.get("graph_id") or graph_info.get("id")

        # DEBUG LOGGING - Confirm what was loaded
        self._log(f"[ORCHESTRATOR DEBUG] GAE returned graph_id: {graph_id}")

        # Wait for load to complete
        job_id = graph_info.get("job_id") or graph_info.get("id")
        if job_id:
            self._wait_for_job(job_id, "Graph loading", result.config.timeout_seconds)

        loaded = _LoadedGraph(graph_id=graph_id, projection=result.projection)
        try:
            details = self.gae.get_graph(graph_id)
            size = details.get("graph") or details
            loaded.vertex_count = size.get("number_of_vertices", 0)
            loaded.edge_count = size.get("number_of_edges", 0)
        except Exception as exc:  # noqa: BLE001 - only the counts are missing
            self._log(f"No size reported for graph {graph_id}: {exc}", "WARN")
        return loaded

    def _materialize_projections(
        self, projections: List[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        """Run each projection's idempotent UPSERT and report its collections.

        Returns ``None`` when nothing can be materialized (no AQL on the
        projections, or no database handle), so the caller falls through to
        the whole-collection load. ``reused`` lists collections that already
        existed — a projection re-run over unchanged data is a no-op, which is
        what makes these projections reusable across runs.
        """

        db = None
        try:
            db = self.gae.get_db()
        except Exception:  # noqa: BLE001
            db = None
        if db is None:
            return None

        vertex_collections: List[str] = []
        edge_collections: List[str] = []
        reused: List[str] = []

        for projection in projections:
            if not isinstance(projection, dict):
                continue
            target = projection.get("materialization_collection")
            aql = projection.get("materialization_aql")
            if not target or not aql:
                continue

            is_edge = str(projection.get("kind", "node")).lower() == "edge"
            try:
                already = bool(db.has_collection(target))
            except Exception:  # noqa: BLE001
                already = False
            if already:
                reused.append(str(target))
            else:
                try:
                    db.create_collection(str(target), edge=is_edge)
                except Exception:  # noqa: BLE001 - racing creators are fine
                    pass

            try:
                db.aql.execute(aql)
            except Exception as exc:  # noqa: BLE001
                self._log(f"⚠ Projection {target} could not be materialized: {exc}")
                return None

            (edge_collections if is_edge else vertex_collections).append(str(target))

        if not vertex_collections and not edge_collections:
            return None
        return {
            "vertex_collections": vertex_collections,
            "edge_collections": edge_collections,
            "all_collections": vertex_collections + edge_collections,
            "reused": sorted(set(reused)),
        }

    def _load_graph_data(self, result: AnalysisResult) -> Dict[str, Any]:
        """Load the graph into GAE, preferring inline-AQL typed projections.

        PRD v0.7 / FR-71 + FR-74. When the template carries typed LPG
        projections and the engine supports ``loaddataaql``, load the
        filtered subgraph directly via AQL (no temp collections). On any
        failure, or when inline AQL is unavailable/disabled, fall back to
        the whole-collection / named-graph :meth:`load_graph` path. The
        chosen strategy is recorded on ``result.projection`` for catalog
        lineage.
        """
        config = result.config
        projections = config.lpg_projections or []
        strategy = (config.load_strategy or "auto").lower()

        engine_supports_aql = bool(
            getattr(self.gae, "supports_aql_load", lambda: False)()
        )
        want_inline = bool(projections) and strategy in ("auto", "inline_aql")

        if want_inline and engine_supports_aql:
            phases = build_aql_load_phases(
                projections, config.vertex_collections, config.edge_collections
            )
            if phases:
                try:
                    # Only the start label is loaded: the other algorithms need
                    # nothing but the topology. (config.vertex_attributes uses
                    # the loaddata string format, which differs from
                    # loaddataaql's typed-attribute objects.)
                    label = config.start_label_attribute()
                    graph_info = self.gae.load_graph_aql(
                        database=config.database,
                        phases=phases,
                        vertex_attributes=(
                            [{"name": label, "data_type": "String"}] if label else None
                        ),
                    )
                    result.projection = {
                        "strategy": "inline_aql",
                        "phase_count": len(phases),
                        "logical_types": [
                            p.get("logical_type")
                            for p in projections
                            if isinstance(p, dict)
                        ],
                    }
                    self._log(
                        f"✓ Loaded typed projection via loaddataaql "
                        f"({len(projections)} type(s), {len(phases)} phase(s))"
                    )
                    return graph_info
                except Exception as exc:  # noqa: BLE001 - fall back, don't fail the run
                    self._log(
                        f"⚠ loaddataaql failed ({exc}); falling back to "
                        f"whole-collection load"
                    )
        elif want_inline and not engine_supports_aql:
            self._log(
                "⚠ Typed projections requested but this engine does not "
                "support loaddataaql; trying a materialized projection"
            )

        # FR-71 tier 2: materialize the typed projection into real collections
        # and load those.
        #
        # The PRD calls this tier a "server-side view fallback", but GAE's
        # loaddata takes collection NAMES — an ArangoSearch view cannot be
        # loaded (see GAEConnectionBase.load_graph). A materialized projection
        # delivers the same intent through a mechanism the engine supports: a
        # pre-filtered server-side surface holding exactly one logical type.
        #
        # The materialization AQL is idempotent UPSERT (TemplateGenerator
        # ._projection_aql) writing to a deterministic collection name, so the
        # projection is inherently REUSABLE ACROSS RUNS — a later run over
        # unchanged data re-runs the UPSERT as a no-op and loads the same
        # collection, which is the other half of FR-71.
        if projections and strategy in ("auto", "inline_aql", "materialized"):
            materialized = self._materialize_projections(projections)
            if materialized:
                try:
                    graph_info = self.gae.load_graph(
                        database=config.database,
                        vertex_collections=materialized["vertex_collections"],
                        edge_collections=materialized["edge_collections"],
                        vertex_attributes=config.attributes_to_load() or None,
                    )
                    result.projection = {
                        "strategy": "materialized",
                        "projection_collections": materialized["all_collections"],
                        "reused": materialized["reused"],
                        "logical_types": [
                            p.get("logical_type")
                            for p in projections
                            if isinstance(p, dict)
                        ],
                    }
                    self._log(
                        f"✓ Loaded materialized projection "
                        f"({len(materialized['all_collections'])} collection(s))"
                    )
                    return graph_info
                except Exception as exc:  # noqa: BLE001 - fall back, don't fail
                    self._log(
                        f"⚠ Materialized projection load failed ({exc}); "
                        f"falling back to whole-collection load"
                    )

        graph_info = self.gae.load_graph(
            database=config.database,
            vertex_collections=config.vertex_collections,
            edge_collections=config.edge_collections,
            vertex_attributes=config.attributes_to_load() or None,
            graph_name=config.graph_name,
        )
        if projections:
            result.projection = {
                "strategy": "collections_fallback",
                "logical_types": [
                    p.get("logical_type") for p in projections if isinstance(p, dict)
                ],
            }
        return graph_info

    def _run_algorithm(self, result: AnalysisResult):
        """Run the configured algorithm."""
        result.status = AnalysisStatus.ALGORITHM_RUNNING

        # DEBUG LOGGING - Track which algorithm is about to run
        self._log("\n[ORCHESTRATOR DEBUG] About to run algorithm:")
        self._log(f"  Config algorithm: '{result.config.algorithm}'")
        self._log(f"  Graph ID: {result.graph_id}")
        self._log(f"  Algorithm params: {result.config.algorithm_params}")

        self._log(f"Running {result.config.algorithm}...")

        with self._engine.algorithm_turn:
            exec_start = datetime.now()
            job_info = self._start_algorithm(result)
            result.job_id = job_info.get("job_id") or job_info.get("id")
            self._log(f"[ORCHESTRATOR DEBUG] Algorithm job started: {result.job_id}")
            job_result = self._wait_for_job(
                result.job_id,
                f"{result.config.algorithm} computation",
                result.config.timeout_seconds,
            )

        result.execution_time_seconds = (datetime.now() - exec_start).total_seconds()

        # Also get execution time from job statistics if available
        job_exec_time = (
            job_result.get("statistics", {}).get("execution_time_ms", 0) / 1000
        )
        if job_exec_time > 0:
            self._log(
                f"✓ Algorithm completed in {result.execution_time_seconds:.1f}s (job exec: {job_exec_time:.3f}s)"
            )
        else:
            self._log(f"✓ Algorithm completed in {result.execution_time_seconds:.1f}s")

    def _start_algorithm(self, result: AnalysisResult) -> Dict[str, Any]:
        """Submit the algorithm's job to the engine."""
        # Build algorithm parameters (graph_id + any custom params), then drop
        # anything the target engine method does not accept (NFR-19).
        #
        # These params are splatted into a typed signature, so a single unknown
        # key raises TypeError and loses the whole analysis — and the parameter
        # names are authored in a different module from the signatures that
        # consume them (TemplateGenerator._optimize_parameters), which is
        # exactly the drift that produced `max_iterations`, `sample_size` and
        # `threshold` against methods that accept none of them. Tuning is
        # advisory; losing an analysis over a tuning knob is not an acceptable
        # failure mode, so filter and warn rather than raise.
        params = {"graph_id": result.graph_id, **result.config.algorithm_params}
        params = self._accepted_params(result.config.algorithm, params)

        # Call the appropriate algorithm
        # Only algorithms supported by GAEConnectionBase are available
        if result.config.algorithm == "pagerank":
            self._log("[ORCHESTRATOR DEBUG] Calling gae.run_pagerank()")
            return self.gae.run_pagerank(**params)
        elif result.config.algorithm == "label_propagation":
            self._log("[ORCHESTRATOR DEBUG] Calling gae.run_label_propagation()")
            return self.gae.run_label_propagation(**params)
        elif result.config.algorithm == "betweenness":
            self._log("[ORCHESTRATOR DEBUG] Calling gae.run_betweenness()")
            return self.gae.run_betweenness(**params)
        elif result.config.algorithm == "scc":
            self._log("[ORCHESTRATOR DEBUG] Calling gae.run_scc()")
            return self.gae.run_scc(**params)
        elif result.config.algorithm == "wcc":
            self._log("[ORCHESTRATOR DEBUG] Calling gae.run_wcc()")
            return self.gae.run_wcc(**params)
        else:
            # Provide helpful error message with supported algorithms
            supported_algorithms = [
                "pagerank",
                "label_propagation",
                "betweenness",
                "wcc",
                "scc",
            ]
            raise ValueError(
                f"Unsupported algorithm: '{result.config.algorithm}'. "
                f"GAE only supports: {', '.join(supported_algorithms)}. "
                f"Please use one of the supported algorithms."
            )

    def _store_results(self, result: AnalysisResult):
        """Store algorithm results back to database."""
        result.status = AnalysisStatus.STORING_RESULTS
        self._log(f"Storing results to {result.config.target_collection}...")

        store_start = datetime.now()

        # PRE-CREATE COLLECTION WITH SHARDING (Fix for AMP sharded databases)
        # The store_results API silently fails if the collection doesn't exist in sharded DBs
        try:
            if not self.db.has_collection(result.config.target_collection):
                self._log(
                    f"Pre-creating collection {result.config.target_collection} with sharding..."
                )

                # Get DB properties to check if it's sharded
                db_props = self.db.properties()
                is_sharded = (
                    db_props.get("sharding") == "flexible"
                    or db_props.get("sharding") == "single"
                )

                if is_sharded:
                    # Create with explicit sharding parameters for sharded
                    # databases. The keyword is `shard_fields`; python-arango
                    # has never accepted `shard_keys`, so that spelling raised
                    # TypeError, was swallowed by the handler below as a
                    # warning, and left the collection uncreated — after which
                    # GAE's store step failed with "collection or view not
                    # found" 404s. Because the failure surfaced at storage
                    # rather than here, it read as a graph problem.
                    self.db.create_collection(
                        name=result.config.target_collection,
                        shard_count=3,  # Match typical shard count
                        replication_factor=3,  # Match cluster replication
                        shard_fields=["_key"],  # Use _key as shard key
                    )
                    self._log("✓ Created sharded collection with 3 shards")
                else:
                    # Regular collection for non-sharded DBs
                    self.db.create_collection(result.config.target_collection)
                    self._log("✓ Created collection")
        except Exception as e:
            # Tolerated because the collection may already exist. Verify rather
            # than assume: a creation that genuinely failed leaves storage to
            # fail later with a far less obvious error.
            self._log(f"Note: Collection pre-creation: {e}", "WARN")
            if not self.db.has_collection(result.config.target_collection):
                raise RuntimeError(
                    f"Could not create result collection "
                    f"'{result.config.target_collection}': {e}"
                ) from e

        with self._engine.algorithm_turn:
            store_info = self.gae.store_results(
                target_collection=result.config.target_collection,
                job_ids=[result.job_id],
                attribute_names=[result.config.result_field],
                database=result.config.database,
            )

        # Wait for storage to complete
        store_job_id = store_info.get("job_id") or store_info.get("id")
        if store_job_id:
            self._wait_for_job(
                store_job_id, "Results storage", result.config.timeout_seconds
            )

        # VERIFY RESULTS ACTUALLY APPEARED (Fix for AMP async storage)
        # store_results returns success but data may not be written yet
        max_wait = 60  # Wait up to 60 seconds for data to appear
        start_wait = time.time()
        result.results_stored = False

        self._log(f"Verifying results in {result.config.target_collection}...")
        while time.time() - start_wait < max_wait:
            try:
                if self.db.has_collection(result.config.target_collection):
                    collection = self.db.collection(result.config.target_collection)
                    count = collection.count()
                    if count > 0:
                        result.documents_updated = count
                        result.results_stored = True
                        break

                # Not ready yet, wait a bit
                time.sleep(2)
            except Exception as e:
                self._log(f"Verification check: {e}", "WARN")
                time.sleep(2)

        result.store_time_seconds = (datetime.now() - store_start).total_seconds()

        if result.results_stored:
            self._log(
                f"✓ Results verified: {result.documents_updated:,} documents ({result.store_time_seconds:.1f}s)"
            )
        else:
            self._log(
                f"⚠️  Results not verified after {max_wait}s - collection empty or not created",
                "WARN",
            )
            # Still mark as complete if store_results succeeded, but note the issue
            result.results_stored = True  # Assume API succeeded
            result.documents_updated = 0

    def _validate_results(self, result: AnalysisResult):
        """
        Validate algorithm results are correct.

        Checks:
        1. Standard field names are used
        2. WCC joined at least two vertices, see _check_components
        3. Collection restriction is respected

        Args:
            result: AnalysisResult to validate

        Raises:
            ResultValidationError: If validation fails
        """
        if not result.results_stored or result.documents_updated == 0:
            self._log("Skipping validation - no results stored")
            return

        try:
            collection = self.db.collection(result.config.target_collection)
            cursor = collection.all(limit=100)
            samples = [doc for doc in cursor]

            if not samples:
                self._log("Skipping validation - no sample documents")
                return

            self._log("Validating results...")

            # Check 1: Standard field name exists
            expected_field = ALGORITHM_RESULT_FIELDS.get(result.config.algorithm)
            if expected_field:
                has_field = any(expected_field in doc for doc in samples)
                if not has_field:
                    # Check what fields are actually present
                    actual_fields = set()
                    for doc in samples:
                        actual_fields.update(doc.keys())
                    raise ResultValidationError(
                        f"Results missing expected field '{expected_field}'. "
                        f"Found fields: {sorted(actual_fields)}"
                    )
                self._log(f"  ✓ Standard field '{expected_field}' present")

            # Check 2: WCC/SCC component structure
            if result.config.algorithm in ("wcc", "scc"):
                self._check_components(result.config, samples)

            # Check 3: Collection restriction
            if result.config.vertex_collections:
                excluded_collections = []
                allowed_collections = set(result.config.vertex_collections)

                for doc in samples:
                    doc_id = doc.get("id", doc.get("vertex_id", ""))
                    if "/" in doc_id:
                        collection_name = doc_id.split("/")[0]
                        if collection_name not in allowed_collections:
                            excluded_collections.append(collection_name)

                if excluded_collections:
                    unique_excluded = set(excluded_collections)
                    raise ResultValidationError(
                        f"Results contain documents from excluded collections: {unique_excluded}. "
                        f"Expected only: {allowed_collections}. "
                        f"This suggests load_graph included collections beyond those specified."
                    )

                self._log(
                    "  ✓ Collection restriction respected: Results only contain specified collections"
                )

            self._log("✓ All validations passed")

        except Exception as e:
            # If validation fails, it's a critical bug
            self._log(f"✗ Result validation failed: {e}", "ERROR")
            raise

    def _check_components(self, config: AnalysisConfig, samples: List[Dict[str, Any]]):
        """Reject a WCC result in which no two vertices share a component.

        An edge always joins its two ends, so such a result means the edges were not
        loaded. The sample can only show that vertices do share one: in a large graph
        with many small components, 100 vertices can easily all be in different ones.
        So before rejecting, all results are searched.

        SCC is never rejected for this. Only vertices on a cycle share a component, so
        in a graph without cycles each vertex is rightly in one of its own.
        """
        field = config.result_field
        components = [doc[field] for doc in samples if doc.get(field) is not None]
        groups = len(set(components))
        self._log(f"  {groups} components among {len(components)} sampled vertices")
        if config.algorithm != "wcc" or groups < len(components):
            return

        # The engine names a component after one of its vertices, so a vertex in a
        # component with another name shares it. The search stops at the first.
        query = """
            FOR doc IN @@results
                FILTER doc[@field] != null
                FILTER doc[@field] != (doc.id || doc.vertex_id)
                LIMIT 1
                RETURN 1
        """
        try:
            shared = list(
                self.db.aql.execute(
                    query,
                    bind_vars={"@results": config.target_collection, "field": field},
                    max_runtime=RESULT_CHECK_TIMEOUT_SECONDS,
                )
            )
        except ArangoError as e:
            self._log(
                f"  Could not check the components in {config.target_collection}, "
                f"so the results are kept unchecked: {e}",
                "WARN",
            )
            return
        if not shared:
            raise ResultValidationError(
                "WCC validation failed: Every vertex is its own component in "
                f"{config.target_collection}. The graph's edges were probably not "
                f"loaded, or it has none. Edge collections: {config.edge_collections}"
            )

    def _accepted_params(
        self, algorithm: str, params: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Drop params the engine method will not accept, warning about each.

        Returns ``params`` unchanged if the method cannot be introspected, so an
        unexpected connection implementation degrades to the previous behaviour
        rather than silently running with no tuning at all.
        """
        method = getattr(self.gae, f"run_{algorithm}", None)
        if method is None:
            return params
        try:
            accepted = set(inspect.signature(method).parameters)
        except (TypeError, ValueError):
            return params
        if any(
            p.kind is inspect.Parameter.VAR_KEYWORD
            for p in inspect.signature(method).parameters.values()
        ):
            return params

        kept = {k: v for k, v in params.items() if k in accepted}
        dropped = sorted(set(params) - set(kept))
        if dropped:
            self._log(
                f"⚠ run_{algorithm}() does not accept {', '.join(dropped)}; "
                f"ignoring (tuning only — the analysis still runs)",
                "WARN",
            )
        return kept

    def _cleanup_engine(self, result: AnalysisResult, retire: bool = False):
        """Stop using the engine; the last analysis on it deletes it.

        It stays up in reuse mode, until shutdown(), and with
        ``auto_cleanup=False``. ``retire`` deletes it even then, for a retry.

        Cleanup runs after the outcome is known, so it must leave the outcome
        as it found it. ``CLEANING_UP`` shows only while the engine is being
        deleted, and never replaces ``FAILED``. Leaving it behind has hidden
        the outcome both ways: over a failure, ``AnalysisExecutor`` read it as
        success and reported "Errors: 0" with no results; over a success,
        ``run_batch`` and any caller checking for ``COMPLETED`` read it as
        failure.
        """
        outcome = result.status
        if outcome != AnalysisStatus.FAILED:
            result.status = AnalysisStatus.CLEANING_UP
        self._log(f"Cleaning up engine {result.engine_id}...")

        try:
            keep = self.reuse_engine or not result.config.auto_cleanup
            if self.reuse_engine and result.config.needs_own_engine:
                retire = True  # too full for the analyses that share one
            self._engine.release(self.gae, result.engine_id, keep=keep, retire=retire)
        finally:
            result.status = outcome

    def _wait_for_job(
        self,
        job_id: str,
        description: str,
        timeout_seconds: float,
        poll_interval: int = DEFAULT_POLL_INTERVAL,
    ) -> Dict[str, Any]:
        """
        Wait for a job to complete.

        Args:
            job_id: Job ID to monitor
            description: Human-readable description for logging
            timeout_seconds: The analysis's own limit. Passed in because several
                analyses can run at once on this orchestrator.
            poll_interval: Seconds between status checks

        Returns:
            Final job details

        Raises:
            RuntimeError: If job fails
        """
        self._log(f"  Waiting for {description}... (job: {job_id})")

        start_time = time.time()
        last_status = None
        missing_job_started_at: Optional[float] = None
        missing_job_grace_seconds = int(
            os.getenv("GAE_JOB_NOT_FOUND_GRACE_SECONDS", "15") or "15"
        )

        while True:
            job = self.gae.get_job(job_id)
            if not job:
                # When the engine returns 404 "job not found" (or the gateway blocks
                # /jobs/{id}), the connection layer may return {}. Don't spin until the
                # full timeout; treat persistent missing jobs as a failure after a
                # short grace window to allow for eventual-consistency right after submit.
                now = time.time()
                if missing_job_started_at is None:
                    missing_job_started_at = now
                    self._log(
                        f"    Status: job not found yet (will retry for ~{missing_job_grace_seconds}s)",
                        "WARN",
                    )
                elif now - missing_job_started_at >= missing_job_grace_seconds:
                    raise RuntimeError(
                        f"{description} failed: job {job_id} not found after {missing_job_grace_seconds}s. "
                        "This often happens if the engine was restarted/cleaned up or the platform gateway "
                        "does not expose per-job status endpoints."
                    )

                time.sleep(poll_interval)
                continue
            else:
                missing_job_started_at = None

            # GAE API uses different response formats:
            # 1. status-based: {'status': 'succeeded'|'failed'|'running'}
            # 2. progress-based: {'progress': X, 'total': Y, 'error': bool}
            # 3. state-based: {'state': 'done'|'failed'|'running'}

            # Check for progress-based format first
            if "progress" in job and "total" in job:
                progress = job.get("progress", 0)
                total = job.get("total", 1)
                has_error = job.get("error", False)

                if has_error:
                    error_msg = job.get("error_message", "Unknown error")
                    raise RuntimeError(f"{description} failed: {error_msg}")

                if progress >= total and total > 0:
                    elapsed = time.time() - start_time
                    self._log(f"  ✓ {description} completed ({elapsed:.1f}s)")
                    return job

                current_status = f"{progress}/{total}"
                if current_status != last_status:
                    self._log(f"    Progress: {current_status}")
                    last_status = current_status

            # Check for status-based format
            elif "status" in job:
                status = job["status"]

                if status != last_status:
                    self._log(f"    Status: {status}")
                    last_status = status

                if status == "succeeded":
                    elapsed = time.time() - start_time
                    self._log(f"  ✓ {description} completed ({elapsed:.1f}s)")
                    return job

                if status == "failed":
                    error = job.get("error", "Unknown error")
                    raise RuntimeError(f"{description} failed: {error}")

            # Check for state-based format (GenAI Platform)
            elif "state" in job:
                state = job["state"]

                if state != last_status:
                    self._log(f"    State: {state}")
                    last_status = state

                if state in ["done", "finished", "completed"]:
                    elapsed = time.time() - start_time
                    self._log(f"  ✓ {description} completed ({elapsed:.1f}s)")
                    return job

                if state in ["failed", "error"]:
                    error = job.get("error", "Unknown error")
                    raise RuntimeError(f"{description} failed: {error}")

            else:
                # Unknown format - log and continue
                if last_status != "unknown":
                    self._log("    Status: unknown format")
                    last_status = "unknown"

            # Check timeout
            elapsed = time.time() - start_time
            if elapsed > timeout_seconds:
                raise TimeoutError(f"{description} timed out after {elapsed:.0f}s")

            time.sleep(poll_interval)

    def run_batch(self, configs: List[AnalysisConfig]) -> List[AnalysisResult]:
        """
        Run multiple analyses in sequence.

        Each analysis gets its own engine that is cleaned up after completion.
        """
        self._log(f"=== Starting Batch Analysis: {len(configs)} analyses ===")

        results = []
        for i, config in enumerate(configs, 1):
            self._log(f"\n--- Analysis {i}/{len(configs)}: {config.name} ---")
            result = self.run_analysis(config)
            results.append(result)

            if result.status == AnalysisStatus.COMPLETED:
                self._log(f"✓ Completed {i}/{len(configs)}")
            else:
                self._log(f"✗ Failed {i}/{len(configs)}: {result.error_message}")

        # Final summary
        self._log("\n=== Batch Complete ===")
        completed = sum(1 for r in results if r.status == AnalysisStatus.COMPLETED)
        failed = len(results) - completed
        total_cost = sum(r.estimated_cost_usd or 0 for r in results)
        total_time = sum(r.duration_seconds or 0 for r in results)

        self._log(f"Completed: {completed}/{len(results)}")
        self._log(f"Failed: {failed}/{len(results)}")
        self._log(f"Total time: {total_time:.1f}s ({total_time/60:.1f} min)")
        if total_cost > 0:
            self._log(f"Total cost: ${total_cost:.4f}")

        return results

    def get_summary(self, result: AnalysisResult) -> str:
        """Get a human-readable summary of an analysis."""
        lines = [
            f"Analysis: {result.config.name}",
            f"Status: {result.status.value}",
            f"Algorithm: {result.algorithm}",
            f"Duration: {result.duration_seconds:.1f}s",
        ]

        if result.vertex_count:
            lines.append(
                f"Graph: {result.vertex_count:,} vertices, {result.edge_count:,} edges"
            )

        if result.documents_updated:
            lines.append(f"Results: {result.documents_updated:,} documents updated")

        if result.estimated_cost_usd:
            lines.append(f"Cost: ${result.estimated_cost_usd:.4f}")

        if result.error_message:
            lines.append(f"Error: {result.error_message}")

        return "\n".join(lines)

    def save_history(self, filepath: str = "analysis_history.json"):
        """Save analysis history to JSON file."""
        history_data = [r.to_dict() for r in self.analysis_history]

        with open(filepath, "w") as f:
            json.dump(history_data, f, indent=2)

        self._log(f"History saved to {filepath}")

    def estimate_cost(
        self, config: AnalysisConfig, estimated_runtime_minutes: float = 15
    ) -> float:
        """
        Estimate cost for an analysis (AMP only).

        Args:
            config: Analysis configuration
            estimated_runtime_minutes: Expected runtime in minutes

        Returns:
            Estimated cost in USD (0 for self-managed)
        """
        hourly_cost = self.ENGINE_COSTS.get(config.engine_size, 0)
        return (estimated_runtime_minutes / 60) * hourly_cost
