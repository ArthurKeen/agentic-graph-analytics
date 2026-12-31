"""
Graph Analytics Engine (GAE) Connection

Unified interface for both Arango Managed Platform (AMP) and self-managed deployments.
"""

import os
import requests
import time
import logging
import warnings
from typing import Optional, Dict, List, Any, Union
from pathlib import Path
from datetime import datetime, timedelta, timezone
from abc import ABC, abstractmethod

from .auth.oasis_token_helper import (
    KEY_ID_ENV,
    KEY_SECRET_ENV,
    TOKEN_ENV,
    TokenError,
    TokenHelper,
    token_expiry,
)
from .config import get_gae_config, get_arango_config, DeploymentMode
from .constants import (
    DEFAULT_POLL_INTERVAL,
    DEFAULT_JOB_TIMEOUT,
    DEFAULT_MAX_SUPERSTEPS,
    DEFAULT_DAMPING_FACTOR,
    DEFAULT_START_LABEL_ATTRIBUTE,
    DEFAULT_BETWEENNESS_START_NODES,
    DEFAULT_BETWEENNESS_PARALLELISM,
    DEFAULT_PARALLELISM,
    DEFAULT_BATCH_SIZE,
    DEFAULT_TIMEOUT,
    DEFAULT_ENGINE_API_TIMEOUT,
    DEFAULT_RETRY_DELAY,
    COMPLETED_STATES,
    FAILED_STATES,
    ICON_SUCCESS,
    ICON_ERROR,
    API_VERSION_PREFIX,
    TOKEN_LIFETIME_HOURS,
    TOKEN_REFRESH_THRESHOLD_HOURS,
)
from .platform_auth import (
    SidecarError,
    SidecarTokenSource,
    open_user_database,
    platform_endpoint,
    platform_tls_verify,
    user_token_source,
)

logger = logging.getLogger(__name__)

# Optional: suppress urllib3 SSL warnings when verify_ssl=False
try:  # pragma: no cover
    import urllib3
    from urllib3.exceptions import InsecureRequestWarning
except Exception:  # pragma: no cover
    urllib3 = None
    InsecureRequestWarning = None


