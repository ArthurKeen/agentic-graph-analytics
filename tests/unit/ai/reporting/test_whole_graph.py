"""What a report says about the whole graph comes from all results (NFR-19).

A report is given 1,000 rows at most, and the LLM 10 of them.
"""

from datetime import datetime
from unittest.mock import create_autospec

import pytest
from arango.aql import AQL
from arango.database import StandardDatabase
from arango.exceptions import ArangoClientError

from graph_analytics_ai.ai.execution.executor import AnalysisExecutor
from graph_analytics_ai.ai.execution.models import (
    AnalysisJob,
    ExecutionResult,
    ExecutionStatus,
)
from graph_analytics_ai.ai.execution.totals import (
    GroupTotals,
    ScoreTotals,
    read_totals,
    totals_of_rows,
)
from graph_analytics_ai.ai.llm.base import LLMProvider, LLMResponse
from graph_analytics_ai.ai.reporting.chart_generator import ChartGenerator
from graph_analytics_ai.ai.reporting.generator import ReportGenerator
from graph_analytics_ai.ai.reporting.whole_graph import percent, rows_for_prompt

# 1,000 nodes that add up to 1. The report gets the 20 highest, which hold 20%.
ROWS = [
    {"id": f"Node/{i}", "source_name": f"metric {i}", "rank": 0.01} for i in range(20)
]
TOTALS = ScoreTotals(nodes=1000, total=1.0, lowest=0.0001, highest=[0.01] * 10)


def _result(totals=TOTALS, algorithm="pagerank", rows=ROWS, stored=1000):
    job = AnalysisJob(
        job_id="1",
        template_name="UC-1",
        algorithm=algorithm,
        status=ExecutionStatus.COMPLETED,
        submitted_at=datetime.now(),
        result_collection="uc_1_results",
        result_count=stored,
    )
    return ExecutionResult(job=job, success=True, results=rows, totals=totals)


def _report(result):
    return ReportGenerator(use_llm_interpretation=False).generate_report(result)


def _prompt(result):
    llm = create_autospec(LLMProvider, instance=True)
    llm.generate.return_value = create_autospec(LLMResponse, instance=True, content="")
    ReportGenerator(llm_provider=llm, enable_charts=False).generate_report(result)
    return llm.generate.call_args_list[0].args[0]


def test_findings_give_shares_of_the_whole_graph():
    titles = [i.title for i in _report(_result()).insights]
    assert "Top 5 Nodes Hold 5.0% of Total Influence" in titles
    assert "Leading Node Has 10.0x the Average Influence" in titles


def test_findings_name_the_leading_node():
    assert "'metric 0'" in " ".join(i.description for i in _report(_result()).insights)


def test_no_share_is_claimed_when_the_totals_are_unknown():
    result = _result(totals=None)
    assert not any("Influence" in i.title for i in _report(result).insights)
    assert "cumulative" not in ChartGenerator().generate_pagerank_charts(ROWS)


def test_metrics_are_those_of_all_results():
    metrics = _report(_result()).metrics
    assert metrics["total_results"] == 1000
    assert metrics["min_score"] == 0.0001
    assert metrics["avg_score"] == 0.001


def test_metrics_leave_out_what_the_rows_cannot_show():
    metrics = _report(_result(totals=None)).metrics
    assert metrics["max_score"] == 0.01
    assert "avg_score" not in metrics and "min_score" not in metrics


def test_metrics_use_the_rows_when_they_are_all_there_is():
    metrics = _report(_result(totals=None, stored=20)).metrics
    assert metrics["avg_score"] == pytest.approx(0.01)


def test_a_tiny_average_is_not_shown_as_zero():
    totals = ScoreTotals(nodes=3_099_773, total=1.0, lowest=2e-7, highest=[0.01] * 10)
    sections = {s.title: s.content for s in _report(_result(totals)).sections}
    assert "**avg_score:** 3.23e-07" in sections["2. Key Metrics"]


def test_the_llm_is_given_the_figures_for_the_whole_graph():
    prompt = _prompt(_result())
    assert "10 of 1,000 results are shown" in prompt
    assert "Share held by the top 5 nodes: 5%" in prompt


def test_the_llm_is_told_not_to_work_out_shares_of_other_algorithms_either():
    rows = [{"id": "Node/1", "component": "Node/1"}] * 20
    prompt = _prompt(_result(totals=None, algorithm="wcc", rows=rows))
    assert "Never work it\nout from the results shown" in prompt
    assert "Figures for the Whole Graph" not in prompt


def test_the_chart_ends_at_the_share_the_rows_hold(monkeypatch):
    import plotly.graph_objects as go

    figures = []
    monkeypatch.setattr(go.Figure, "to_html", lambda fig, **_: figures.append(fig))
    ChartGenerator().generate_pagerank_charts(ROWS, totals=TOTALS)
    assert figures[2].data[0].y[-1] == pytest.approx(20.0)


