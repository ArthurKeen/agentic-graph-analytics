"""UI-ready view and result types for the product service.

These are the read models :mod:`graph_analytics_ai.product.service` returns to
the API layer: pure data with no behaviour beyond ``to_dict`` serialization and
no dependency on the service, repository or models modules. They live here so
the service module carries workflow logic rather than its own vocabulary.

They remain importable from :mod:`graph_analytics_ai.product.service`, which
re-exports every name defined here; that is the path the API layer and the
existing test suite use.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class WorkspaceOverview:
    """Workspace summary for dashboard and API landing pages."""

    workspace: Dict[str, Any]
    counts: Dict[str, int]
    latest_connection_profiles: List[Dict[str, Any]] = field(default_factory=list)
    latest_graph_profiles: List[Dict[str, Any]] = field(default_factory=list)
    latest_source_documents: List[Dict[str, Any]] = field(default_factory=list)
    latest_requirement_versions: List[Dict[str, Any]] = field(default_factory=list)
    latest_workflow_runs: List[Dict[str, Any]] = field(default_factory=list)
    latest_reports: List[Dict[str, Any]] = field(default_factory=list)
    latest_audit_events: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert overview to an API-friendly dictionary."""

        return {
            "workspace": self.workspace,
            "counts": self.counts,
            "latest_connection_profiles": self.latest_connection_profiles,
            "latest_graph_profiles": self.latest_graph_profiles,
            "latest_source_documents": self.latest_source_documents,
            "latest_requirement_versions": self.latest_requirement_versions,
            "latest_workflow_runs": self.latest_workflow_runs,
            "latest_reports": self.latest_reports,
            "latest_audit_events": self.latest_audit_events,
        }


@dataclass
class WorkflowDAGView:
    """Workflow run DAG shape for the operational visualizer."""

    run_id: str
    workspace_id: str
    status: str
    workflow_mode: str
    nodes: List[Dict[str, Any]]
    edges: List[Dict[str, Any]]
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert DAG view to an API-friendly dictionary."""

        return {
            "run_id": self.run_id,
            "workspace_id": self.workspace_id,
            "status": self.status,
            "workflow_mode": self.workflow_mode,
            "nodes": self.nodes,
            "edges": self.edges,
            "warnings": self.warnings,
            "errors": self.errors,
        }


@dataclass
class ReportBundle:
    """Complete dynamic report payload for rendering or publication."""

    manifest: Dict[str, Any]
    sections: List[Dict[str, Any]]
    charts: List[Dict[str, Any]]
    snapshots: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert report bundle to an API-friendly dictionary."""

        return {
            "manifest": self.manifest,
            "sections": self.sections,
            "charts": self.charts,
            "snapshots": self.snapshots,
        }


@dataclass
class ReportExportResult:
    """Renderable export of a report (HTML or Markdown).

    Deliberately has NO ``to_dict`` method. The framework-neutral dispatcher
    (``ProductAPIDispatcher._serialize_response``) only auto-serializes
    objects with ``to_dict``, so by leaving it off we get pass-through
    behavior. The FastAPI adapter (``fastapi_app.py``) detects this type
    after dispatch and converts it to a non-JSON HTTP ``Response`` with the
    correct ``Content-Type`` and ``Content-Disposition`` headers, so the
    browser triggers a file download.
    """

    content: str
    media_type: str
    filename: str
    fmt: str


