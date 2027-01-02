"""What a report says about the whole graph, from the figures about all results.

The LLM gets them in its prompt (``prompt_figures``, ``rows_for_prompt``) and repeats
them. Without an LLM, ``whole_graph_findings`` are the report's findings.
"""

from typing import Any, Dict, List, Optional, Tuple

from ...gae_orchestrator import ALGORITHM_RESULT_FIELDS
from ..execution.totals import GroupTotals, ScoreTotals, Totals
from .models import Insight, InsightType

Row = Dict[str, Any]

GROUP_NAMES = {
    "wcc": "Components",
    "scc": "Components",
    "label_propagation": "Communities",
}


def percent(share: float) -> str:
    """A percentage that never rounds a part to nothing or to everything."""
    if 0 < share < 0.001:
        return "under 0.001%"
    if 99.99 < share < 100:
        return "over 99.99%"
    if share >= 1000:
        return f"{share:,.0f}%"
    return f"{share:.2g}%" if share < 1 else f"{share:.4g}%"


def times(ratio: float) -> str:
    """A ratio with about three digits that mean something."""
    return f"{ratio:,.0f}x" if ratio >= 100 else f"{ratio:.3g}x"


def node_name(row: Row) -> str:
    """What to call a node in text: its name if it has one, else its ID."""
    return str(
        row.get("source_name") or row.get("id") or row.get("_key") or "unknown node"
    )


def examples(rows: List[Row], algorithm: str, group: Any, count: int = 5) -> str:
    """Names of some nodes in a group, or nothing if the rows hold none of them."""
    field = ALGORITHM_RESULT_FIELDS[algorithm]
    members = [node_name(r) for r in rows if r.get(field) == group]
    return ", ".join(list(dict.fromkeys(members))[:count])


# --------------------------------------------------------------------------- #
# For the LLM                                                                  #
# --------------------------------------------------------------------------- #


def prompt_figures(algorithm: str, totals: Totals, rows: List[Row]) -> str:
    """The figures about the whole graph, one to a line."""
    if isinstance(totals, ScoreTotals):
        lines = [
            f"Nodes with a score: {totals.nodes:,}",
            f"Average score: {totals.average:.4g}",
            "Share of the total score held by the top node: "
            + percent(totals.share_of_highest(1)),
            f"Share held by the top 5 nodes: {percent(totals.share_of_highest(5))}",
            f"Share held by the top 10 nodes: {percent(totals.share_of_highest(10))}",
        ]
        return "\n".join(lines)

    name = GROUP_NAMES[algorithm]
    alone = totals.groups_of_one
    lines = [f"Nodes: {totals.nodes:,}", f"{name}: {totals.groups:,}"]
    if algorithm == "scc":
        in_circles = totals.nodes - alone
        lines += [
            "Groups of nodes in circular relationships (components of 2 or more "
            f"nodes): {totals.groups - alone:,}",
            f"Nodes in such a group: {in_circles:,} "
            f"({percent(totals.share(in_circles))} of all nodes)",
            f"Nodes in no circular relationship: {alone:,} "
            f"({percent(totals.share(alone))})",
        ]
    else:
        lines += [
            f"{name} of 2 or more nodes: {totals.groups - alone:,}",
            f"{name} of one node: {alone:,} ({percent(totals.share(alone))} of all "
            "nodes)",
        ]
    lines.append(f"Largest {name.lower()}:")
    for number, (group, size) in enumerate(totals.largest[:10], 1):
        if size == 1:
            break
        some = examples(rows, algorithm, group)
        lines.append(
            f"{number}. {size:,} nodes ({percent(totals.share(size))} of all nodes)"
            + (f", for example: {some}" if some else "")
        )
    return "\n".join(lines)


def rows_for_prompt(
    algorithm: str, rows: List[Row], totals: Optional[Totals], count: int = 10
) -> List[Row]:
    """The rows the LLM sees.

    Scores come with the comparisons a report makes, worked out. Left to divide for
    itself, an LLM called a score 2.2 times as high "45% higher". Of groups it sees
    nodes from each of the largest, not ten from the largest one.
    """
    if isinstance(totals, ScoreTotals):
        return _with_comparisons(rows, ALGORITHM_RESULT_FIELDS[algorithm], totals)[
            :count
        ]
    if algorithm not in GROUP_NAMES:
        return rows[:count]

    by_group: Dict[Any, List[Row]] = {}
    for row in rows:
        by_group.setdefault(row.get(ALGORITHM_RESULT_FIELDS[algorithm]), []).append(row)
    chosen: List[Row] = []
    for turn in range(count):
        for members in by_group.values():
            if turn < len(members) and len(chosen) < count:
                chosen.append(members[turn])
    return chosen


