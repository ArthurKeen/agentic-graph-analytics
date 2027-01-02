"""Figures about all the results of an analysis.

``ExecutionResult.results`` holds 1,000 rows at most, the highest-ranked or those of the
largest groups. They cannot show what the whole graph looks like: the 1,000 highest of
3.1M PageRank scores add up to 2.7% of the total, and 1,000 rows of connected components
once all came from one component of 3,322. Anything a report says about the whole graph
comes from here.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from arango.database import StandardDatabase

from ...gae_orchestrator import ALGORITHM_RESULT_FIELDS

SCORE_ALGORITHMS = frozenset({"pagerank", "betweenness"})
"""Algorithms that give every node a score."""

GROUP_ALGORITHMS = frozenset({"wcc", "scc", "label_propagation"})
"""Algorithms that put every node in a group: a component or a community."""

_LISTED = 20
"""Highest scores and largest groups to keep."""


@dataclass(frozen=True)
class ScoreTotals:
    """A score over all nodes."""

    nodes: int
    """Nodes that have a score."""

    total: float
    """All scores added up."""

    lowest: float
    """The lowest score."""

    highest: List[float]
    """The highest scores, highest first."""

    @property
    def average(self) -> float:
        return self.total / self.nodes

    def share_of_highest(self, count: int) -> float:
        """Percentage of the total that the ``count`` highest scores hold."""
        return sum(self.highest[:count]) / self.total * 100


@dataclass(frozen=True)
class GroupTotals:
    """How all nodes divide into groups."""

    sizes: List[Tuple[int, int]]
    """A group size and how many groups have it, largest first."""

    largest: List[Tuple[Any, int]]
    """The largest groups, as their ID and size, largest first."""

    @property
    def nodes(self) -> int:
        return sum(size * groups for size, groups in self.sizes)

    @property
    def groups(self) -> int:
        return sum(groups for _, groups in self.sizes)

    @property
    def groups_of_one(self) -> int:
        """Groups of one node, which is also how many nodes are on their own."""
        return sum(groups for size, groups in self.sizes if size == 1)

    @property
    def largest_size(self) -> int:
        return self.sizes[0][0]

    def share(self, nodes: int) -> float:
        """Percentage of all nodes."""
        return nodes / self.nodes * 100


Totals = Union[ScoreTotals, GroupTotals]

_SCORE_QUERY = """
    LET sums = FIRST(
        FOR doc IN @@coll
            FILTER IS_NUMBER(doc[@field])
            COLLECT AGGREGATE nodes = COUNT(1), total = SUM(doc[@field]),
                lowest = MIN(doc[@field])
            RETURN {nodes, total, lowest}
    )
    LET highest = (
        FOR doc IN @@coll
            FILTER IS_NUMBER(doc[@field])
            SORT doc[@field] DESC
            LIMIT @listed
            RETURN doc[@field]
    )
    RETURN MERGE(sums, {highest})
"""

_GROUP_QUERY = """
    LET sizes = (
        FOR doc IN @@coll
            FILTER doc[@field] != null
            COLLECT group = doc[@field] WITH COUNT INTO members
            COLLECT size = members WITH COUNT INTO groups
            SORT size DESC
            RETURN [size, groups]
    )
    LET largest = (
        FOR doc IN @@coll
            FILTER doc[@field] != null
            COLLECT group = doc[@field] WITH COUNT INTO size
            SORT size DESC, group
            LIMIT @listed
            RETURN [group, size]
    )
    RETURN {sizes, largest}
"""


def _score_totals(row: Dict[str, Any]) -> Optional[ScoreTotals]:
    # Nothing can be a share of a total of 0
    return ScoreTotals(**row) if row["nodes"] and row["total"] else None


def _group_totals(row: Dict[str, Any]) -> Optional[GroupTotals]:
    if not row["sizes"]:
        return None
    return GroupTotals(
        sizes=[(size, groups) for size, groups in row["sizes"]],
        largest=[(group, size) for group, size in row["largest"]],
    )


def read_totals(
    db: StandardDatabase, collection_name: str, algorithm: str
) -> Optional[Totals]:
    """Read the figures about all stored results. None if there are none.

    Takes about 3 s on 3.1M nodes.
    """
    algorithm = (algorithm or "").lower().strip()
    if algorithm not in SCORE_ALGORITHMS | GROUP_ALGORITHMS:
        return None
    is_score = algorithm in SCORE_ALGORITHMS
    row = next(
        iter(
            db.aql.execute(
                _SCORE_QUERY if is_score else _GROUP_QUERY,
                bind_vars={
                    "@coll": collection_name,
                    "field": ALGORITHM_RESULT_FIELDS[algorithm],
                    "listed": _LISTED,
                },
            )
        )
    )
    return _score_totals(row) if is_score else _group_totals(row)


def totals_of_rows(rows: Sequence[Dict[str, Any]], algorithm: str) -> Optional[Totals]:
    """The same figures, from rows that are all the results there are."""
    algorithm = (algorithm or "").lower().strip()
    values = [
        row[field]
        for field in [ALGORITHM_RESULT_FIELDS.get(algorithm)]
        for row in rows
        if row.get(field) is not None
    ]
    if algorithm in SCORE_ALGORITHMS:
        scores = sorted(
            (v for v in values if isinstance(v, (int, float))), reverse=True
        )
        return _score_totals(
            {
                "nodes": len(scores),
                "total": sum(scores),
                "lowest": scores[-1] if scores else None,
                "highest": scores[:_LISTED],
            }
        )
    if algorithm in GROUP_ALGORITHMS:
        members = Counter(values)
        return _group_totals(
            {
                "sizes": sorted(Counter(members.values()).items(), reverse=True),
                "largest": members.most_common(_LISTED),
            }
        )
    return None
