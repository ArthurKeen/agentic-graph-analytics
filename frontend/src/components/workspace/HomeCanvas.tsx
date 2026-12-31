"use client";

import { useState } from "react";
import type { FormEvent } from "react";
import {
  formatDuration,
  isActiveRun,
  newestFirst,
  runFindings,
  typicalRunMs
} from "@/lib/runView";
import { ACTION_HINTS, STATUS_HINTS, TERM_HINTS } from "@/lib/hints";
import type { ReportBundle, WorkspaceAsset } from "@/lib/product-api/types";
import type { ContextMenuItem } from "./contextMenus/types";
import { ChevronRightIcon, StatusIcon } from "./icons";
import { Findings, RunSkeleton } from "./RunCanvas";
import { rowDetail } from "./AssetExplorer";

const FINDINGS_SHOWN = 3;
const RUNS_SHOWN = 5;

/** Questions that fit any graph. The planner picks the algorithm by keyword and
 * runs PageRank when it knows none (`_named_use_case_type` in `use_cases.py`), so
 * check there that a question gets the analysis it asks for: PageRank, then WCC. */
const EXAMPLES = ["Which items matter most?", "Which clusters are cut off from the rest?"];

export interface HomeCanvasProps {
  status: "demo" | "loading" | "ready" | "error";
  graphName: string | null;
  runs: WorkspaceAsset[];
  reports: ReportBundle[];
  /** The database to read graphs from, once there is one. */
  connection: WorkspaceAsset | null;
  /** Ways to analyze other than asking a question. */
  otherModes: ContextMenuItem[];
  isStarting: boolean;
  errorMessage: string | null;
  onAsk: (question: string) => void;
  onOpenRun: (run: WorkspaceAsset) => void;
  onOpenReport: (reportId: string) => void;
  onCreateWorkspace: () => void;
  onConnectDatabase: () => void;
  onDiscoverGraph: (connection: WorkspaceAsset) => void;
}

/** The start page. Until there is a graph it says what to do next. After that
 * it leads with the question box, then what is running and what was found. */
export function HomeCanvas(props: HomeCanvasProps) {
  if (props.status === "loading") {
    return <RunSkeleton label="Loading workspace" />;
  }
  if (props.status === "error") {
    // The bar above says what went wrong and offers a retry. Setup steps here
    // would claim that the workspace is gone.
    return null;
  }
  return props.status === "demo" || !props.graphName ? (
    <SetupSteps {...props} />
  ) : (
    <Start {...props} graphName={props.graphName} />
  );
}

function SetupSteps({
  status,
  connection,
  onCreateWorkspace,
  onConnectDatabase,
  onDiscoverGraph
}: HomeCanvasProps) {
  const isDemo = status === "demo";
  const steps = [
    {
      title: "Create a workspace",
      detail: "Holds your databases, runs and reports.",
      action: "Create workspace",
      hint: ACTION_HINTS["create-workspace"],
      done: !isDemo,
      onSelect: onCreateWorkspace
    },
    {
      title: "Connect a database",
      detail: "The ArangoDB database that holds your graph.",
      action: "Connect database",
      hint: TERM_HINTS.connectDatabase,
      done: !isDemo && connection !== null,
      onSelect: onConnectDatabase
    },
    {
      title: "Choose a graph",
      detail: "Reads the database and lists its graphs.",
      action: "Discover graph",
      hint: ACTION_HINTS["discover-graph"],
      done: false,
      onSelect: () => connection && onDiscoverGraph(connection)
    },
    {
      title: "Ask a question",
      detail: "The answer comes back as a report.",
      action: null,
      hint: undefined,
      done: false,
      onSelect: () => undefined
    }
  ];
  const current = steps.findIndex((step) => !step.done);

  return (
    <div className="home">
      <h2 className="home-title">Set up your first analysis</h2>
      <ol className="setup-steps">
        {steps.map((step, index) => (
          <li
            key={step.title}
            data-state={step.done ? "done" : index === current ? "current" : "later"}
            aria-current={index === current ? "step" : undefined}
          >
            {step.done ? (
              <StatusIcon status="completed" />
            ) : (
              <span className="setup-number" aria-hidden="true">
                {index + 1}
              </span>
            )}
            <span className="setup-text">
              <strong>{step.title}</strong>
              <span className="muted">{step.done ? "Done" : step.detail}</span>
            </span>
            {index === current && step.action ? (
              <button
                type="button"
                className="button"
                data-primary="true"
                data-hint={step.hint}
                onClick={step.onSelect}
              >
                {step.action}
              </button>
            ) : null}
          </li>
        ))}
      </ol>
    </div>
  );
}