@dataclass
class WorkspaceBundle:
    """Portable workspace export payload."""

    schema_version: str
    workspace: Dict[str, Any]
    connection_profiles: List[Dict[str, Any]]
    graph_profiles: List[Dict[str, Any]]
    source_documents: List[Dict[str, Any]]
    requirement_interviews: List[Dict[str, Any]]
    requirement_versions: List[Dict[str, Any]]
    workflow_runs: List[Dict[str, Any]]
    reports: List[Dict[str, Any]]
    audit_events: List[Dict[str, Any]] = field(default_factory=list)
    analysis_epochs: List[Dict[str, Any]] = field(default_factory=list)
    analysis_executions: List[Dict[str, Any]] = field(default_factory=list)
    # FR-51 names templates explicitly. Use cases and analysis templates became
    # first-class product records in the FR-19..FR-26 work; this exporter
    # predates them and was never extended, so exports silently omitted both
    # and an "exported" workspace could not be restored intact. Defaulted so
    # older bundles (schema_version < 0.3) still import.
    use_cases: List[Dict[str, Any]] = field(default_factory=list)
    analysis_templates: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert bundle to an API-friendly dictionary."""

        return {
            "schema_version": self.schema_version,
            "workspace": self.workspace,
            "connection_profiles": self.connection_profiles,
            "graph_profiles": self.graph_profiles,
            "source_documents": self.source_documents,
            "requirement_interviews": self.requirement_interviews,
            "requirement_versions": self.requirement_versions,
            "workflow_runs": self.workflow_runs,
            "reports": self.reports,
            "audit_events": self.audit_events,
            "analysis_epochs": self.analysis_epochs,
            "analysis_executions": self.analysis_executions,
            "use_cases": self.use_cases,
            "analysis_templates": self.analysis_templates,
        }


@dataclass
class WorkspaceImportResult:
    """Result summary for a workspace bundle import."""

    workspace_id: str
    counts: Dict[str, int]

    def to_dict(self) -> Dict[str, Any]:
        """Convert import result to an API-friendly dictionary."""

        return {
            "workspace_id": self.workspace_id,
            "counts": self.counts,
        }


@dataclass
class ConnectionVerificationResult:
    """Result of testing a connection profile."""

    connection_profile_id: str
    workspace_id: str
    status: str
    verified_at: str
    endpoint: str
    database: str
    error_message: Optional[str] = None
    # FR-7: best-effort GAE deployment reachability, e.g.
    # {"status": "success"} or {"status": "failed", "message": "..."}.
    # GAE credentials are deployment-wide env vars, not per-profile fields,
    # so this reports the deployment's GAE reachability rather than
    # anything specific to this connection profile.
    gae_status: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert verification result to an API-friendly dictionary."""

        return {
            "connection_profile_id": self.connection_profile_id,
            "workspace_id": self.workspace_id,
            "status": self.status,
            "verified_at": self.verified_at,
            "endpoint": self.endpoint,
            "database": self.database,
            "error_message": self.error_message,
            "gae_status": self.gae_status,
        }


@dataclass
class GraphDiscoveryResult:
    """Result of discovering and persisting a graph profile."""

    graph_profile: Dict[str, Any]
    schema_summary: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        """Convert discovery result to an API-friendly dictionary."""

        return {
            "graph_profile": self.graph_profile,
            "schema_summary": self.schema_summary,
        }


@dataclass
class WorkspaceGraphInventoryResult:
    """Result of bulk-discovering every named graph on a connection (FR-67).

    The plural variant of :class:`GraphDiscoveryResult`. Returned by
    :meth:`ProductService.discover_graph_profiles`. Callers iterate
    ``graph_profiles`` to render the workspace's complete graph
    inventory and use ``failures`` to surface per-graph errors
    without aborting the whole sweep.

    ``database_only`` is an optional fallback entry returned when
    the connection's database has no named graphs at all (so the
    UI can still show a "treat the database as a single graph"
    card with the same shape as the regular profile cards).
    """

    connection_profile_id: str
    workspace_id: str
    database: str
    discovered_graph_count: int
    graph_profiles: List[Dict[str, Any]]
    failures: List[Dict[str, Any]] = field(default_factory=list)
    database_only: Optional[Dict[str, Any]] = None
    arango_product: Optional[Dict[str, Any]] = None
    """First-party Arango product report (PRD v0.6 / FR-67 follow-up).

    When the connection's database contains artefacts created by an
    Arango product (today: Autograph corpus + KG projects), this
    block carries the detection result so the UI can badge the
    inventory and auto-suggest GraphSets. ``None`` when no product
    artefacts were detected.
    """
    auto_created_graph_sets: List[Dict[str, Any]] = field(default_factory=list)
    """GraphSets that were auto-created from the detection report.

    One entry per detected Autograph project (corpus + KG bundled
    together with the implicit ``rags.entity_types ->
    Entities.entity_type`` cross-graph link). Empty when no
    Autograph projects were detected.
    """

    def to_dict(self) -> Dict[str, Any]:
        """Convert inventory result to an API-friendly dictionary."""

        return {
            "connection_profile_id": self.connection_profile_id,
            "workspace_id": self.workspace_id,
            "database": self.database,
            "discovered_graph_count": self.discovered_graph_count,
            "graph_profiles": self.graph_profiles,
            "failures": self.failures,
            "database_only": self.database_only,
            "arango_product": self.arango_product,
            "auto_created_graph_sets": self.auto_created_graph_sets,
        }


