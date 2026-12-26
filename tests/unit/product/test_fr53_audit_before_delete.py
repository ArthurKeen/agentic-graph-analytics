"""FR-53: every hard delete records itself BEFORE removing anything.

The requirement states that deletion is the one operation leaving no surviving
record of itself, so "any future hard delete MUST audit before removing".
Every hard-delete path wrote its audit event afterwards instead, which meant a
successful delete followed by a failed audit write left the row gone and
nothing saying it had existed.

The decisive test is not that an audit event exists -- it did before, just too
late -- but what happens when the audit write FAILS. Under the old ordering
the row was already gone by then. Under the new one the delete has not been
attempted, so nothing is lost. That property is exactly inverted by the fix,
which is why these tests fail against the previous implementation rather than
merely passing against both.
"""

import pytest

from graph_analytics_ai.product.exceptions import StorageError
from graph_analytics_ai.product.models import (
    create_report_manifest,
    create_workspace,
)
from graph_analytics_ai.product.service import ProductService

from test_service import (
    FakeProductRepository,
    _connection_profile_args,
    _run_workspace,
    _workspace_with_graph_profile,
)


class _AuditOutageRepository(FakeProductRepository):
    """A repository whose audit writes fail, but whose deletes work.

    This is the shape that makes the ordering observable. If the delete runs
    first, it succeeds and the audit failure then destroys the only record of
    it. If the audit runs first, it fails and the delete never happens.
    """

    def __init__(self, fail_audit_after: int = 0):
        super().__init__()
        self.fail_audit_after = fail_audit_after
        self.audit_attempts = 0

    def create_audit_event(self, event):
        self.audit_attempts += 1
        if self.audit_attempts > self.fail_audit_after:
            raise StorageError("audit collection unreachable")
        return super().create_audit_event(event)


def _workspace(repository):
    workspace = create_workspace(
        customer_name="Example Customer",
        project_name="Graph Analytics",
        environment="dev",
    )
    repository.workspaces[workspace.workspace_id] = workspace
    return workspace


def test_a_connection_profile_is_not_deleted_when_its_audit_write_fails():
    """The row must survive an audit outage, not vanish unrecorded."""

    repository = _AuditOutageRepository()
    workspace = _workspace(repository)
    service = ProductService(repository)
    # Creating the profile audits too, so allow writes until it exists.
    repository.fail_audit_after = 99
    profile = service.create_connection_profile(
        workspace_id=workspace.workspace_id, **_connection_profile_args()
    )
    repository.fail_audit_after = 0
    repository.audit_attempts = 0

    with pytest.raises(StorageError):
        service.delete_connection_profile(profile.connection_profile_id)

    surviving = repository.list_connection_profiles(workspace.workspace_id)
    assert [item.connection_profile_id for item in surviving] == [
        profile.connection_profile_id
    ], (
        "the audit write failed, so the delete must not have run: a row "
        "removed with no record of it is the exact failure FR-53 forbids"
    )


def test_the_connection_profile_audit_event_precedes_the_delete():
    """Ordering is the requirement, so assert the order directly."""

    order = []

    class _OrderingRepository(FakeProductRepository):
        def create_audit_event(self, event):
            order.append(("audit", event.action))
            return super().create_audit_event(event)

        def delete_document_by_key(self, collection_name, key):
            order.append(("delete", collection_name))
            return super().delete_document_by_key(collection_name, key)

    repository = _OrderingRepository()
    workspace = _workspace(repository)
    service = ProductService(repository)
    profile = service.create_connection_profile(
        workspace_id=workspace.workspace_id, **_connection_profile_args()
    )
    order.clear()

    service.delete_connection_profile(profile.connection_profile_id)

    assert order[0] == (
        "audit",
        "delete_connection_profile",
    ), f"the audit event must come first; got {order}"
    assert ("delete", "aga_connection_profiles") in order


def test_a_graph_profile_is_not_deleted_when_its_audit_write_fails():
    """The same invariant on the second single-row delete path."""

    repository = _AuditOutageRepository(fail_audit_after=99)
    service, workspace, graph_profile = _workspace_with_graph_profile(repository)
    repository.fail_audit_after = 0
    repository.audit_attempts = 0

    with pytest.raises(StorageError):
        service.delete_graph_profile(graph_profile.graph_profile_id)

    surviving = repository.list_graph_profiles(workspace.workspace_id)
    assert graph_profile.graph_profile_id in [
        item.graph_profile_id for item in surviving
    ], "an audit outage must not take the graph profile with it"


def test_a_workflow_run_cascade_is_not_started_when_its_audit_write_fails():
    """The cascade is the costliest one to lose: it removes many rows.

    A cascade that deleted sections, charts and manifests and only then failed
    to record itself destroyed far more than a single-row delete would.
    """

    repository = _AuditOutageRepository(fail_audit_after=99)
    service, workspace, run = _run_workspace(repository)
    report = create_report_manifest(
        workspace_id=workspace.workspace_id, run_id=run.run_id, title="Report A"
    )
    repository.reports[report.report_id] = report
    repository.fail_audit_after = 0
    repository.audit_attempts = 0

    with pytest.raises(StorageError):
        service.delete_workflow_run(run.run_id)

    assert run.run_id in repository.workflow_runs, "the run must survive"
    assert report.report_id in repository.reports, (
        "nothing in the cascade may be removed once the opening audit write "
        "has failed"
    )


# The retention sweep's ordering is pinned in test_retention.py, which has the
# fixture supporting retention policies: see
# test_a_sweep_that_dies_half_way_still_records_what_it_deleted. It is the path
# where the old ordering was most damaging, because the sweep deletes audit
# events -- it could remove them and then fail to record what it had removed.