class GAEConnectionBase(ABC):
    """Base class for GAE connections."""

    @abstractmethod
    def deploy_engine(
        self, size_id: str = "e8", type_id: str = "gral"
    ) -> Dict[str, Any]:
        """Deploy a new GAE engine."""
        pass

    @abstractmethod
    def delete_engine(self, engine_id: Optional[str] = None) -> Dict[str, Any]:
        """Delete an engine."""
        pass

    @abstractmethod
    def load_graph(
        self,
        database: str,
        vertex_collections: Optional[List[str]] = None,
        edge_collections: Optional[List[str]] = None,
        graph_name: Optional[str] = None,
        vertex_attributes: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Load graph data into the engine.

        Args:
            database: Database name
            vertex_collections: List of vertex collection names (required if graph_name not provided)
            edge_collections: List of edge collection names (required if graph_name not provided)
            graph_name: Named graph to load (alternative to specifying collections)
            vertex_attributes: Optional list of vertex attributes to load

        Returns:
            Dictionary with job_id, graph_id, and id fields
        """
        pass

    def supports_aql_load(self) -> bool:
        """Whether this engine exposes the ``v1/loaddataaql`` endpoint.

        PRD v0.7 / FR-74. Concrete connections override this; the base
        default is ``False`` so callers transparently fall back to
        whole-collection :meth:`load_graph` on engines (or test doubles)
        that don't implement AQL-based loading.
        """
        return False

    def load_graph_aql(
        self,
        database: str,
        phases: List[Dict[str, Any]],
        vertex_attributes: Optional[List[Dict[str, Any]]] = None,
        edge_attributes: Optional[List[Dict[str, Any]]] = None,
        parallelism: Optional[int] = None,
        batch_size: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Load a filtered/projected graph into the engine via AQL.

        PRD v0.7 / FR-74. Wraps the GAE ``POST v1/loaddataaql`` endpoint,
        which loads a graph from custom AQL queries (filter / project /
        traverse at load time) instead of whole collections. ``phases``
        is a list of query groups executed sequentially; each query
        returns ``{"vertices": [...]}`` and/or ``{"edges": [...]}``.

        The base implementation raises ``NotImplementedError``; concrete
        connections override it.
        """
        raise NotImplementedError(
            "This GAE connection does not implement load_graph_aql()"
        )

    @abstractmethod
    def run_pagerank(
        self,
        graph_id: str,
        damping_factor: float = DEFAULT_DAMPING_FACTOR,
        maximum_supersteps: int = DEFAULT_MAX_SUPERSTEPS,
    ) -> Dict[str, Any]:
        """Run PageRank algorithm."""
        pass

    @abstractmethod
    def run_wcc(self, graph_id: str) -> Dict[str, Any]:
        """Run Weakly Connected Components."""
        pass

    @abstractmethod
    def run_scc(self, graph_id: str) -> Dict[str, Any]:
        """Run Strongly Connected Components."""
        pass

    @abstractmethod
    def run_label_propagation(
        self,
        graph_id: str,
        start_label_attribute: str = DEFAULT_START_LABEL_ATTRIBUTE,
        synchronous: bool = False,
        random_tiebreak: bool = False,
        maximum_supersteps: int = DEFAULT_MAX_SUPERSTEPS,
    ) -> Dict[str, Any]:
        """Run Label Propagation."""
        pass

    @abstractmethod
    def run_betweenness(
        self,
        graph_id: str,
        k: int = DEFAULT_BETWEENNESS_START_NODES,
        undirected: bool = False,
        normalized: bool = True,
        parallelism: int = DEFAULT_BETWEENNESS_PARALLELISM,
    ) -> Dict[str, Any]:
        """Run Betweenness Centrality.

        Args:
            graph_id: Graph to run on
            k: Number of random start nodes; 0 uses every node (exact)
            undirected: Follow edges in both directions
            normalized: Scale scores to 0..1
            parallelism: Worker threads; each needs memory for the whole graph
        """
        pass

    @abstractmethod
    def store_results(
        self,
        target_collection: str,
        job_ids: List[str],
        attribute_names: List[str],
        database: Optional[str] = None,
        parallelism: int = DEFAULT_PARALLELISM,
        batch_size: int = DEFAULT_BATCH_SIZE,
    ) -> Dict[str, Any]:
        """Store job results back to ArangoDB."""
        pass

    @abstractmethod
    def get_job(self, job_id: str) -> Dict[str, Any]:
        """Get job status."""
        pass

    @abstractmethod
    def get_graph(self, graph_id: str) -> Dict[str, Any]:
        """Get graph details."""
        pass


class GAEManager(GAEConnectionBase):
    """
    Manager for Graph Analytics Engine operations on Arango Managed Platform (AMP).

    Gets its access token through :class:`~graph_analytics_ai.auth.TokenHelper`:
    ``ARANGO_GRAPH_TOKEN``, then the helper's on-disk cache, then ``oasisctl``.
    Every token it mints is written back to that cache, so other processes
    and the ``oasis_token_helper`` CLI share it.

    The API key pair is optional when a token is supplied. That token is then
    used until it expires, as there is no way to renew it.
    """

    # Token lifetime in hours (ArangoGraph tokens expire after 24 hours)
    # Imported from constants module
    TOKEN_LIFETIME_HOURS = TOKEN_LIFETIME_HOURS
    # Refresh token proactively when it's this close to expiry
    TOKEN_REFRESH_THRESHOLD_HOURS = TOKEN_REFRESH_THRESHOLD_HOURS

    def __init__(self, auto_refresh: bool = True):
        """
        Initialize GAE Manager with credentials from environment.

        Args:
            auto_refresh: Enable automatic token refresh (default: True)
        """
        # Get configuration from environment
        config = get_gae_config()

        if config["deployment_mode"] != DeploymentMode.AMP.value:
            raise ValueError(
                f"GAEManager requires AMP deployment mode, "
                f"but got: {config['deployment_mode']}"
            )

        self.api_key_id = config["api_key_id"]
        self.api_key_secret = config["api_key_secret"]
        self.deployment_url = config["deployment_url"]
        self.gae_port = config["gae_port"]

        # Management API base URL
        self.base_url = f"{self.deployment_url}:{self.gae_port}/graph-analytics/api/graphanalytics/v1"

        # Token management
        self.auto_refresh = auto_refresh
        self.access_token = None
        self.token_created_at = None
        # When the token expires (UTC), if known: from its exp claim or the
        # cache. None means unknown, and age is measured from token_created_at.
        self.token_expires_at: Optional[datetime] = None
        self._token_helper = TokenHelper(
            key_id=self.api_key_id, key_secret=self.api_key_secret
        )

        self._warned_cannot_renew = False

        # Get or generate access token
        self._initialize_token(config)

        # Current engine info
        self.current_engine_id = None
        self.current_engine_url = None

    def _initialize_token(self, config: Dict[str, str]) -> None:
        """Take the token from the environment, else the cache, else mint one."""
        token = config.get("access_token", "")
        if token:
            print("Using existing access token from environment")
            # The real expiry, when the token carries one. Without it the age
            # is unknown and is measured from now, as before.
            self._set_token(token, token_expiry(token))
        else:
            # _refresh_token takes the cached token when there is one.
            print("No token found in environment, checking the token cache...")
            self._refresh_token()

    def _set_token(self, token: str, expires_at: Optional[datetime]) -> None:
        self.access_token = token
        self.token_created_at = datetime.now()
        self.token_expires_at = expires_at

    def _refresh_token(self) -> None:
        """Replace the access token: from the cache if it holds a different one, else mint."""
        print("Refreshing access token...")

        # A token cached by an earlier run, another process or the CLI helper.
        if self._adopt_cached_token():
            return

        if not self._can_mint():
            raise TokenError(
                "The access token has expired or was refused, and there is no API "
                f"key to renew it with. Set a new {TOKEN_ENV}, or set {KEY_ID_ENV} "
                f"and {KEY_SECRET_ENV} so that it can be renewed."
            )

        # Validate API key format (basic validation to prevent command injection)
        if not isinstance(self.api_key_id, str):
            raise ValueError("Invalid API key ID format")
        if not isinstance(self.api_key_secret, str):
            raise ValueError("Invalid API key secret format")

        # Sanitize: ensure no shell metacharacters
        if any(
            char in self.api_key_id
            for char in [";", "&", "|", "`", "$", "(", ")", "<", ">"]
        ):
            raise ValueError("API key ID contains invalid characters")
        if any(
            char in self.api_key_secret
            for char in [";", "&", "|", "`", "$", "(", ")", "<", ">"]
        ):
            raise ValueError("API key secret contains invalid characters")

        try:
            # TokenError is a RuntimeError, as this method raised before.
            token = self._token_helper.mint_token()
        except RuntimeError as e:
            print(f"Error: {e}")
            raise

        self._set_token(token, self._token_helper.cache_token(token))
        print(
            f"✓ Token refreshed successfully at {self.token_created_at.strftime('%Y-%m-%d %H:%M:%S')}"
        )

    def _can_mint(self) -> bool:
        return bool(self.api_key_id and self.api_key_secret)

    def _adopt_cached_token(self) -> bool:
        """Switch to the cached token, if there is one and it is not ours.

        The one we hold may be the one that just failed, so never re-adopt it.
        """
        cached = self._token_helper.read_cache()
        if not cached or cached["token"] == self.access_token:
            return False
        self._set_token(cached["token"], cached["expires_at"])
        print("✓ Using the access token from the cache")
        return True

    def _keep_unrenewable_token(self) -> bool:
        """Whether to go on using a token that is due for renewal.

        Without an API key it cannot be renewed, but it is still good until its
        expiry; if that is unknown, the server decides.
        """
        if self._can_mint():
            return False
        if self.token_expires_at and datetime.now(timezone.utc) >= (
            self.token_expires_at
        ):
            return False
        if not self._warned_cannot_renew:
            self._warned_cannot_renew = True
            when = (
                f"expires at {self.token_expires_at:%Y-%m-%d %H:%M} UTC"
                if self.token_expires_at
                else "may have expired"
            )
            print(f"Warning: the access token {when}; no API key to renew it with")
        return True

    def _is_token_expired(self) -> bool:
        """Check if the token is expired or close to expiry."""
        if self.token_expires_at is not None:
            refresh_at = self.token_expires_at - timedelta(
                hours=self.TOKEN_REFRESH_THRESHOLD_HOURS
            )
            return datetime.now(timezone.utc) >= refresh_at

        if not self.token_created_at:
            return True

        age = datetime.now() - self.token_created_at
        threshold = timedelta(
            hours=self.TOKEN_LIFETIME_HOURS - self.TOKEN_REFRESH_THRESHOLD_HOURS
        )

        return age >= threshold

    def _ensure_token_valid(self) -> None:
        """Ensure the access token is valid, refreshing if necessary."""
        if not self.auto_refresh:
            return

        if self._is_token_expired():
            if not self._can_mint() and self._adopt_cached_token():
                return
            if self._keep_unrenewable_token():
                return
            age_hours = (
                (datetime.now() - self.token_created_at).total_seconds() / 3600
                if self.token_created_at
                else 0
            )
            print(f"Token is {age_hours:.1f} hours old, refreshing...")
            self._refresh_token()

    def _api_request_with_retry(
        self,
        method: str,
        url: str,
        headers: Dict[str, str],
        json_data: Optional[Dict] = None,
        max_retries: int = 1,
    ) -> requests.Response:
        """Make an API request with automatic retry on 401 errors."""
        for attempt in range(max_retries + 1):
            try:
                if method == "GET":
                    response = requests.get(url, headers=headers)
                elif method == "POST":
                    response = requests.post(url, headers=headers, json=json_data)
                elif method == "DELETE":
                    response = requests.delete(url, headers=headers)
                else:
                    raise ValueError(f"Unsupported HTTP method: {method}")

                response.raise_for_status()
                return response

            except requests.HTTPError as e:
                # Check if it's a 401 error and we can retry
                if (
                    e.response.status_code == 401
                    and attempt < max_retries
                    and self.auto_refresh
                ):
                    print("Token expired (401 error), refreshing and retrying...")
                    self._refresh_token()
                    # Update headers with new token
                    headers["Authorization"] = f"bearer {self.access_token}"
                    continue
                else:
                    raise

        raise RuntimeError("Request failed after all retry attempts")

    def _management_headers(self) -> Dict[str, str]:
        """Get headers for Management API requests."""
        return {
            "Authorization": f"bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    def _engine_headers(self) -> Dict[str, str]:
        """Get headers for Engine API requests."""
        return {
            "Authorization": f"bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    def get_api_version(self) -> Dict[str, Any]:
        """Get the Management API version."""
        self._ensure_token_valid()
        url = f"{self.base_url}/api-version"
        response = self._api_request_with_retry("GET", url, self._management_headers())
        return response.json()

    def list_engine_sizes(self) -> List[Dict[str, Any]]:
        """List available engine sizes."""
        self._ensure_token_valid()
        url = f"{self.base_url}/enginesizes"
        response = self._api_request_with_retry("GET", url, self._management_headers())
        return response.json().get("items", [])

    def list_engines(self) -> List[Dict[str, Any]]:
        """List all deployed engines."""
        self._ensure_token_valid()
        url = f"{self.base_url}/engines"
        response = self._api_request_with_retry("GET", url, self._management_headers())
        return response.json().get("items", [])

    def deploy_engine(
        self, size_id: str = "e8", type_id: str = "gral"
    ) -> Dict[str, Any]:
        """Deploy a new Graph Analytics Engine."""
        self._ensure_token_valid()
        url = f"{self.base_url}/engines"
        payload = {"type_id": type_id, "size_id": size_id}

        print(f"Deploying {type_id} engine with size {size_id}...")
        response = self._api_request_with_retry(
            "POST", url, self._management_headers(), json_data=payload
        )

        engine_info = response.json()
        self.current_engine_id = engine_info.get("id")

        # Wait for engine to be ready
        print("Waiting for engine to start...")
        engine_details = self._wait_for_engine_ready(self.current_engine_id)

        self.current_engine_url = engine_details["status"]["endpoint"]
        print(f"✓ Engine deployed successfully: {self.current_engine_id}")
        print(f"  Engine URL: {self.current_engine_url}")

        # Additional wait for API endpoints to be ready
        self._wait_for_engine_api_ready()

        return engine_details

    def delete_engine(self, engine_id: Optional[str] = None) -> Dict[str, Any]:
        """Delete an engine."""
        if engine_id is None:
            engine_id = self.current_engine_id

        if engine_id is None:
            raise ValueError("No engine ID specified and no current engine set")

        self._ensure_token_valid()
        url = f"{self.base_url}/engines/{engine_id}"
        print(f"Deleting engine {engine_id}...")
        response = self._api_request_with_retry(
            "DELETE", url, self._management_headers()
        )

        if engine_id == self.current_engine_id:
            self.current_engine_id = None
            self.current_engine_url = None

        print("✓ Engine deleted successfully")
        return response.json() if response.text else {}

    def _wait_for_engine_ready(
        self, engine_id: str, timeout: int = 60
    ) -> Dict[str, Any]:
        """Wait for engine to be in ready state."""
        start_time = time.time()
        while time.time() - start_time < timeout:
            engine = self.get_engine(engine_id)
            status = engine.get("status", {})

            if status.get("is_started") and status.get("succeeded"):
                return engine

            time.sleep(2)

        raise TimeoutError(f"Engine {engine_id} did not start within {timeout} seconds")

    def get_engine(self, engine_id: str) -> Dict[str, Any]:
        """Get details about a specific engine."""
        self._ensure_token_valid()
        url = f"{self.base_url}/engines/{engine_id}"
        response = self._api_request_with_retry("GET", url, self._management_headers())
        return response.json()

    def _wait_for_engine_api_ready(
        self,
        timeout: int = DEFAULT_ENGINE_API_TIMEOUT,
        retry_delay: int = DEFAULT_RETRY_DELAY,
    ) -> None:
        """Wait for engine API endpoints to be ready."""
        print("Waiting for engine API to be ready...")
        start_time = time.time()
        last_error = None

        while time.time() - start_time < timeout:
            try:
                self.get_engine_version()
                print("✓ Engine API is ready")
                return
            except Exception as e:
                last_error = e
                time.sleep(retry_delay)

        raise TimeoutError(
            f"Engine API did not become ready within {timeout} seconds. "
            f"Last error: {last_error}"
        )

    def _engine_api_call(
        self, endpoint: str, method: str = "GET", data: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """Make a call to the Engine API."""
        if not self.current_engine_url:
            raise ValueError(
                "No engine URL set. Deploy an engine first or set current_engine_url"
            )

        self._ensure_token_valid()
        url = f"{self.current_engine_url}/{endpoint}"
        response = self._api_request_with_retry(
            method, url, self._engine_headers(), json_data=data
        )
        return response.json() if response.text else {}

    def get_engine_version(self) -> Dict[str, Any]:
        """Get the Engine API version."""
        return self._engine_api_call("v1/version")

    def load_graph(
        self,
        database: str,
        vertex_collections: Optional[List[str]] = None,
        edge_collections: Optional[List[str]] = None,
        graph_name: Optional[str] = None,
        vertex_attributes: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Load graph data from ArangoDB into the GAE.

        Note: AMP may not support named graphs. If graph_name is provided and not supported,
        an error will be raised.

        Args:
            database: Database name
            vertex_collections: List of vertex collection names (required if graph_name not provided)
            edge_collections: List of edge collection names (required if graph_name not provided)
            graph_name: Named graph to load (may not be supported by AMP)
            vertex_attributes: Optional list of vertex attributes to load
        """
        if not graph_name and not (vertex_collections and edge_collections):
            raise ValueError(
                "Must specify either graph_name or both vertex_collections and edge_collections"
            )

        payload = {"database": database}

        if graph_name:
            payload["graph_name"] = graph_name
            print(f"Loading named graph '{graph_name}' from database '{database}'...")
        else:
            payload["vertex_collections"] = vertex_collections
            payload["edge_collections"] = edge_collections
            print(
                f"Loading graph from database '{database}': "
                f"{len(vertex_collections)} vertex collections, "
                f"{len(edge_collections)} edge collections"
            )

        if vertex_attributes:
            payload["vertex_attributes"] = vertex_attributes

        result = self._engine_api_call("v1/loaddata", method="POST", data=payload)
        print(f"✓ Graph loaded: {result.get('graph_id')}")
        return result

    def supports_aql_load(self) -> bool:
        """AMP engines support ``v1/loaddataaql`` (PRD v0.7 / FR-74).

        Honors the ``GAE_DISABLE_LOADDATAAQL`` escape hatch so operators
        can force the whole-collection path if needed.
        """
        return os.getenv("GAE_DISABLE_LOADDATAAQL", "").lower() not in (
            "1",
            "true",
            "yes",
        )

    def load_graph_aql(
        self,
        database: str,
        phases: List[Dict[str, Any]],
        vertex_attributes: Optional[List[Dict[str, Any]]] = None,
        edge_attributes: Optional[List[Dict[str, Any]]] = None,
        parallelism: Optional[int] = None,
        batch_size: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Load a filtered graph via ``v1/loaddataaql`` (PRD v0.7 / FR-74)."""
        if not phases:
            raise ValueError("load_graph_aql requires at least one phase")

        # The GAE loaddataaql endpoint requires vertex_attributes and
        # edge_attributes to be present in the body (even when empty) —
        # omitting them yields a 400 "missing field `edge_attributes`".
        payload: Dict[str, Any] = {
            "database": database,
            "phases": phases,
            "vertex_attributes": vertex_attributes or [],
            "edge_attributes": edge_attributes or [],
        }
        if parallelism is not None:
            payload["parallelism"] = parallelism
        if batch_size is not None:
            payload["batch_size"] = batch_size

        print(
            f"Loading graph via AQL from database '{database}': "
            f"{len(phases)} phase(s)"
        )
        result = self._engine_api_call("v1/loaddataaql", method="POST", data=payload)
        print(f"✓ Graph loaded (AQL): {result.get('graph_id')}")
        return result

    def run_pagerank(
        self,
        graph_id: str,
        damping_factor: float = DEFAULT_DAMPING_FACTOR,
        maximum_supersteps: int = DEFAULT_MAX_SUPERSTEPS,
    ) -> Dict[str, Any]:
        """Run PageRank algorithm on a graph."""
        payload = {
            "graph_id": graph_id,
            "damping_factor": damping_factor,
            "maximum_supersteps": maximum_supersteps,
        }

        print(f"Running PageRank on graph {graph_id}...")
        result = self._engine_api_call("v1/pagerank", method="POST", data=payload)
        print(f"✓ PageRank job started: {result.get('job_id')}")
        return result

    def run_wcc(self, graph_id: str) -> Dict[str, Any]:
        """Run Weakly Connected Components on a graph."""
        payload = {"graph_id": graph_id}

        print(f"Running WCC on graph {graph_id}...")
        result = self._engine_api_call("v1/wcc", method="POST", data=payload)
        print(f"✓ WCC job started: {result.get('job_id')}")
        return result

    def run_scc(self, graph_id: str) -> Dict[str, Any]:
        """Run Strongly Connected Components on a graph."""
        payload = {"graph_id": graph_id}

        print(f"Running SCC on graph {graph_id}...")
        result = self._engine_api_call("v1/scc", method="POST", data=payload)
        print(f"✓ SCC job started: {result.get('job_id')}")
        return result

    def run_label_propagation(
        self,
        graph_id: str,
        start_label_attribute: str = DEFAULT_START_LABEL_ATTRIBUTE,
        synchronous: bool = False,
        random_tiebreak: bool = False,
        maximum_supersteps: int = DEFAULT_MAX_SUPERSTEPS,
    ) -> Dict[str, Any]:
        """Run Label Propagation (community detection) on a graph."""
        payload = {
            "graph_id": graph_id,
            "start_label_attribute": start_label_attribute,
            "synchronous": synchronous,
            "random_tiebreak": random_tiebreak,
            "maximum_supersteps": maximum_supersteps,
        }

        print(f"Running Label Propagation on graph {graph_id}...")
        result = self._engine_api_call(
            "v1/labelpropagation", method="POST", data=payload
        )
        print(f"✓ Label Propagation job started: {result.get('job_id')}")
        return result

    def run_betweenness(
        self,
        graph_id: str,
        k: int = DEFAULT_BETWEENNESS_START_NODES,
        undirected: bool = False,
        normalized: bool = True,
        parallelism: int = DEFAULT_BETWEENNESS_PARALLELISM,
    ) -> Dict[str, Any]:
        """Run Betweenness Centrality on a graph.

        Args:
            graph_id: Graph to run on
            k: Number of random start nodes; 0 uses every node (exact)
            undirected: Follow edges in both directions
            normalized: Scale scores to 0..1
            parallelism: Worker threads; each needs memory for the whole graph
        """
        payload = {
            "graph_id": graph_id,
            "k": k,
            "undirected": undirected,
            "normalized": normalized,
            "parallelism": parallelism,
        }

        print(f"Running Betweenness Centrality on graph {graph_id}...")
        result = self._engine_api_call(
            "v1/betweennesscentrality", method="POST", data=payload
        )
        print(f"✓ Betweenness Centrality job started: {result.get('job_id')}")
        return result

    def store_results(
        self,
        target_collection: str,
        job_ids: List[str],
        attribute_names: List[str],
        database: Optional[str] = None,
        parallelism: int = DEFAULT_PARALLELISM,
        batch_size: int = DEFAULT_BATCH_SIZE,
    ) -> Dict[str, Any]:
        """
        Store job results back to ArangoDB.

        Args:
            target_collection: Collection to store results in
            job_ids: List of job IDs to store
            attribute_names: List of attribute names for each job
            database: Database name (required for AMP)
            parallelism: Degree of parallelism
            batch_size: Batch size for writing
        """
        if not database:
            raise ValueError("database parameter is required for AMP deployments")

        payload = {
            "database": database,
            "target_collection": target_collection,
            "job_ids": job_ids,
            "attribute_names": attribute_names,
            "parallelism": parallelism,
            "batch_size": batch_size,
        }

        print(
            f"Storing {len(job_ids)} job results to {database}.{target_collection}..."
        )
        result = self._engine_api_call("v1/storeresults", method="POST", data=payload)
        print("✓ Results stored successfully")
        return result

    def get_job(self, job_id: str) -> Dict[str, Any]:
        """Get details about a specific job."""
        return self._engine_api_call(f"v1/jobs/{job_id}")

    def get_graph(self, graph_id: str) -> Dict[str, Any]:
        """Get details about a specific graph."""
        return self._engine_api_call(f"v1/graphs/{graph_id}")


class GenAIGAEConnection(GAEConnectionBase):
    """
    Manager for ArangoDB Graph Analytics Engine via GenAI Platform (self-managed).

    Uses JWT tokens from ArangoDB for authentication.
    """

    def __init__(
        self,
        db_endpoint: Optional[str] = None,
        db_name: Optional[str] = None,
        db_user: Optional[str] = None,
        db_password: Optional[str] = None,
        timeout: int = DEFAULT_TIMEOUT,
        verify_ssl: Union[bool, str] = False,
        auto_reuse_services: bool = True,
        token_source: Optional[SidecarTokenSource] = None,
    ):
        """
        Initialize GenAI GAE Connection.

        Args:
            db_endpoint: ArangoDB endpoint (e.g., https://host:8529)
            db_name: Database name
            db_user: Database username
            db_password: Database password
            timeout: Request timeout in seconds
            verify_ssl: Verify SSL certificates (False for self-signed), or the
                path of a CA bundle to verify against
            auto_reuse_services: Automatically reuse existing services (default: True)
            token_source: Log in with this user's tokens instead of a password.
                ``db_endpoint``, ``db_name`` and ``verify_ssl`` are then used as
                given, and no login is read from the environment.
        """
        self.token_source = token_source
        self.db_password: Optional[str]
        if token_source is not None:
            if not db_endpoint or not db_name:
                raise ValueError("A token login needs db_endpoint and db_name")
            self.db_endpoint = db_endpoint.rstrip("/")
            self.db_name = db_name
            self.db_user = token_source.user
            self.db_password = None
        else:
            # Get config from environment or parameters
            arango_config = get_arango_config()

            self.db_endpoint = (db_endpoint or arango_config["endpoint"]).rstrip("/")
            self.db_name = db_name or arango_config["database"]
            self.db_user = db_user or arango_config["user"]
            self.db_password = db_password or arango_config["password"]

        self.timeout = timeout
        if verify_ssl is False and token_source is None:
            verify_ssl_str = os.getenv("ARANGO_VERIFY_SSL", "false").lower()
            verify_ssl = verify_ssl_str in ("true", "1", "yes")
        self.verify_ssl = verify_ssl
        self.auto_reuse_services = auto_reuse_services

        # Security warning if SSL verification is disabled
        if not self.verify_ssl:
            logger.warning(
                "SSL verification is disabled. This may allow man-in-the-middle attacks. "
                "Only disable SSL verification in trusted environments."
            )
            suppress = os.getenv(
                "ARANGO_SUPPRESS_INSECURE_WARNINGS", "true"
            ).lower() in (
                "true",
                "1",
                "yes",
            )
            if suppress and InsecureRequestWarning is not None:
                # Avoid spamming console output with urllib3 warnings when the user
                # intentionally disables verification for a trusted environment.
                try:
                    if urllib3 is not None:
                        urllib3.disable_warnings(InsecureRequestWarning)
                except Exception:
                    pass
                try:
                    warnings.filterwarnings("ignore", category=InsecureRequestWarning)
                except Exception:
                    pass

        # Will be populated after authentication
        self.jwt_token: Optional[str] = None
        self.engine_id: Optional[str] = None

        # Validate required credentials
        if token_source is None and (not self.db_endpoint or not self.db_password):
            raise ValueError(
                "Database credentials are required. Set ARANGO_ENDPOINT and ARANGO_PASSWORD"
            )

        # Validate endpoint format - warn if missing port (a common customer issue)
        if self.db_endpoint and self.db_endpoint.startswith("http"):
            # Extract hostname part (after protocol)
            host_part = self.db_endpoint.split("://", 1)[-1].split("/", 1)[0]
            # Check if port is missing (no colon in hostname part)
            if ":" not in host_part:
                logger.warning(
                    f"ARANGO_ENDPOINT appears to be missing the port number.\n"
                    f"  Current: {self.db_endpoint}\n"
                    f"  Expected: {self.db_endpoint}:8529\n"
                    f"  If you get 401 errors, add :8529 to your endpoint URL."
                )

    def _get_jwt_token(self) -> str:
        """Get JWT session token from ArangoDB, or from the token source."""
        if self.token_source is not None:
            self.jwt_token = self.token_source.token()
            return self.jwt_token

        print("Getting JWT token from ArangoDB...")

        auth_url = f"{self.db_endpoint}/_open/auth"
        payload = {"username": self.db_user, "password": self.db_password}

        try:
            response = requests.post(
                auth_url, json=payload, timeout=self.timeout, verify=self.verify_ssl
            )
            response.raise_for_status()

            data = response.json()
            token = data.get("jwt")

            if not token:
                raise ValueError("No JWT token in response")

            self.jwt_token = token
            print("JWT token obtained")
            return token

        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 401:
                print("Authentication failed (401 Unauthorized)")
                print(f"   URL: {auth_url}")
                print("   This usually means:")
                print("   1. Wrong username or password")
                print("   2. Endpoint URL is incorrect (missing port :8529?)")
                print("   3. Network/VPN access issue")
                print("   4. Password may have extra spaces (check .env file)")

                # Check for missing port
                if ":8529" not in self.db_endpoint:
                    print(
                        f"\n   WARNING: Your endpoint '{self.db_endpoint}' is missing port :8529"
                    )
                    print(f"   It should be: {self.db_endpoint}:8529")
                    print("   This is the #1 cause of 401 errors!")

                # Check for password formatting issues
                if self.db_password:
                    if self.db_password.startswith(" ") or self.db_password.endswith(
                        " "
                    ):
                        print(
                            "\n   WARNING: Password appears to have leading/trailing spaces"
                        )
                        print("   Remove spaces from ARANGO_PASSWORD in .env file")

                print("\n   Troubleshooting steps:")
                print("   1. Verify endpoint includes :8529 port")
                print("   2. Check credentials match exactly (no extra spaces)")
                print("   3. Verify credentials work in ArangoDB web UI")
                print("   4. Check network/VPN connectivity")
            raise
        except Exception as e:
            print(f"Failed to get JWT token: {e}")
            # Check for missing port in any error
            if ":8529" not in self.db_endpoint:
                print("\n   TIP: Check if your endpoint includes port :8529")
                print(f"   Current: {self.db_endpoint}")
                print(f"   Should be: {self.db_endpoint}:8529")
            raise

    def _get_headers(self) -> Dict[str, str]:
        """Get HTTP headers with JWT authentication."""
        # A token source renews before expiry, so it is asked for every request.
        if not self.jwt_token or self.token_source is not None:
            self._get_jwt_token()

        return {
            "Authorization": f"bearer {self.jwt_token}",
            "Content-Type": "application/json",
        }

    def _refresh_jwt_token(self) -> None:
        """Force-refresh the JWT token (e.g., when a 401 indicates expiry)."""
        self.jwt_token = None
        if self.token_source is not None:
            self.token_source.refresh()
        self._get_jwt_token()

    def start_engine(self) -> str:
        """Start a new GAE service via GenAI platform."""
        print("Starting GAE service...")

        url = f"{self.db_endpoint}/gen-ai/v1/graphanalytics"
        headers = self._get_headers()

        try:
            response = requests.post(
                url,
                json={},
                headers=headers,
                timeout=self.timeout,
                verify=self.verify_ssl,
            )
            if response.status_code == 401:
                # Common in long runs: JWT expires; refresh + retry once.
                self._refresh_jwt_token()
                headers = self._get_headers()
                response = requests.post(
                    url,
                    json={},
                    headers=headers,
                    timeout=self.timeout,
                    verify=self.verify_ssl,
                )
            response.raise_for_status()

            data = response.json()
            service_info = data.get("serviceInfo", {})
            service_id = service_info.get("serviceId")

            if not service_id or service_id == "null":
                raise RuntimeError("Failed to start engine")

            self.engine_id = service_id
            print("Engine started successfully")
            print(f"   Service ID: {service_id}")

            return service_id

        except Exception as e:
            print(f"Failed to start engine: {e}")
            raise

    def deploy_engine(
        self, size_id: str = "e8", type_id: str = "gral"
    ) -> Dict[str, Any]:
        """
        Deploy a new engine (AMP interface). Never adopts one that is up: its
        owner may delete it mid-run, and the caller would then delete theirs.

        Waits until the service is reachable; otherwise immediate Engine API
        calls can intermittently fail with 404s during rollout.
        """
        service_id = self.ensure_service(
            size_id=size_id, reuse_existing=False, wait_for_ready=True
        )
        return {"id": service_id, "status": {"is_started": True, "succeeded": True}}

    def stop_engine(self, service_id: Optional[str] = None) -> bool:
        """Stop a GAE service."""
        service_id = service_id or self.engine_id
        if not service_id:
            print("No service ID provided")
            return False

        print(f"Stopping GAE service {service_id}...")

        url = f"{self.db_endpoint}/gen-ai/v1/service/{service_id}"
        headers = self._get_headers()

        try:
            response = requests.delete(
                url, headers=headers, timeout=self.timeout, verify=self.verify_ssl
            )
            if response.status_code == 401:
                self._refresh_jwt_token()
                headers = self._get_headers()
                response = requests.delete(
                    url, headers=headers, timeout=self.timeout, verify=self.verify_ssl
                )
            try:
                response.raise_for_status()
            except requests.exceptions.HTTPError:
                # Some deployments return a 500 with a NOT_FOUND payload when the
                # Helm release is already gone. Treat that as successfully stopped.
                body = (response.text or "").lower()
                if response.status_code == 500 and (
                    "not found" in body or "release" in body
                ):
                    print("Engine already stopped (not found)")
                else:
                    raise

            print("Engine stopped successfully")
            if service_id == self.engine_id:
                self.engine_id = None
            return True

        except Exception as e:
            print(f"Failed to stop engine: {e}")
            return False

    def ensure_service(
        self,
        size_id: str = "e8",
        reuse_existing: bool = True,
        wait_for_ready: bool = True,
        max_retries: int = 60,
        retry_interval: int = 2,
    ) -> str:
        """
        Ensure a GAE service is available, reusing existing if possible.

        This method intelligently manages GAE services by:
        1. Checking for existing DEPLOYED GRAL services
        2. Reusing them if found (avoids 404 errors)
        3. Starting a new service if needed
        4. Waiting for service API to be ready

        Args:
            size_id: Engine size (e.g., 'e8', 'e16') - used only if starting new service
            reuse_existing: If True, reuse existing DEPLOYED services (default: True)
            wait_for_ready: If True, wait for service API health check (default: True)
            max_retries: Maximum health check attempts (default: 60 = 120 seconds)
            retry_interval: Seconds between health checks (default: 2)

        Returns:
            Service ID of the ready service
        """
        service_id = None

        # 1. Try to reuse an existing service
        if reuse_existing:
            print("Checking for existing GAE services...")
            try:
                services = self.list_services()

                # Prefer reusing an already-deployed GRAL service.
                # Some deployments do not populate `type`, so fall back to the serviceId prefix.
                candidates: List[str] = []
                for service in services:
                    sid = str(service.get("serviceId") or "")
                    status = service.get("status")
                    svc_type = service.get("type")

                    if status != "DEPLOYED":
                        continue
                    if svc_type == "gral" or sid.startswith("arangodb-gral-"):
                        candidates.append(sid)

                # Probe each candidate once; pick the first that responds.
                for sid in candidates:
                    try:
                        self.engine_id = sid
                        self._get_engine_url()
                        self.get_engine_version()
                        print(f"Found ready DEPLOYED service: {sid}")
                        service_id = sid
                        break
                    except Exception:
                        continue

            except Exception as e:
                print(f"Warning: Failed to list services: {e}")

        # 2. Start new service if needed
        if not service_id:
            print("No suitable existing service found. Starting new one...")
            # Note: start_engine doesn't currently support size_id for GenAI
            # but we keep the parameter for future compatibility
            service_id = self.start_engine()

        # 3. Wait for service to be ready
        if wait_for_ready:
            print(f"Waiting for service {service_id} to be ready...")

            # Some deployments exhibit a brief period where the service is DEPLOYED
            # but the GRAL ingress route is not yet fully propagated. During this
            # time, /v1/version may intermittently return 404/503 even though the
            # pod is starting. To avoid flakiness (e.g. loaddata 404 right after a
            # single successful probe), require a few consecutive successful probes.
            consecutive_ok = 0
            required_consecutive_ok = 3

            for i in range(max_retries):
                try:
                    # Test connection by checking version
                    self._get_engine_url()  # Ensures URL is constructed correctly
                    self.get_engine_version()
                    consecutive_ok += 1
                    if consecutive_ok >= required_consecutive_ok:
                        print(f"✓ Service {service_id} is ready")
                        # Small warm-up delay to reduce immediate POST flakiness
                        time.sleep(2)
                        return service_id
                except Exception:
                    consecutive_ok = 0
                    if i % 5 == 0:  # Log every 5th attempt to avoid spam
                        print(f"  Waiting for API... ({i+1}/{max_retries})")
                    time.sleep(retry_interval)

            # If we get here, we timed out
            print(
                f"Warning: Service {service_id} did not become ready after {max_retries*retry_interval}s"
            )

        return service_id

    def delete_engine(self, engine_id: Optional[str] = None) -> Dict[str, Any]:
        """Delete engine (alias for stop_engine)."""
        service_id = engine_id or self.engine_id
        if self.stop_engine(service_id):
            return {"status": "deleted"}
        raise RuntimeError(f"Failed to delete engine {service_id}")

    def _get_engine_url(self) -> str:
        """Get the engine API base URL."""
        if not self.engine_id:
            raise ValueError("No engine running. Call start_engine() first.")

        # Extract short ID from full service ID (e.g., "arangodb-gral-hkhti" -> "hkhti")
        short_id = self.engine_id.split("-")[-1]

        # GenAI Platform: /gral/<short_id> path
        return f"{self.db_endpoint}/gral/{short_id}"

    def _make_request(
        self,
        method: str,
        endpoint: str,
        payload: Optional[Dict[str, Any]] = None,
        success_message: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Make an HTTP request to the GAE engine API.

        Args:
            method: HTTP method ('GET', 'POST', 'DELETE')
            endpoint: API endpoint (e.g., 'v1/pagerank', 'v1/graphs')
            payload: Optional JSON payload for POST requests
            success_message: Optional success message to print (can use {job_id} placeholder)
            error_message: Optional error message prefix

        Returns:
            Response JSON as dictionary

        Raises:
            requests.HTTPError: If request fails
        """
        if not self.engine_id:
            if self.auto_reuse_services:
                self.ensure_service()
            else:
                self.start_engine()

        engine_url = self._get_engine_url()
        url = f"{engine_url}/{endpoint.lstrip('/')}"
        headers = self._get_headers()

        # The GRAL ingress route can be briefly inconsistent during rollout:
        # some calls may hit the ArangoDB router (JSON "unknown path '/gral/..'")
        # or an Envoy upstream error before the service is fully ready. Retry a
        # few times on those transient signatures.
        max_attempts = int(os.getenv("GAE_ENGINE_API_RETRIES", "5") or "5")
        for attempt in range(1, max_attempts + 1):
            try:
                if method == "GET":
                    response = requests.get(
                        url,
                        headers=headers,
                        timeout=self.timeout,
                        verify=self.verify_ssl,
                    )
                elif method == "POST":
                    response = requests.post(
                        url,
                        headers=headers,
                        json=payload,
                        timeout=self.timeout,
                        verify=self.verify_ssl,
                    )
                elif method == "DELETE":
                    response = requests.delete(
                        url,
                        headers=headers,
                        timeout=self.timeout,
                        verify=self.verify_ssl,
                    )
                else:
                    raise ValueError(f"Unsupported HTTP method: {method}")

                if response.status_code == 401 and attempt < max_attempts:
                    # JWT expired mid-run. Refresh token and retry.
                    self._refresh_jwt_token()
                    headers = self._get_headers()
                    time.sleep(1)
                    continue

                response.raise_for_status()

                result = response.json() if response.text else {}

                # Format success message with job_id if present
                if success_message:
                    job_id = result.get("job_id", result.get("id", "N/A"))
                    formatted_msg = (
                        success_message.format(job_id=job_id)
                        if "{job_id}" in success_message
                        else success_message
                    )
                    print(f"{ICON_SUCCESS} {formatted_msg}")

                return result

            except requests.exceptions.HTTPError as e:
                status = e.response.status_code if e.response is not None else None
                body = (e.response.text or "") if e.response is not None else ""
                body_l = body.lower()

                is_transient_gral_route = status in (404, 503) and (
                    "unknown path '/gral/" in body_l
                    or "upstream connect error" in body_l
                    or "connection refused" in body_l
                    or "disconnect/reset before headers" in body_l
                )
                if is_transient_gral_route and attempt < max_attempts:
                    time.sleep(2)
                    continue

                # If we exhausted retries on a known transient rollout signature,
                # avoid printing noisy [ERROR] lines. The caller (e.g., ensure_service)
                # already prints periodic "Waiting for API..." status.
                log_transient = os.getenv(
                    "GAE_LOG_TRANSIENT_ERRORS", "false"
                ).lower() in (
                    "true",
                    "1",
                    "yes",
                )
                if is_transient_gral_route and not log_transient:
                    raise

                if status == 401 and attempt < max_attempts:
                    # Same as above but for raise_for_status paths.
                    self._refresh_jwt_token()
                    headers = self._get_headers()
                    time.sleep(1)
                    continue

                error_msg = error_message or "Request failed"
                print(f"{ICON_ERROR} {error_msg}: {e}")
                if body:
                    print(f"   Response: {body[:200]}")
                raise

            except Exception as e:
                error_msg = error_message or "Request failed"
                print(f"{ICON_ERROR} {error_msg}: {e}")
                raise

    def _normalize_job_response(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """
        Normalize job response to have consistent 'id' field.

        Args:
            job: Job response dictionary

        Returns:
            Normalized job dictionary with 'id' field
        """
        # GenAI Platform returns 'job_id', normalize to 'id' for consistency
        if "job_id" in job and "id" not in job:
            job["id"] = job["job_id"]
        return job

    def load_graph(
        self,
        database: Optional[str] = None,
        vertex_collections: Optional[List[str]] = None,
        edge_collections: Optional[List[str]] = None,
        graph_name: Optional[str] = None,
        vertex_attributes: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Load graph data into the engine.

        Supports both named graphs and collection-based loading.

        Args:
            database: Database name (uses self.db_name if not provided)
            vertex_collections: List of vertex collection names (required if graph_name not provided)
            edge_collections: List of edge collection names (required if graph_name not provided)
            graph_name: Named graph to load (alternative to specifying collections)
            vertex_attributes: Optional list of vertex attributes to load

        Returns:
            Dictionary with job_id, graph_id, and id fields
        """
        if not graph_name and not (vertex_collections and edge_collections):
            raise ValueError(
                "Must specify either graph_name or both vertex_collections and edge_collections"
            )

        if not self.engine_id:
            if self.auto_reuse_services:
                self.ensure_service()
            else:
                self.start_engine()

        self._get_engine_url()
        self._get_headers()

        # Use provided database or self.db_name
        db = database or self.db_name
        payload = {"database": db}

        if graph_name:
            payload["graph_name"] = graph_name
            print(f"Loading named graph: {graph_name} from database '{db}'")
        else:
            payload["vertex_collections"] = vertex_collections
            payload["edge_collections"] = edge_collections
            print(
                f"Loading graph from database '{db}': "
                f"{len(vertex_collections)} vertex collections, "
                f"{len(edge_collections)} edge collections"
            )

        if vertex_attributes:
            payload["vertex_attributes"] = vertex_attributes

        job = self._make_request(
            method="POST",
            endpoint=f"{API_VERSION_PREFIX}loaddata",
            payload=payload,
            success_message="Load data job submitted",
            error_message="Failed to load graph",
        )

        # Extract and display job_id and graph_id
        job_id = job.get("job_id")
        graph_id = job.get("graph_id")
        if job_id and graph_id:
            print(f"   job_id={job_id}, graph_id={graph_id}")

        return self._normalize_job_response(job)

    def supports_aql_load(self) -> bool:
        """Self-managed engines support ``v1/loaddataaql`` (PRD v0.7 / FR-74).

        Honors the ``GAE_DISABLE_LOADDATAAQL`` escape hatch.
        """
        return os.getenv("GAE_DISABLE_LOADDATAAQL", "").lower() not in (
            "1",
            "true",
            "yes",
        )

    def load_graph_aql(
        self,
        database: str,
        phases: List[Dict[str, Any]],
        vertex_attributes: Optional[List[Dict[str, Any]]] = None,
        edge_attributes: Optional[List[Dict[str, Any]]] = None,
        parallelism: Optional[int] = None,
        batch_size: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Load a filtered graph via ``v1/loaddataaql`` (PRD v0.7 / FR-74)."""
        if not phases:
            raise ValueError("load_graph_aql requires at least one phase")

        if not self.engine_id:
            if self.auto_reuse_services:
                self.ensure_service()
            else:
                self.start_engine()

        self._get_engine_url()
        self._get_headers()

        db = database or self.db_name
        # vertex_attributes / edge_attributes are required by the GAE
        # loaddataaql body (even when empty) — see GAEManager.load_graph_aql.
        payload: Dict[str, Any] = {
            "database": db,
            "phases": phases,
            "vertex_attributes": vertex_attributes or [],
            "edge_attributes": edge_attributes or [],
        }
        if parallelism is not None:
            payload["parallelism"] = parallelism
        if batch_size is not None:
            payload["batch_size"] = batch_size

        print(f"Loading graph via AQL from database '{db}': {len(phases)} phase(s)")
        job = self._make_request(
            method="POST",
            endpoint=f"{API_VERSION_PREFIX}loaddataaql",
            payload=payload,
            success_message="Load data (AQL) job submitted",
            error_message="Failed to load graph via AQL",
        )

        job_id = job.get("job_id")
        graph_id = job.get("graph_id")
        if job_id and graph_id:
            print(f"   job_id={job_id}, graph_id={graph_id}")

        return self._normalize_job_response(job)

    def run_pagerank(
        self,
        graph_id: str,
        damping_factor: float = DEFAULT_DAMPING_FACTOR,
        maximum_supersteps: int = DEFAULT_MAX_SUPERSTEPS,
    ) -> Dict[str, Any]:
        """Run PageRank algorithm."""
        print(f"Running PageRank on graph {graph_id}...")

        payload = {
            "graph_id": graph_id,
            "damping_factor": damping_factor,
            "maximum_supersteps": maximum_supersteps,
        }

        job = self._make_request(
            method="POST",
            endpoint=f"{API_VERSION_PREFIX}pagerank",
            payload=payload,
            success_message="PageRank job submitted: {job_id}",
            error_message="Failed to run PageRank",
        )

        return self._normalize_job_response(job)

    def run_wcc(self, graph_id: str) -> Dict[str, Any]:
        """Run Weakly Connected Components algorithm."""
        print(f"Running WCC on graph {graph_id}...")

        payload = {"graph_id": graph_id}

        job = self._make_request(
            method="POST",
            endpoint=f"{API_VERSION_PREFIX}wcc",
            payload=payload,
            success_message="WCC job submitted: {job_id}",
            error_message="Failed to run WCC",
        )

        return self._normalize_job_response(job)

    def run_scc(self, graph_id: str) -> Dict[str, Any]:
        """Run Strongly Connected Components algorithm."""
        print(f"Running SCC on graph {graph_id}...")

        payload = {"graph_id": graph_id}

        job = self._make_request(
            method="POST",
            endpoint=f"{API_VERSION_PREFIX}scc",
            payload=payload,
            success_message="SCC job submitted: {job_id}",
            error_message="Failed to run SCC",
        )

        return self._normalize_job_response(job)

    def run_label_propagation(
        self,
        graph_id: str,
        start_label_attribute: str = DEFAULT_START_LABEL_ATTRIBUTE,
        synchronous: bool = False,
        random_tiebreak: bool = False,
        maximum_supersteps: int = DEFAULT_MAX_SUPERSTEPS,
    ) -> Dict[str, Any]:
        """Run Label Propagation (community detection)."""
        print(f"Running Label Propagation on graph {graph_id}...")

        payload = {
            "graph_id": graph_id,
            "start_label_attribute": start_label_attribute,
            "synchronous": synchronous,
            "random_tiebreak": random_tiebreak,
            "maximum_supersteps": maximum_supersteps,
        }

        job = self._make_request(
            method="POST",
            endpoint=f"{API_VERSION_PREFIX}labelpropagation",
            payload=payload,
            success_message="Label Propagation job submitted: {job_id}",
            error_message="Failed to run Label Propagation",
        )

        return self._normalize_job_response(job)

    def run_betweenness(
        self,
        graph_id: str,
        k: int = DEFAULT_BETWEENNESS_START_NODES,
        undirected: bool = False,
        normalized: bool = True,
        parallelism: int = DEFAULT_BETWEENNESS_PARALLELISM,
    ) -> Dict[str, Any]:
        """Run Betweenness Centrality.

        Args:
            graph_id: Graph to run on
            k: Number of random start nodes; 0 uses every node (exact)
            undirected: Follow edges in both directions
            normalized: Scale scores to 0..1
            parallelism: Worker threads; each needs memory for the whole graph
        """
        print(f"Running Betweenness Centrality on graph {graph_id}...")

        payload = {
            "graph_id": graph_id,
            "k": k,
            "undirected": undirected,
            "normalized": normalized,
            "parallelism": parallelism,
        }

        job = self._make_request(
            method="POST",
            endpoint=f"{API_VERSION_PREFIX}betweennesscentrality",
            payload=payload,
            success_message="Betweenness Centrality job submitted: {job_id}",
            error_message="Failed to run Betweenness Centrality",
        )

        return self._normalize_job_response(job)

    def store_results(
        self,
        target_collection: str,
        job_ids: List[str],
        attribute_names: List[str],
        database: Optional[str] = None,
        parallelism: int = DEFAULT_PARALLELISM,
        batch_size: int = DEFAULT_BATCH_SIZE,
    ) -> Dict[str, Any]:
        """
        Store job results to database.

        Args:
            target_collection: Collection to store results in
            job_ids: List of job IDs to store
            attribute_names: List of attribute names for each job
            database: Database name (uses self.db_name if not provided)
            parallelism: Degree of parallelism
            batch_size: Batch size for writing
        """
        if not self.engine_id:
            self.start_engine()

        # Use provided database or self.db_name
        db = database or self.db_name

        self._get_engine_url()
        self._get_headers()

        payload = {
            "database": db,
            "target_collection": target_collection,
            "job_ids": job_ids,
            "attribute_names": attribute_names,
            "parallelism": parallelism,
            "batch_size": batch_size,
        }

        print(f"Storing results to {db}.{target_collection}...")

        job = self._make_request(
            method="POST",
            endpoint=f"{API_VERSION_PREFIX}storeresults",
            payload=payload,
            success_message="Store results job submitted: {job_id}",
            error_message="Failed to store results",
        )

        return self._normalize_job_response(job)

    def get_job(self, job_id: str) -> Dict[str, Any]:
        """Get status of a job.

        Uses GET /v1/jobs/{job_id} per GRAL protocol (https://arangodb.github.io/graph-analytics/).
        Some platform gateways return 404/405 for that path; in that case we fall back
        to GET /v1/jobs (list all) and filter by job_id.
        """
        if not self.engine_id:
            if self.auto_reuse_services:
                self.ensure_service()
            else:
                self.start_engine()

        engine_url = self._get_engine_url()
        url = f"{engine_url}/{API_VERSION_PREFIX}jobs/{job_id}"
        headers = self._get_headers()

        # Try direct per-job endpoint (best signal when available).
        try:
            response = requests.get(
                url, headers=headers, timeout=self.timeout, verify=self.verify_ssl
            )
            if response.status_code == 401:
                self._refresh_jwt_token()
                headers = self._get_headers()
                response = requests.get(
                    url, headers=headers, timeout=self.timeout, verify=self.verify_ssl
                )

            # Some gateways / deployments don't support this path.
            if response.status_code not in (404, 405):
                response.raise_for_status()
                return response.json() if response.text else {}
        except Exception:
            # We'll attempt a fallback below.
            pass

        # Fallback: list jobs and filter (works on gateways that block /jobs/{id}).
        try:
            list_url = f"{engine_url}/{API_VERSION_PREFIX}jobs"
            response = requests.get(
                list_url, headers=headers, timeout=self.timeout, verify=self.verify_ssl
            )
            if response.status_code == 401:
                self._refresh_jwt_token()
                headers = self._get_headers()
                response = requests.get(
                    list_url,
                    headers=headers,
                    timeout=self.timeout,
                    verify=self.verify_ssl,
                )
            response.raise_for_status()

            jobs_resp = response.json() if response.text else {}
            jobs = jobs_resp.get("jobs", [])
            job_id_str = str(job_id)
            job_id_int = int(job_id) if str(job_id).isdigit() else None
            for j in jobs:
                jid = j.get("job_id", j.get("id"))
                if jid == job_id or jid == job_id_str or jid == job_id_int:
                    return j
        except Exception:
            pass

        return {}

    def list_services(self, raise_on_error: bool = False) -> List[Dict[str, Any]]:
        """
        List all running GenAI services.

        Args:
            raise_on_error: If True, raise when the services cannot be listed.
                By default that returns an empty list, which looks the same as
                there being none.

        Returns:
            List of service information dictionaries
        """
        url = f"{self.db_endpoint}/gen-ai/v1/list_services"
        headers = self._get_headers()

        try:
            response = requests.post(
                url, headers=headers, timeout=self.timeout, verify=self.verify_ssl
            )
            if response.status_code == 401:
                self._refresh_jwt_token()
                headers = self._get_headers()
                response = requests.post(
                    url, headers=headers, timeout=self.timeout, verify=self.verify_ssl
                )
            response.raise_for_status()
            data = response.json()
            # Response has structure: {"services": [...]}
            return data.get("services", [])
        except Exception as e:
            if raise_on_error:
                raise
            print(f"Error listing services: {e}")
            return []

    def test_connection(self) -> bool:
        """
        Test connection to GenAI GAE.

        Returns:
            True if connection is successful, False otherwise
        """
        try:
            # Try to get JWT token
            self._get_jwt_token()

            # Try to list services (lightweight operation)
            self.list_services(raise_on_error=True)
            print("Connection test successful")
            return True
        except Exception as e:
            print(f"Connection test failed: {e}")
            return False

    def get_engine_version(self) -> Dict[str, Any]:
        """
        Get engine version (self-managed).

        This is used as a lightweight readiness probe for newly spawned GRAL pods.
        """
        if not self.engine_id:
            raise ValueError("No engine running. Call start_engine() first.")

        return self._make_request(
            method="GET",
            endpoint=f"{API_VERSION_PREFIX}version",
            error_message="Failed to get engine version",
        )

    def list_graphs(self) -> List[Dict[str, Any]]:
        """
        List all graphs loaded in the GAE.

        Returns:
            List of graph information dictionaries
        """
        if not self.engine_id:
            raise ValueError("No engine running. Call start_engine() first.")

        try:
            graphs = self._make_request(
                method="GET",
                endpoint=f"{API_VERSION_PREFIX}graphs",
                error_message="Failed to list graphs",
            )
            return graphs if isinstance(graphs, list) else []
        except Exception as e:
            print(f"Failed to list graphs: {e}")
            raise

    def delete_graph(self, graph_id: str) -> Dict[str, Any]:
        """
        Delete a loaded graph from GAE engine memory.

        Args:
            graph_id: Graph ID to delete

        Returns:
            Deletion response dictionary
        """
        if not self.engine_id:
            raise ValueError("No engine running. Call start_engine() first.")

        result = self._make_request(
            method="DELETE",
            endpoint=f"{API_VERSION_PREFIX}graphs/{graph_id}",
            success_message=f"Graph {graph_id} deleted successfully",
            error_message=f"Failed to delete graph {graph_id}",
        )

        # Return empty dict if no content, otherwise return result
        return result if result else {"status": "deleted"}

    def wait_for_job(
        self,
        job_id: str,
        poll_interval: int = DEFAULT_POLL_INTERVAL,
        max_wait: int = DEFAULT_JOB_TIMEOUT,
    ) -> Dict[str, Any]:
        """
        Wait for a job to complete.

        Args:
            job_id: Job ID to wait for
            poll_interval: Seconds between status checks
            max_wait: Maximum seconds to wait before timing out

        Returns:
            Final job status dictionary

        Raises:
            TimeoutError: If job doesn't complete within max_wait seconds
            RuntimeError: If job fails
        """
        print(f"Waiting for job {job_id}...")
        start_time = time.time()

        while True:
            elapsed = time.time() - start_time
            if elapsed > max_wait:
                raise TimeoutError(f"Job {job_id} did not complete within {max_wait}s")

            job = self.get_job(job_id)
            status = job.get("status", {})
            state = status.get("state", job.get("state", "unknown"))

            # Check for progress-based format (flat structure)
            if "progress" in job and "total" in job:
                progress = job.get("progress", 0)
                total = job.get("total", 1)

                # Check for explicit error field
                if job.get("error", False):
                    error_msg = job.get(
                        "error_message", job.get("errorMessage", "Unknown error")
                    )
                    raise RuntimeError(f"Job {job_id} failed: {error_msg}")

                if progress >= total and total > 0:
                    print(f"{ICON_SUCCESS} Job {job_id} completed in {int(elapsed)}s")
                    return job

            if state in COMPLETED_STATES:
                print(f"{ICON_SUCCESS} Job {job_id} completed in {int(elapsed)}s")
                return job
            elif state in FAILED_STATES:
                error_msg = status.get("error", job.get("error", "Unknown error"))
                raise RuntimeError(f"Job {job_id} failed: {error_msg}")

            # Show progress for long-running jobs
            if int(elapsed) % 10 == 0 and int(elapsed) > 0:
                print(f"  Job still running... ({int(elapsed)}s elapsed)")

            time.sleep(poll_interval)

    def list_jobs(self) -> List[Dict[str, Any]]:
        """
        List all jobs on the GAE.

        Returns:
            List of job information dictionaries
        """
        if not self.engine_id:
            raise ValueError("No engine running. Call start_engine() first.")

        jobs = self._make_request(
            method="GET",
            endpoint=f"{API_VERSION_PREFIX}jobs",
            error_message="Failed to list jobs",
        )

        return jobs if isinstance(jobs, list) else []

    def get_graph(self, graph_id: str) -> Dict[str, Any]:
        """Get graph details."""
        try:
            graph = self._make_request(
                method="GET",
                endpoint=f"{API_VERSION_PREFIX}graphs/{graph_id}",
                error_message=f"Failed to get graph {graph_id}",
            )
            return graph
        except Exception:
            # Return empty dict on error (backward compatibility)
            return {}

    def get_db(self):
        """
        Get ArangoDB database connection object.

        Returns:
            StandardDatabase: ArangoDB database connection
        """
        if self.token_source is not None:
            return open_user_database(self.db_name, self.db_user)

        from .db_connection import get_db_connection

        return get_db_connection()

    # ====================================================================
    # RESULT COLLECTION MANAGEMENT (delegates to results module)
    # ====================================================================

    def ensure_result_collection_indexes(
        self, collection_names: Optional[List[str]] = None, verbose: bool = False
    ) -> Dict[str, int]:
        """Ensure indexes exist on 'id' field for result collections."""
        from .results import ensure_result_collection_indexes

        return ensure_result_collection_indexes(
            self.get_db(), collection_names, verbose
        )

    def verify_result_collection(
        self,
        collection_name: str,
        check_id_field: bool = True,
        check_index: bool = True,
    ) -> Dict[str, Any]:
        """Verify that a result collection has the expected structure."""
        from .results import verify_result_collection

        return verify_result_collection(
            self.get_db(), collection_name, check_id_field, check_index
        )

    def validate_result_schema(
        self,
        result_collection: str,
        expected_fields: Optional[List[str]] = None,
        expected_field_types: Optional[Dict[str, type]] = None,
        sample_size: int = 100,
    ) -> Dict[str, Any]:
        """Validate that result collection matches expected schema."""
        from .results import validate_result_schema

        return validate_result_schema(
            self.get_db(),
            result_collection,
            expected_fields,
            expected_field_types,
            sample_size,
        )

    def compare_result_collections(
        self,
        collection1: str,
        collection2: str,
        compare_fields: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Compare two result collections."""
        from .results import compare_result_collections

        return compare_result_collections(
            self.get_db(), collection1, collection2, compare_fields
        )

    # ====================================================================
    # RESULT QUERY HELPERS (delegates to queries module)
    # ====================================================================

    def cross_reference_results(
        self,
        collection1: str,
        collection2: str,
        filter1: Optional[str] = None,
        filter2: Optional[str] = None,
        join_fields: Optional[Dict[str, str]] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Cross-reference two result collections by 'id' field."""
        from .queries import cross_reference_results

        return cross_reference_results(
            self.get_db(),
            collection1,
            collection2,
            filter1,
            filter2,
            join_fields,
            limit,
        )

    def get_top_influential_connected(
        self,
        pagerank_collection: str = "pagerank_results",
        wcc_collection: str = "wcc_results",
        component_id: Optional[str] = None,
        min_influence: Optional[float] = None,
        limit: int = 100,
        include_vertex_details: bool = False,
        vertex_collection: str = "persons",
        vertex_fields: Optional[List[str]] = None,
        rank_field: Optional[str] = None,
        component_field: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Get top influential vertices who are in the connected component."""
        from .queries import get_top_influential_connected

        return get_top_influential_connected(
            self.get_db(),
            pagerank_collection,
            wcc_collection,
            component_id,
            min_influence,
            limit,
            include_vertex_details,
            vertex_collection,
            vertex_fields,
            rank_field,
            component_field,
        )

    def get_results_with_details(
        self,
        result_collection: str,
        vertex_collection: str = "persons",
        result_filter: Optional[str] = None,
        fields: Optional[List[str]] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Get result collection data joined with vertex details."""
        from .queries import get_results_with_details

        return get_results_with_details(
            self.get_db(),
            result_collection,
            vertex_collection,
            result_filter,
            fields,
            limit,
        )

    # ====================================================================
    # EXPORT UTILITIES (delegates to export module)
    # ====================================================================

    def export_results_to_csv(
        self,
        result_collection: str,
        output_path: Union[str, Path],
        query: Optional[str] = None,
        fields: Optional[List[str]] = None,
        include_headers: bool = True,
        join_vertex: bool = False,
        vertex_collection: str = "persons",
        vertex_fields: Optional[List[str]] = None,
    ) -> int:
        """Export result collection to CSV file."""
        from .export import export_results_to_csv

        return export_results_to_csv(
            self.get_db(),
            result_collection,
            output_path,
            query,
            fields,
            include_headers,
            join_vertex,
            vertex_collection,
            vertex_fields,
        )

    def export_results_to_json(
        self,
        result_collection: str,
        output_path: Union[str, Path],
        query: Optional[str] = None,
        pretty: bool = True,
        join_vertex: bool = False,
        vertex_collection: str = "persons",
        vertex_fields: Optional[List[str]] = None,
    ) -> int:
        """Export result collection to JSON file."""
        from .export import export_results_to_json

        return export_results_to_json(
            self.get_db(),
            result_collection,
            output_path,
            query,
            pretty,
            join_vertex,
            vertex_collection,
            vertex_fields,
        )

    # ====================================================================
    # BATCH RESULT OPERATIONS (delegates to results module)
    # ====================================================================

    def bulk_update_result_metadata(
        self,
        result_collection: str,
        metadata: Dict[str, Any],
        filter_query: Optional[str] = None,
        batch_size: int = 1000,
    ) -> int:
        """Add metadata fields to all results in a collection."""
        from .results import bulk_update_result_metadata

        return bulk_update_result_metadata(
            self.get_db(), result_collection, metadata, filter_query, batch_size
        )

    def copy_results(
        self,
        source_collection: str,
        target_collection: str,
        filter_query: Optional[str] = None,
        transform: Optional[str] = None,
        batch_size: int = 1000,
    ) -> int:
        """Copy results from one collection to another."""
        from .results import copy_results

        return copy_results(
            self.get_db(),
            source_collection,
            target_collection,
            filter_query,
            transform,
            batch_size,
        )

    def delete_results_by_filter(
        self, result_collection: str, filter_query: str, batch_size: int = 1000
    ) -> int:
        """Delete results matching a filter query."""
        from .results import delete_results_by_filter

        return delete_results_by_filter(
            self.get_db(), result_collection, filter_query, batch_size
        )


def get_gae_connection() -> GAEConnectionBase:
    """
    Factory function to get the appropriate GAE connection based on configuration.

    Returns:
        GAEConnectionBase: Either GAEManager (AMP) or GenAIGAEConnection (self-managed)
    """
    config = get_gae_config()

    if config["deployment_mode"] == DeploymentMode.AMP.value:
        return GAEManager()
    else:
        return GenAIGAEConnection()


def get_platform_gae_connection(database: str, user: str) -> GenAIGAEConnection:
    """An engine connection that acts as *user* on the Arango platform (NFR-24).

    Engines are started, loaded from *database* and stopped with that user's
    permissions, on tokens the integration sidecar mints for them.
    """
    endpoint = platform_endpoint()
    if endpoint is None:
        raise SidecarError(
            "platform login is not available here (no ARANGO_DEPLOYMENT_ENDPOINT, "
            "or AGA_PLATFORM_AUTH=off)"
        )
    return GenAIGAEConnection(
        db_endpoint=endpoint,
        db_name=database,
        verify_ssl=platform_tls_verify(),
        token_source=user_token_source(user),
    )