def _with_comparisons(rows: List[Row], field: str, totals: ScoreTotals) -> List[Row]:
    ranked = sorted(
        (r for r in rows if isinstance(r.get(field), (int, float))),
        key=lambda r: r[field],
        reverse=True,
    )
    compared = []
    for place, row in enumerate(ranked):
        score = row[field]
        row = {
            **row,
            "compared_with_average": times(score / totals.average),
            "share_of_total": percent(score / totals.total * 100),
        }
        following = ranked[place + 1][field] if place + 1 < len(ranked) else 0
        if following > 0:
            row["higher_than_next"] = percent((score / following - 1) * 100)
        compared.append(row)
    return compared


# --------------------------------------------------------------------------- #
# Findings without an LLM                                                      #
# --------------------------------------------------------------------------- #


def whole_graph_findings(
    algorithm: str, rows: List[Row], totals: Optional[Totals]
) -> List[Insight]:
    """Findings about the whole graph. None without the figures to base them on."""
    if isinstance(totals, ScoreTotals):
        return _score_findings(algorithm, rows, totals)
    if isinstance(totals, GroupTotals):
        if algorithm == "scc":
            return _circle_findings(rows, totals)
        return _group_findings(algorithm, rows, totals)
    return []


def _score_findings(
    algorithm: str, rows: List[Row], totals: ScoreTotals
) -> List[Insight]:
    field = ALGORITHM_RESULT_FIELDS[algorithm]
    ranked = [r for r in rows if isinstance(r.get(field), (int, float))]
    if not ranked:
        return []
    is_bridge = algorithm == "betweenness"
    measure = "Betweenness" if is_bridge else "Influence"
    score_name = "betweenness" if is_bridge else "PageRank"

    findings = []
    if totals.nodes >= 5:
        share = totals.share_of_highest(5)
        few = share > 50
        findings.append(
            Insight(
                title=f"Top 5 Nodes Hold {share:.1f}% of Total {measure}",
                description=(
                    f"Of all {totals.nodes:,} nodes, the 5 highest-ranked hold "
                    f"{share:.1f}% of the total {score_name} score. "
                    + (
                        "A few nodes dominate."
                        if few
                        else f"{measure} is spread over many nodes."
                    )
                ),
                insight_type=InsightType.PATTERN,
                confidence=0.90,
                supporting_data={
                    "top_5_pct": share,
                    "total_score": totals.total,
                    "nodes": totals.nodes,
                },
                business_impact=(
                    f"Focus on the top 5 nodes. They hold most of the {measure.lower()}."
                    if few
                    else f"Look beyond the top 5 nodes. Most {measure.lower()} is "
                    "elsewhere."
                ),
            )
        )

    top_node = max(ranked, key=lambda r: r[field])
    multiplier = top_node[field] / totals.average
    findings.append(
        Insight(
            title=(
                f"Leading {'Bridge ' if is_bridge else ''}Node Has {multiplier:,.1f}x "
                f"the Average {measure}"
            ),
            description=(
                f"'{node_name(top_node)}' has a {score_name} score of "
                f"{top_node[field]:.6f}. The average over all {totals.nodes:,} "
                f"nodes is {totals.average:.3g}."
            ),
            insight_type=InsightType.KEY_FINDING,
            confidence=0.95,
            supporting_data={"top_node": top_node, "multiplier": multiplier},
            business_impact=(
                "Check what would happen without this node. More of the shortest "
                "paths between other nodes run through it than through any other."
                if is_bridge
                else "Check what depends on this node first. A change to it reaches "
                "more of the graph than a change to any other."
            ),
        )
    )
    return findings


def _for_example(rows: List[Row], algorithm: str, totals: GroupTotals) -> str:
    some = examples(rows, algorithm, totals.largest[0][0])
    return f" It includes {some}." if some else ""


def _group_data(totals: GroupTotals) -> Dict[str, Any]:
    return {
        "nodes": totals.nodes,
        "groups": totals.groups,
        "groups_of_one": totals.groups_of_one,
        "largest": totals.largest_size,
    }


