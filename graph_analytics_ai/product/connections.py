"""Connection profiles, cluster/database discovery and connection verification.

Covers FR-4/FR-5 (connection profile lifecycle), FR-5a (delete rules),
FR-6 (connection verification) and the platform-login clauses of NFR-24.

Split out of :mod:`graph_analytics_ai.product.service`.
:class:`ConnectionsMixin` is mixed into ``ProductService``, so its methods
keep resolving on the same object and no caller changes.

This mixin is the one the earlier stages were waiting on. ``_open_profile``
and ``_connect_for_connection_profile`` were deliberately left in
``service.py`` by the GraphSet (#52) and Discovery (#55) extractions, because
callers outside those clusters needed them and they belong with the
connection code rather than with either caller. They now live here, which
turns two implicit host dependencies into explicit mixin-to-mixin ones:

- :class:`~graph_analytics_ai.product.discovery.DiscoveryMixin` calls
  ``_open_profile`` from ``discover_graph_profile``,
  ``get_graph_profile_schema_change`` and ``list_connection_profile_graphs``.
- :class:`~graph_analytics_ai.product.graph_sets.GraphSetMixin` calls
  ``_connect_for_connection_profile`` from ``_probe_cross_graph_edges``.

``_export_connection_profile`` is still called by ``export_workspace_bundle``,
which stays in ``service.py`` until the bundle stage.

The cluster has **no** outbound dependency on any method outside itself, so
nothing here reaches back into the host beyond the three attributes below.
"""

import os
from typing import Any, Dict, Optional

from ..config import parse_ssl_verify
from ..platform_auth import platform_endpoint
from .constants import CONNECTION_PROFILES_COLLECTION
from .exceptions import (
    ConflictError,
    DuplicateError,
    LoginRequiredError,
    ValidationError,
)
from .models import (
    ConnectionProfile,
    ConnectionVerificationStatus,
    DeploymentMode,
    create_connection_profile,
    current_timestamp,
)
from .profile_connection import (
    ProfileDatabase,
    acting_user,
    is_platform_login,
    open_as_platform_user,
    open_profile_database,
    platform_login_ref,
    uses_platform_login,
)
from .repository import ProductRepository
from .secrets import SecretResolver
from .views import ConnectionVerificationResult


