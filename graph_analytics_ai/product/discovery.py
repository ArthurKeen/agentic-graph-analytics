"""Graph discovery, schema acquisition and graph-profile curation.

Covers FR-10 (collection roles), FR-57/FR-58 (schema acquisition and the
``force_llm`` escalation), FR-60 (schema-change probe), FR-64 (conceptual
schema), FR-65 (analytical purpose) and FR-67 (bulk discovery).

Split out of :mod:`graph_analytics_ai.product.service`.
:class:`DiscoveryMixin` is mixed into ``ProductService``, so its methods keep
resolving on the same object and no caller changes.

**The ``acquire_schema`` seam moved with the code.** ``_acquire_and_persist_bundle``
calls the module-level :func:`acquire_schema` imported here, so a test that
stubs schema acquisition must patch it on *this* module, not on ``service``.

``service`` no longer imports the name at all, and that is deliberate: a stale
``monkeypatch.setattr(service_mod, "acquire_schema", ...)`` now raises
``AttributeError`` instead of binding an attribute nothing reads. Re-exporting
it from ``service`` for compatibility would have turned every such patch into a
silent no-op, which is the failure mode this split had to avoid.

Both tests that patched the old location were updated in the same change. One
of them, ``test_discover_succeeds_when_acquisition_raises``, also had to be
strengthened: it passed with its patch deliberately misdirected, so it was
proving nothing about the stub either before or after the move.

Beyond ``repository`` and ``schema_extractor_factory`` it uses one method from
its host, ``_open_profile``, which resolves a connection profile to a live
database handle. That helper stays in ``service.py`` deliberately: three
methods outside this cluster call it, so it belongs with the connection code.
It moves to the connections mixin in a later stage, at which point this
dependency becomes an explicit mixin-to-mixin one.

``create_graph_set`` and ``list_graph_sets`` come from
:class:`~graph_analytics_ai.product.graph_sets.GraphSetMixin`, a sibling mixin
on the same host.
"""

import logging
from typing import Any, Dict, List, Optional

from ..ai.schema.acquire import (
    SchemaAcquisitionBundle,
    SchemaChangeReport,
    acquire_schema,
    describe_schema_change,
)
from ..ai.schema.arango_products import detect_arango_products
from ..ai.schema.graph_purpose import classify_graph_purpose
from ..ai.schema.models import GraphSchema
from ..ai.schema.sensitivity import (
    classify_conceptual_schema,
    classify_schema_sensitivity,
)
from ..ai.schema.sharding import detect_sharding_profile
from .exceptions import ValidationError
from .models import (
    GraphProfile,
    create_audit_event,
    create_graph_profile,
    current_timestamp,
)
from .repository import ProductRepository, WorkspaceSchemaCache
from .views import (
    ConnectionGraphSummary,
    ConnectionGraphsResult,
    GraphDiscoveryResult,
    SchemaChangeView,
    WorkspaceGraphInventoryResult,
)

logger = logging.getLogger(__name__)


def _collections_from_edge_definitions(
    edge_definitions: List[Dict[str, Any]],
    orphan_collections: List[str],
) -> tuple[List[str], List[str]]:
    """Derive deduplicated vertex/edge collection lists from edge definitions."""

    vertex: Dict[str, None] = {}
    edge: Dict[str, None] = {}
    for definition in edge_definitions:
        name = definition.get("edge_collection") or definition.get("collection")
        if name:
            edge[str(name)] = None
        for source in definition.get("from_vertex_collections") or []:
            vertex[str(source)] = None
        for source in definition.get("from") or []:
            vertex[str(source)] = None
        for target in definition.get("to_vertex_collections") or []:
            vertex[str(target)] = None
        for target in definition.get("to") or []:
            vertex[str(target)] = None
    for orphan in orphan_collections or []:
        vertex[str(orphan)] = None
    return list(vertex.keys()), list(edge.keys())


def _safe_collection_total(db: Any, collection_names: List[str]) -> Optional[int]:
    """Sum LENGTH() over the named collections, returning None on failure."""

    if not collection_names:
        return 0
    total = 0
    try:
        for name in collection_names:
            try:
                collection = db.collection(name)
                count = collection.count()
            except Exception:
                cursor = db.aql.execute(
                    "RETURN LENGTH(@@col)",
                    bind_vars={"@col": name},
                )
                count = next(iter(cursor), 0)
            total += int(count or 0)
    except Exception:
        return None
    return total