def _group_findings(
    algorithm: str, rows: List[Row], totals: GroupTotals
) -> List[Insight]:
    """Connected components and communities."""
    connected = algorithm == "wcc"
    one, many = (
        ("Connected Component", "Connected Components")
        if connected
        else ("Community", "Communities")
    )
    name = one if totals.groups == 1 else many
    share = totals.share(totals.largest_size)
    findings = [
        Insight(
            title=f"Found {totals.groups:,} {name} Across {totals.nodes:,} Nodes",
            description=(
                f"The largest has {totals.largest_size:,} nodes, which is "
                f"{percent(share)} of all {totals.nodes:,}."
                + _for_example(rows, algorithm, totals)
            ),
            insight_type=InsightType.PATTERN,
            confidence=0.95,
            supporting_data=_group_data(totals),
            business_impact=(
                (
                    "Most of the graph is connected, so an analysis that follows "
                    "relationships can reach most of it."
                    if share > 50
                    else "The graph is in separate parts. An analysis that follows "
                    "relationships stays within one of them."
                )
                if connected
                else (
                    "One community holds most nodes. Look inside it for structure."
                    if share > 50
                    else "No community holds most nodes. Compare the largest ones."
                )
            ),
        )
    ]
    alone = totals.groups_of_one
    if connected and alone and totals.groups > 1:
        findings.append(
            Insight(
                title=f"{alone:,} Isolated Nodes ({percent(totals.share(alone))} of All)",
                description=(
                    f"Of all {totals.nodes:,} nodes, {alone:,} have no relationship "
                    "to another node in this analysis."
                ),
                insight_type=(
                    InsightType.ANOMALY
                    if totals.share(alone) > 5
                    else InsightType.PATTERN
                ),
                confidence=0.92,
                supporting_data=_group_data(totals),
                business_impact="Check whether their relationships are missing from the data.",
            )
        )
    return findings


def _circle_findings(rows: List[Row], totals: GroupTotals) -> List[Insight]:
    """Strongly connected components: nodes that can all reach each other."""
    alone = totals.groups_of_one
    circles = totals.groups - alone
    in_circles = totals.nodes - alone
    if not circles:
        return [
            Insight(
                title="No Circular Relationships Found",
                description=(
                    f"No two of the {totals.nodes:,} nodes can reach each other in "
                    "both directions."
                ),
                insight_type=InsightType.KEY_FINDING,
                confidence=0.95,
                supporting_data=_group_data(totals),
                business_impact="The relationships form a hierarchy or a sequence.",
            )
        ]
    return [
        Insight(
            title=(
                f"{circles:,} Group{'' if circles == 1 else 's'} of Nodes in "
                "Circular Relationships"
            ),
            description=(
                f"In each group, every node can reach every other. Together they hold "
                f"{in_circles:,} of all {totals.nodes:,} nodes "
                f"({percent(totals.share(in_circles))}). The largest has "
                f"{totals.largest_size:,} nodes." + _for_example(rows, "scc", totals)
            ),
            insight_type=InsightType.PATTERN,
            confidence=0.95,
            supporting_data=_group_data(totals),
            business_impact=(
                "A change to one node in a group can come back to it through the "
                "others. Start with the largest group."
            ),
        )
    ]


# --------------------------------------------------------------------------- #
# Tables                                                                       #
# --------------------------------------------------------------------------- #


def _cell(text: Any) -> str:
    """Text for a table cell. The report views split at every "|", escaped or not."""
    return " ".join(str(text).replace("|", "/").split())


def results_table(
    algorithm: str, rows: List[Row], totals: Optional[Totals]
) -> Tuple[str, str]:
    """The title and the Markdown table of a report's last section."""
    if algorithm in GROUP_NAMES:
        name = GROUP_NAMES[algorithm]
        if isinstance(totals, GroupTotals):
            lines = [
                "| # | Nodes | Share of All Nodes | Some of Its Nodes |",
                "|---|-------|--------------------|-------------------|",
            ]
            for number, (group, size) in enumerate(totals.largest[:10], 1):
                lines.append(
                    f"| {number} | {size:,} | {percent(totals.share(size))} | "
                    f"{_cell(examples(rows, algorithm, group))} |"
                )
            return f"Largest {name}", "\n".join(lines)
        lines = [f"| Node | {name} ID |", "|------|------|"]
        field = ALGORITHM_RESULT_FIELDS[algorithm]
        lines += [
            f"| {_cell(node_name(r))} | {_cell(r.get(field))} |" for r in rows[:20]
        ]
        return "Some of the Results", "\n".join(lines)

    fields = [ALGORITHM_RESULT_FIELDS.get(algorithm)]
    fields += ["score", "rank", "centrality", "pagerank", "result", "value"]
    field = next((f for f in fields if f and rows and f in rows[0]), None)
    lines = ["| Rank | Node | Score |", "|------|------|-------|"]
    for number, row in enumerate(rows[:20], 1):
        score = row.get(field, "N/A") if field else "N/A"
        shown = f"{score:.6f}" if isinstance(score, float) else str(score)
        lines.append(f"| {number} | {_cell(node_name(row))} | {shown} |")
    return "Top Results", "\n".join(lines)