class ConnectionsMixin:
    """Connection profiles, database discovery, and verification."""

    # Supplied by ProductService.__init__. Annotations only: they bind no
    # class attribute, they record what this mixin needs from its host.
    repository: ProductRepository
    secret_resolver: SecretResolver
    db_connector: Any

    def create_connection_profile(
        self,
        workspace_id: str,
        name: str,
        deployment_mode: DeploymentMode,
        endpoint: str,
        database: str,
        username: str,
        verify_ssl: bool = True,
        secret_refs: Optional[Dict[str, Dict[str, str]]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> ConnectionProfile:
        """Create non-secret ArangoDB connection metadata for a workspace."""

        self.repository.get_workspace(workspace_id)
        if not name.strip():
            raise ValidationError("Connection profile name is required")
        if not endpoint.strip():
            raise ValidationError("Connection endpoint is required")
        if not database.strip():
            raise ValidationError("Database name is required")
        if not username.strip():
            raise ValidationError("Database username is required")

        # Reject a profile that targets a cluster/database/user this workspace
        # already has. Two profiles with the same target are indistinguishable
        # in the Assets panel, so discovering against "the wrong one" is silent.
        # Name is deliberately NOT part of the identity: a differently-labelled
        # profile pointing at the same place is still the same connection.
        existing = self._find_matching_connection_profile(
            workspace_id=workspace_id,
            endpoint=endpoint.strip(),
            database=database.strip(),
            username=username.strip(),
            deployment_mode=deployment_mode,
        )
        if existing is not None:
            # Describe the profile that already exists, not the raw input —
            # echoing the caller's string reproduced its trailing slash and
            # casing ("arango.ai//IAM"), which reads like a different target.
            raise DuplicateError(
                f"This workspace already has a connection profile for "
                f"{existing.username}@{existing.endpoint.rstrip('/')}"
                f"/{existing.database}: '{existing.name}' "
                f"({existing.connection_profile_id}). "
                f"Use it instead of creating a duplicate."
            )

        profile = create_connection_profile(
            workspace_id=workspace_id,
            name=name.strip(),
            deployment_mode=deployment_mode,
            endpoint=endpoint.strip(),
            database=database.strip(),
            username=username.strip(),
            verify_ssl=verify_ssl,
            secret_refs=secret_refs or {},
            metadata=metadata or {},
        )
        self.repository.create_connection_profile(profile)
        return profile

    def _find_matching_connection_profile(
        self,
        workspace_id: str,
        endpoint: str,
        database: str,
        username: str,
        deployment_mode: DeploymentMode,
    ) -> Optional[ConnectionProfile]:
        """Return an existing profile with the same connection target, if any.

        Endpoint comparison is case-insensitive and ignores a trailing slash,
        so ``https://host:8529/`` and ``https://HOST:8529`` are recognised as
        the same cluster. Database and username stay case-sensitive because
        ArangoDB treats them that way.
        """

        def normalized_endpoint(value: str) -> str:
            return value.strip().rstrip("/").lower()

        target_endpoint = normalized_endpoint(endpoint)
        for candidate in self.repository.list_connection_profiles(workspace_id):
            if (
                normalized_endpoint(candidate.endpoint) == target_endpoint
                and candidate.database == database
                and candidate.username == username
                and candidate.deployment_mode is deployment_mode
            ):
                return candidate
        return None

    def delete_connection_profile(
        self,
        connection_profile_id: str,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Delete a connection profile that nothing depends on.

        Refuses while graph profiles still reference it: those carry the
        discovered schema and are what runs and reports are scoped by, so
        removing the connection underneath them would strand records pointing
        at an id that no longer resolves. The caller is told which profiles
        block the delete so they can remove those first.

        Returns a small summary rather than None so the API has a body to
        report, and audits the removal — deletion is the one operation with no
        surviving record of itself.
        """

        profile = self.repository.get_connection_profile(connection_profile_id)

        blocking = [
            graph_profile
            for graph_profile in self.repository.list_graph_profiles(
                profile.workspace_id
            )
            if graph_profile.connection_profile_id == connection_profile_id
        ]
        if blocking:
            names = ", ".join(
                f"'{item.graph_name or item.graph_profile_id}'" for item in blocking
            )
            raise ConflictError(
                f"Connection profile '{profile.name}' still has "
                f"{len(blocking)} graph profile(s) using it: {names}. "
                f"Delete those first."
            )

        # FR-53: the audit event goes in BEFORE the row does, via the shared
        # helper in product/audit.py. See that module for why the inverse
        # failure is the acceptable one.
        self._audited_delete(
            workspace_id=profile.workspace_id,
            actor=actor,
            action="delete_connection_profile",
            target_type="connection_profile",
            target_id=connection_profile_id,
            details={
                "name": profile.name,
                "endpoint": profile.endpoint,
                "database": profile.database,
            },
            delete=lambda _progress: self.repository.delete_document_by_key(
                CONNECTION_PROFILES_COLLECTION, connection_profile_id
            ),
        )
        return {
            "connection_profile_id": connection_profile_id,
            "workspace_id": profile.workspace_id,
            "deleted": True,
        }

    def list_cluster_databases(
        self,
        endpoint: str,
        username: str,
        password_secret_env_var: str,
        verify_ssl: bool = True,
        include_system: bool = False,
    ) -> Dict[str, Any]:
        """List the databases visible to a set of cluster credentials.

        Part 1 of the two-step connect flow (FR-73 UX): rather than
        forcing the user to know a database name up front, connect to the
        cluster's ``_system`` database with the supplied credentials and
        enumerate the databases those credentials can see, so the UI can
        present a picker. The password is referenced by env-var name
        (``password_secret_env_var``) and resolved at runtime — no secret
        value is accepted or stored here.

        Returns ``{"endpoint": ..., "databases": [...]}``. Raises
        ``ValidationError`` (mapped to 400) when the credentials are
        missing/invalid or lack permission to list databases.
        """

        if not endpoint.strip():
            raise ValidationError("Cluster endpoint is required")
        if not username.strip():
            raise ValidationError("Cluster username is required")
        if not password_secret_env_var.strip():
            raise ValidationError("Password secret env var is required")

        password = self.secret_resolver.resolve(
            {"kind": "env", "ref": password_secret_env_var.strip()}
        )

        try:
            db = self.db_connector(
                endpoint=endpoint.strip(),
                username=username.strip(),
                password=password,
                database="_system",
                verify_ssl=verify_ssl,
                verify_system=False,
            )
            names = list(db.databases() or [])
        except Exception as exc:  # pragma: no cover - depends on driver/cluster
            raise ValidationError(
                self._mask_secret(
                    f"Failed to list databases on '{endpoint.strip()}': {exc}",
                    password,
                )
            ) from exc

        if not include_system:
            names = [name for name in names if not name.startswith("_")]
        return {"endpoint": endpoint.strip(), "databases": sorted(names)}

    def get_connection_defaults(self) -> Dict[str, Any]:
        """Non-secret connection defaults derived from the environment.

        Prefills the connection-profile form so an operator doesn't have
        to retype what the deployment already has configured (endpoint,
        user, database, SSL, deployment mode). This intentionally NEVER
        returns the password value — only the env-var *name* the password
        is referenced by (``ARANGO_PASSWORD``). All fields are best-effort:
        unset variables come back as empty strings so the form simply
        falls back to its own placeholders.
        """

        endpoint = (os.getenv("ARANGO_ENDPOINT") or "").strip()
        username = (os.getenv("ARANGO_USER") or "root").strip()
        database = (os.getenv("ARANGO_DATABASE") or "").strip()

        verify_ssl = True
        verify_raw = os.getenv("ARANGO_VERIFY_SSL")
        if verify_raw is not None:
            parsed = parse_ssl_verify(verify_raw)
            # A CA-path string still means "verify"; only an explicit
            # false disables it.
            verify_ssl = parsed if isinstance(parsed, bool) else True

        mode_str = (os.getenv("GAE_DEPLOYMENT_MODE") or "").strip().lower()
        if mode_str in ("amp", "managed", "arangograph"):
            deployment_mode = "amp"
        elif mode_str in ("self_managed", "self-managed", "genai", "gen-ai"):
            deployment_mode = "self_managed"
        else:
            deployment_mode = ""

        defaults = {
            "endpoint": endpoint,
            "username": username,
            "database": database,
            "verify_ssl": verify_ssl,
            "deployment_mode": deployment_mode,
            "password_secret_env_var": "ARANGO_PASSWORD",
            "login": "password",
        }
        if platform_endpoint() is not None:
            # NFR-24: on the platform a profile can use the signed-in user's
            # own login instead of a password; offer that first.
            defaults["login"] = "platform"
            defaults["username"] = acting_user() or ""
            defaults["secret_ref"] = platform_login_ref()
        return defaults

    def _list_platform_user_databases(
        self, defaults: Dict[str, Any], include_system: bool
    ) -> Dict[str, Any]:
        """The databases the signed-in platform user can use (NFR-24), for the
        zero-config connect flow: no endpoint, user or password to type."""

        user = acting_user()
        system_db = open_as_platform_user("_system", user, check_access=False)
        try:
            names = list(system_db.databases_accessible_to_user() or [])
        except Exception as exc:  # pragma: no cover - depends on driver/cluster
            raise ValidationError(
                f"Failed to list the databases {user!r} can use: {exc}"
            ) from exc
        if not include_system:
            names = [name for name in names if not name.startswith("_")]
        return {
            "endpoint": defaults.get("endpoint") or platform_endpoint(),
            "databases": sorted(names),
            "username": user,
            "verify_ssl": True,
            "deployment_mode": defaults.get("deployment_mode") or "",
            "login": "platform",
            "secret_ref": platform_login_ref(),
        }

    def list_default_cluster_databases(
        self,
        include_system: bool = False,
    ) -> Dict[str, Any]:
        """List databases on the cluster this deployment is already wired to.

        Zero-config connect. ``list_cluster_databases`` makes the caller supply
        endpoint, username and password env-var name — but for the common
        deployment those are the server's own, already in its environment, and
        the connect form was asking an operator to retype what
        ``get_connection_defaults`` had just handed it. That is not a security
        boundary: the password is resolved server-side either way, so taking
        the endpoint and username from the same place widens nothing.

        It matters most for bring-your-own-container, where the container runs
        in the same cluster as ArangoDB and ambient access *is* the deployment
        model, and for demos, where it turns a credentials form into "pick a
        database".

        Raises ``ValidationError`` (400) when the environment has no endpoint,
        which is the signal for the UI to fall back to asking explicitly.
        """

        defaults = self.get_connection_defaults()
        endpoint = (defaults.get("endpoint") or "").strip()
        if defaults.get("login") == "platform":
            return self._list_platform_user_databases(defaults, include_system)
        if not endpoint:
            raise ValidationError(
                "This deployment has no ARANGO_ENDPOINT configured; "
                "connect to a cluster explicitly instead"
            )

        result = self.list_cluster_databases(
            endpoint=endpoint,
            username=defaults.get("username") or "root",
            password_secret_env_var=(
                defaults.get("password_secret_env_var") or "ARANGO_PASSWORD"
            ),
            verify_ssl=bool(defaults.get("verify_ssl", True)),
            include_system=include_system,
        )
        # Echo the non-secret context so the UI can show what it connected as
        # without a second round trip.
        result["username"] = defaults.get("username") or "root"
        result["verify_ssl"] = bool(defaults.get("verify_ssl", True))
        result["deployment_mode"] = defaults.get("deployment_mode") or ""
        return result

    def verify_connection_profile(
        self,
        connection_profile_id: str,
        password_secret_key: str = "password",
        verify_system: bool = True,
    ) -> ConnectionVerificationResult:
        """Resolve a profile password and test its ArangoDB connection."""

        profile = self.repository.get_connection_profile(connection_profile_id)
        password_ref = profile.secret_refs.get(password_secret_key)
        if not password_ref:
            raise ValidationError(
                f"Connection profile is missing secret ref: {password_secret_key}"
            )

        platform_login = is_platform_login(password_ref)
        password = (
            None if platform_login else self.secret_resolver.resolve(password_ref)
        )
        verified_at = current_timestamp()

        try:
            if platform_login:
                open_as_platform_user(profile.database, acting_user())
            else:
                self.db_connector(
                    endpoint=profile.endpoint,
                    username=profile.username,
                    password=password,
                    database=profile.database,
                    verify_ssl=profile.verify_ssl,
                    verify_system=verify_system,
                )
        except LoginRequiredError:
            # Not a property of the profile: the request had no login.
            raise
        except Exception as exc:
            profile.last_verified_at = verified_at
            profile.last_verification_status = ConnectionVerificationStatus.FAILED
            self.repository.update_connection_profile(profile)
            return ConnectionVerificationResult(
                connection_profile_id=profile.connection_profile_id,
                workspace_id=profile.workspace_id,
                status=ConnectionVerificationStatus.FAILED.value,
                verified_at=verified_at.isoformat(),
                endpoint=profile.endpoint,
                database=profile.database,
                error_message=self._mask_secret(str(exc), password),
                gae_status=self._check_gae_access(profile),
            )

        profile.last_verified_at = verified_at
        profile.last_verification_status = ConnectionVerificationStatus.SUCCESS
        self.repository.update_connection_profile(profile)
        return ConnectionVerificationResult(
            connection_profile_id=profile.connection_profile_id,
            workspace_id=profile.workspace_id,
            status=ConnectionVerificationStatus.SUCCESS.value,
            verified_at=verified_at.isoformat(),
            endpoint=profile.endpoint,
            database=profile.database,
            gae_status=self._check_gae_access(profile),
        )

    @staticmethod
    def _check_gae_access(profile: ConnectionProfile) -> Dict[str, Any]:
        """Best-effort GAE reachability check (FR-7).

        For a platform-login profile this lists the engines as the signed-in
        user, which is how that user's runs will reach them (NFR-24). For any
        other profile the credentials are the deployment's own (see
        ``config.GAEConfig``), so it reports the deployment's reachability.
        Never raises: a failure degrades to ``{"status": "failed", ...}``
        rather than blocking the DB verification result above.
        """

        try:
            if uses_platform_login(profile):
                from ..gae_connection import get_platform_gae_connection

                get_platform_gae_connection(
                    profile.database, acting_user() or ""
                ).list_services(raise_on_error=True)
                return {"status": "success"}

            from ..gae_connection import get_gae_connection

            connection = get_gae_connection()
            if hasattr(connection, "test_connection"):
                reachable = bool(connection.test_connection())
            else:
                connection.list_engines()
                reachable = True
            return {"status": "success" if reachable else "failed"}
        except Exception as exc:  # noqa: BLE001 — never block DB verification
            return {"status": "failed", "message": str(exc)}

    def _open_profile(
        self,
        profile: ConnectionProfile,
        password_secret_key: str = "password",
        verify_system: bool = True,
    ) -> ProfileDatabase:
        """Open *profile*'s database: with its password, or as the signed-in
        platform user for a platform-login profile (NFR-24)."""

        return open_profile_database(
            profile,
            secret_resolver=self.secret_resolver,
            db_connector=self.db_connector,
            secret_key=password_secret_key,
            verify_system=verify_system,
        )

    def _connect_for_connection_profile(
        self, connection_profile_id: str, password_secret_key: str = "password"
    ):
        """Open a database handle for a connection profile."""

        profile = self.repository.get_connection_profile(connection_profile_id)
        return self._open_profile(profile, password_secret_key, verify_system=False).db

    def _export_connection_profile(
        self,
        profile: ConnectionProfile,
    ) -> Dict[str, Any]:
        doc = profile.to_dict()
        secret_ref_keys = sorted(doc.get("secret_refs", {}).keys())
        doc.pop("secret_refs", None)
        doc["secret_ref_keys"] = secret_ref_keys
        return doc

    def _mask_secret(self, message: str, secret_value: str) -> str:
        if not secret_value:
            return message
        return message.replace(secret_value, "***MASKED***")