class DiscoveryMixin:
    """Graph discovery, schema acquisition, and graph-profile curation."""

    # Supplied by ProductService.__init__. Annotations only: they bind no
    # class attribute, they record what this mixin needs from its host.
    repository: ProductRepository
    schema_extractor_factory: Any

    def list_connection_profile_graphs(
        self,
        connection_profile_id: str,
        password_secret_key: str = "password",
        verify_system: bool = True,
        include_system: bool = False,
        include_counts: bool = True,
    ) -> ConnectionGraphsResult:
        """Enumerate named graphs available on a connection profile."""

        profile = self.repository.get_connection_profile(connection_profile_id)
        db = self._open_profile(profile, password_secret_key, verify_system).db

        try:
            raw_graphs = list(db.graphs() or [])
        except Exception as exc:  # pragma: no cover - depends on driver
            raise ValidationError(
                f"Failed to enumerate graphs on '{profile.database}': {exc}"
            ) from exc

        summaries: List[ConnectionGraphSummary] = []
        for raw in raw_graphs:
            name = raw.get("name") or ""
            if not name:
                continue
            is_system = name.startswith("_")
            if is_system and not include_system:
                continue
            edge_definitions = list(raw.get("edge_definitions") or [])
            orphan_collections = list(raw.get("orphan_collections") or [])
            vertex_collections, edge_collections = _collections_from_edge_definitions(
                edge_definitions, orphan_collections
            )

            vertex_count: Optional[int] = None
            edge_count: Optional[int] = None
            if include_counts:
                vertex_count = _safe_collection_total(db, vertex_collections)
                edge_count = _safe_collection_total(db, edge_collections)

            summaries.append(
                ConnectionGraphSummary(
                    name=name,
                    is_system=is_system,
                    vertex_collections=vertex_collections,
                    edge_collections=edge_collections,
                    orphan_collections=orphan_collections,
                    edge_definitions=edge_definitions,
                    vertex_count=vertex_count,
                    edge_count=edge_count,
                )
            )

        summaries.sort(key=lambda graph: (graph.is_system, graph.name.lower()))

        return ConnectionGraphsResult(
            connection_profile_id=profile.connection_profile_id,
            workspace_id=profile.workspace_id,
            database=profile.database,
            graphs=summaries,
        )

    # Sentinel passed as ``graph_name`` to mean "ignore named graphs in
    # this database; create a database-scope profile covering every
    # collection". Surfaces in the UI / API as the literal string
    # ``default``. Kept as a constant so frontend, scripts, and tests
    # all reference the same well-known name.
    DEFAULT_GRAPH_NAME: str = "default"

    def discover_graph_profile(
        self,
        connection_profile_id: str,
        graph_name: Optional[str] = None,
        created_by: Optional[str] = None,
        password_secret_key: str = "password",
        sample_size: int = 100,
        max_samples_per_collection: int = 3,
        verify_system: bool = True,
        schema_strategy: str = "auto",
        force_database_scope: bool = False,
        force_llm: bool = False,
    ) -> GraphDiscoveryResult:
        """Discover graph schema from a connection profile and persist it.

        v0.6 (FR-56..FR-65) — after the legacy collection-typed extraction,
        we additionally run :func:`acquire_schema` to obtain a bundle that
        understands LPG / hybrid / RPT graphs, then stamp the rolled-up
        ``schema_kind`` and conceptual + physical mappings onto the
        persisted :class:`GraphProfile`. The bundle is also written through
        to ``aga_schema_snapshots`` via :class:`WorkspaceSchemaCache` so
        subsequent discoveries / requirements-copilot runs hit the cache.
        ``schema_strategy`` ("auto" | "analyzer" | "heuristic") is the
        FR-57 escalation knob — see :func:`acquire_schema` for the
        precedence rules.

        ``force_llm`` (FR-58): forces the LLM-assisted analyzer path even
        when the algorithmic/heuristic path would otherwise be judged
        sufficient — passed straight through to :func:`acquire_schema`.

        ``force_database_scope`` (FR-67b): create a database-scope
        profile covering every collection regardless of which named
        graphs exist. The persisted profile is named ``"default"`` and
        carries ``metadata.scope == "database"``. Caller-provided
        ``graph_name`` is ignored when this flag is set.
        """

        profile = self.repository.get_connection_profile(connection_profile_id)
        db = self._open_profile(profile, password_secret_key, verify_system).db
        extractor = self.schema_extractor_factory(
            db,
            sample_size=sample_size,
            max_samples_per_collection=max_samples_per_collection,
        )
        schema = extractor.extract()

        if force_database_scope:
            # FR-67b: explicit "default / all-collections" path.
            # Skip _select_graph_name (which would otherwise resolve
            # to schema.graph_names[0] and quietly produce a
            # named-graph profile) and label the profile with the
            # well-known DEFAULT_GRAPH_NAME so the UI / picker can
            # recognise it.
            selected_graph_name = self.DEFAULT_GRAPH_NAME
        else:
            selected_graph_name = self._select_graph_name(
                schema, graph_name, profile.database
            )

        graph_scope = self._scope_to_named_graph(db, schema, selected_graph_name)
        scoped_vertex_collections = sorted(graph_scope["vertex_collections"])
        scoped_edge_collections = sorted(graph_scope["edge_collections"])
        scoped_edge_definitions = graph_scope[
            "edge_definitions"
        ] or self._schema_edge_definitions(schema)
        scoped_counts: Dict[str, int] = {
            "vertex_collections": len(scoped_vertex_collections),
            "edge_collections": len(scoped_edge_collections),
            "document_collections": len(schema.document_collections),
            "total_documents": graph_scope.get(
                "total_documents", schema.total_documents
            ),
            "total_edges": graph_scope.get("total_edges", schema.total_edges),
            "relationships": len(scoped_edge_definitions),
        }

        # v0.6 enrichment: acquire a typed conceptual + physical bundle.
        # Run after the legacy extraction so a failure here can degrade
        # gracefully — the GraphProfile still gets created with its
        # collection lists; only the v0.6 fields are skipped.
        acquisition_bundle, snapshot_id = self._acquire_and_persist_bundle(
            db=db,
            workspace_id=profile.workspace_id,
            graph_name=selected_graph_name,
            strategy=schema_strategy,
            force_llm=force_llm,
        )

        v6_kwargs: Dict[str, Any] = {}
        if acquisition_bundle is not None:
            v6_kwargs["schema_kind"] = acquisition_bundle.schema_kind
            v6_kwargs["conceptual_schema"] = acquisition_bundle.conceptual_schema
            v6_kwargs["physical_mapping"] = acquisition_bundle.physical_mapping
            v6_kwargs["analyzer_metadata"] = acquisition_bundle.analyzer_metadata
            if snapshot_id is not None:
                v6_kwargs["schema_snapshot_id"] = snapshot_id

            # Phase 6b (FR-61..FR-63): classify the analytical purpose
            # so the UI can badge each profile (corpus / KG /
            # structured / analytics / hybrid / unknown). The
            # classification result is stamped into ``analyzer_metadata``
            # under "graph_purpose_classification" so reasons +
            # confidence + per-rule scores survive the round-trip and
            # back the workbench tooltip.
            try:
                classification = classify_graph_purpose(acquisition_bundle)
            except Exception:  # noqa: BLE001 — never block discovery
                classification = None
            if classification is not None:
                v6_kwargs["graph_purpose"] = classification.purpose
                merged_meta = dict(v6_kwargs["analyzer_metadata"])
                merged_meta["graph_purpose_classification"] = classification.to_dict()
                v6_kwargs["analyzer_metadata"] = merged_meta

            # Phase 6d (FR-72): tag every conceptual property with a
            # sensitivity level (high/medium/low/safe/unknown). Stored
            # under analyzer_metadata.sensitivity so the report
            # generator's masking pass + Graph Explorer overlay can read
            # it without re-running the classifier.
            try:
                sensitivity_report = classify_schema_sensitivity(acquisition_bundle)
            except Exception:  # noqa: BLE001 — never block discovery
                sensitivity_report = None
            if sensitivity_report is not None:
                merged_meta = dict(v6_kwargs["analyzer_metadata"])
                merged_meta["sensitivity"] = sensitivity_report.to_dict()
                v6_kwargs["analyzer_metadata"] = merged_meta

        # FR-65: read the deployment's sharding/multitenancy layout straight
        # from ArangoDB. This does NOT depend on the acquisition bundle — the
        # upstream analyzer never emits metadata.multitenancy /
        # metadata.shardingProfile, so waiting for it would leave FR-65
        # permanently blocked. Runs even when acquisition failed, and its own
        # failure is non-fatal.
        try:
            sharding_profile = detect_sharding_profile(db)
        except Exception:  # noqa: BLE001 — never block discovery
            sharding_profile = None
        if sharding_profile is not None:
            merged_meta = dict(v6_kwargs.get("analyzer_metadata") or {})
            merged_meta["sharding_profile"] = sharding_profile.to_dict()
            merged_meta["multitenancy"] = {
                "is_multitenant": sharding_profile.is_multitenant,
                "tenant_key": sharding_profile.tenant_key,
            }
            merged_meta["gae_projection_hints"] = (
                sharding_profile.gae_projection_hints()
            )
            v6_kwargs["analyzer_metadata"] = merged_meta

        # FR-11: re-discovering a graph_name already profiled on this
        # connection bumps the version in place instead of piling up
        # disconnected duplicate rows. Picking the most recently updated
        # match is defensive against pre-existing duplicates; the common
        # case is exactly one match.
        existing_matches = sorted(
            (
                candidate
                for candidate in self.repository.list_graph_profiles(
                    profile.workspace_id
                )
                if candidate.connection_profile_id == connection_profile_id
                and candidate.graph_name == selected_graph_name
            ),
            key=lambda candidate: candidate.updated_at,
        )
        existing_profile = existing_matches[-1] if existing_matches else None

        graph_profile = create_graph_profile(
            workspace_id=profile.workspace_id,
            connection_profile_id=profile.connection_profile_id,
            graph_name=selected_graph_name,
            vertex_collections=scoped_vertex_collections,
            edge_collections=scoped_edge_collections,
            edge_definitions=scoped_edge_definitions,
            counts=scoped_counts,
            created_by=created_by,
            metadata={
                "database": schema.database_name,
                "available_graphs": schema.graph_names,
                "scope": graph_scope.get("scope", "named_graph"),
                "schema_summary": schema.to_summary_dict(),
                "discovered_at": current_timestamp().isoformat(),
                "schema_strategy": schema_strategy,
            },
            **v6_kwargs,
        )

        if existing_profile is not None:
            # Keep the same graph_profile_id so every existing reference
            # (workspace.active_graph_profile_id, GraphSet membership,
            # WorkflowRun.graph_profile_id) still resolves after
            # re-discovery — only the version and discovered content move.
            graph_profile.graph_profile_id = existing_profile.graph_profile_id
            graph_profile.version = existing_profile.version + 1
            graph_profile.status = existing_profile.status
            graph_profile.created_at = existing_profile.created_at
            graph_profile.created_by = existing_profile.created_by or created_by
            graph_profile.collection_roles = existing_profile.collection_roles
            self.repository.update_graph_profile(graph_profile)
        else:
            self.repository.create_graph_profile(graph_profile)

        return GraphDiscoveryResult(
            graph_profile=graph_profile.to_dict(),
            schema_summary=schema.to_summary_dict(),
        )

    def discover_graph_profiles(
        self,
        connection_profile_id: str,
        created_by: Optional[str] = None,
        password_secret_key: str = "password",
        sample_size: int = 100,
        max_samples_per_collection: int = 3,
        verify_system: bool = True,
        schema_strategy: str = "auto",
        include_system: bool = False,
        force_llm: bool = False,
    ) -> WorkspaceGraphInventoryResult:
        """Bulk-discover every named graph on a connection (FR-67).

        Iterates :meth:`list_connection_profile_graphs`, calls
        :meth:`discover_graph_profile` for each non-system graph, and
        aggregates the resulting profiles into a single inventory
        result. Per-graph failures are collected into ``failures``
        rather than aborting the sweep — the UI can render a partial
        inventory with red flags on the broken entries instead of
        nothing at all.

        When the database exposes no named graphs (a common case for
        small / hand-built corpora), a single fallback profile is
        created against the whole database and returned in the
        ``database_only`` slot. This preserves the v0.5 single-graph
        UX for that case while still funnelling everything through
        the same downstream wiring (acquisition + classifier + cache).
        """

        # Enumerate the named graphs first so we can persist each one
        # individually. ``list_connection_profile_graphs`` already opens
        # a database handle and reads ``db.graphs()``; we rely on its
        # error mapping (ValidationError on driver failure).
        inventory = self.list_connection_profile_graphs(
            connection_profile_id=connection_profile_id,
            password_secret_key=password_secret_key,
            verify_system=verify_system,
            include_system=include_system,
            include_counts=False,
        )
        connection = self.repository.get_connection_profile(connection_profile_id)

        graph_profiles: List[Dict[str, Any]] = []
        failures: List[Dict[str, Any]] = []
        database_only: Optional[Dict[str, Any]] = None

        eligible_names = [g.name for g in inventory.graphs if not g.is_system]

        # FR-67b: always create a "default" (database-scope) profile so
        # workspaces with multiple named graphs still expose an
        # all-collections view in the picker. When there are no named
        # graphs at all we *also* surface the same profile in the
        # legacy ``database_only`` slot for older frontends.
        try:
            result = self.discover_graph_profile(
                connection_profile_id=connection_profile_id,
                graph_name=None,
                created_by=created_by,
                password_secret_key=password_secret_key,
                sample_size=sample_size,
                max_samples_per_collection=max_samples_per_collection,
                verify_system=verify_system,
                schema_strategy=schema_strategy,
                force_database_scope=True,
                force_llm=force_llm,
            )
            graph_profiles.append(result.graph_profile)
            if not eligible_names:
                database_only = result.to_dict()
        except Exception as exc:  # noqa: BLE001
            failures.append(
                {
                    "graph_name": self.DEFAULT_GRAPH_NAME,
                    "error_type": exc.__class__.__name__,
                    "message": str(exc),
                }
            )

        for graph_name in eligible_names:
            try:
                result = self.discover_graph_profile(
                    connection_profile_id=connection_profile_id,
                    graph_name=graph_name,
                    created_by=created_by,
                    password_secret_key=password_secret_key,
                    sample_size=sample_size,
                    max_samples_per_collection=max_samples_per_collection,
                    verify_system=verify_system,
                    schema_strategy=schema_strategy,
                    force_llm=force_llm,
                )
                graph_profiles.append(result.graph_profile)
            except Exception as exc:  # noqa: BLE001
                # Per-graph failure should NOT take down the sweep.
                # The UI surfaces the error next to the failing
                # graph card and the user can retry that one
                # individually with discover_graph_profile.
                failures.append(
                    {
                        "graph_name": graph_name,
                        "error_type": exc.__class__.__name__,
                        "message": str(exc),
                    }
                )

        # PRD v0.6 follow-up: detect first-party Arango product
        # artefacts (Autograph corpora + KGs) from the inventory and
        # auto-create one GraphSet per detected project. Failures here
        # are non-fatal — the inventory still returns even if the
        # detector or GraphSet creation throws.
        arango_product_dict, auto_graph_sets = self._detect_and_auto_pair_products(
            connection_profile_id=connection_profile_id,
            workspace_id=connection.workspace_id,
            graph_profiles=graph_profiles,
            inventory=inventory,
            actor=created_by,
        )

        return WorkspaceGraphInventoryResult(
            connection_profile_id=connection_profile_id,
            workspace_id=connection.workspace_id,
            database=connection.database,
            discovered_graph_count=len(graph_profiles),
            graph_profiles=graph_profiles,
            failures=failures,
            database_only=database_only,
            arango_product=arango_product_dict,
            auto_created_graph_sets=auto_graph_sets,
        )

    def _detect_and_auto_pair_products(
        self,
        *,
        connection_profile_id: str,
        workspace_id: str,
        graph_profiles: List[Dict[str, Any]],
        inventory: "ConnectionGraphsResult",
        actor: Optional[str],
    ) -> tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
        """Detect Autograph projects and auto-create one GraphSet each.

        Builds a minimal snapshot from the inventory's collection +
        named-graph names, runs :func:`detect_arango_products`, and
        for each detected project:

        - Locates the corpus + KG :class:`GraphProfile` records that
          belong to this project (matched by ``graph_name`` ==
          ``<project>_CorpusGraph`` / ``<project>_kg``).
        - Calls :meth:`create_graph_set` to register a workspace
          GraphSet wrapping both, with the implicit
          ``rags.entity_types -> Entities.entity_type`` cross-graph
          link pre-populated.

        Idempotent: if a GraphSet with the same name already exists
        for the workspace, we attach to it instead of creating a
        duplicate.

        Returns ``(arango_product_dict_or_None, auto_created_graph_sets)``.
        """

        # Build the snapshot the detector expects (just names — no
        # samples needed). Use the inventory we already have rather
        # than re-querying the DB.
        try:
            snapshot = {
                "collections": [
                    {"name": name}
                    for graph in inventory.graphs
                    for name in (
                        list(graph.vertex_collections)
                        + list(graph.edge_collections)
                        + list(graph.orphan_collections)
                    )
                ],
                "graphs": [{"name": g.name} for g in inventory.graphs],
            }
            # De-dupe collection list — multiple graphs may share collections.
            seen_names: set[str] = set()
            unique_collections: list[dict[str, str]] = []
            for entry in snapshot["collections"]:
                if entry["name"] not in seen_names:
                    seen_names.add(entry["name"])
                    unique_collections.append(entry)
            snapshot["collections"] = unique_collections

            report = detect_arango_products(snapshot)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Autograph detection failed for connection %s: %s",
                connection_profile_id,
                exc,
            )
            return None, []

        if report.is_empty:
            return None, []

        product_dict = report.to_dict()
        auto_created: List[Dict[str, Any]] = []

        # Index the just-discovered graph profiles by graph_name for
        # quick lookup when pairing corpus + KG into a GraphSet.
        profiles_by_graph_name: Dict[str, str] = {}
        for profile_dict in graph_profiles:
            graph_name = profile_dict.get("graph_name")
            graph_profile_id = profile_dict.get("graph_profile_id")
            if graph_name and graph_profile_id:
                profiles_by_graph_name[graph_name] = graph_profile_id

        for project in report.autograph_projects:
            corpus_pid = (
                profiles_by_graph_name.get(project.corpus_graph)
                if project.corpus_graph
                else None
            )
            kg_pid = (
                profiles_by_graph_name.get(project.kg_graph)
                if project.kg_graph
                else None
            )
            members = [pid for pid in (corpus_pid, kg_pid) if pid]
            if len(members) < 1:
                # No matching profile in the just-created sweep —
                # likely the project's graphs were skipped (system or
                # excluded). Skip auto-creation rather than guessing.
                continue

            primary = kg_pid or corpus_pid
            graph_set_name = f"autograph:{project.project_name}"

            # Build cross-graph links from the detector's implicit
            # links — but only when both endpoints map to actual
            # GraphProfiles. (When KG is missing for a corpus_only
            # project, no cross-graph link is possible.)
            cross_links: List[Dict[str, Any]] = []
            if corpus_pid and kg_pid:
                for link in project.implicit_links:
                    cross_links.append(
                        {
                            "from_graph_profile_id": corpus_pid,
                            "from_field": link["from"],
                            "to_graph_profile_id": kg_pid,
                            "to_field": link["to"],
                            "link_type": "equality",
                            "confidence": project.confidence,
                            "metadata": {
                                "kind": link["kind"],
                                "discovered_by": "autograph_detector",
                            },
                        }
                    )

            try:
                # Idempotent: re-use existing GraphSet if same name
                # already registered for this workspace.
                existing = [
                    gs
                    for gs in self.list_graph_sets(workspace_id=workspace_id)
                    if gs.name == graph_set_name
                ]
                if existing:
                    auto_created.append(existing[0].to_dict())
                    continue

                graph_set = self.create_graph_set(
                    workspace_id=workspace_id,
                    name=graph_set_name,
                    description=(
                        f"Auto-created from detected Autograph project "
                        f"'{project.project_name}' "
                        f"({project.completeness}). "
                        f"{'; '.join(project.warnings) if project.warnings else ''}"
                    ).strip(),
                    graph_profile_ids=members,
                    primary_graph_profile_id=primary,
                    cross_graph_links=cross_links,
                    actor=actor,
                )
                auto_created.append(graph_set.to_dict())
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Auto-creating GraphSet for Autograph project '%s' " "failed: %s",
                    project.project_name,
                    exc,
                )

        return product_dict, auto_created

    def _acquire_and_persist_bundle(
        self,
        db: Any,
        workspace_id: str,
        graph_name: str,
        strategy: str,
        force_llm: bool = False,
    ) -> tuple[Optional[SchemaAcquisitionBundle], Optional[str]]:
        """Run :func:`acquire_schema` and write through to ``aga_schema_snapshots``.

        Failures here are *non-fatal* — discover_graph_profile must still
        succeed and persist a v0.5-shaped profile. The fallback path the
        acquisition module already provides (analyzer → heuristic →
        warning) covers the most common failure mode (analyzer not
        installed); only a hard storage outage on the cache write or a
        DB-side AQL failure during sampling will surface here.

        ``force_llm`` (FR-58) is passed straight through to
        :func:`acquire_schema`, which is the actual owner of the
        algorithmic-first / LLM-escalation decision (FR-58).

        Returns ``(bundle, snapshot_id)``. ``snapshot_id`` is set when
        the cache write succeeded so the caller can stamp it onto the
        ``GraphProfile`` for the UI back-pointer.
        """

        try:
            cache = WorkspaceSchemaCache(self.repository, workspace_id)
            bundle = acquire_schema(
                db,
                strategy=strategy,  # type: ignore[arg-type]
                graph_name=graph_name,
                cache=cache,
                force_llm=force_llm,
            )
        except Exception:  # noqa: BLE001 — degrade gracefully on any failure
            return None, None

        # Look up the snapshot row that WorkspaceSchemaCache.set just
        # persisted, keyed by the same cache_key the acquisition module
        # uses. The lookup is best-effort — when missing, the GraphProfile
        # simply omits the back-pointer.
        snapshot_id: Optional[str] = None
        try:
            from ..ai.schema.acquire import cache_key as _cache_key

            persisted = self.repository.get_schema_snapshot_by_cache_key(
                _cache_key(database=bundle.database, graph_name=bundle.graph_name)
            )
            snapshot_id = persisted.schema_snapshot_id if persisted else None
        except Exception:  # noqa: BLE001
            snapshot_id = None

        return bundle, snapshot_id

    def get_graph_profile_schema_change(
        self,
        graph_profile_id: str,
        password_secret_key: str = "password",
        verify_system: bool = True,
    ) -> SchemaChangeView:
        """Lightweight schema-change probe for a graph profile (FR-60).

        Resolves the connection from the profile's
        ``connection_profile_id``, opens a database handle, and calls
        :func:`describe_schema_change` against the L2 cache. Read-only:
        does not mutate either cache, never re-runs the analyzer, and
        does not write a snapshot. Typical cost is well under 200ms.
        """

        graph_profile = self.repository.get_graph_profile(graph_profile_id)
        connection = self.repository.get_connection_profile(
            graph_profile.connection_profile_id
        )

        db = self._open_profile(connection, password_secret_key, verify_system).db
        cache = WorkspaceSchemaCache(self.repository, connection.workspace_id)
        report: SchemaChangeReport = describe_schema_change(
            db, graph_name=graph_profile.graph_name, cache=cache
        )
        return SchemaChangeView(
            graph_profile_id=graph_profile_id,
            status=report.status,
            current_shape_fingerprint=report.current_shape_fingerprint,
            current_full_fingerprint=report.current_full_fingerprint,
            cached_shape_fingerprint=report.cached_shape_fingerprint,
            cached_full_fingerprint=report.cached_full_fingerprint,
            needs_full_rebuild=report.needs_full_rebuild,
        )

    def update_graph_profile_conceptual_schema(
        self,
        graph_profile_id: str,
        conceptual_schema: Dict[str, Any],
        actor: Optional[str] = None,
    ) -> GraphProfile:
        """Patch the conceptual schema on a graph profile (FR-64).

        Used by the Type Role editor in Graph Explorer when the user
        renames a logical entity, splits a hybrid label, or attaches
        a description that the analyzer could not infer. The patch is
        bounded — only ``conceptual_schema`` changes; physical mapping
        is owned by the analyzer and untouched here.

        Validates the incoming payload as a dict with at least
        ``entities`` and ``relationships`` keys (lists). Stamps an
        audit event with the actor + before/after summary so the
        change history is traceable.
        """

        if not isinstance(conceptual_schema, dict):
            raise ValidationError("conceptual_schema must be a JSON object")
        for required_key in ("entities", "relationships"):
            value = conceptual_schema.get(required_key)
            if not isinstance(value, list):
                raise ValidationError(
                    f"conceptual_schema.{required_key} must be a list "
                    "(got {})".format(type(value).__name__)
                )

        graph_profile = self.repository.get_graph_profile(graph_profile_id)
        before_entities = len(
            (graph_profile.conceptual_schema or {}).get("entities", [])
        )
        before_relationships = len(
            (graph_profile.conceptual_schema or {}).get("relationships", [])
        )

        graph_profile.conceptual_schema = conceptual_schema
        # Stamp a manual-override marker on analyzer_metadata so the UI
        # can show "edited by user" provenance and so the next
        # acquisition's reconciliation step can preserve user edits.
        meta = dict(graph_profile.analyzer_metadata or {})
        meta["manual_override"] = {
            "edited_at": current_timestamp().isoformat(),
            "edited_by": actor or "system",
            "field": "conceptual_schema",
        }
        # Phase 6d (FR-72): re-classify sensitivity now that the
        # entity/property names changed. Failures are non-fatal — we
        # keep the prior tags rather than blocking the user's edit.
        try:
            updated_sensitivity = classify_conceptual_schema(conceptual_schema)
            meta["sensitivity"] = updated_sensitivity.to_dict()
        except Exception:  # noqa: BLE001
            pass
        graph_profile.analyzer_metadata = meta

        self.repository.update_graph_profile(graph_profile)
        self.repository.create_audit_event(
            create_audit_event(
                workspace_id=graph_profile.workspace_id,
                actor=actor or "system",
                action="update_graph_profile_conceptual_schema",
                target_type="graph_profile",
                target_id=graph_profile.graph_profile_id,
                metadata={
                    "before": {
                        "entities": before_entities,
                        "relationships": before_relationships,
                    },
                    "after": {
                        "entities": len(conceptual_schema.get("entities", [])),
                        "relationships": len(
                            conceptual_schema.get("relationships", [])
                        ),
                    },
                },
            )
        )
        return graph_profile

    def update_graph_profile_purpose(
        self,
        graph_profile_id: str,
        graph_purpose: str,
        actor: Optional[str] = None,
    ) -> GraphProfile:
        """Patch the analytical purpose tag on a graph profile (FR-65).

        Used when the user disagrees with the classifier's verdict.
        ``graph_purpose`` must be one of the closed set defined in
        :data:`graph_analytics_ai.ai.schema.graph_purpose.GraphPurpose`.

        The override is recorded on ``analyzer_metadata.manual_override``
        (with field ``graph_purpose``) so the UI can flag the badge as
        "user-set" and so subsequent re-classifications can defer to
        the user's choice unless explicitly reset.
        """

        valid_values = {
            "corpus",
            "knowledge_graph",
            "structured",
            "analytics",
            "hybrid",
            "unknown",
        }
        if graph_purpose not in valid_values:
            raise ValidationError(
                f"graph_purpose must be one of {sorted(valid_values)}, "
                f"got {graph_purpose!r}"
            )

        graph_profile = self.repository.get_graph_profile(graph_profile_id)
        before = graph_profile.graph_purpose

        graph_profile.graph_purpose = graph_purpose
        meta = dict(graph_profile.analyzer_metadata or {})
        meta["manual_override"] = {
            "edited_at": current_timestamp().isoformat(),
            "edited_by": actor or "system",
            "field": "graph_purpose",
            "previous_value": before,
        }
        graph_profile.analyzer_metadata = meta

        self.repository.update_graph_profile(graph_profile)
        self.repository.create_audit_event(
            create_audit_event(
                workspace_id=graph_profile.workspace_id,
                actor=actor or "system",
                action="update_graph_profile_purpose",
                target_type="graph_profile",
                target_id=graph_profile.graph_profile_id,
                metadata={"before": before, "after": graph_purpose},
            )
        )
        return graph_profile

    def assign_graph_profile_collection_roles(
        self,
        graph_profile_id: str,
        collection_roles: Dict[str, List[str]],
        actor: Optional[str] = None,
    ) -> GraphProfile:
        """Assign analytical roles to collections on a graph profile (FR-10).

        ``collection_roles`` maps a role name (e.g. ``"entity"``,
        ``"fact"``, ``"dimension"`` — an open vocabulary, not a closed
        enum) to the collection names that play that role. Every
        referenced collection must already be part of the profile's
        discovered ``vertex_collections`` or ``edge_collections`` — this
        assigns a role to existing inventory, it does not add collections.

        Re-discovery (:meth:`discover_graph_profile`) preserves whatever
        roles are assigned here across schema refreshes.
        """

        if not isinstance(collection_roles, dict):
            raise ValidationError("collection_roles must be a JSON object")

        graph_profile = self.repository.get_graph_profile(graph_profile_id)
        known_collections = set(graph_profile.vertex_collections) | set(
            graph_profile.edge_collections
        )

        normalized: Dict[str, List[str]] = {}
        for role, collections in collection_roles.items():
            if not isinstance(role, str) or not role.strip():
                raise ValidationError("collection_roles keys must be non-empty strings")
            if not isinstance(collections, list) or not all(
                isinstance(name, str) for name in collections
            ):
                raise ValidationError(
                    f"collection_roles[{role!r}] must be a list of collection names"
                )
            unknown = sorted(set(collections) - known_collections)
            if unknown:
                raise ValidationError(
                    f"collection_roles[{role!r}] references collections not on "
                    f"this profile: {unknown}"
                )
            normalized[role] = list(collections)

        before = dict(graph_profile.collection_roles)
        graph_profile.collection_roles = normalized
        self.repository.update_graph_profile(graph_profile)
        self.repository.create_audit_event(
            create_audit_event(
                workspace_id=graph_profile.workspace_id,
                actor=actor or "system",
                action="assign_graph_profile_collection_roles",
                target_type="graph_profile",
                target_id=graph_profile.graph_profile_id,
                metadata={"before": before, "after": normalized},
            )
        )
        return graph_profile

    def _select_graph_name(
        self,
        schema: GraphSchema,
        requested_graph_name: Optional[str],
        fallback_name: str,
    ) -> str:
        if requested_graph_name:
            if schema.graph_names and requested_graph_name not in schema.graph_names:
                raise ValidationError(
                    f"Graph '{requested_graph_name}' was not found in database"
                )
            return requested_graph_name
        if schema.graph_names:
            return schema.graph_names[0]
        return fallback_name

    def _schema_edge_definitions(self, schema: GraphSchema) -> List[Dict[str, Any]]:
        definitions = []
        for relationship in schema.relationships:
            definitions.append(
                {
                    "edge_collection": relationship.edge_collection,
                    "from_vertex_collections": [relationship.from_collection],
                    "to_vertex_collections": [relationship.to_collection],
                    "edge_count": relationship.edge_count,
                    "relationship_type": relationship.relationship_type,
                }
            )
        return definitions

    def _scope_to_named_graph(
        self,
        db: Any,
        schema: GraphSchema,
        graph_name: str,
    ) -> Dict[str, Any]:
        """Resolve the vertex/edge collections for a named graph.

        Falls back to the full schema if the graph is the database name (no real
        named graph) or if the driver cannot fetch graph metadata.
        """

        scope: Dict[str, Any] = {
            "vertex_collections": list(schema.vertex_collections.keys()),
            "edge_collections": list(schema.edge_collections.keys()),
            "edge_definitions": [],
            "scope": "database",
            "total_documents": schema.total_documents,
            "total_edges": schema.total_edges,
        }

        if not graph_name or graph_name not in (schema.graph_names or []):
            return scope

        try:
            graph_handle = db.graph(graph_name)
            edge_definitions = list(graph_handle.edge_definitions() or [])
        except Exception:
            return scope

        try:
            orphan_collections = list(graph_handle.orphan_collections() or [])
        except Exception:
            orphan_collections = []

        vertex_collections, edge_collections = _collections_from_edge_definitions(
            edge_definitions, orphan_collections
        )
        if not vertex_collections and not edge_collections:
            return scope

        total_documents = _safe_collection_total(db, vertex_collections)
        total_edges = _safe_collection_total(db, edge_collections)

        scope.update(
            {
                "vertex_collections": vertex_collections,
                "edge_collections": edge_collections,
                "edge_definitions": edge_definitions,
                "scope": "named_graph",
                "total_documents": (
                    total_documents if total_documents is not None else 0
                )
                + sum(
                    schema.document_collections[name].document_count
                    for name in schema.document_collections
                    if name in orphan_collections
                ),
                "total_edges": total_edges if total_edges is not None else 0,
            }
        )
        return scope

    def _schema_observations_from_graph_profile(
        self,
        graph_profile: GraphProfile,
    ) -> Dict[str, Any]:
        """Build the schema context the Requirements Copilot reasons over.

        FR-72: when the profile carries a v0.6 conceptual schema
        (FR-62) the copilot should reason about *logical* entity and
        relationship types rather than raw collection names — on an LPG
        graph the collection list is often just ``Entities`` /
        ``Relationships``, which tells a business user nothing. The
        graph purpose (FR-67) and any cross-graph links declared on a
        GraphSet containing this profile (FR-68/69) are included for the
        same reason.

        Raw collection lists are always kept: they remain the only
        signal for profiles discovered before v0.6, and the draft
        builder falls back to them when no conceptual schema exists.
        """

        observations: Dict[str, Any] = {
            "graph_name": graph_profile.graph_name,
            "vertex_collections": graph_profile.vertex_collections,
            "edge_collections": graph_profile.edge_collections,
            "edge_definitions": graph_profile.edge_definitions,
            "collection_roles": graph_profile.collection_roles,
            "counts": graph_profile.counts,
            "schema_summary": graph_profile.metadata.get("schema_summary", {}),
        }

        if graph_profile.graph_purpose:
            observations["graph_purpose"] = graph_profile.graph_purpose

        conceptual = graph_profile.conceptual_schema or {}
        entities = conceptual.get("entities") or []
        relationships = conceptual.get("relationships") or []
        if entities or relationships:
            observations["entity_types"] = [
                name
                for name in (
                    entity.get("name")
                    for entity in entities
                    if isinstance(entity, dict)
                )
                if name
            ]
            observations["relationship_types"] = [
                {
                    "type": rel.get("type"),
                    "from": rel.get("fromEntity", "Any"),
                    "to": rel.get("toEntity", "Any"),
                }
                for rel in relationships
                if isinstance(rel, dict) and rel.get("type")
            ]
            observations["entity_type_count"] = len(observations["entity_types"])
            observations["relationship_type_count"] = len(
                observations["relationship_types"]
            )

        cross_graph_links = self._cross_graph_links_for_profile(graph_profile)
        if cross_graph_links:
            observations["cross_graph_links"] = cross_graph_links

        # FR-65c: surface the inferred tenant key so Copilot questions can be
        # tenant-scoped, and warn when an analysis would span tenants.
        analyzer_metadata = graph_profile.analyzer_metadata or {}
        multitenancy = analyzer_metadata.get("multitenancy") or {}
        if multitenancy.get("is_multitenant"):
            observations["multitenancy"] = {
                "tenant_key": multitenancy.get("tenant_key"),
                "note": (
                    "This deployment is sharded by "
                    f"{multitenancy.get('tenant_key')!r}. Scope questions to a "
                    "single tenant unless a cross-tenant view is intended."
                ),
            }
        sharding_profile = analyzer_metadata.get("sharding_profile") or {}
        if sharding_profile.get("deployment_kind") not in (None, "", "unknown"):
            observations["deployment_kind"] = sharding_profile["deployment_kind"]

        return observations

    def _cross_graph_links_for_profile(
        self,
        graph_profile: GraphProfile,
    ) -> List[Dict[str, Any]]:
        """Cross-graph links (FR-68/69) touching this profile, best-effort.

        Returns an empty list when the workspace has no GraphSets, when
        none of them contain this profile, or when the repository does
        not expose GraphSets at all — the copilot must still start for
        workspaces that never built one.
        """

        try:
            graph_sets = self.repository.list_graph_sets(graph_profile.workspace_id)
        except Exception:  # noqa: BLE001 — copilot must not fail on this
            return []

        links: List[Dict[str, Any]] = []
        for graph_set in graph_sets or []:
            if graph_profile.graph_profile_id not in (
                graph_set.graph_profile_ids or []
            ):
                continue
            for link in graph_set.cross_graph_links or []:
                links.append(
                    {
                        "graph_set": graph_set.name,
                        "from_graph_profile_id": link.from_graph_profile_id,
                        "to_graph_profile_id": link.to_graph_profile_id,
                        "from_field": link.from_field,
                        "to_field": link.to_field,
                    }
                )
        return links
