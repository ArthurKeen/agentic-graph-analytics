"use client";

import { useEffect, useRef, useState } from "react";
import type { MouseEvent } from "react";
import {
  algorithmName,
  executionDurationMs,
  formatDuration,
  isActiveRun,
  reportTitle,
  runFindings,
  runTiming,
  sentenceCase
} from "@/lib/runView";
import type { Finding } from "@/lib/runView";
import type {
  AnalysisExecution,
  ReportBundle,
  WorkflowArtifactRef,
  WorkflowDAGNode,
  WorkflowDAGView,
  WorkflowRunStatusView
} from "@/lib/product-api/types";
import { ChevronRightIcon, FileTextIcon } from "./icons";
import { Fact, RunSteps, Time } from "./RunSteps";
import { StatusBadge } from "./StatusBadge";

const FINDINGS_SHOWN = 5;

export interface RunCanvasProps {
  dagView: WorkflowDAGView;
  /** Supervisor snapshot, polled for agentic runs (FR-31a). */
  runStatus: WorkflowRunStatusView | null;
  /** Graph the run analysed. */
  target?: string;
  reports: ReportBundle[];
  executions: AnalysisExecution[];
  openStepId: string | null;
  recoveryActions: string[];
  canOpenArtifact?: (ref: WorkflowArtifactRef) => boolean;
  onOpenArtifact?: (ref: WorkflowArtifactRef) => void;
  onOpenReport: (reportId: string) => void;
  onToggleStep: (step: WorkflowDAGNode) => void;
  onRecoverStep: (step: WorkflowDAGNode) => void;
  onStepContextMenu: (step: WorkflowDAGNode, event: MouseEvent) => void;
}

/** One run: what it found, then how it got there.
 *
 * While a run is going there is nothing to read but the steps, so they take
 * the page. Once it ends they move aside for the results. */
export function RunCanvas({
  dagView,
  runStatus,
  target,
  reports,
  executions,
  openStepId,
  recoveryActions,
  canOpenArtifact,
  onOpenArtifact,
  onOpenReport,
  onToggleStep,
  onRecoverStep,
  onStepContextMenu
}: RunCanvasProps) {
  const now = useNow(dagView.status === "running");
  const timing = runTiming(dagView, runStatus, now);
  const findings = runFindings(reports);
  const isActive = isActiveRun(dagView.status);
  const isAgentic = ["agentic", "parallel_agentic"].includes(dagView.workflowMode);
  const errors = unique([...dagView.errors, ...(runStatus?.errors ?? [])]);
  const failedStep = dagView.nodes.find((node) => node.status === "failed");
  const hasResults = reports.length > 0 || executions.length > 0;

  return (
    <section
      className="run"
      aria-label="Workflow run"
      data-workflow-mode={dagView.workflowMode}
      data-layout={isActive || !hasResults ? "steps" : "results"}
    >
      <dl className="run-facts">
        <Fact label="Graph">{target}</Fact>
        <Fact label="Started">
          {timing.startedAt ? <Time value={timing.startedAt} /> : null}
        </Fact>
        <Fact label={isActive ? "Running for" : "Duration"}>
          {timing.durationMs !== null ? (
            <span suppressHydrationWarning>{formatDuration(timing.durationMs)}</span>
          ) : null}
        </Fact>
      </dl>

      {dagView.status === "failed" ? (
        <div className="alert" data-tone="danger" role="alert">
          <strong>
            {failedStep
              ? `Failed at ${sentenceCase(failedStep.label).toLowerCase()}`
              : "The run failed"}
          </strong>
          {(errors.length > 0 ? errors : failedStep?.errorMessages ?? []).map(
            (message, index) => (
              <p key={index}>{message}</p>
            )
          )}
        </div>
      ) : errors.length > 0 ? (
        <RunAlert tone="danger" title="Errors" messages={errors} />
      ) : null}
      {dagView.warnings.length > 0 ? (
        <RunAlert
          tone="warning"
          title="Finished with warnings"
          messages={unique(dagView.warnings)}
        />
      ) : null}

      <div className="run-body">
        {isActive || !(hasResults || dagView.status === "completed") ? null : (
          <div className="run-results">
            {findings.length > 0 ? (
              <Findings
                key={dagView.runId}
                findings={findings}
                showReport={reports.length > 1}
                onOpenReport={onOpenReport}
              />
            ) : null}
            {reports.length > 0 ? (
              <Reports reports={reports} onOpenReport={onOpenReport} />
            ) : dagView.status === "completed" ? (
              <p className="run-empty">This run finished without a report.</p>
            ) : null}
            {executions.length > 0 ? <Analyses executions={executions} /> : null}
          </div>
        )}
        <div className="run-side">
          <RunSteps
            dagView={dagView}
            now={now}
            openStepId={openStepId}
            recoveryActions={recoveryActions}
            canOpenArtifact={canOpenArtifact}
            onOpenArtifact={onOpenArtifact}
            onToggleStep={onToggleStep}
            onRecoverStep={isAgentic ? undefined : onRecoverStep}
            onStepContextMenu={onStepContextMenu}
          />
          <details className="run-details">
            <summary>Run details</summary>
            <dl className="facts">
              <Fact label="Run ID">
                <code>{dagView.runId}</code>
              </Fact>
              <Fact label="Mode">{sentenceCase(dagView.workflowMode)}</Fact>
              <Fact label="Executor">
                {runStatus?.executorKind === "inprocess"
                  ? "In process"
                  : runStatus?.executorKind}
              </Fact>
            </dl>
          </details>
        </div>
      </div>
    </section>
  );
}