def _db(rows=None, error=None):
    db = create_autospec(StandardDatabase, instance=True)
    db.aql = create_autospec(AQL, instance=True)
    db.aql.execute.return_value = iter(rows or [])
    db.aql.execute.side_effect = error
    return db


@pytest.mark.parametrize("algorithm", ["pagerank", "betweenness"])
def test_scores_are_added_up_over_all_nodes(algorithm):
    row = {"nodes": 3, "total": 1.0, "lowest": 0.1, "highest": [0.6, 0.3, 0.1]}
    totals = read_totals(_db([row]), "uc_1_results", algorithm)
    assert totals.share_of_highest(2) == pytest.approx(90.0)


@pytest.mark.parametrize("algorithm", ["wcc", "scc", "label_propagation"])
def test_groups_are_counted_over_all_nodes(algorithm):
    row = {"sizes": [[5, 1], [2, 3], [1, 4]], "largest": [["Node/a", 5]]}
    totals = read_totals(_db([row]), "uc_1_results", algorithm)
    assert (totals.nodes, totals.groups, totals.groups_of_one) == (15, 8, 4)


def test_no_figures_are_read_for_an_unknown_algorithm():
    db = _db()
    assert read_totals(db, "uc_1_results", "triangles") is None
    db.aql.execute.assert_not_called()


def test_a_result_without_values_has_no_totals():
    scores = {"nodes": 0, "total": 0, "lowest": None, "highest": []}
    assert read_totals(_db([scores]), "uc_1_results", "pagerank") is None
    groups = {"sizes": [], "largest": []}
    assert read_totals(_db([groups]), "uc_1_results", "wcc") is None


@pytest.mark.parametrize("algorithm", ["pagerank", "betweenness", "wcc", "scc"])
def test_no_rows_have_no_totals(algorithm):
    assert totals_of_rows([], algorithm) is None


def test_failing_to_read_the_totals_does_not_fail_the_analysis():
    executor = AnalysisExecutor.__new__(AnalysisExecutor)
    executor.db = _db(error=ArangoClientError("timed out"))
    assert executor._read_totals(_result().job) is None


# --------------------------------------------------------------------------- #
# Components and communities                                                   #
# --------------------------------------------------------------------------- #

# The figures of a real graph. The report got 1,000 rows of its largest components.
WCC = GroupTotals(
    sizes=[(3_091_396, 1), (18, 1), (3, 588), (2, 2346), (1, 35)],
    largest=[("Node/a", 3_091_396), ("Node/b", 18), ("Node/c", 3)],
)
SCC = GroupTotals(
    sizes=[(94_962, 1), (2, 133), (1, 3_004_497)],
    largest=[("Node/a", 94_962), ("Node/b", 2)],
)
MEMBERS = [
    {"id": f"Node/{g}{i}", "source_name": f"{g} member {i}", "component": f"Node/{g}"}
    for g in "abc"
    for i in range(20)
]


def _groups(totals, algorithm, rows=MEMBERS, stored=3_099_773):
    return _result(totals, algorithm=algorithm, rows=rows, stored=stored)


def _text(report):
    return " ".join(f"{i.title} {i.description}" for i in report.insights)


def test_component_findings_count_all_components():
    text = _text(_report(_groups(WCC, "wcc")))
    assert f"Found {WCC.groups:,} Connected Components" in text
    assert "3,091,396 nodes" in text
    assert "35 Isolated Nodes" in text


def test_scc_findings_say_how_many_groups_are_circular():
    text = _text(_report(_groups(SCC, "scc")))
    assert "134 Groups of Nodes in Circular Relationships" in text
    assert "The largest has 94,962 nodes" in text
    assert "a member 0" in text


def test_scc_findings_say_when_nothing_is_circular():
    rows = [{"id": f"Node/{i}", "component": f"Node/{i}"} for i in range(5)]
    report = _report(_groups(None, "scc", rows=rows, stored=5))
    assert [i.title for i in report.insights] == ["No Circular Relationships Found"]


@pytest.mark.parametrize(
    "groups,title", [(1, "Found 1 Community"), (2, "Found 2 Communities")]
)
def test_community_findings_count_all_communities(groups, title):
    totals = GroupTotals(sizes=[(10, groups)], largest=[("Node/a", 10)])
    report = _report(_groups(totals, "label_propagation"))
    assert title in report.insights[0].title


