"""Save the reports an agentic run wrote (FR-31, FR-40).

:class:`RunReportMixin` is mixed into ``ProductService``.

The runner returns its reports on the workflow state. Until this module existed
nothing copied them into the workspace, so a run started in the app finished
with its findings discarded: the only reports a user could open came from the
seed scripts.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from .models import (
    AnalysisExecution,
    ChartType,
    ReportManifest,
    ReportSectionType,
    create_audit_event,
    create_chart_spec,
    create_report_manifest,
    create_report_section,
)
from .repository import ProductRepository

_CHART_TITLES = {
    "top_influencers": "Top entities",
    "distribution": "Score distribution",
    "cumulative": "Cumulative influence",
    "top_components": "Largest components",
    "size_distribution": "Component sizes",
    "connectivity": "Connectivity",
}

# The generator numbers its section titles for a flat document ("3. Key
# Insights"). Here the order is a field of its own.
_SECTION_NUMBER = re.compile(r"^\d+\.\s*")
# Stored one record per finding instead, so the UI can rank and link them.
_STRUCTURED_SECTIONS = {"key insights", "recommendations"}


def _text(value: Any) -> str:
    """An enum-or-string field as plain text."""

    return str(getattr(value, "value", value) or "").strip()


def _insight_content(insight: Any) -> Dict[str, Any]:
    description = _text(getattr(insight, "description", ""))
    impact = _text(getattr(insight, "business_impact", ""))
    return {
        # Complete on its own: exports render only this key.
        "text": (
            f"{description}\n\n**Business impact:** {impact}" if impact else description
        ),
        "description": description,
        "business_impact": impact,
        "confidence": getattr(insight, "confidence", None),
        "insight_type": _text(getattr(insight, "insight_type", "")),
    }


def _recommendation_content(recommendation: Any) -> Dict[str, Any]:
    description = _text(getattr(recommendation, "description", ""))
    impact = _text(getattr(recommendation, "expected_impact", ""))
    return {
        "text": (
            f"{description}\n\n**Expected impact:** {impact}" if impact else description
        ),
        "description": description,
        "expected_impact": impact,
        "priority": _text(getattr(recommendation, "priority", "")),
        "effort": _text(getattr(recommendation, "effort", "")),
    }


def _report_sections(
    report: Any,
) -> List[Tuple[ReportSectionType, str, Dict[str, Any]]]:
    """A generator report as ordered product sections: findings first."""

    summary: List[Tuple[ReportSectionType, str, Dict[str, Any]]] = []
    detail: List[Tuple[ReportSectionType, str, Dict[str, Any]]] = []
    for section in getattr(report, "sections", None) or []:
        title = _SECTION_NUMBER.sub("", _text(getattr(section, "title", "")))
        if title.lower() in _STRUCTURED_SECTIONS:
            continue
        content = {"text": _text(getattr(section, "content", ""))}
        if title.lower() == "discovery summary":
            summary.append((ReportSectionType.SUMMARY, title, content))
        else:
            detail.append((ReportSectionType.TEXT, title, content))

    insights = [
        (ReportSectionType.INSIGHT, _text(insight.title), _insight_content(insight))
        for insight in getattr(report, "insights", None) or []
    ]
    recommendations = [
        (
            ReportSectionType.RECOMMENDATION,
            _text(recommendation.title),
            _recommendation_content(recommendation),
        )
        for recommendation in getattr(report, "recommendations", None) or []
    ]
    return summary + insights + recommendations + detail


class RunReportMixin:
    """Copies a finished run's reports into the workspace."""

    # Supplied by ProductService.__init__. Annotation only.
    repository: ProductRepository

    def record_workflow_reports(self, run_id: str, state: Any) -> List[ReportManifest]:
        """Store ``state.reports`` as product reports linked to the run.

        Idempotent by GAE job ID, as ``record_workflow_analysis_executions``
        is, so a supervisor retry cannot duplicate a report. Call it after
        that method: the reports link to the executions it creates.
        """

        reports = list(getattr(state, "reports", None) or [])
        if not reports:
            return []

        run = self.repository.get_workflow_run(run_id)
        saved_job_ids = {
            manifest.metadata.get("gae_job_id")
            for manifest in self.repository.list_report_manifests(run.workspace_id)
            if manifest.run_id == run_id
        }
        executions: Dict[Optional[str], AnalysisExecution] = {
            execution.metadata.get("gae_job_id"): execution
            for execution in self.repository.list_analysis_executions(run.workspace_id)
            if execution.run_id == run_id and execution.metadata.get("gae_job_id")
        }

        recorded: List[ReportManifest] = []
        for report in reports:
            job_id = (getattr(report, "dataset_info", None) or {}).get("job_id")
            if job_id and job_id in saved_job_ids:
                continue
            recorded.append(self._store_report(run, report, executions.get(job_id)))
            saved_job_ids.add(job_id)

        if recorded:
            # Re-read: the executions step writes the same row.
            run = self.repository.get_workflow_run(run_id)
            run.report_ids = list(run.report_ids or []) + [
                manifest.report_id for manifest in recorded
            ]
            self.repository.update_workflow_run(run)
        return recorded

    def _store_report(
        self, run: Any, report: Any, execution: Optional[AnalysisExecution]
    ) -> ReportManifest:
        metadata = getattr(report, "metadata", None) or {}
        dataset = getattr(report, "dataset_info", None) or {}
        manifest = create_report_manifest(
            workspace_id=run.workspace_id,
            run_id=run.run_id,
            title=_text(getattr(report, "title", "")) or "Analysis report",
            summary=_text(getattr(report, "summary", "")),
            requirement_version_id=run.requirement_version_id,
            use_case_ids=(
                [execution.use_case_id] if execution and execution.use_case_id else []
            ),
            template_ids=(
                [execution.template_id] if execution and execution.template_id else []
            ),
            analysis_execution_ids=(
                [execution.analysis_execution_id] if execution else []
            ),
            result_collections=(
                [execution.results_location]
                if execution and execution.results_location
                else []
            ),
            metadata={
                "source": "agentic_run",
                "gae_job_id": dataset.get("job_id"),
                "algorithm": _text(getattr(report, "algorithm", "")),
                "risk_level": metadata.get("risk_level"),
            },
        )

        sections = [
            create_report_section(
                workspace_id=run.workspace_id,
                report_id=manifest.report_id,
                order=order,
                type=section_type,
                title=title,
                content=content,
            )
            for order, (section_type, title, content) in enumerate(
                _report_sections(report), 1
            )
        ]
        charts = [
            create_chart_spec(
                workspace_id=run.workspace_id,
                report_id=manifest.report_id,
                title=_CHART_TITLES.get(key, key.replace("_", " ").capitalize()),
                chart_type=ChartType.CUSTOM,
                data={"kind": "plotly_html", "html": chart_html},
                metadata={"source": "agentic_run", "chart_key": key},
            )
            for key, chart_html in (metadata.get("charts") or {}).items()
            if isinstance(chart_html, str) and chart_html.strip()
        ]
        manifest.section_ids = [section.section_id for section in sections]
        manifest.chart_ids = [chart.chart_id for chart in charts]

        # The manifest goes last. It is what lists a report, so a failure part
        # way through leaves nothing half-written for a user to open.
        for section in sections:
            self.repository.create_report_section(section)
        for chart in charts:
            self.repository.create_chart_spec(chart)
        self.repository.create_report_manifest(manifest)
        self.repository.create_audit_event(
            create_audit_event(
                workspace_id=run.workspace_id,
                actor="workflow-runner",
                action="create_report",
                target_type="report",
                target_id=manifest.report_id,
                metadata={"run_id": run.run_id},
            )
        )
        return manifest
