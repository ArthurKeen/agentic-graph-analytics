"""
GAE Analysis Executor.

Executes GAE analysis templates using the existing GAEOrchestrator.
Provides high-level interface with monitoring and result collection.
"""

from datetime import datetime
from typing import Callable, List, Optional, Dict, Any
import logging
import uuid

from ...gae_orchestrator import (
    ALGORITHM_RESULT_FIELDS,
    AnalysisConfig,
    AnalysisResult,
    AnalysisStatus,
    GAEOrchestrator,
)
from ..templates.models import AnalysisTemplate
from .models import (
    AnalysisJob,
    ExecutionConfig,
    ExecutionResult,
    ExecutionStatus,
)
from .result_selector import ResultSelector
from .totals import Totals, read_totals

# Optional catalog imports - catalog is optional dependency
try:
    from ...catalog import AnalysisCatalog
    from ...catalog.models import (
        AnalysisExecution,
        GraphConfig,
        PerformanceMetrics,
        ResultSample,
        ExecutionStatus as CatalogExecutionStatus,
        generate_execution_id,
        current_timestamp,
    )

    CATALOG_AVAILABLE = True
except ImportError:
    CATALOG_AVAILABLE = False

logger = logging.getLogger(__name__)


class AnalysisExecutor:
    """
    Executes GAE analysis templates on ArangoDB clusters.

    Provides high-level interface for:
    - Template execution
    - Job monitoring
    - Result collection
    - Batch execution
    - Error handling

    Example:
        >>> from graph_analytics_ai.ai.execution import AnalysisExecutor
        >>> from graph_analytics_ai.ai.templates import TemplateGenerator
        >>>
        >>> # Generate templates
        >>> generator = TemplateGenerator()
        >>> templates = generator.generate_templates(use_cases, schema)
        >>>
        >>> # Execute on cluster
        >>> executor = AnalysisExecutor()
        >>> result = executor.execute_template(templates[0])
        >>>
        >>> if result.success:
        ...     print(f"Analysis complete! {len(result.results)} results")
        ...     top_results = result.get_top_results(10)
    """

    def __init__(
        self,
        config: Optional[ExecutionConfig] = None,
        orchestrator: Optional[GAEOrchestrator] = None,
        catalog: Optional["AnalysisCatalog"] = None,
        auto_track: bool = True,
        epoch_id: Optional[str] = None,
        workflow_mode: str = "traditional",
        gae_connection: Optional[Any] = None,
        db_connection: Optional[Any] = None,
    ):
        """
        Initialize analysis executor.

        Args:
            config: Execution configuration (uses defaults if None)
            orchestrator: Existing orchestrator (creates new if None)
            catalog: Analysis catalog for tracking executions (optional)
            auto_track: Automatically track executions if catalog provided
            epoch_id: Default epoch ID for tracked executions
            workflow_mode: Workflow mode identifier (traditional, agentic, parallel_agentic)
            gae_connection: Engine login to use instead of the deployment's own.
                Ignored when an orchestrator is given.
            db_connection: Database to load from, store in and read results from,
                instead of the configured one
        """
        self.config = config or ExecutionConfig()
        self.db = db_connection
        self.orchestrator = orchestrator or GAEOrchestrator(
            gae_connection=gae_connection, db_connection=db_connection
        )
        self.job_history: List[AnalysisJob] = []

        # Catalog integration (optional)
        self.catalog = catalog if CATALOG_AVAILABLE else None
        self.auto_track = auto_track and self.catalog is not None
        self.epoch_id = epoch_id
        self.workflow_mode = workflow_mode

        if catalog and not CATALOG_AVAILABLE:
            logger.warning(
                "Catalog provided but catalog module not available. "
                "Install catalog dependencies to enable tracking."
            )

    def execute_template(
        self,
        template: AnalysisTemplate,
        wait: bool = True,
        epoch_id: Optional[str] = None,
        requirements_id: Optional[str] = None,
        use_case_id: Optional[str] = None,
        cancel_requested: Optional[Callable[[], bool]] = None,
    ) -> ExecutionResult:
        """
        Execute a single analysis template.

        Args:
            template: Template to execute
            wait: Whether to wait for completion
            epoch_id: Optional epoch ID (overrides default)
            requirements_id: Optional requirements ID (for lineage tracking)
            use_case_id: Optional use case ID (for lineage tracking)
            cancel_requested: Asked before each retry; True stops retrying

        Returns:
            ExecutionResult with job info and results
        """
        # Convert template to AnalysisConfig
        analysis_config = self._template_to_config(template)

        # Create job record
        job = AnalysisJob(
            job_id="",  # Will be set after submission
            template_name=template.name,
            algorithm=template.algorithm.algorithm.value,
            status=ExecutionStatus.PENDING,
            submitted_at=datetime.now(),
            result_collection=template.config.result_collection,
            metadata={
                "use_case_id": template.use_case_id,
                "engine_size": template.config.engine_size.value,
                "estimated_runtime": template.estimated_runtime_seconds,
            },
        )

        try:
            # Submit job
            job.status = ExecutionStatus.SUBMITTED
            # The next call runs the whole analysis and returns when it is done
            job.started_at = datetime.now()
            # Held here, not looked up by job ID: analyses run side by side, and
            # each engine numbers its own jobs, so two can both be job "1".
            analysis_result = self._submit_job(analysis_config, cancel_requested)
            job.job_id = analysis_result.job_id or str(uuid.uuid4())

            if self.config.store_job_history:
                self.job_history.append(job)

            # If not waiting, return immediately
            if not wait:
                return ExecutionResult(
                    job=job, success=True, metrics={"submitted": True}
                )

            # Wait for completion
            job.status = ExecutionStatus.RUNNING

            success = self._wait_for_completion(job, analysis_result)

            if success:
                job.status = ExecutionStatus.COMPLETED
                job.completed_at = datetime.now()

                if job.started_at:
                    job.execution_time_seconds = (
                        job.completed_at - job.started_at
                    ).total_seconds()

                # Collect results if configured
                results = []
                totals = None
                if self.config.auto_collect_results:
                    results = self._collect_results(job, analysis_result)
                    # Only some rows are fetched; the count is of all of them
                    job.result_count = job.result_count or len(results)
                    if results:
                        totals = self._read_totals(job)

                # Surface typed-projection provenance from the orchestrator
                # result onto the job so it lands in the catalog execution
                # row (PRD v0.7 / FR-71, FR-74).
                if analysis_result.projection:
                    job.metadata["projection"] = analysis_result.projection

                # Track execution in catalog if enabled
                if self.auto_track and self.catalog:
                    try:
                        self._track_execution(
                            job,
                            template,
                            epoch_id=epoch_id,
                            requirements_id=requirements_id,
                            use_case_id=use_case_id,
                        )
                    except Exception as e:
                        # Log but don't fail execution if tracking fails
                        logger.warning(f"Failed to track execution in catalog: {e}")

                return ExecutionResult(
                    job=job,
                    success=True,
                    results=results,
                    totals=totals,
                    metrics={
                        "execution_time": job.execution_time_seconds,
                        "result_count": job.result_count,
                    },
                )
            else:
                job.status = ExecutionStatus.FAILED
                job.completed_at = datetime.now()

                return ExecutionResult(
                    job=job, success=False, error=job.error_message or "Job failed"
                )

        except Exception as e:
            job.status = ExecutionStatus.FAILED
            job.error_message = str(e)
            job.completed_at = datetime.now()

            return ExecutionResult(job=job, success=False, error=str(e))

    def execute_batch(
        self, templates: List[AnalysisTemplate], parallel: bool = False
    ) -> List[ExecutionResult]:
        """
        Execute multiple templates.

        Args:
            templates: Templates to execute
            parallel: Whether to run in parallel (not yet implemented)

        Returns:
            List of execution results
        """
        results = []

        for i, template in enumerate(templates):
            print(f"Executing template {i+1}/{len(templates)}: {template.name}")

            result = self.execute_template(template, wait=True)
            results.append(result)

            if result.success:
                print(f"  ✓ Completed in {result.job.execution_time_seconds:.1f}s")
            else:
                print(f"  ✗ Failed: {result.error}")

        return results

    def get_job_status(self, job_id: str) -> Optional[ExecutionStatus]:
        """
        Get current status of a job.

        Args:
            job_id: Job ID to check

        Returns:
            Current execution status
        """
        # This would query the GAE API for job status
        # For now, return None (not implemented in base orchestrator)
        return None

    def _template_to_config(self, template: AnalysisTemplate) -> AnalysisConfig:
        """Convert template to AnalysisConfig for orchestrator."""
        config_dict = template.to_analysis_config()

        # Extract vertex and edge collections from template
        vertex_collections = config_dict.get("vertex_collections", [])
        edge_collections = config_dict.get("edge_collections", [])
        algorithm = config_dict.get("algorithm")
        graph_name = config_dict.get("graph_name") or getattr(
            template, "graph_name", None
        )

        # DEBUG LOGGING - Track collection and algorithm values
        print("\n[EXECUTOR DEBUG] Template to Config Conversion:")
        print(f"  Template name: {template.name}")
        template_algo = (
            template.algorithm.algorithm.value
            if hasattr(template.algorithm, "algorithm")
            else template.algorithm
        )
        print(f"  Template algorithm: {template_algo}")
        print(f"  Config dict algorithm: {algorithm}")
        print(f"  Vertex collections ({len(vertex_collections)}): {vertex_collections}")
        print(f"  Edge collections ({len(edge_collections)}): {edge_collections}")

        # Fallback: try template.vertex_collections if config_dict doesn't have them
        if not vertex_collections and hasattr(template, "vertex_collections"):
            vertex_collections = template.vertex_collections
            print("  [EXECUTOR DEBUG] Using fallback vertex_collections from template")
        if not edge_collections and hasattr(template, "edge_collections"):
            edge_collections = template.edge_collections
            print("  [EXECUTOR DEBUG] Using fallback edge_collections from template")

        # Validate algorithm is present
        if not algorithm:
            raise ValueError(
                f"Template '{template.name}' has no algorithm specified! This is a critical bug."
            )

        # Create AnalysisConfig object
        # NOTE: We intentionally DON'T pass result_field here
        # Let AnalysisConfig.__post_init__ generate the standard field name
        # based on ALGORITHM_RESULT_FIELDS mapping (e.g., wcc -> "component")
        config = AnalysisConfig(
            name=config_dict["name"],
            database=self.db.name if self.db is not None else None,
            description=template.description,
            vertex_collections=vertex_collections,
            edge_collections=edge_collections,
            graph_name=graph_name,
            algorithm=algorithm,
            algorithm_params=config_dict["params"],
            engine_size=config_dict.get("engine_size", "e16"),
            target_collection=config_dict.get(
                "result_collection", "graph_analysis_results"
            ),
            # Typed LPG projection specs (PRD v0.7 / FR-71, FR-74). Carried
            # through so the orchestrator can load a filtered subgraph via
            # loaddataaql instead of whole collections.
            lpg_projections=config_dict.get("lpg_projections", []) or [],
            # result_field is NOT passed - will be auto-generated as standard name
        )

        # DEBUG LOGGING - Verify AnalysisConfig was created correctly
        print("[EXECUTOR DEBUG] Created AnalysisConfig:")
        print(f"  Name: {config.name}")
        print(f"  Algorithm: {config.algorithm}")
        print(
            f"  Vertex collections ({len(config.vertex_collections)}): {config.vertex_collections}"
        )
        print(
            f"  Edge collections ({len(config.edge_collections)}): {config.edge_collections}"
        )
        print(f"  Result field: {config.result_field}")
        print("[EXECUTOR DEBUG] End of conversion\n")

        return config

    def _submit_job(
        self,
        config: AnalysisConfig,
        cancel_requested: Optional[Callable[[], bool]] = None,
    ) -> AnalysisResult:
        """
        Submit job to GAE.

        Args:
            config: Analysis configuration
            cancel_requested: See :meth:`execute_template`

        Returns:
            What the orchestrator reported for this analysis
        """
        return self.orchestrator.run_analysis(config, cancel_requested=cancel_requested)

    def _wait_for_completion(self, job: AnalysisJob, result: AnalysisResult) -> bool:
        """
        Wait for job to complete.

        Args:
            job: Job to monitor
            result: What the orchestrator reported for it

        Returns:
            True if successful, False if failed
        """
        # An error_message means the analysis failed, whatever the status says.
        # Belt-and-braces against status clobbering: engine cleanup used to
        # stamp CLEANING_UP over FAILED, and because CLEANING_UP counts as
        # success below, hard failures surfaced as success with 0 results.
        # The root cause is fixed in GAEOrchestrator._cleanup_engine, but a
        # status that disagrees with error_message must never read as success.
        if result.error_message and result.status != AnalysisStatus.COMPLETED:
            job.error_message = result.error_message
            return False

        # Check if analysis succeeded
        # CLEANING_UP means the analysis completed successfully and is just cleaning up resources
        if result.status in (AnalysisStatus.COMPLETED, AnalysisStatus.CLEANING_UP):
            # Update job with result details
            if result.duration_seconds:
                job.execution_time_seconds = result.duration_seconds
            return True
        elif result.status == AnalysisStatus.FAILED:
            job.error_message = result.error_message or "Analysis failed"
            return False
        else:
            job.error_message = f"Unexpected status: {result.status}"
            return False

    def _collect_results(
        self, job: AnalysisJob, result: AnalysisResult
    ) -> List[Dict[str, Any]]:
        """
        Collect results from completed job.

        Args:
            job: Completed job
            result: What the orchestrator reported for it

        Returns:
            List of result records
        """
        if not job.result_collection:
            return []

        try:
            # Update job with result count
            if result.documents_updated:
                job.result_count = result.documents_updated

            # Get database connection
            from ...db_connection import get_db_connection

            db = self.db if self.db is not None else get_db_connection()

            # Check if result collection exists
            if not db.has_collection(job.result_collection):
                print(f"Warning: Result collection {job.result_collection} not found")
                return []

            # Fetch results
            collection = db.collection(job.result_collection)
            count = collection.count()

            if count == 0:
                print(f"Warning: Result collection {job.result_collection} is empty")
                return []
            # Without a count, 1,000 fetched rows would pass for all the results
            job.result_count = job.result_count or count

            # Get up to max_results using an algorithm-aware selection strategy
            results, effective_selection = ResultSelector.select_results(
                db,
                collection_name=job.result_collection,
                algorithm=job.algorithm,
                limit=self.config.max_results_to_fetch,
                selection=self.config.result_selection,
            )

            # A collection that several runs share (see result_collections) keeps the
            # scores of other algorithms on the same rows. They are not this job's.
            own = ALGORITHM_RESULT_FIELDS.get(job.algorithm)
            others = set(ALGORITHM_RESULT_FIELDS.values()) - {own} if own else set()
            results = [
                {k: v for k, v in row.items() if k not in others} for row in results
            ]

            selection_desc = effective_selection.strategy.value
            if (
                effective_selection.strategy.value == "top_k"
                and effective_selection.sort_field
            ):
                direction = "desc" if effective_selection.sort_desc else "asc"
                selection_desc = f"top_k({effective_selection.sort_field} {direction})"
            elif (
                effective_selection.strategy.value == "largest_groups"
                and effective_selection.group_field
            ):
                selection_desc = (
                    f"largest_groups({effective_selection.group_field}, "
                    f"groups={effective_selection.groups}, per_group={effective_selection.per_group})"
                )

            enriched = self._attach_source_attributes(db, results)

            print(
                f"✓ Collected {len(results)} results from {job.result_collection} "
                f"(selection={selection_desc})"
            )
            return enriched

        except Exception as e:
            # Log error but don't fail
            print(f"Warning: Could not collect results: {e}")
            return []

    def _read_totals(self, job: AnalysisJob) -> Optional[Totals]:
        """Read the figures about all results, or None when that fails.

        Without it a report leaves out what it would say about the whole graph, which
        is better than losing the report.
        """
        try:
            from ...db_connection import get_db_connection

            db = self.db if self.db is not None else get_db_connection()
            return read_totals(db, job.result_collection, job.algorithm)
        except Exception as e:  # noqa: BLE001 - must never fail a finished analysis
            logger.warning(
                "Could not count all results in %s, so the report says nothing "
                "about the whole graph: %s",
                job.result_collection,
                e,
            )
            return None

    # Attributes tried, in order, as a human-readable label for a vertex.
    _LABEL_ATTRIBUTES = ("name", "title", "label", "display_name", "displayName")

    def _attach_source_attributes(
        self, db: Any, results: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Resolve each result row back to its source vertex's name and type (NFR-19).

        GAE result rows carry only identifiers -- ``{"id": "Node/ab12", "rank":
        0.0016}`` -- so a report built from them can describe the shape of a
        distribution but never say what is in it. A FinReflectKG PageRank report
        read "the top-ranked node (0.00157) is 6.9x more influential than the
        10th", when the top two were `net income` and `revenue`. Worse, the
        missing names invited invention: one insight attributed the result to
        "multiple GICS sectors", a dimension absent from the graph entirely —
        which is NFR-19's case exactly, a product reporting what it did not
        establish. Names are what let a report cite evidence instead of inferring.

        Community/component fields hold a representative vertex id too, so those
        are resolved as well -- a component is far more legible as "anchored on
        net income" than as `Node/e5f41aa9`.

        Best-effort by construction: unresolvable ids are left alone and any
        failure returns the rows untouched, because losing names degrades a
        report while losing results destroys it.
        """
        if not results:
            return results

        def _looks_like_id(value: Any) -> bool:
            return isinstance(value, str) and value.count("/") == 1 and len(value) < 256

        wanted: set = set()
        for row in results:
            for key, value in row.items():
                if key.startswith("_"):
                    continue
                if _looks_like_id(value):
                    wanted.add(value)
        if not wanted:
            return results

        try:
            cursor = db.aql.execute(
                """
                FOR id IN @ids
                    LET d = DOCUMENT(id)
                    FILTER d != null
                    RETURN {id: id, doc: d}
                """,
                bind_vars={"ids": sorted(wanted)},
            )
            resolved = {r["id"]: r["doc"] for r in cursor}
        except Exception as exc:  # noqa: BLE001 - enrichment must never fail collection
            print(f"Warning: could not resolve source attributes: {exc}")
            return results

        if not resolved:
            return results

        def _label_of(doc: Dict[str, Any]) -> Optional[str]:
            for attr in self._LABEL_ATTRIBUTES:
                value = doc.get(attr)
                if isinstance(value, str) and value.strip():
                    return value
            return None

        enriched: List[Dict[str, Any]] = []
        for row in results:
            new_row = dict(row)
            for key, value in row.items():
                if key.startswith("_") or not _looks_like_id(value):
                    continue
                doc = resolved.get(value)
                if not doc:
                    continue
                label = _label_of(doc)
                # `id` is the row's own subject: name it plainly so a report can
                # say "net income" rather than "the id field of the top row".
                prefix = "source" if key == "id" else key
                if label:
                    new_row[f"{prefix}_name"] = label
                doc_type = doc.get("type")
                if isinstance(doc_type, str) and doc_type.strip():
                    new_row[f"{prefix}_type"] = doc_type
            enriched.append(new_row)

        named = sum(1 for r in enriched if "source_name" in r)
        if named:
            print(f"  resolved names for {named}/{len(enriched)} result rows")
        return enriched

    def _track_execution(
        self,
        job: AnalysisJob,
        template: AnalysisTemplate,
        epoch_id: Optional[str] = None,
        requirements_id: Optional[str] = None,
        use_case_id: Optional[str] = None,
    ) -> None:
        """
        Track execution in catalog.

        Args:
            job: Completed job
            template: Executed template
            epoch_id: Optional epoch ID
            requirements_id: Optional requirements ID
            use_case_id: Optional use case ID
        """
        if not CATALOG_AVAILABLE or not self.catalog:
            return

        try:
            # Extract graph configuration from template
            graph_config = GraphConfig(
                graph_name=getattr(template, "graph_name", "unknown"),
                graph_type=(
                    "named_graph"
                    if hasattr(template, "graph_name")
                    else "explicit_collections"
                ),
                vertex_collections=getattr(template, "vertex_collections", []),
                edge_collections=getattr(template, "edge_collections", []),
                vertex_count=0,  # Would need to query DB
                edge_count=0,  # Would need to query DB
            )

            # Create performance metrics
            perf_metrics = PerformanceMetrics(
                execution_time_seconds=job.execution_time_seconds or 0.0,
                cost_usd=None,  # Could be calculated based on engine size/time
            )

            # Create result sample if we have results
            result_sample = None
            if job.result_count and job.result_count > 0:
                # Would sample top results here
                result_sample = ResultSample(
                    top_results=[],  # Could populate from job results
                    summary_stats={},
                    sample_size=0,
                )

            # Map job status to catalog status
            status_map = {
                ExecutionStatus.COMPLETED: CatalogExecutionStatus.COMPLETED,
                ExecutionStatus.FAILED: CatalogExecutionStatus.FAILED,
            }
            catalog_status = status_map.get(
                job.status, CatalogExecutionStatus.COMPLETED
            )

            # Create catalog execution record
            execution = AnalysisExecution(
                execution_id=generate_execution_id(),
                timestamp=job.submitted_at or current_timestamp(),
                algorithm=job.algorithm,
                algorithm_version="1.0",  # Could be tracked
                parameters=(
                    template.algorithm.params
                    if hasattr(template.algorithm, "params")
                    else {}
                ),
                template_id=getattr(template, "template_id", f"template-{job.job_id}"),
                template_name=template.name,
                graph_config=graph_config,
                results_location=job.result_collection or "unknown",
                result_count=job.result_count or 0,
                performance_metrics=perf_metrics,
                status=catalog_status,
                requirements_id=requirements_id,
                use_case_id=use_case_id or template.use_case_id,
                epoch_id=epoch_id or self.epoch_id,
                result_sample=result_sample,
                error_message=job.error_message,
                workflow_mode=self.workflow_mode,
                metadata={
                    "job_id": job.job_id,
                    "engine_size": job.metadata.get("engine_size", "unknown"),
                    "estimated_runtime": job.metadata.get("estimated_runtime"),
                    # Typed-projection provenance (PRD v0.7 / FR-71, FR-74):
                    # which load strategy + logical types fed GAE, for lineage.
                    "projection": job.metadata.get("projection"),
                },
            )

            # Track in catalog
            execution_id = self.catalog.track_execution(execution)
            logger.info(
                f"Tracked execution {execution_id} for template '{template.name}'"
            )

        except Exception as e:
            logger.error(f"Error tracking execution: {e}", exc_info=True)
            raise

    def get_execution_summary(self) -> Dict[str, Any]:
        """
        Get summary of all executions.

        Returns:
            Summary statistics
        """
        if not self.job_history:
            return {
                "total_jobs": 0,
                "completed": 0,
                "failed": 0,
                "avg_execution_time": 0.0,
            }

        completed = [
            j for j in self.job_history if j.status == ExecutionStatus.COMPLETED
        ]
        failed = [j for j in self.job_history if j.status == ExecutionStatus.FAILED]

        exec_times = [
            j.execution_time_seconds
            for j in completed
            if j.execution_time_seconds is not None
        ]

        return {
            "total_jobs": len(self.job_history),
            "completed": len(completed),
            "failed": len(failed),
            "success_rate": (
                len(completed) / len(self.job_history) if self.job_history else 0.0
            ),
            "avg_execution_time": (
                sum(exec_times) / len(exec_times) if exec_times else 0.0
            ),
            "total_results": sum(j.result_count or 0 for j in completed),
        }


def execute_template(template: AnalysisTemplate, wait: bool = True) -> ExecutionResult:
    """
    Convenience function to execute a single template.

    Args:
        template: Template to execute
        wait: Whether to wait for completion

    Returns:
        Execution result
    """
    executor = AnalysisExecutor()
    return executor.execute_template(template, wait=wait)
