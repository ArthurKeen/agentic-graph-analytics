"""Use cases: authoring, status, priority (FR-19..FR-21).

Split out of :mod:`graph_analytics_ai.product.service`.
:class:`UseCaseMixin` is mixed into ``ProductService``, so its methods keep
resolving on the same object and no caller changes.

``create_use_case`` and ``list_use_cases`` are also called from outside this
cluster (``import_vertical_project`` and ``export_workspace_bundle``); method
resolution makes that work unchanged.
"""

from typing import Any, Dict, List, Optional

from .exceptions import ConflictError, ValidationError
from .models import (
    UseCase,
    UseCaseOrigin,
    UseCaseStatus,
    create_audit_event,
    create_use_case,
    current_timestamp,
)
from .repository import ProductRepository


class UseCaseMixin:
    """Use-case records and their lifecycle."""

    # Supplied by ProductService.__init__. Annotation only.
    repository: ProductRepository

    USE_CASE_TYPES = (
        "centrality",
        "community",
        "pathfinding",
        "pattern",
        "anomaly",
        "recommendation",
        "similarity",
    )
    USE_CASE_PRIORITIES = ("critical", "high", "medium", "low", "unknown")

    def create_use_case(
        self,
        workspace_id: str,
        title: str,
        description: str = "",
        use_case_type: str = "pattern",
        priority: str = "medium",
        requirement_version_id: Optional[str] = None,
        related_requirements: Optional[List[str]] = None,
        graph_algorithms: Optional[List[str]] = None,
        data_needs: Optional[List[str]] = None,
        expected_outputs: Optional[List[str]] = None,
        success_metrics: Optional[List[str]] = None,
        origin: str = "manual",
        actor: Optional[str] = None,
    ) -> UseCase:
        """Author a use case by hand (FR-19).

        Created as a DRAFT — approval is a separate, audited decision
        (FR-20). ``origin`` distinguishes user-authored rows from ones an
        agentic run generated, so provenance is visible in the UI.
        """

        if not title.strip():
            raise ValidationError("Use case title is required")
        self._validate_use_case_type(use_case_type)
        self._validate_use_case_priority(priority)
        if origin not in {item.value for item in UseCaseOrigin}:
            raise ValidationError(
                f"origin must be one of {[i.value for i in UseCaseOrigin]}"
            )
        self.repository.get_workspace(workspace_id)

        if requirement_version_id:
            version = self.repository.get_requirement_version(requirement_version_id)
            if version.workspace_id != workspace_id:
                raise ValidationError(
                    "requirement_version_id must belong to this workspace"
                )

        use_case = create_use_case(
            workspace_id=workspace_id,
            title=title.strip(),
            description=description.strip(),
            use_case_type=use_case_type,
            priority=priority,
            origin=UseCaseOrigin(origin),
            requirement_version_id=requirement_version_id,
            related_requirements=list(related_requirements or []),
            graph_algorithms=list(graph_algorithms or []),
            data_needs=list(data_needs or []),
            expected_outputs=list(expected_outputs or []),
            success_metrics=list(success_metrics or []),
            created_by=actor,
        )
        self.repository.create_use_case(use_case)
        self.repository.create_audit_event(
            create_audit_event(
                workspace_id=workspace_id,
                actor=actor or "system",
                action="create_use_case",
                target_type="use_case",
                target_id=use_case.use_case_id,
                details={"title": use_case.title, "origin": origin},
            )
        )
        return use_case

    def update_use_case(
        self,
        use_case_id: str,
        title: Optional[str] = None,
        description: Optional[str] = None,
        use_case_type: Optional[str] = None,
        priority: Optional[str] = None,
        related_requirements: Optional[List[str]] = None,
        graph_algorithms: Optional[List[str]] = None,
        data_needs: Optional[List[str]] = None,
        expected_outputs: Optional[List[str]] = None,
        success_metrics: Optional[List[str]] = None,
        actor: Optional[str] = None,
    ) -> UseCase:
        """Edit a draft use case (FR-19).

        Only DRAFT and REJECTED rows are editable. An APPROVED use case is
        the input to template generation, so silently mutating one would
        change what downstream templates claim to be derived from; a
        rejected one can be revised and re-submitted.
        """

        use_case = self.repository.get_use_case(use_case_id)
        if use_case.status in {UseCaseStatus.APPROVED, UseCaseStatus.ARCHIVED}:
            raise ConflictError(
                f"Use case {use_case_id} is {use_case.status.value} and cannot be "
                "edited. Approved use cases are inputs to template generation; "
                "archive and clone instead."
            )

        changes: Dict[str, Any] = {}
        if title is not None:
            stripped = title.strip()
            if not stripped:
                raise ValidationError("Use case title cannot be empty")
            if stripped != use_case.title:
                changes["title"] = {"from": use_case.title, "to": stripped}
                use_case.title = stripped
        if description is not None and description.strip() != use_case.description:
            changes["description"] = True
            use_case.description = description.strip()
        if use_case_type is not None and use_case_type != use_case.use_case_type:
            self._validate_use_case_type(use_case_type)
            changes["use_case_type"] = {
                "from": use_case.use_case_type,
                "to": use_case_type,
            }
            use_case.use_case_type = use_case_type
        if priority is not None and priority != use_case.priority:
            self._validate_use_case_priority(priority)
            changes["priority"] = {"from": use_case.priority, "to": priority}
            use_case.priority = priority

        for field_name, value in (
            ("related_requirements", related_requirements),
            ("graph_algorithms", graph_algorithms),
            ("data_needs", data_needs),
            ("expected_outputs", expected_outputs),
            ("success_metrics", success_metrics),
        ):
            if value is not None and list(value) != getattr(use_case, field_name):
                changes[field_name] = {"count": len(value)}
                setattr(use_case, field_name, list(value))

        if not changes:
            return use_case

        use_case.updated_at = current_timestamp()
        self.repository.update_use_case(use_case)
        self.repository.create_audit_event(
            create_audit_event(
                workspace_id=use_case.workspace_id,
                actor=actor or "system",
                action="update_use_case",
                target_type="use_case",
                target_id=use_case.use_case_id,
                details={"changes": changes},
            )
        )
        return use_case

    def set_use_case_status(
        self,
        use_case_id: str,
        status: str,
        review_note: str = "",
        actor: Optional[str] = None,
    ) -> UseCase:
        """Approve, reject, or archive a use case (FR-20).

        Prioritisation is a separate concern handled by
        :meth:`update_use_case` (draft) and
        :meth:`set_use_case_priority` (any non-archived state), because a
        reviewer often needs to re-rank an already-approved backlog without
        reopening it for edits.

        ARCHIVED is terminal: an archived row is history, and re-approving
        it would silently resurrect a use case that downstream templates may
        already have been retired against.
        """

        try:
            target = UseCaseStatus(status)
        except ValueError:
            raise ValidationError(
                f"status must be one of {[s.value for s in UseCaseStatus]}"
            ) from None

        use_case = self.repository.get_use_case(use_case_id)
        if use_case.status is UseCaseStatus.ARCHIVED:
            raise ConflictError(
                f"Use case {use_case_id} is archived; archived use cases are "
                "terminal and cannot be re-opened."
            )
        if use_case.status is target:
            return use_case

        previous = use_case.status.value
        use_case.status = target
        use_case.reviewed_by = actor
        use_case.reviewed_at = current_timestamp()
        use_case.review_note = review_note.strip()
        use_case.updated_at = current_timestamp()
        self.repository.update_use_case(use_case)
        self.repository.create_audit_event(
            create_audit_event(
                workspace_id=use_case.workspace_id,
                actor=actor or "system",
                action=f"{target.value}_use_case",
                target_type="use_case",
                target_id=use_case.use_case_id,
                details={"from": previous, "to": target.value, "note": review_note},
            )
        )
        return use_case

    def set_use_case_priority(
        self,
        use_case_id: str,
        priority: str,
        actor: Optional[str] = None,
    ) -> UseCase:
        """Re-prioritise a use case at any non-archived status (FR-20)."""

        self._validate_use_case_priority(priority)
        use_case = self.repository.get_use_case(use_case_id)
        if use_case.status is UseCaseStatus.ARCHIVED:
            raise ConflictError("Archived use cases cannot be re-prioritised")
        if use_case.priority == priority:
            return use_case

        previous = use_case.priority
        use_case.priority = priority
        use_case.updated_at = current_timestamp()
        self.repository.update_use_case(use_case)
        self.repository.create_audit_event(
            create_audit_event(
                workspace_id=use_case.workspace_id,
                actor=actor or "system",
                action="prioritize_use_case",
                target_type="use_case",
                target_id=use_case.use_case_id,
                details={"from": previous, "to": priority},
            )
        )
        return use_case

    def get_use_case(self, use_case_id: str) -> UseCase:
        """Get a single use case."""

        return self.repository.get_use_case(use_case_id)

    def list_use_cases(
        self,
        workspace_id: str,
        status: Optional[str] = None,
        priority: Optional[str] = None,
    ) -> List[UseCase]:
        """List a workspace's use cases, optionally filtered (FR-45)."""

        self.repository.get_workspace(workspace_id)
        rows = self.repository.list_use_cases(workspace_id)
        if status:
            normalized = UseCaseStatus(status)
            rows = [row for row in rows if row.status is normalized]
        if priority:
            rows = [row for row in rows if row.priority == priority]
        return rows

    def _validate_use_case_type(self, use_case_type: str) -> None:
        if use_case_type not in self.USE_CASE_TYPES:
            raise ValidationError(
                f"use_case_type must be one of {list(self.USE_CASE_TYPES)}, "
                f"got {use_case_type!r}"
            )

    def _validate_use_case_priority(self, priority: str) -> None:
        if priority not in self.USE_CASE_PRIORITIES:
            raise ValidationError(
                f"priority must be one of {list(self.USE_CASE_PRIORITIES)}, "
                f"got {priority!r}"
            )
