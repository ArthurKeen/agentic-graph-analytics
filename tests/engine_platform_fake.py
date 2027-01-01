"""A stand-in for the platform that runs graph engines, at the HTTP level.

The real connection classes talk to it, for Arango Managed Platform and for
self-managed deployments. It knows which engines are up and which engine holds
each job and graph, so a request sent to a deleted engine, or to the wrong one, fails as
it does for real. That is what a mock of the connection cannot show.
"""

import itertools
import json
import threading
from urllib.parse import urlparse

import requests


class EnginePlatform:
    """Answers ``requests.get/post/delete`` for both deployment types."""

    PREFIX = "arangodb-gral-"
    # What engine 0.2.0 has. Any other path is a 404 there, and so it is here.
    CALLS = {
        "v1/loaddata",
        "v1/loaddataaql",
        "v1/storeresults",
        "v1/pagerank",
        "v1/wcc",
        "v1/scc",
        "v1/labelpropagation",
        "v1/betweennesscentrality",
    }

    def __init__(self, polls_per_job=2):
        self.engines = {}  # id -> {job id: polls left}
        self.started = []
        self.deleted = []
        self.fail_loads = 0  # answer this many graph loads with a 503
        self.refuse_start = False
        self.polls_per_job = polls_per_job
        self.copies_that_fit = None  # an engine given more restarts on the next job
        self.loads = []  # (engine, edge collections) of each graph loaded
        self.hung = False  # asked to start a job while an algorithm ran
        self._algorithms = set()  # (engine, job id) of those started
        self._attributes = {}  # (engine, graph id) -> vertex attributes loaded
        self._errors = {}  # (engine, job id) -> why it failed
        self._ids = itertools.count(1)
        self._lock = threading.RLock()

    def install(self, monkeypatch):
        for method in ("get", "post", "delete"):
            monkeypatch.setattr(requests, method, self._handler(method.upper()))
        return self

    def add_engine(self, name):
        """An engine that somebody else started."""
        self.engines[self.PREFIX + name] = {}
        return self.PREFIX + name

    def _handler(self, method):
        def handle(url, **kwargs):
            with self._lock:
                status, body = self._answer(method, urlparse(url).path, kwargs)
            response = requests.Response()
            response.status_code = status
            response.url = url
            response._content = json.dumps(body).encode()
            return response

        return handle

    def _answer(self, method, path, kwargs):
        if path == "/_open/auth":
            return 200, {"jwt": "token"}
        if path == "/gen-ai/v1/list_services":
            services = [
                {"serviceId": i, "status": "DEPLOYED", "type": "gral"}
                for i in self.engines
            ]
            return 200, {"services": services}
        if path == "/gen-ai/v1/graphanalytics":
            return self._start(lambda i: {"serviceInfo": {"serviceId": i}})
        if path.startswith("/gen-ai/v1/service/"):
            return self._delete(path.rsplit("/", 1)[1])
        if path.startswith("/gral/"):
            _, _, short_id, call = path.split("/", 3)
            return self._engine_call(
                self.PREFIX + short_id, method, call, kwargs.get("json") or {}
            )
        if "/graphanalytics/v1/engines" in path:
            engine_id = path.split("/engines", 1)[1].strip("/")
            if method == "POST":
                return self._start(self._amp_engine)
            if method == "DELETE":
                return self._delete(engine_id)
            if engine_id:
                return 200, self._amp_engine(engine_id)
            return 200, {"items": [self._amp_engine(i) for i in self.engines]}
        return 404, {"error": f"unexpected request {method} {path}"}

    def _amp_engine(self, engine_id):
        short_id = engine_id[len(self.PREFIX) :]
        return {
            "id": engine_id,
            "size_id": "e16",
            "status": {
                "is_started": True,
                "succeeded": True,
                "endpoint": f"https://engines.test/gral/{short_id}",
            },
        }

    def _start(self, describe):
        if self.refuse_start:
            return 503, {"error": "no capacity"}
        engine_id = f"{self.PREFIX}new{next(self._ids)}"
        self.engines[engine_id] = {}
        self.started.append(engine_id)
        return 200, describe(engine_id)

    def _delete(self, engine_id):
        if engine_id not in self.engines:
            return 404, {"error": "no such engine"}
        del self.engines[engine_id]
        self.deleted.append(engine_id)
        return 200, {}

    def _engine_call(self, engine_id, method, call, payload):
        jobs = self.engines.get(engine_id)
        if jobs is None:
            return 404, {"error": f"no such engine {engine_id}"}
        if call == "v1/version":
            return 200, {"version": "1.0"}
        if call.startswith("v1/graphs/"):
            return 200, {"graph": {"number_of_vertices": 3, "number_of_edges": 4}}
        if call.startswith("v1/jobs/"):
            job_id = call.rsplit("/", 1)[1]
            if job_id not in jobs:
                return 404, {"error": "no such job"}
            if (engine_id, job_id) in self._errors:
                message = self._errors[engine_id, job_id]
                return 200, {
                    "progress": 100,
                    "total": 100,
                    "error": True,
                    "error_message": message,
                }
            jobs[job_id] -= 1
            state = "succeeded" if jobs[job_id] <= 0 else "running"
            return 200, {"status": state}
        if method != "POST":
            return 404, {"error": f"unexpected request {method} {call}"}
        if call not in self.CALLS:
            return 404, {"error_code": 404, "error_message": "NOT_FOUND"}
        if call == "v1/loaddata" and self.fail_loads:
            self.fail_loads -= 1
            return 503, {"error": "busy"}
        graph_id = payload.get("graph_id")
        if graph_id and graph_id[len("graph-") :] not in jobs:
            return 404, {"error": f"graph {graph_id} is not on this engine"}
        copies = [engine for engine, _ in self.loads].count(engine_id)
        if graph_id and self.copies_that_fit and copies > self.copies_that_fit:
            jobs.clear()  # out of memory: it restarts, and nothing on it survives
            return 503, {"error": "upstream connect error"}
        # Engine 0.2.0 can stop answering when two algorithms start close together.
        if any(
            left > 0 and (engine_id, job_id) in self._algorithms
            for job_id, left in jobs.items()
        ):
            self.hung = True
        # Every engine numbers its own jobs, so two engines both have a job-1.
        job_id = f"job-{len(jobs) + 1}"
        jobs[job_id] = self.polls_per_job
        if call not in ("v1/loaddata", "v1/loaddataaql", "v1/storeresults"):
            self._algorithms.add((engine_id, job_id))
        if call == "v1/loaddata":
            self.loads.append((engine_id, tuple(payload["edge_collections"])))
            self._attributes[engine_id, f"graph-{job_id}"] = (
                payload.get("vertex_attributes") or []
            )
        if call == "v1/labelpropagation":
            label = payload["start_label_attribute"]
            if label not in self._attributes[engine_id, graph_id]:
                self._errors[engine_id, job_id] = (
                    f"Need '{label}' as a column name in column store!"
                )
        return 200, {"job_id": job_id, "graph_id": f"graph-{job_id}"}