@dataclass
class ConnectionGraphSummary:
    """Lightweight named-graph descriptor for a connection profile."""

    name: str
    is_system: bool
    vertex_collections: List[str]
    edge_collections: List[str]
    orphan_collections: List[str]
    edge_definitions: List[Dict[str, Any]]
    vertex_count: Optional[int] = None
    edge_count: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to an API-friendly dictionary."""

        return {
            "name": self.name,
            "is_system": self.is_system,
            "vertex_collections": self.vertex_collections,
            "edge_collections": self.edge_collections,
            "orphan_collections": self.orphan_collections,
            "edge_definitions": self.edge_definitions,
            "vertex_count": self.vertex_count,
            "edge_count": self.edge_count,
        }


@dataclass
class ConnectionGraphsResult:
    """Result of enumerating named graphs for a connection profile."""

    connection_profile_id: str
    workspace_id: str
    database: str
    graphs: List[ConnectionGraphSummary]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "connection_profile_id": self.connection_profile_id,
            "workspace_id": self.workspace_id,
            "database": self.database,
            "graphs": [graph.to_dict() for graph in self.graphs],
        }


@dataclass
class RequirementsDraftResult:
    """Result of generating a Requirements Copilot draft."""

    requirement_interview: Dict[str, Any]
    draft_brd: str
    provenance_labels: List[Dict[str, Any]]

    def to_dict(self) -> Dict[str, Any]:
        """Convert draft result to an API-friendly dictionary."""

        return {
            "requirement_interview": self.requirement_interview,
            "draft_brd": self.draft_brd,
            "provenance_labels": self.provenance_labels,
        }


@dataclass
class WorkflowStepUpdateResult:
    """Result of updating workflow run step state."""

    workflow_run: Dict[str, Any]
    dag_view: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        """Convert update result to an API-friendly dictionary."""

        return {
            "workflow_run": self.workflow_run,
            "dag_view": self.dag_view,
        }


@dataclass
class SchemaChangeView:
    """Result of probing a graph profile's cached schema for staleness.

    PRD v0.6 / FR-60. Returned by
    :meth:`ProductService.get_graph_profile_schema_change`. The fields
    mirror :class:`graph_analytics_ai.ai.schema.SchemaChangeReport` plus
    the originating ``graph_profile_id`` so the UI can route the response
    back to the right profile card without re-resolving it.
    """

    graph_profile_id: str
    status: str
    current_shape_fingerprint: str
    current_full_fingerprint: str
    cached_shape_fingerprint: Optional[str]
    cached_full_fingerprint: Optional[str]
    needs_full_rebuild: bool

    def to_dict(self) -> Dict[str, Any]:
        """Convert to an API-friendly dictionary."""

        return {
            "graph_profile_id": self.graph_profile_id,
            "status": self.status,
            "current_shape_fingerprint": self.current_shape_fingerprint,
            "current_full_fingerprint": self.current_full_fingerprint,
            "cached_shape_fingerprint": self.cached_shape_fingerprint,
            "cached_full_fingerprint": self.cached_full_fingerprint,
            "needs_full_rebuild": self.needs_full_rebuild,
        }


@dataclass
class WorkspaceHealthResult:
    """Workspace product metadata health summary."""

    workspace_id: str
    status: str
    counts: Dict[str, int]
    issues: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert health result to an API-friendly dictionary."""

        return {
            "workspace_id": self.workspace_id,
            "status": self.status,
            "counts": self.counts,
            "issues": self.issues,
        }
