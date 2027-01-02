"""Retention policy and the on-demand retention sweep (FR-54).

Split out of :mod:`graph_analytics_ai.product.service`, which carries the rest
of the product workflow. :class:`RetentionMixin` is mixed into
``ProductService`` rather than held by it, so the methods keep resolving on the
same object and every existing caller, test and ``isinstance`` check is
unaffected.

The mixin reads one attribute from its host, ``repository``, declared below so
the dependency is stated rather than implied.
"""

from typing import Any, Dict, Optional

from .constants import (
    AUDIT_EVENTS_COLLECTION,
    DOCUMENTS_COLLECTION,
    REPORT_MANIFESTS_COLLECTION,
    REQUIREMENT_VERSIONS_COLLECTION,
    WORKFLOW_RUNS_COLLECTION,
)
from .exceptions import NotFoundError, ValidationError
from .models import (
    RequirementVersionStatus,
    create_audit_event,
    create_retention_policy,
    current_timestamp,
)
from .repository import ProductRepository


class RetentionMixin:
    """Retention policy reads, writes and the sweep that applies them."""

    # Supplied by ProductService.__init__. Annotation only: it binds no class
    # attribute, it just records what this mixin needs from its host.
    repository: ProductRepository

    RETENTION_CATEGORIES = (
        "drafts",
        "runs",
        "documents",
        "report_snapshots",
        "audit_logs",
    )

    def get_retention_policy(self, workspace_id: str) -> Dict[str, Any]:
        """Return the workspace's retention policy, defaulted when unset.

        An unset workspace reports ``enabled: false`` with zero windows —
        "keep everything" — so callers never have to distinguish "no policy"
        from "policy that deletes nothing".
        """

        self.repository.get_workspace(workspace_id)
        policy = self.repository.get_retention_policy(workspace_id)
        if policy is None:
            return {
                "workspace_id": workspace_id,
                "enabled": False,
                "draft_retention_days": 0,
                "run_retention_days": 0,
                "document_retention_days": 0,
                "report_snapshot_retention_days": 0,
                "audit_log_retention_days": 0,
                "configured": False,
            }
        result = policy.to_dict()
        result["configured"] = True
        return result

    def set_retention_policy(
        self,
        workspace_id: str,
        enabled: Optional[bool] = None,
        draft_retention_days: Optional[int] = None,
        run_retention_days: Optional[int] = None,
        document_retention_days: Optional[int] = None,
        report_snapshot_retention_days: Optional[int] = None,
        audit_log_retention_days: Optional[int] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Configure retention windows for a workspace (FR-54).

        Windows are whole days; ``0`` means keep forever. Negative values are
        rejected rather than clamped — a negative window most likely means a
        caller computed it wrong, and silently treating it as "delete
        everything" would be destructive.
        """

        self.repository.get_workspace(workspace_id)
        windows = {
            "draft_retention_days": draft_retention_days,
            "run_retention_days": run_retention_days,
            "document_retention_days": document_retention_days,
            "report_snapshot_retention_days": report_snapshot_retention_days,
            "audit_log_retention_days": audit_log_retention_days,
        }
        for name, value in windows.items():
            if value is not None and int(value) < 0:
                raise ValidationError(f"{name} must be >= 0 (0 means keep forever)")

        policy = self.repository.get_retention_policy(workspace_id)
        created = policy is None
        if policy is None:
            policy = create_retention_policy(workspace_id=workspace_id)

        if enabled is not None:
            policy.enabled = bool(enabled)
        for name, value in windows.items():
            if value is not None:
                setattr(policy, name, int(value))
        policy.updated_by = actor
        policy.updated_at = current_timestamp()

        if created:
            self.repository.create_retention_policy(policy)
        else:
            self.repository.update_retention_policy(policy)

        self.repository.create_audit_event(
            create_audit_event(
                workspace_id=workspace_id,
                actor=actor or "system",
                action="set_retention_policy",
                target_type="workspace",
                target_id=workspace_id,
                details={
                    "enabled": policy.enabled,
                    **{name: getattr(policy, name) for name in windows},
                },
            )
        )
        result = policy.to_dict()
        result["configured"] = True
        return result

    def apply_retention_policy(
        self,
        workspace_id: str,
        dry_run: bool = True,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Sweep expired records for a workspace (FR-54).

        **Dry run by default.** This deletes data, so a caller must pass
        ``dry_run=False`` explicitly; the default returns exactly what *would*
        be removed. Returns the same shape either way, with ``deleted`` telling
        the caller which mode ran.

        Deliberately excluded from every category, regardless of age, because
        these are the records an audit would ask for:

        * APPROVED requirement versions (only DRAFT / REJECTED are eligible)
        * published report snapshots and any report manifest that has one
        * runs that produced a published report
        * audit events, unless ``audit_log_retention_days`` is set explicitly —
          they are the record of everything else being deleted

        Ephemeral quick-analysis runs (``metadata.ephemeral``) are swept under
        the ``runs`` window, which is the concrete behaviour the PRD names.
        """

        from datetime import timedelta

        self.repository.get_workspace(workspace_id)
        policy = self.repository.get_retention_policy(workspace_id)
        now = current_timestamp()

        result: Dict[str, Any] = {
            "workspace_id": workspace_id,
            "deleted": not dry_run,
            "enabled": bool(policy and policy.enabled),
            "candidates": {category: [] for category in self.RETENTION_CATEGORIES},
            "protected": {},
            # Always present so callers get one response shape regardless of
            # whether a policy exists, is disabled, or actually swept.
            "counts": {category: 0 for category in self.RETENTION_CATEGORIES},
        }
        if policy is None or not policy.enabled:
            result["reason"] = (
                "No retention policy configured"
                if policy is None
                else "Retention policy is disabled"
            )
            return result

        def _expired(timestamp, days: int) -> bool:
            if not days or timestamp is None:
                return False
            return timestamp < now - timedelta(days=days)

        protected_report_ids = set()
        protected_run_ids = set()
        for manifest in self.repository.list_report_manifests(workspace_id):
            if manifest.published_snapshot_id:
                protected_report_ids.add(manifest.report_id)
                if manifest.run_id:
                    protected_run_ids.add(manifest.run_id)

        # Drafts: only unapproved requirement versions.
        draft_days = policy.draft_retention_days
        for version in self.repository.list_requirement_versions(workspace_id):
            if version.status in (
                RequirementVersionStatus.APPROVED,
                RequirementVersionStatus.SUPERSEDED,
            ):
                continue
            if _expired(version.created_at, draft_days):
                result["candidates"]["drafts"].append(
                    {
                        "id": version.requirement_version_id,
                        "collection": REQUIREMENT_VERSIONS_COLLECTION,
                        "label": f"v{version.version} ({version.status.value})",
                    }
                )

        # Runs: skip anything that produced a published report.
        run_days = policy.run_retention_days
        for run in self.repository.list_workflow_runs(workspace_id):
            if run.run_id in protected_run_ids:
                continue
            if _expired(run.created_at, run_days):
                result["candidates"]["runs"].append(
                    {
                        "id": run.run_id,
                        "collection": WORKFLOW_RUNS_COLLECTION,
                        "label": run.workflow_mode.value,
                        "ephemeral": bool((run.metadata or {}).get("ephemeral")),
                    }
                )

        document_days = policy.document_retention_days
        for document in self.repository.list_source_documents(workspace_id):
            if _expired(document.uploaded_at, document_days):
                result["candidates"]["documents"].append(
                    {
                        "id": document.document_id,
                        "collection": DOCUMENTS_COLLECTION,
                        "label": document.filename,
                    }
                )

        snapshot_days = policy.report_snapshot_retention_days
        for manifest in self.repository.list_report_manifests(workspace_id):
            if manifest.report_id in protected_report_ids:
                continue
            if _expired(manifest.created_at, snapshot_days):
                result["candidates"]["report_snapshots"].append(
                    {
                        "id": manifest.report_id,
                        "collection": REPORT_MANIFESTS_COLLECTION,
                        "label": manifest.title,
                    }
                )

        audit_days = policy.audit_log_retention_days
        if audit_days:
            for event in self.repository.list_audit_events(workspace_id, limit=10_000):
                if _expired(event.timestamp, audit_days):
                    result["candidates"]["audit_logs"].append(
                        {
                            "id": event.audit_event_id,
                            "collection": AUDIT_EVENTS_COLLECTION,
                            "label": event.action,
                        }
                    )

        result["protected"] = {
            "published_report_ids": sorted(protected_report_ids),
            "runs_with_published_reports": sorted(protected_run_ids),
        }
        result["counts"] = {
            category: len(items) for category, items in result["candidates"].items()
        }

        if dry_run:
            return result

        # FR-53: the sweep runs inside _audited_delete, so the record of it
        # exists before the first row is removed. This matters more here than
        # anywhere else, because one of the categories this sweep deletes is
        # the audit log itself -- a sweep that removed audit events and then
        # failed to write its own event destroyed the only account of what it
        # had done.
        #
        # The pre-event carries the planned counts; the helper writes the
        # actual `removed` afterwards from the progress mapping, whether the
        # sweep finished or raised part-way.
        # `removed` is read back after a failure as well as a success, so the
        # sweep counts into the helper's own progress mapping and we keep a
        # reference to it rather than a second copy that could disagree.
        progress: Dict[str, Any] = {}

        def _sweep(tracker: Dict[str, Any]) -> None:
            progress["tracker"] = tracker
            tracker["removed"] = 0
            for item in result["candidates"]["runs"]:
                try:
                    run = self.repository.get_workflow_run(item["id"])
                except NotFoundError:
                    continue  # Deleted meanwhile, with its results
                outcome = self._delete_run_results(run)  # type: ignore[attr-defined]
                item.update(outcome)
                tracker["result_collections_deleted"] = tracker.get(
                    "result_collections_deleted", 0
                ) + len(outcome["result_collections_deleted"])
            for items in result["candidates"].values():
                for item in items:
                    if self.repository.delete_document_by_key(
                        item["collection"], item["id"]
                    ):
                        tracker["removed"] += 1

        sweep_error: Optional[Exception] = None
        try:
            self._audited_delete(
                workspace_id=workspace_id,
                actor=actor,
                action="apply_retention_policy",
                target_type="workspace",
                target_id=workspace_id,
                details={"counts": result["counts"]},
                delete=_sweep,
            )
        except Exception as exc:  # noqa: BLE001 - recorded by the helper
            sweep_error = exc

        result["removed"] = progress.get("tracker", {}).get("removed", 0)

        # Only a completed sweep marks the workspace as swept. A partial one
        # must be retried, so last_applied_at stays where it was.
        if sweep_error is None:
            policy.last_applied_at = now
            self.repository.update_retention_policy(policy)
            return result

        raise sweep_error
