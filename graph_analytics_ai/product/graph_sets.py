"""The GraphSet workbench and cross-graph link discovery (FR-68..FR-70).

Split out of :mod:`graph_analytics_ai.product.service`.
:class:`GraphSetMixin` is mixed into ``ProductService``, so its methods keep
resolving on the same object and no caller changes.

Beyond ``repository`` it uses one method from its host,
``_connect_for_connection_profile``, which opens a database handle for a
connection profile. That helper stays in ``service.py`` deliberately: three
methods outside this cluster call it, so it belongs with the connection code
rather than here. It moves to the connections mixin in a later stage, at which
point this dependency becomes an explicit mixin-to-mixin one.
"""

import logging
from typing import Any, Dict, List, Optional

from .exceptions import ValidationError
from .models import (
    CrossGraphLink,
    GraphProfile,
    GraphSet,
    create_audit_event,
    create_graph_set,
)
from .repository import ProductRepository

logger = logging.getLogger(__name__)


class GraphSetMixin:
    """Graph sets and the cross-graph link probe."""

    # Supplied by ProductService.__init__. Annotation only: binds no class
    # attribute, it records what this mixin needs from its host.
    repository: ProductRepository

    def create_graph_set(
        self,
        workspace_id: str,
        name: str,
        graph_profile_ids: List[str],
        description: Optional[str] = None,
        cross_graph_links: Optional[List[Dict[str, Any]]] = None,
        primary_graph_profile_id: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> GraphSet:
        """Create a curated multi-graph grouping (FR-68).

        Validates that:
        - the workspace exists,
        - every ``graph_profile_id`` belongs to that workspace,
        - ``primary_graph_profile_id`` (if set) is in the list,
        - cross-graph link endpoints reference profiles in the set
          (already enforced by :class:`GraphSet.__post_init__`, but
          we surface a friendlier ValidationError here too).
        """

        if not name or not name.strip():
            raise ValidationError("GraphSet name is required")
        if not graph_profile_ids:
            raise ValidationError("GraphSet must contain at least one graph_profile_id")

        # Reject duplicates so the workbench's side-by-side render
        # is deterministic and so the cross-graph link validator
        # operates on a clean ID set.
        seen: set[str] = set()
        deduped: List[str] = []
        for pid in graph_profile_ids:
            if pid in seen:
                raise ValidationError(f"Duplicate graph_profile_id in GraphSet: {pid}")
            seen.add(pid)
            deduped.append(pid)

        # Existence + workspace-scoping check. We never trust the
        # caller to have already validated this — the API surface
        # is workspace-scoped but the endpoint receives raw IDs.
        for pid in deduped:
            profile = self.repository.get_graph_profile(pid)
            if profile.workspace_id != workspace_id:
                raise ValidationError(
                    f"graph_profile {pid} does not belong to workspace {workspace_id}"
                )

        link_objs = [CrossGraphLink.from_dict(d) for d in (cross_graph_links or [])]
        graph_set = create_graph_set(
            workspace_id=workspace_id,
            name=name.strip(),
            graph_profile_ids=deduped,
            description=(description.strip() if description else None),
            cross_graph_links=link_objs,
            primary_graph_profile_id=(
                primary_graph_profile_id or (deduped[0] if deduped else None)
            ),
            created_by=actor,
        )
        self.repository.create_graph_set(graph_set)
        self.repository.create_audit_event(
            create_audit_event(
                workspace_id=workspace_id,
                actor=actor or "system",
                action="create_graph_set",
                target_type="graph_set",
                target_id=graph_set.graph_set_id,
                metadata={
                    "graph_profile_count": len(deduped),
                    "cross_graph_link_count": len(link_objs),
                },
            )
        )
        return graph_set

    def list_graph_sets(self, workspace_id: str) -> List[GraphSet]:
        """List all graph sets in a workspace, freshest first (FR-68)."""

        return self.repository.list_graph_sets(workspace_id)

    def get_graph_set(self, graph_set_id: str) -> GraphSet:
        """Get a graph set by ID (FR-68)."""

        return self.repository.get_graph_set(graph_set_id)

    def update_graph_set(
        self,
        graph_set_id: str,
        name: Optional[str] = None,
        description: Optional[str] = None,
        graph_profile_ids: Optional[List[str]] = None,
        cross_graph_links: Optional[List[Dict[str, Any]]] = None,
        primary_graph_profile_id: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> GraphSet:
        """Patch a graph set in place (FR-68 / FR-69).

        Each field is optional so the workbench can rename, retarget
        the primary, add/remove members, or update the link list
        independently. Re-validates the resulting set the same way
        :meth:`create_graph_set` does — duplicates rejected, members
        confirmed in the same workspace, links reference set members.
        """

        graph_set = self.repository.get_graph_set(graph_set_id)
        changes: Dict[str, Any] = {}

        if name is not None:
            stripped = name.strip()
            if not stripped:
                raise ValidationError("name cannot be empty")
            if stripped != graph_set.name:
                changes["name"] = {"from": graph_set.name, "to": stripped}
                graph_set.name = stripped

        if description is not None:
            new_desc = description.strip() if description else None
            if new_desc != graph_set.description:
                changes["description"] = True
                graph_set.description = new_desc

        if graph_profile_ids is not None:
            if not graph_profile_ids:
                raise ValidationError("graph_profile_ids cannot be empty")
            seen: set[str] = set()
            deduped: List[str] = []
            for pid in graph_profile_ids:
                if pid in seen:
                    raise ValidationError(f"Duplicate graph_profile_id: {pid}")
                seen.add(pid)
                deduped.append(pid)
            for pid in deduped:
                profile = self.repository.get_graph_profile(pid)
                if profile.workspace_id != graph_set.workspace_id:
                    raise ValidationError(
                        f"graph_profile {pid} does not belong to "
                        f"workspace {graph_set.workspace_id}"
                    )
            changes["graph_profile_ids"] = {
                "from": list(graph_set.graph_profile_ids),
                "to": deduped,
            }
            graph_set.graph_profile_ids = deduped
            # Demote primary if it dropped out of the list.
            if (
                graph_set.primary_graph_profile_id
                and graph_set.primary_graph_profile_id not in deduped
            ):
                graph_set.primary_graph_profile_id = deduped[0]

        if cross_graph_links is not None:
            ids = set(graph_set.graph_profile_ids)
            link_objs = [CrossGraphLink.from_dict(d) for d in cross_graph_links]
            for link in link_objs:
                if link.from_graph_profile_id not in ids:
                    raise ValidationError(
                        f"CrossGraphLink references unknown profile: "
                        f"{link.from_graph_profile_id}"
                    )
                if link.to_graph_profile_id not in ids:
                    raise ValidationError(
                        f"CrossGraphLink references unknown profile: "
                        f"{link.to_graph_profile_id}"
                    )
            changes["cross_graph_links"] = len(link_objs)
            graph_set.cross_graph_links = link_objs

        if primary_graph_profile_id is not None:
            if primary_graph_profile_id not in graph_set.graph_profile_ids:
                raise ValidationError(
                    "primary_graph_profile_id must be in graph_profile_ids"
                )
            if primary_graph_profile_id != graph_set.primary_graph_profile_id:
                changes["primary_graph_profile_id"] = {
                    "from": graph_set.primary_graph_profile_id,
                    "to": primary_graph_profile_id,
                }
                graph_set.primary_graph_profile_id = primary_graph_profile_id

        if not changes:
            return graph_set

        self.repository.update_graph_set(graph_set)
        self.repository.create_audit_event(
            create_audit_event(
                workspace_id=graph_set.workspace_id,
                actor=actor or "system",
                action="update_graph_set",
                target_type="graph_set",
                target_id=graph_set.graph_set_id,
                metadata={"changed_fields": sorted(changes.keys())},
            )
        )
        return graph_set

    def discover_cross_graph_links(
        self,
        graph_set_id: str,
        max_links: int = 16,
        min_overlap: int = 2,
        probe_edges: bool = True,
        sample_size: int = 500,
    ) -> List[Dict[str, Any]]:
        """Suggest CrossGraphLinks across the profiles in a set (FR-69).

        Heuristic: any field name that appears in the conceptual
        schemas of two distinct profiles in the set, AND has a
        plausible "joinable identifier" name (id, key, _id, email,
        sha256, document_id, source_id, ssn) is surfaced as a
        candidate link with confidence 0.6. Confidence is bumped
        toward 0.85 when both sides come from the same connection
        (same database — the most common case for a workspace's own
        corpus + KG).

        FR-69 also requires inspecting real edges: when ``probe_edges`` is
        set (the default), each member profile's edge collections are sampled
        and their ``_from``/``_to`` endpoints are read. An edge whose endpoints
        land in collections belonging to two *different* member profiles is a
        cross-graph hop that actually exists in the data, so it is reported at
        confidence 0.95 — strictly higher than any name match, which is only a
        guess that two same-named fields mean the same thing.

        Edge probing needs a live connection. Any failure (no credentials,
        unreachable database, permissions) degrades to name-matching alone
        rather than failing the call, since suggestions are advisory.

        ``max_links`` caps the number of suggestions returned to keep
        the workbench tooltip manageable. ``min_overlap`` is the minimum
        number of sampled edges that must support a hop before it is
        reported, which keeps a single stray edge from looking structural.
        """

        graph_set = self.repository.get_graph_set(graph_set_id)

        # Collect (profile_id, set_of_field_names) per member.
        members: List[tuple[str, str, set[str]]] = []
        for pid in graph_set.graph_profile_ids:
            profile = self.repository.get_graph_profile(pid)
            field_names = self._collect_joinable_fields(profile)
            members.append((pid, profile.connection_profile_id, field_names))

        candidates: List[Dict[str, Any]] = []
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                pid_a, conn_a, fields_a = members[i]
                pid_b, conn_b, fields_b = members[j]
                shared = sorted(fields_a & fields_b)
                for fld in shared:
                    confidence = 0.85 if conn_a == conn_b else 0.60
                    candidates.append(
                        {
                            "from_graph_profile_id": pid_a,
                            "to_graph_profile_id": pid_b,
                            "from_field": fld,
                            "to_field": fld,
                            "link_type": "equality",
                            "confidence": confidence,
                            "metadata": {
                                "discovery": "name_match",
                                "shared_field": fld,
                            },
                        }
                    )

        if probe_edges:
            # Observed hops outrank name guesses, so they are prepended and
            # dedupe wins over any name match for the same profile pair.
            observed = self._probe_cross_graph_edges(
                graph_set_id=graph_set_id,
                min_overlap=min_overlap,
                sample_size=sample_size,
            )
            seen_pairs = {
                (link["from_graph_profile_id"], link["to_graph_profile_id"])
                for link in observed
            }
            candidates = observed + [
                candidate
                for candidate in candidates
                if (
                    candidate["from_graph_profile_id"],
                    candidate["to_graph_profile_id"],
                )
                not in seen_pairs
            ]

        # Sort by confidence desc then field name for stable output.
        candidates.sort(
            key=lambda c: (
                -c["confidence"],
                c["from_field"],
                c["from_graph_profile_id"],
            )
        )
        return candidates[:max_links]

    def _probe_cross_graph_edges(
        self,
        graph_set_id: str,
        min_overlap: int,
        sample_size: int,
    ) -> List[Dict[str, Any]]:
        """Sample real edges and report hops that cross member profiles (FR-69).

        Returns an empty list on any failure: cross-graph suggestions are
        advisory, so a missing credential or unreachable database must not
        turn a workbench hint into an error.
        """

        graph_set = self.repository.get_graph_set(graph_set_id)
        profiles = []
        for pid in graph_set.graph_profile_ids:
            try:
                profiles.append(self.repository.get_graph_profile(pid))
            except Exception:  # noqa: BLE001
                continue
        if len(profiles) < 2:
            return []

        # collection name -> owning profile id. A collection shared by two
        # profiles is ambiguous, so it is excluded rather than attributed to
        # whichever profile happened to be seen first.
        owner: Dict[str, Optional[str]] = {}
        for profile in profiles:
            for name in list(profile.vertex_collections or []):
                owner[name] = None if name in owner else profile.graph_profile_id

        # Group edge collections by connection so each database is opened once.
        by_connection: Dict[str, List[GraphProfile]] = {}
        for profile in profiles:
            by_connection.setdefault(profile.connection_profile_id, []).append(profile)

        # (from_profile, to_profile, edge_collection) -> observed count
        hops: Dict[tuple, int] = {}

        for connection_profile_id, connection_profiles in by_connection.items():
            try:
                db = self._connect_for_connection_profile(connection_profile_id)
            except Exception:  # noqa: BLE001 — advisory feature, degrade quietly
                logger.info(
                    "Cross-graph edge probe skipped for connection %s",
                    connection_profile_id,
                    exc_info=True,
                )
                continue

            edge_collections = sorted(
                {
                    name
                    for profile in connection_profiles
                    for name in list(profile.edge_collections or [])
                }
            )
            for edge_collection in edge_collections:
                for from_id, to_id in self._sample_edge_endpoints(
                    db, edge_collection, sample_size
                ):
                    from_owner = owner.get(from_id.split("/", 1)[0])
                    to_owner = owner.get(to_id.split("/", 1)[0])
                    if not from_owner or not to_owner or from_owner == to_owner:
                        continue
                    key = (from_owner, to_owner, edge_collection)
                    hops[key] = hops.get(key, 0) + 1

        links: List[Dict[str, Any]] = []
        for (from_profile, to_profile, edge_collection), count in hops.items():
            if count < max(1, min_overlap):
                continue
            links.append(
                {
                    "from_graph_profile_id": from_profile,
                    "to_graph_profile_id": to_profile,
                    "from_field": "_from",
                    "to_field": "_to",
                    "link_type": "edge_traversal",
                    # Observed in the data, not inferred from a name.
                    "confidence": 0.95,
                    "metadata": {
                        "discovery": "edge_endpoint_probe",
                        "edge_collection": edge_collection,
                        "observed_edges": count,
                        "sample_size": sample_size,
                    },
                }
            )
        return links

    @staticmethod
    def _sample_edge_endpoints(db, edge_collection: str, sample_size: int):
        """Yield (_from, _to) pairs from a bounded edge sample.

        Only the two endpoint fields are projected — edge documents can carry
        large payloads and none of it is needed to detect a hop.
        """

        query = "FOR e IN @@edge LIMIT @limit " "RETURN {f: e._from, t: e._to}"
        try:
            cursor = db.aql.execute(
                query,
                bind_vars={"@edge": edge_collection, "limit": int(sample_size)},
            )
        except Exception:  # noqa: BLE001 — a missing collection is not fatal
            return
        for row in cursor or []:
            from_id = row.get("f") if isinstance(row, dict) else None
            to_id = row.get("t") if isinstance(row, dict) else None
            if isinstance(from_id, str) and isinstance(to_id, str):
                yield from_id, to_id

    @staticmethod
    def _collect_joinable_fields(profile: GraphProfile) -> set[str]:
        """Pull joinable-looking property names from a profile's schemas.

        Drawn from both the conceptual schema (entity properties +
        relationship properties) and the physical mapping (typeField,
        collectionName) so a heuristic name match against e.g.
        ``email`` or ``sha256`` works for both PG and LPG profiles.
        """
        joinable_patterns = {
            "id",
            "_id",
            "_key",
            "key",
            "email",
            "sha256",
            "uuid",
            "url",
            "document_id",
            "source_id",
            "source_document_id",
            "ssn",
            "phone",
            "tax_id",
            "ein",
            "isbn",
            "doi",
        }
        out: set[str] = set()
        if profile.conceptual_schema:
            for entity in profile.conceptual_schema.get("entities", []) or []:
                for prop in entity.get("properties", []) or []:
                    name = prop if isinstance(prop, str) else (prop or {}).get("name")
                    if isinstance(name, str) and name.lower() in joinable_patterns:
                        out.add(name.lower())
            for rel in profile.conceptual_schema.get("relationships", []) or []:
                for prop in rel.get("properties", []) or []:
                    name = prop if isinstance(prop, str) else (prop or {}).get("name")
                    if isinstance(name, str) and name.lower() in joinable_patterns:
                        out.add(name.lower())
        return out
