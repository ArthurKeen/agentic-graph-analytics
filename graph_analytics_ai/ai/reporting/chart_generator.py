"""
Chart generator for analysis reports.

Creates interactive visualizations using Plotly for different graph algorithms.
"""

from itertools import accumulate
from typing import List, Dict, Any, Optional
import logging

from ..execution.totals import GroupTotals, ScoreTotals, totals_of_rows

try:
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    PLOTLY_AVAILABLE = True
except ImportError:
    PLOTLY_AVAILABLE = False
    logging.warning("Plotly not available. Install with: pip install plotly")


class ChartGenerator:
    """
    Generates interactive charts for graph analysis results.

    Uses Plotly to create professional, interactive visualizations
    tailored to each graph algorithm's output.

    Example:
        >>> from graph_analytics_ai.ai.reporting import ChartGenerator
        >>>
        >>> generator = ChartGenerator()
        >>> chart_html = generator.generate_wcc_charts(results)
        >>>
        >>> # Embed in report
        >>> with open('report.html', 'w') as f:
        ...     f.write(chart_html)
    """

    def __init__(self, theme: str = "plotly_white"):
        """
        Initialize chart generator.

        Args:
            theme: Plotly theme (plotly, plotly_white, plotly_dark, etc.)
        """
        if not PLOTLY_AVAILABLE:
            raise ImportError(
                "Plotly is required for chart generation. Install with: pip install plotly"
            )

        self.theme = theme
        self.logger = logging.getLogger(__name__)

    def generate_pagerank_charts(
        self,
        results: List[Dict[str, Any]],
        top_n: int = 20,
        totals: Optional[ScoreTotals] = None,
    ) -> Dict[str, str]:
        """
        Generate charts for PageRank results.

        Creates:
        - Top influencers bar chart
        - Rank distribution histogram
        - Share of influence held by the top nodes, if ``totals`` is given

        Args:
            results: List of PageRank results with 'rank' field
            top_n: Number of top nodes to show
            totals: The score over all nodes

        Returns:
            Dictionary with chart HTML strings
        """
        charts = {}

        # Extract ranks
        ranks = [r.get("rank", 0) for r in results if "rank" in r]
        if not ranks:
            self.logger.warning("No rank data found in results")
            return charts

        # Chart 1: Top Influencers
        top_results = sorted(results, key=lambda x: x.get("rank", 0), reverse=True)[
            :top_n
        ]

        fig1 = go.Figure()
        fig1.add_trace(
            go.Bar(
                x=[
                    self._format_node_id(r.get("_key", r.get("id", f"Node {i}")))
                    for i, r in enumerate(top_results)
                ],
                y=[r.get("rank", 0) for r in top_results],
                text=[f"{r.get('rank', 0):.6f}" for r in top_results],
                textposition="auto",
                marker_color="rgb(55, 83, 109)",
                hovertemplate="<b>%{x}</b><br>PageRank: %{y:.6f}<extra></extra>",
            )
        )

        fig1.update_layout(
            title=f"Top {top_n} Most Influential Nodes",
            xaxis_title="Node",
            yaxis_title="PageRank Score",
            template=self.theme,
            height=500,
            showlegend=False,
        )

        fig1.update_xaxes(tickangle=45)
        charts["top_influencers"] = fig1.to_html(
            include_plotlyjs="cdn", div_id="pagerank-top"
        )

        # Chart 2: Distribution
        fig2 = go.Figure()
        fig2.add_trace(
            go.Histogram(
                x=ranks,
                nbinsx=50,
                marker_color="rgb(26, 118, 255)",
                hovertemplate="Rank Range: %{x}<br>Count: %{y}<extra></extra>",
            )
        )

        fig2.update_layout(
            title=(
                f"PageRank Distribution of the Top {len(ranks):,} Nodes"
                if totals and totals.nodes > len(ranks)
                else "PageRank Distribution"
            ),
            xaxis_title="PageRank Score",
            yaxis_title="Number of Nodes",
            template=self.theme,
            height=400,
            showlegend=False,
        )

        # Use log scale if distribution is very skewed
        if len(ranks) > 100:
            fig2.update_xaxes(type="log", title="PageRank Score (log scale)")

        charts["distribution"] = fig2.to_html(
            include_plotlyjs=False, div_id="pagerank-dist"
        )

        # Chart 3: Cumulative influence. Needs the score of all nodes: these rows are
        # the highest-ranked ones, so their own sum would make them 100% of it.
        if totals is None:
            return charts
        cumulative = [
            100 * held / totals.total
            for held in accumulate(sorted(ranks, reverse=True))
        ]

        fig3 = go.Figure()
        fig3.add_trace(
            go.Scatter(
                x=list(range(1, len(cumulative) + 1)),
                y=cumulative,
                mode="lines",
                line=dict(color="rgb(255, 127, 14)", width=2),
                fill="tozeroy",
                hovertemplate="Top %{x} nodes<br>Hold %{y:.2f}% of influence<extra></extra>",
            )
        )

        fig3.update_layout(
            title=f"Share of Influence Held by the Top Nodes (of {totals.nodes:,})",
            xaxis_title="Number of Top Nodes",
            yaxis_title="% of Total Influence",
            template=self.theme,
            height=400,
            showlegend=False,
        )

        charts["cumulative"] = fig3.to_html(
            include_plotlyjs=False, div_id="pagerank-cumulative"
        )

        return charts

    def generate_wcc_charts(
        self,
        results: List[Dict[str, Any]],
        top_n: int = 10,
        totals: Optional[GroupTotals] = None,
    ) -> Dict[str, str]:
        """
        Generate charts for Weakly Connected Components results.

        Creates:
        - Top N largest components
        - Component size distribution
        - Share of the nodes in the largest components

        Args:
            results: List of WCC results with 'component' field
            top_n: Number of top components to show, 20 at most
            totals: How all nodes divide into components. Without it, ``results``
                must be all there are

        Returns:
            Dictionary with chart HTML strings
        """
        return self._component_charts("wcc", results, top_n, totals)

    def _component_charts(
        self,
        algorithm: str,
        results: List[Dict[str, Any]],
        top_n: int,
        totals: Optional[GroupTotals],
    ) -> Dict[str, str]:
        totals = totals or totals_of_rows(results, algorithm)
        if not isinstance(totals, GroupTotals):
            self.logger.warning("No component data found in results")
            return {}
        return {
            "top_components": self._largest_groups_chart(
                totals, top_n, "Component", "steelblue", f"{algorithm}-top"
            ),
            "size_distribution": self._group_sizes_chart(
                totals, "Component", "rgb(26, 118, 255)", f"{algorithm}-dist"
            ),
            "connectivity": self._group_shares_chart(
                totals, f"{algorithm}-connectivity"
            ),
        }

    def _largest_groups_chart(
        self, totals: GroupTotals, top_n: int, name: str, color: str, div_id: str
    ) -> str:
        """Bar chart of the largest components or communities."""
        largest = totals.largest[:top_n]
        fig = go.Figure(
            go.Bar(
                x=[f"{name} {i}" for i in range(1, len(largest) + 1)],
                y=[size for _, size in largest],
                text=[f"{size:,}" for _, size in largest],
                textposition="auto",
                marker_color=color,
                customdata=[self._format_node_id(str(group)) for group, _ in largest],
                hovertemplate="<b>%{x}</b><br>Size: %{y:,} nodes<br>"
                "ID: %{customdata}<extra></extra>",
            )
        )
        plural = self._plural(name)
        fig.update_layout(
            title=(
                f"{len(largest)} Largest of {totals.groups:,} {plural}"
                if totals.groups > len(largest)
                else f"{plural} by Size"
            ),
            xaxis_title=f"{name} Rank",
            yaxis_title="Number of Nodes",
            template=self.theme,
            height=500,
            showlegend=False,
        )
        return fig.to_html(include_plotlyjs="cdn", div_id=div_id)

    def _group_sizes_chart(
        self, totals: GroupTotals, name: str, color: str, div_id: str
    ) -> str:
        """How many components or communities there are of each size."""
        plural = self._plural(name)
        fig = go.Figure(
            go.Scatter(
                x=[size for size, _ in totals.sizes],
                y=[groups for _, groups in totals.sizes],
                mode="markers",
                marker=dict(color=color, size=9),
                hovertemplate="Size: %{x:,} nodes<br>"
                f"{plural}: %{{y:,}}<extra></extra>",
            )
        )
        fig.update_layout(
            title=f"{name} Size Distribution",
            xaxis_title=f"{name} Size (nodes)",
            yaxis_title=f"Number of {plural}",
            template=self.theme,
            height=400,
            showlegend=False,
        )
        # Sizes often run from 1 to millions
        if totals.largest_size > 100 * totals.sizes[-1][0]:
            fig.update_xaxes(type="log")
            fig.update_yaxes(type="log")
        return fig.to_html(include_plotlyjs=False, div_id=div_id)

    def _group_shares_chart(self, totals: GroupTotals, div_id: str) -> str:
        """Donut chart of the nodes in the 5 largest components and in the rest."""
        largest = totals.largest[:5]
        sizes = [size for _, size in largest]
        labels = [
            f"Component {i}<br>({size:,} nodes)" for i, size in enumerate(sizes, 1)
        ]
        rest = totals.nodes - sum(sizes)
        if rest:
            sizes.append(rest)
            labels.append(
                f"Other {totals.groups - len(largest):,}<br>Components"
                f"<br>({rest:,} nodes)"
            )
        fig = go.Figure(
            go.Pie(
                labels=labels,
                values=sizes,
                hole=0.6,
                marker=dict(
                    colors=[
                        "rgb(55, 83, 109)",
                        "rgb(26, 118, 255)",
                        "rgb(255, 127, 14)",
                        "rgb(44, 160, 44)",
                        "rgb(214, 39, 40)",
                        "rgb(148, 103, 189)",
                    ]
                ),
                # The labels of slices too thin to see would cover each other. The
                # legend names them.
                texttemplate=[
                    "%{percent}" if totals.share(size) >= 1 else "" for size in sizes
                ],
                hovertemplate="<b>%{label}</b><br>%{value:,} nodes<br>%{percent}<extra></extra>",
            )
        )
        fig.update_layout(
            title="Network Connectivity Overview",
            template=self.theme,
            height=500,
            showlegend=True,
            annotations=[
                dict(
                    text=f"{totals.groups:,}<br>Components",
                    x=0.5,
                    y=0.5,
                    font_size=16,
                    showarrow=False,
                )
            ],
        )
        return fig.to_html(include_plotlyjs=False, div_id=div_id)

    @staticmethod
    def _plural(name: str) -> str:
        return {"Component": "Components", "Community": "Communities"}[name]

    def generate_betweenness_charts(
        self,
        results: List[Dict[str, Any]],
        top_n: int = 20,
        totals: Optional[ScoreTotals] = None,
    ) -> Dict[str, str]:
        """
        Generate charts for Betweenness Centrality results.

        Creates:
        - Top bridge nodes bar chart
        - Betweenness distribution

        Args:
            results: List of betweenness results with 'centrality' or 'betweenness' field
            top_n: Number of top nodes to show
            totals: The score over all nodes

        Returns:
            Dictionary with chart HTML strings
        """
        charts = {}

        # Extract betweenness values (try both field names)
        betweenness_values = []
        for r in results:
            value = r.get("centrality", r.get("betweenness", 0))
            betweenness_values.append(value)

        if not betweenness_values or all(v == 0 for v in betweenness_values):
            self.logger.warning("No betweenness data found in results")
            return charts

        # Chart 1: Top Bridge Nodes
        # Create list with original index for sorting
        results_with_values = [
            (r, r.get("centrality", r.get("betweenness", 0))) for r in results
        ]
        top_results = sorted(results_with_values, key=lambda x: x[1], reverse=True)[
            :top_n
        ]

        fig1 = go.Figure()
        fig1.add_trace(
            go.Bar(
                x=[
                    self._format_node_id(r.get("_key", r.get("id", f"Node {i}")))
                    for i, (r, _) in enumerate(top_results)
                ],
                y=[value for _, value in top_results],
                text=[f"{value:.4f}" for _, value in top_results],
                textposition="auto",
                marker_color="rgb(214, 39, 40)",
                hovertemplate="<b>%{x}</b><br>Betweenness: %{y:.6f}<extra></extra>",
            )
        )

        fig1.update_layout(
            title=f"Top {top_n} Bridge Nodes (Critical for Network Flow)",
            xaxis_title="Node",
            yaxis_title="Betweenness Centrality",
            template=self.theme,
            height=500,
            showlegend=False,
        )

        fig1.update_xaxes(tickangle=45)
        charts["top_bridges"] = fig1.to_html(
            include_plotlyjs="cdn", div_id="betweenness-top"
        )

        # Chart 2: Distribution
        fig2 = go.Figure()
        fig2.add_trace(
            go.Histogram(
                x=betweenness_values,
                nbinsx=50,
                marker_color="rgb(255, 127, 14)",
                hovertemplate="Betweenness Range: %{x}<br>Count: %{y}<extra></extra>",
            )
        )

        fig2.update_layout(
            title=(
                "Betweenness Centrality Distribution of the Top "
                f"{len(betweenness_values):,} Nodes"
                if totals and totals.nodes > len(betweenness_values)
                else "Betweenness Centrality Distribution"
            ),
            xaxis_title="Betweenness Score",
            yaxis_title="Number of Nodes",
            template=self.theme,
            height=400,
            showlegend=False,
        )

        # Use log scale if very skewed
        if len(betweenness_values) > 100:
            non_zero_values = [v for v in betweenness_values if v > 0]
            if non_zero_values:
                fig2.update_xaxes(type="log")

        charts["distribution"] = fig2.to_html(
            include_plotlyjs=False, div_id="betweenness-dist"
        )

        return charts

    def generate_label_propagation_charts(
        self,
        results: List[Dict[str, Any]],
        top_n: int = 10,
        totals: Optional[GroupTotals] = None,
    ) -> Dict[str, str]:
        """
        Generate charts for Label Propagation (community detection) results.

        Creates:
        - Top N communities
        - Community size distribution

        Args:
            results: List of results with 'community' field
            top_n: Number of top communities to show, 20 at most
            totals: How all nodes divide into communities. Without it, ``results``
                must be all there are

        Returns:
            Dictionary with chart HTML strings
        """
        totals = totals or totals_of_rows(results, "label_propagation")
        if not isinstance(totals, GroupTotals):
            self.logger.warning("No community data found in results")
            return {}
        return {
            "top_communities": self._largest_groups_chart(
                totals, top_n, "Community", "rgb(44, 160, 44)", "community-top"
            ),
            "size_distribution": self._group_sizes_chart(
                totals, "Community", "rgb(148, 103, 189)", "community-dist"
            ),
        }

    def generate_scc_charts(
        self,
        results: List[Dict[str, Any]],
        top_n: int = 10,
        totals: Optional[GroupTotals] = None,
    ) -> Dict[str, str]:
        """
        Generate charts for Strongly Connected Components results.

        The same charts as ``generate_wcc_charts``, with the same arguments.
        """
        return self._component_charts("scc", results, top_n, totals)

    def generate_combined_summary(
        self, algorithm: str, total_nodes: int, key_metrics: Dict[str, Any]
    ) -> str:
        """
        Generate a summary metrics card/chart.

        Args:
            algorithm: Algorithm name
            total_nodes: Total nodes processed
            key_metrics: Dictionary of key metrics

        Returns:
            HTML string with metrics card
        """
        fig = go.Figure()

        # Create indicator/gauge charts for key metrics
        metrics_list = []
        for metric_name, metric_value in key_metrics.items():
            if isinstance(metric_value, (int, float)):
                metrics_list.append((metric_name, metric_value))

        if not metrics_list:
            return ""

        # Create subplots for each metric
        fig = make_subplots(
            rows=1,
            cols=len(metrics_list),
            subplot_titles=[name for name, _ in metrics_list],
            specs=[[{"type": "indicator"}] * len(metrics_list)],
        )

        for i, (name, value) in enumerate(metrics_list, 1):
            fig.add_trace(
                go.Indicator(
                    mode="number",
                    value=value,
                    title={"text": name},
                    number={"font": {"size": 40}},
                ),
                row=1,
                col=i,
            )

        fig.update_layout(height=200, template=self.theme, showlegend=False)

        return fig.to_html(include_plotlyjs=False, div_id="metrics-summary")

    def _format_node_id(self, node_id: str, max_length: int = 20) -> str:
        """
        Format node ID for display (truncate if too long).

        Args:
            node_id: Node identifier
            max_length: Maximum length before truncation

        Returns:
            Formatted node ID
        """
        if not isinstance(node_id, str):
            node_id = str(node_id)

        if len(node_id) <= max_length:
            return node_id

        # Truncate and add ellipsis
        return node_id[: max_length - 3] + "..."


def is_plotly_available() -> bool:
    """Check if Plotly is available."""
    return PLOTLY_AVAILABLE