function Start({
  graphName,
  runs,
  reports,
  otherModes,
  isStarting,
  errorMessage,
  onAsk,
  onOpenRun,
  onOpenReport
}: HomeCanvasProps & { graphName: string }) {
  const [question, setQuestion] = useState("");
  const canAsk = question.trim().length > 0 && !isStarting;
  const recent = newestFirst(runs);
  const active = recent.filter((run) => isActiveRun(run.status) && run.startedAt);
  const typical = formatDuration(roundToMinute(typicalRunMs(runs)));

  // Only the newest run with something to say. Mixing runs would put an old
  // finding above a new one whenever it was more certain.
  const source = recent.find((run) => findingsOf(run, reports).length > 0);

  const ask = () => {
    if (canAsk) {
      onAsk(question.trim());
    }
  };

  return (
    <div className="home">
      {active.map((run) => (
        <button
          key={run.id}
          type="button"
          className="home-running"
          data-hint={STATUS_HINTS[run.status ?? "running"]}
          onClick={() => onOpenRun(run)}
        >
          <StatusIcon status="running" />
          <span className="home-run-text">
            <span className="home-row-title">{run.label}</span>
            <span suppressHydrationWarning>{rowDetail(run, false)}</span>
          </span>
          <ChevronRightIcon />
        </button>
      ))}

      <form
        className="home-ask"
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          ask();
        }}
      >
        <h2 className="home-title">
          <label htmlFor="home-question">What do you want to know about {graphName}?</label>
        </h2>
        <textarea
          id="home-question"
          rows={3}
          value={question}
          disabled={isStarting}
          placeholder="Type a question in your own words"
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
              event.preventDefault();
              ask();
            }
          }}
        />
        <div className="home-ask-row">
          <div className="home-examples" role="group" aria-label="Example questions">
            {EXAMPLES.map((example) => (
              <button
                key={example}
                type="button"
                className="chip"
                disabled={isStarting}
                data-hint="Put this question in the box. You can edit it first."
                onClick={() => {
                  setQuestion(example);
                  document.getElementById("home-question")?.focus();
                }}
              >
                {example}
              </button>
            ))}
          </div>
          <button
            type="submit"
            className="button"
            data-primary="true"
            data-hint={ACTION_HINTS["quick-analysis"]}
            disabled={!canAsk}
          >
            {isStarting ? "Starting" : "Get report"}
          </button>
        </div>
        {typical ? (
          <p className="muted home-typical">Recent runs took about {typical}.</p>
        ) : null}
        {errorMessage ? (
          <p className="error-text" role="alert">
            {errorMessage}
          </p>
        ) : null}
      </form>

      <section aria-label="Other ways to start" className="home-modes">
        <h3>No question yet?</h3>
        <ul className="report-links">
          {otherModes.map((mode) => (
            <li key={mode.id}>
              <button
                type="button"
                className="report-link home-mode"
                disabled={mode.disabled || isStarting}
                data-hint={ACTION_HINTS[mode.id]}
                onClick={mode.onSelect}
              >
                <span className="report-link-title">{mode.label}</span>
                <span className="muted">{mode.description}</span>
                <ChevronRightIcon />
              </button>
            </li>
          ))}
        </ul>
      </section>

      {recent.length > 0 ? (
        <div className="home-results">
          {source ? (
            <Findings
              title="Latest findings"
              findings={findingsOf(source, reports)}
              limit={FINDINGS_SHOWN}
              source={
                <button
                  type="button"
                  className="text-link"
                  data-hint="Open the run these come from."
                  onClick={() => onOpenRun(source)}
                >
                  From {source.label}
                </button>
              }
              onOpenReport={onOpenReport}
            />
          ) : null}
          <section aria-label="Recent runs">
            <header className="run-section-head">
              <h3>Recent runs</h3>
            </header>
            <ul className="report-links">
              {recent.slice(0, RUNS_SHOWN).map((run) => (
                <li key={run.id}>
                  <button
                    type="button"
                    className="report-link home-run"
                    data-hint={STATUS_HINTS[run.status ?? ""]}
                    onClick={() => onOpenRun(run)}
                  >
                    <StatusIcon status={run.status ?? "queued"} />
                    <span className="home-run-text">
                      <span className="home-row-title">{run.label}</span>
                      <span className="muted" suppressHydrationWarning>
                        {rowDetail(run, false)}
                      </span>
                    </span>
                    <ChevronRightIcon />
                  </button>
                </li>
              ))}
            </ul>
          </section>
        </div>
      ) : null}
    </div>
  );
}

function findingsOf(run: WorkspaceAsset, reports: ReportBundle[]) {
  return runFindings(reports.filter((report) => report.manifest.runId === run.id));
}

/** "About 17 min 42 s" claims more than two or three runs can tell. */
function roundToMinute(ms: number | null): number | null {
  return ms === null ? null : Math.max(1, Math.round(ms / 60000)) * 60000;
}