@pytest.mark.parametrize(
    "algorithm", ["pagerank", "betweenness", "wcc", "scc", "label_propagation"]
)
def test_some_rows_alone_support_no_claim_about_the_graph(algorithm):
    """Industry detectors count rows too, so they have to stay out of it."""
    rows = [
        {
            "id": f"Node/{i}",
            "rank": 0.9 if i == 0 else 0.001,
            "centrality": 0.1,
            "component": i,
            "community": i,
        }
        for i in range(50)
    ]
    result = _groups(None, algorithm, rows=rows, stored=5000)
    generator = ReportGenerator(use_llm_interpretation=False, industry="adtech")
    report = generator.generate_report(result)
    assert report.insights == []
    assert "groups" not in report.metrics
    assert not {"top_components", "top_communities"} & set(report.metadata["charts"])


def test_rows_are_counted_when_they_are_all_the_results():
    rows = [{"id": str(i), "component": i // 2} for i in range(10)]
    metrics = _report(_groups(None, "wcc", rows=rows, stored=10)).metrics
    assert (metrics["groups"], metrics["largest_group_share"]) == (5, "20%")


def test_the_llm_is_given_the_counts_of_all_components():
    prompt = _prompt(_groups(SCC, "scc"))
    assert "(components of 2 or more nodes): 134" in prompt
    assert "Nodes in no circular relationship: 3,004,497 (96.93%)" in prompt
    assert "1. 94,962 nodes (3.064% of all nodes), for example: a member 0" in prompt


def test_the_llm_sees_nodes_of_every_large_group():
    shown = rows_for_prompt("scc", MEMBERS, SCC)
    assert len(shown) == 10
    assert {r["component"] for r in shown} == {"Node/a", "Node/b", "Node/c"}


def test_the_largest_groups_replace_the_table_of_scores():
    sections = {s.title: s.content for s in _report(_groups(WCC, "wcc")).sections}
    table = sections["5. Largest Components"]
    assert "| 1 | 3,091,396 | 99.79% | a member 0, a member 1" in table
    assert "N/A" not in table


def test_the_table_of_scores_names_the_nodes():
    sections = {s.title: s.content for s in _report(_result()).sections}
    assert "| 1 | metric 0 | 0.010000 |" in sections["5. Top Results"]


def test_a_name_cannot_break_the_table():
    rows = [{"id": "Node/1", "source_name": "a|b\nc", "rank": 0.5}]
    sections = _report(_result(rows=rows)).sections
    assert sections[-1].content.splitlines()[-1] == "| 1 | a/b c | 0.500000 |"


@pytest.mark.parametrize("algorithm", ["wcc", "scc", "label_propagation"])
def test_group_charts_show_all_groups(monkeypatch, algorithm):
    import plotly.graph_objects as go

    figures = []
    monkeypatch.setattr(go.Figure, "to_html", lambda fig, **_: figures.append(fig))
    charts = ChartGenerator()
    getattr(charts, f"generate_{algorithm}_charts")(MEMBERS, totals=WCC)
    assert figures[0].data[0].y[0] == 3_091_396
    assert sum(figures[1].data[0].y) == WCC.groups
    if algorithm != "label_propagation":
        assert sum(figures[2].data[0].values) == WCC.nodes


# --------------------------------------------------------------------------- #
# Comparisons are worked out for the LLM                                       #
# --------------------------------------------------------------------------- #


def test_the_llm_is_given_the_comparisons_between_scores():
    """It called 0.0207 against 0.00935 "45% higher"."""
    totals = ScoreTotals(
        nodes=3_099_773, total=1.0, lowest=2e-7, highest=[0.0207, 0.00935]
    )
    rows = [{"id": "Node/1", "rank": 0.0207}, {"id": "Node/2", "rank": 0.00935}]
    first, second = rows_for_prompt("pagerank", rows, totals)
    assert first["higher_than_next"] == "121.4%"
    assert first["compared_with_average"] == "64,165x"
    assert first["share_of_total"] == "2.07%"
    assert "higher_than_next" not in second


def test_the_last_row_shown_is_compared_with_one_that_is_not():
    assert "higher_than_next" in rows_for_prompt("pagerank", ROWS, TOTALS)[-1]
    assert len(rows_for_prompt("pagerank", ROWS, TOTALS)) == 10


def test_the_llm_is_told_to_do_no_arithmetic():
    assert "Do no arithmetic." in _prompt(_result())


@pytest.mark.parametrize(
    "share,shown",
    [
        (0, "0%"),
        (0.0000323, "under 0.001%"),
        (0.53, "0.53%"),
        (5, "5%"),
        (99.73, "99.73%"),
        (99.999, "over 99.99%"),
        (100, "100%"),
        (25_000, "25,000%"),
    ],
)
def test_a_percentage_never_rounds_to_nothing_or_everything(share, shown):
    assert percent(share) == shown
