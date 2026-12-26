"""Audit-before-delete, the FR-53 invariant, in one place.

Deletion is the one operation that leaves no surviving record of itself, so
FR-53 states that any hard delete MUST audit before removing. Every hard
delete in the product went the other way: remove the rows, then write the
audit event. If the delete succeeded and the audit write then failed, the
record was gone with nothing saying it had ever existed -- exactly the failure
the requirement exists to prevent.

:meth:`AuditMixin._audited_delete` inverts that ordering once, for every
caller, rather than being reordered independently at each site. Four paths
hard-delete and all four had the gap, so a per-site fix would very likely have
closed the reported one and left the rest.

**Why the inverse failure is the acceptable one.** Writing the audit event
first means a delete that then fails has already been recorded. That is not
left to stand: the helper writes a ``<action>_failed`` event carrying the
error and re-raises, so the log corrects itself and NFR-19 ("an unconfirmed
success reports as *not* succeeded") still holds. The two orderings fail
differently, and only one of them is silent:

- audit last: delete succeeds, audit fails, the row is gone with no trace, and
  nothing surfaces. Unrecoverable and invisible.
- audit first: delete fails, the log briefly over-claims, a correcting event is
  written, and the exception reaches the caller. Recoverable and loud.

**Counts.** A single-row delete has nothing to report beyond its own
identifiers, so it writes exactly one event, as before -- only now before the
row goes rather than after. A cascade knows its planned scope up front but its
actual counts only afterwards, so it fills the ``progress`` mapping the helper
hands it and gets a second ``<action>_completed`` event carrying the actuals.
Keeping the original action name on the *first* event means existing readers
and tests that look for ``delete_workflow_run`` or ``apply_retention_policy``
still find exactly one such event.
"""

import logging
from typing import Any, Callable, Dict, Optional

from .models import create_audit_event
from .repository import ProductRepository

logger = logging.getLogger(__name__)


class AuditMixin:
    """The FR-53 audit-before-delete helper, shared by every delete path."""

    # Supplied by ProductService.__init__. Annotation only: it binds no class
    # attribute, it records what this mixin needs from its host.
    repository: ProductRepository

    def _audited_delete(
        self,
        *,
        workspace_id: str,
        actor: Optional[str],
        action: str,
        target_type: str,
        target_id: str,
        details: Dict[str, Any],
        delete: Callable[[Dict[str, Any]], Any],
    ) -> Any:
        """Record the deletion, then perform it (FR-53).

        ``delete`` is called with a mutable ``progress`` mapping. A cascade
        should record what it has actually removed there as it goes, so that
        the figures survive whether it finishes or raises part-way. A
        single-row delete can ignore it.

        Returns whatever ``delete`` returns. Re-raises whatever it raises,
        after recording the failure.
        """

        progress: Dict[str, Any] = {}

        self.repository.create_audit_event(
            create_audit_event(
                workspace_id=workspace_id,
                actor=actor or "system",
                action=action,
                target_type=target_type,
                target_id=target_id,
                details=details,
            )
        )

        try:
            result = delete(progress)
        except Exception as exc:  # noqa: BLE001 - recorded, then re-raised
            # The correcting event is best-effort on purpose. If this write
            # fails too, the original delete failure is the more important one
            # to surface, and swallowing it to raise a logging error instead
            # would hide the cause. Log and let the original propagate.
            try:
                self.repository.create_audit_event(
                    create_audit_event(
                        workspace_id=workspace_id,
                        actor=actor or "system",
                        action=f"{action}_failed",
                        target_type=target_type,
                        target_id=target_id,
                        details={
                            **details,
                            **progress,
                            "failed": True,
                            "error": str(exc),
                        },
                    )
                )
            except Exception:  # noqa: BLE001 - never mask the real failure
                logger.exception(
                    "could not record the failure of %s on %s/%s; "
                    "the audit log over-claims this deletion",
                    action,
                    target_type,
                    target_id,
                )
            raise

        if progress:
            self.repository.create_audit_event(
                create_audit_event(
                    workspace_id=workspace_id,
                    actor=actor or "system",
                    action=f"{action}_completed",
                    target_type=target_type,
                    target_id=target_id,
                    details={**details, **progress},
                )
            )

        return result
