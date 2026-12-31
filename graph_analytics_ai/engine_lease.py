"""Which graph engine a run has up, and who may delete it.

Two rules, for Arango Managed Platform and self-managed deployments alike:

- A run deletes only the engine it started. An engine that was already up may be
  in use by somebody else, and the platform does not say whether it is.
- That engine is deleted only when no analysis is using it. A connection can
  address one engine at a time, so analyses that run at once have to share one.
"""

import threading
from typing import Any, Callable, Dict, List, Optional, Set, Tuple


def running_engines(gae: Any) -> List[Dict[str, Any]]:
    """The engines that are up, on either deployment type, each with an "id".

    Raises if they cannot be listed: an empty list has to mean there are none.
    """
    if hasattr(gae, "list_engines"):  # Arango Managed Platform
        return list(gae.list_engines() or [])
    # Self-managed: the platform lists every service, not only graph engines.
    services = gae.list_services(raise_on_error=True)
    return [
        {**s, "id": s["serviceId"]}
        for s in services
        if s.get("serviceId")
        and (s.get("type") == "gral" or s["serviceId"].startswith("arangodb-gral-"))
    ]


def cleanup_command(gae: Any) -> str:
    """The command that lists leftover engines and offers to delete them."""
    if hasattr(gae, "list_engines"):
        return "python -m graph_analytics_ai.cli.gae_cleanup"
    return "python scripts/cleanup_gae_engines.py"


def _addressed_engine(gae: Any) -> Any:
    """The engine a connection sends its requests to, if any."""
    return getattr(gae, "current_engine_id", None) or getattr(gae, "engine_id", None)


class EngineLease:
    """The one engine an orchestrator has up, shared by the analyses using it."""

    def __init__(self, log: Callable[..., None]):
        self.engine_id: Optional[str] = None
        self.started: Set[str] = set()  # every engine started here, ever
        self._log = log
        self._changed = threading.Condition()
        self._users = 0
        self._spec: Optional[Tuple[str, str]] = None
        self._keep = False  # leave the engine up once nobody is using it
        self._retired = False  # suspect: nobody else may join it
        self._exclusive = False  # its analysis needs all of it

    def acquire(
        self,
        gae: Any,
        size_id: str,
        type_id: str,
        reuse_idle: bool = False,
        exclusive: bool = False,
    ) -> Tuple[str, bool]:
        """Join the engine that is up, or start one.

        Waits when the engine in use is the wrong size or is being retired: a
        second one would take over the connection from the analyses on the first.

        Args:
            gae: Connection to the platform
            size_id: Engine size
            type_id: Engine type
            reuse_idle: Also take an engine that no analysis is using, of any
                size. Otherwise such an engine is deleted and replaced.
            exclusive: Wait until nobody is using an engine, start a new one, and
                let nobody join it. A used one still holds graphs and results

        Returns:
            The engine's id, and whether it was started by this call
        """
        spec = (size_id, type_id)
        with self._changed:
            while self._users and (
                exclusive
                or self._exclusive
                or self._retired
                or (spec != self._spec and not reuse_idle)
            ):
                self._changed.wait()

            joinable = self.engine_id and not self._retired and not exclusive
            if joinable and (self._users or reuse_idle):
                self._users += 1
                self._exclusive = False
                return self.engine_id, False

            self._discard(gae)
            self.engine_id = self._start(gae, size_id, type_id)
            self._users, self._spec = 1, spec
            self._keep = self._retired = False
            self._exclusive = exclusive
            return self.engine_id, True

    def release(
        self, gae: Any, engine_id: str, keep: bool = False, retire: bool = False
    ) -> None:
        """Stop using the engine, and delete it if nobody else is.

        Args:
            gae: Connection to the platform
            engine_id: The engine that acquire() returned
            keep: Leave the engine up once nobody is using it
            retire: The engine may be broken. Let the others finish, then delete
                it even if it was to be kept

        Raises:
            Whatever the platform raised, if the engine could not be deleted
        """
        with self._changed:
            if engine_id != self.engine_id or not self._users:
                self._log(f"Engine {engine_id} is not this run's; left alone", "WARN")
                return
            self._users -= 1
            self._keep = self._keep or keep
            self._retired = self._retired or retire
            self._changed.notify_all()
            if self._users:
                self._log(f"Engine {engine_id} still in use by {self._users} more")
            elif self._keep and not self._retired:
                self._log(f"Engine {engine_id} left running, and still billing", "WARN")
            else:
                self._delete(gae)

    def close(self, gae: Any) -> None:
        """Delete the engine if there is one. Raises if that fails."""
        with self._changed:
            if self.engine_id:
                self._delete(gae)
                self._users = 0
                self._changed.notify_all()

    def _delete(self, gae: Any) -> None:
        gae.delete_engine(self.engine_id)
        self._log(f"✓ Engine {self.engine_id} deleted (billing stopped)")
        self.engine_id = None

    def _discard(self, gae: Any) -> None:
        """Delete an engine nobody is using; if that fails, say so and move on."""
        if not self.engine_id:
            return
        try:
            self._delete(gae)
        except Exception as exc:  # noqa: BLE001 - must not stop the next engine
            self._log(
                f"CRITICAL: Engine cleanup failed: {exc}. You MUST manually delete "
                f"engine {self.engine_id}: {cleanup_command(gae)}",
                "ERROR",
            )
            self.engine_id = None

    def _start(self, gae: Any, size_id: str, type_id: str) -> str:
        before = _addressed_engine(gae)
        try:
            engine_id = gae.deploy_engine(size_id=size_id, type_id=type_id)["id"]
        except Exception:
            # It may have started and then not become ready. If the connection
            # still names the engine it had before, that one is not ours.
            half_started = _addressed_engine(gae)
            if half_started and half_started != before:
                self.started.add(half_started)
                self.engine_id = half_started
                self._discard(gae)
            raise
        self.started.add(engine_id)
        return engine_id
