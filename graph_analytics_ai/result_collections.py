"""Names of the collections that analyses store their results in.

A run started in the workspace gets collections of its own, such as
``uc_001_results_b454e34e3eb0``. Without the run's part of the name, every run wrote
to ``uc_001_results``: it replaced the results of the one before, and a report could
show a score that another run had left on the same rows.
"""

import hashlib
import re
from typing import Any, Optional

# The run's part is 12 hex digits, so that a name can be matched to its run exactly.
_RESULTS = re.compile(r"uc_\w+_results(?:_(?P<run>[0-9a-f]{12}))?")


def _run_part(run_id: str) -> str:
    """The first 12 hex digits of a run ID such as ``run-b454e34e-3eb0-...``.

    An ID in another form, from an imported workspace say, is hashed.
    """
    digits = run_id.removeprefix("run-").replace("-", "")[:12].lower()
    if re.fullmatch(r"[0-9a-f]{12}", digits):
        return digits
    return hashlib.sha256(run_id.encode()).hexdigest()[:12]


def result_collection_name(use_case_id: str, run_id: Optional[str] = None) -> str:
    """Where the analysis for a use case stores its results.

    Without ``run_id`` (the library and the command line) the name is the same for
    every run.
    """
    name = f"{use_case_id.lower().replace('-', '_')}_results"
    return name if run_id is None else f"{name}_{_run_part(run_id)}"


def is_result_collection(name: str) -> bool:
    """Whether analyses stored their results here, in this or an earlier release."""
    return _RESULTS.fullmatch(name) is not None


def belongs_to_run(name: str, run_id: str) -> bool:
    """Whether this run stored its results here, and no other run did."""
    match = _RESULTS.fullmatch(name)
    return match is not None and match["run"] == _run_part(run_id)


class WithoutResults:
    """A database whose list of collections leaves out stored results.

    For schema analysis: results are not part of the customer's graph, and every run
    adds some. Everything else goes to the database itself.
    """

    def __init__(self, db: Any):
        self._db = db

    def __getattr__(self, name: str) -> Any:
        return getattr(self._db, name)

    def collections(self, *args: Any, **kwargs: Any) -> Any:
        listed = self._db.collections(*args, **kwargs)
        if not isinstance(listed, list):
            return listed
        return [
            c
            for c in listed
            if not (isinstance(c, dict) and is_result_collection(str(c.get("name"))))
        ]
