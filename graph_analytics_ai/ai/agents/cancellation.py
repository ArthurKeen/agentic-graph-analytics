"""Cooperative cancellation, shared by the orchestrator and the agents."""

from typing import Any, Callable, Optional, Union


class WorkflowCancelled(Exception):
    """Raised when a cooperative cancel token is set mid-workflow.

    The orchestrator checks the token before each step. The execution agent also
    checks it before each analysis, because each one can start a billable engine,
    and then says in ``during`` how far it got. The caller (the product-layer
    ``AgenticRunSupervisor``) can so surface a ``cancelled`` status without
    confusing it with an agent error.
    """

    def __init__(
        self, observed_at_step: Optional[str] = None, during: Optional[str] = None
    ) -> None:
        self.observed_at_step = observed_at_step
        suffix = ""
        if during:
            suffix = f" (observed during step={observed_at_step}: {during})"
        elif observed_at_step:
            suffix = f" (observed before step={observed_at_step})"
        super().__init__(f"workflow cancelled by cooperative cancel token{suffix}")


# A cancel token is anything truthy when the caller wants to cancel.
# Most callers will pass a ``threading.Event`` and we'll call ``.is_set()``,
# but plain callables and even raw booleans are accepted so unit tests can
# stay lightweight.
CancelToken = Union[Callable[[], bool], Any]


def _is_cancel_requested(token: Optional[CancelToken]) -> bool:
    """Inspect a cancel token in a duck-typed way.

    Accepts None, ``threading.Event``-likes (with ``.is_set()``), plain
    callables, and bare booleans. Anything we can't recognize as a
    cancellation signal is treated as "not cancelled" so a misuse never
    accidentally aborts a real run.
    """

    if token is None:
        return False
    if callable(token):
        try:
            return bool(token())
        except Exception:  # noqa: BLE001
            return False
    is_set = getattr(token, "is_set", None)
    if callable(is_set):
        try:
            return bool(is_set())
        except Exception:  # noqa: BLE001
            return False
    return bool(token)