function RunAlert({
  tone,
  title,
  messages
}: {
  tone: "danger" | "warning";
  title: string;
  messages: string[];
}) {
  return (
    <div className="alert" data-tone={tone} role="status">
      <strong>{title}</strong>
      {messages.map((message, index) => (
        <p key={index}>{message}</p>
      ))}
    </div>
  );
}

function Findings({
  findings,
  showReport,
  onOpenReport
}: {
  findings: Finding[];
  showReport: boolean;
  onOpenReport: (reportId: string) => void;
}) {
  const [showAll, setShowAll] = useState(false);
  const shown = showAll ? findings : findings.slice(0, FINDINGS_SHOWN);

  return (
    <section aria-label="Findings">
      <header className="run-section-head">
        <h3>Findings</h3>
      </header>
      <ol className="finding-list">
        {shown.map((finding) => (
          <li key={finding.id}>
            <button
              type="button"
              className="finding"
              onClick={(event) => {
                event.stopPropagation();
                onOpenReport(finding.reportId);
              }}
            >
              <span className="finding-title">{finding.title}</span>
              {finding.description ? (
                <span className="finding-text">{finding.description}</span>
              ) : null}
              <span className="finding-meta">
                {finding.confidence !== null ? (
                  <span>{Math.round(finding.confidence * 100)}% confidence</span>
                ) : null}
                {showReport ? <span>{finding.reportTitle}</span> : null}
              </span>
            </button>
          </li>
        ))}
      </ol>
      {findings.length > shown.length ? (
        <button
          type="button"
          className="button"
          onClick={(event) => {
            event.stopPropagation();
            setShowAll(true);
          }}
        >
          Show all {findings.length}
        </button>
      ) : null}
    </section>
  );
}

function Reports({
  reports,
  onOpenReport
}: {
  reports: ReportBundle[];
  onOpenReport: (reportId: string) => void;
}) {
  return (
    <section aria-label="Reports">
      <header className="run-section-head">
        <h3>{reports.length === 1 ? "Report" : "Reports"}</h3>
      </header>
      <ul className="report-links">
        {reports.map(({ manifest, charts }) => (
          <li key={manifest.reportId}>
            <button
              type="button"
              className="report-link"
              onClick={(event) => {
                event.stopPropagation();
                onOpenReport(manifest.reportId);
              }}
            >
              <FileTextIcon />
              <span className="report-link-title">{reportTitle(manifest.title)}</span>
              <span className="muted">
                {[
                  sentenceCase(manifest.status),
                  charts.length > 0
                    ? `${charts.length} chart${charts.length === 1 ? "" : "s"}`
                    : null
                ]
                  .filter(Boolean)
                  .join(", ")}
              </span>
              <ChevronRightIcon />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Analyses({ executions }: { executions: AnalysisExecution[] }) {
  return (
    <section aria-label="Analyses">
      <header className="run-section-head">
        <h3>Analyses</h3>
      </header>
      <div className="table-scroll">
        <table className="run-table">
          <thead>
            <tr>
              <th scope="col">Analysis</th>
              <th scope="col">Algorithm</th>
              <th scope="col">Status</th>
              <th scope="col" className="number">
                Results
              </th>
              <th scope="col" className="number">
                Time
              </th>
            </tr>
          </thead>
          <tbody>
            {executions.map((execution) => (
              <tr key={execution.analysisExecutionId}>
                <td>
                  {execution.templateName || algorithmName(execution.algorithm)}
                  {execution.errorMessage ? (
                    <span className="run-table-error">{execution.errorMessage}</span>
                  ) : null}
                </td>
                <td>{algorithmName(execution.algorithm)}</td>
                <td>
                  <StatusBadge status={execution.status} />
                </td>
                <td className="number">{execution.resultCount.toLocaleString("en-US")}</td>
                <td className="number">
                  {formatDuration(executionDurationMs(execution)) ?? "Not recorded"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** Placeholder with the run screen's own layout, so nothing jumps. */
export function RunSkeleton() {
  return (
    <div className="run-skeleton" role="status" aria-label="Loading run">
      {[72, 48, 60, 54, 66].map((width) => (
        <span key={width} style={{ width: `${width}%` }} />
      ))}
    </div>
  );
}

/** A run's rows in the analysis catalog, fetched again when it finishes. */
export function useRunExecutions(
  runId: string | null,
  status: string | undefined,
  load: (() => Promise<AnalysisExecution[]>) | undefined
): AnalysisExecution[] {
  const [loaded, setLoaded] = useState<{ runId: string; rows: AnalysisExecution[] } | null>(
    null
  );
  // The shell rebuilds this callback on every render.
  const loadRef = useRef(load);
  useEffect(() => {
    loadRef.current = load;
  });

  useEffect(() => {
    if (!runId || !status || isActiveRun(status) || !loadRef.current) {
      return;
    }
    let cancelled = false;
    loadRef
      .current()
      .then((rows) => {
        if (!cancelled) {
          setLoaded({ runId, rows: rows.filter((row) => row.runId === runId) });
        }
      })
      .catch(() => {
        // The findings and reports still stand without this table, and the
        // Analysis Catalog reports its own errors.
      });
    return () => {
      cancelled = true;
    };
  }, [runId, status]);

  return loaded && loaded.runId === runId ? loaded.rows : [];
}

/** The current time, ticking only while something on screen is counting. */
function useNow(isTicking: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!isTicking) {
      return;
    }
    setNow(Date.now());
    const interval = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(interval);
  }, [isTicking]);
  return now;
}

function unique(messages: string[]): string[] {
  return [...new Set(messages)];
}
