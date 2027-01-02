"""Deleting the analysis results a run stored in the customer's database.

Mixed into ``ProductService``, like :mod:`graph_analytics_ai.product.retention`.
"""

import logging
from typing import Any, Dict, List

from ..result_collections import belongs_to_run, result_collection_name
from .repository import ProductRepository

logger = logging.getLogger(__name__)


class RunResultsMixin:
    """Deletes the collections that belong to one run."""

    # Supplied by ProductService.__init__ and ConnectionsMixin. Annotation only.
    repository: ProductRepository

    def _delete_run_results(self, run: Any) -> Dict[str, Any]:
        """Delete the collections this run stored its results in.

        Only names that carry this run's ID are touched. Older runs shared their
        collections, so theirs stay.

        A database that cannot be reached must not make the run undeletable, so this
        never raises. ``results_kept`` says what was left behind, and why.
        """
        deleted: List[str] = []
        outcome: Dict[str, Any] = {"result_collections_deleted": deleted}
        if not run.graph_profile_id:
            return outcome  # It had no database to store in
        try:
            graph_profile = self.repository.get_graph_profile(run.graph_profile_id)
            db = self._connect_for_connection_profile(  # type: ignore[attr-defined]
                graph_profile.connection_profile_id
            )
            for collection in db.collections():
                name = collection["name"]
                if belongs_to_run(name, run.run_id):
                    db.delete_collection(name, ignore_missing=True)
                    deleted.append(name)
        except Exception as exc:  # noqa: BLE001 - reported to the caller
            logger.warning(
                "Could not delete the stored results of run %s: %s", run.run_id, exc
            )
            outcome["results_kept"] = (
                f"Collections named {result_collection_name('uc_*', run.run_id)} "
                f"were not all deleted: {exc}"
            )
        return outcome
