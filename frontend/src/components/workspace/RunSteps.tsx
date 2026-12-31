"use client";

import { Fragment } from "react";
import type { MouseEvent, ReactNode } from "react";
import {
  artifactSummary,
  formatDuration,
  sentenceCase,
  stepDependencies,
  stepDurationMs,
  stepLevels
} from "@/lib/runView";
import { STEP_HINTS, TERM_HINTS } from "@/lib/hints";
import { Term } from "./HintLayer";
import type {
  WorkflowArtifactRef,
  WorkflowDAGNode,
  WorkflowDAGView
} from "@/lib/product-api/types";
import { ChevronRightIcon, StatusIcon } from "./icons";

interface RunStepsProps {
  dagView: WorkflowDAGView;
  now: number;
  openStepId: string | null;
  /** Recovery actions the API allows on the open step (FR-38). */
  recoveryActions: string[];
  canOpenArtifact?: (ref: WorkflowArtifactRef) => boolean;
  onOpenArtifact?: (ref: WorkflowArtifactRef) => void;
  onToggleStep: (step: WorkflowDAGNode) => void;
  /** Omitted for agentic runs: they restart from the first step (FR-31a). */
  onRecoverStep?: (step: WorkflowDAGNode) => void;
  onStepContextMenu: (step: WorkflowDAGNode, event: MouseEvent) => void;
}

/** The run's steps in dependency order, each opening in place (FR-32 to FR-37).
 *
 * Reading order carries the dependencies. Steps that run side by side are
 * grouped and labelled, which is the one case order cannot show. */
export function RunSteps({ dagView, ...shared }: RunStepsProps) {
  const levels = stepLevels(dagView);
  const done = dagView.nodes.filter((node) =>
    ["completed", "skipped"].includes(node.status)
  ).length;

  return (
    <section className="run-steps" aria-label="Steps">
      <header className="run-section-head">
        <h3>Steps</h3>
        <span className="muted">
          {done} of {dagView.nodes.length} done
        </span>
      </header>
      <ol className="step-list">
        {levels.map((level) => {
          const rows = level.map((node) => (
            <StepRow key={node.id} node={node} dagView={dagView} {...shared} />
          ));
          return level.length > 1 ? (
            <li key={level[0].id} className="step-parallel">
              <span className="muted" data-hint={TERM_HINTS.parallelSteps}>
                In parallel
              </span>
              <ol className="step-list">{rows}</ol>
            </li>
          ) : (
            <Fragment key={level[0].id}>{rows}</Fragment>
          );
        })}
      </ol>
    </section>
  );
}

function StepRow({
  node,
  dagView,
  now,
  openStepId,
  recoveryActions,
  canOpenArtifact,
  onOpenArtifact,
  onToggleStep,
  onRecoverStep,
  onStepContextMenu
}: RunStepsProps & { node: WorkflowDAGNode }) {
  const isOpen = openStepId === node.id;
  const duration = formatDuration(stepDurationMs(node, now));
  const problem =
    node.errorMessages?.[0] ??
    (node.warningMessages?.length === 1 ? node.warningMessages[0] : null) ??
    (node.warningCount > 0
      ? `${node.warningCount} warning${node.warningCount === 1 ? "" : "s"}`
      : null);
  const note = problem ?? artifactSummary(node.artifactRefs);
  const detailId = `step-detail-${node.id}`;

  return (
    <li className="step" data-status={node.status}>
      <button
        type="button"
        className="step-row"
        data-hint={isOpen ? undefined : STEP_HINTS[node.id]}
        aria-expanded={isOpen}
        aria-controls={detailId}
        onClick={(event) => {
          event.stopPropagation();
          onToggleStep(node);
        }}
        onContextMenu={(event) => onStepContextMenu(node, event)}
      >
        <StatusIcon status={node.status} />
        <span className="step-text">
          <span className="step-title">{sentenceCase(node.label)}</span>
          {/* Opening the step shows the whole message. */}
          {note && !(isOpen && problem) ? (
            <span className="step-note" data-problem={problem ? "true" : undefined}>
              {note}
            </span>
          ) : null}
        </span>
        <span className="step-meta" suppressHydrationWarning>
          {/* A finished step's time says it finished; screen readers still get
              the word. */}
          {node.status === "completed" ? (
            <>
              <span className="visually-hidden">Completed</span>
              {duration ?? "Completed"}
            </>
          ) : (
            [sentenceCase(node.status), node.status === "running" ? duration : null]
              .filter(Boolean)
              .join(", ")
          )}
        </span>
        <ChevronRightIcon />
      </button>
      {isOpen ? (
        <div className="step-detail" id={detailId}>
          <StepDetail
            node={node}
            dependencies={stepDependencies(dagView, node.id)}
            duration={duration}
            canOpenArtifact={canOpenArtifact}
            onOpenArtifact={onOpenArtifact}
          />
          {onRecoverStep &&
          (recoveryActions.includes("retry") || recoveryActions.includes("resume")) ? (
            <button
              type="button"
              className="button"
              onClick={(event) => {
                event.stopPropagation();
                onRecoverStep(node);
              }}
            >
              {recoveryActions.includes("resume") ? "Resume step" : "Retry step"}
            </button>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

function StepDetail({
  node,
  dependencies,
  duration,
  canOpenArtifact,
  onOpenArtifact
}: {
  node: WorkflowDAGNode;
  dependencies: string[];
  duration: string | null;
  canOpenArtifact?: (ref: WorkflowArtifactRef) => boolean;
  onOpenArtifact?: (ref: WorkflowArtifactRef) => void;
}) {
  // Already shown as the step's duration.
  const { duration_ms: _duration, ...cost } = node.cost ?? {};

  return (
    <>
      <Messages title="Errors" messages={node.errorMessages} tone="danger" />
      <Messages title="Warnings" messages={node.warningMessages} tone="warning" />
      <dl className="facts">
        <Fact label="Agent">{node.agentName}</Fact>
        <Fact label="Waits for">{dependencies.map(sentenceCase).join(", ")}</Fact>
        <Fact label="Started">{node.startedAt ? <Time value={node.startedAt} /> : null}</Fact>
        <Fact label="Finished">
          {node.completedAt ? <Time value={node.completedAt} /> : null}
        </Fact>
        <Fact label="Duration">{duration}</Fact>
        <Fact label="Retries">{node.retryCount ? node.retryCount : null}</Fact>
        <Fact label="Checkpoint">
          {node.checkpointId ? <code>{node.checkpointId}</code> : null}
        </Fact>
        <Fact label="Produced">
          {node.artifactRefs?.length ? (
            <ul className="artifact-list">
              {node.artifactRefs.map((ref) => {
                const text = ref.label ?? sentenceCase(ref.type);
                // An artifact no screen can show stays text: a link that does
                // nothing is worse than none.
                const canOpen = Boolean(onOpenArtifact) && (canOpenArtifact?.(ref) ?? false);
                return (
                  <li key={`${ref.type}-${ref.id}`}>
                    {canOpen ? (
                      <button
                        type="button"
                        className="artifact-link"
                        data-hint={`Open this. ID: ${ref.id}`}
                        onClick={(event) => {
                          event.stopPropagation();
                          onOpenArtifact?.(ref);
                        }}
                      >
                        {text}
                      </button>
                    ) : (
                      <span data-hint={`ID: ${ref.id}`}>{text}</span>
                    )}
                  </li>
                );
              })}
            </ul>
          ) : null}
        </Fact>
      </dl>
      <Values title="Inputs" values={node.inputs} />
      <Values title="Outputs" values={node.outputs} />
      <Values title="Cost" values={cost} />
    </>
  );
}

export function Fact({
  label,
  hint,
  children
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  if (children === null || children === undefined || children === "") {
    return null;
  }
  return (
    <div>
      <dt>
        <Term hint={hint}>{label}</Term>
      </dt>
      <dd>{children}</dd>
    </div>
  );
}

export function Time({ value }: { value: string }) {
  const date = new Date(value);
  return (
    // The server renders in its own time zone.
    <time dateTime={value} suppressHydrationWarning>
      {Number.isNaN(date.getTime())
        ? value
        : new Intl.DateTimeFormat(undefined, {
            dateStyle: "medium",
            timeStyle: "short"
          }).format(date)}
    </time>
  );
}

function Messages({
  title,
  messages,
  tone
}: {
  title: string;
  messages?: string[];
  tone: "danger" | "warning";
}) {
  if (!messages?.length) {
    return null;
  }
  return (
    <div className="step-messages" data-tone={tone}>
      <strong>{title}</strong>
      <ul>
        {messages.map((message, index) => (
          <li key={index}>{message}</li>
        ))}
      </ul>
    </div>
  );
}

/** Whatever a step recorded: plain values as facts, nested ones as JSON. */
function Values({ title, values }: { title: string; values?: Record<string, unknown> }) {
  const entries = Object.entries(values ?? {}).filter(
    ([, value]) => value !== null && value !== undefined && value !== ""
  );
  if (entries.length === 0) {
    return null;
  }
  return (
    <div className="step-values">
      <strong>{title}</strong>
      <dl className="facts">
        {entries.map(([key, value]) => (
          <Fact key={key} label={sentenceCase(key)}>
            {typeof value === "object" ? (
              <pre>{JSON.stringify(value, null, 2)}</pre>
            ) : typeof value === "number" ? (
              value.toLocaleString("en-US")
            ) : (
              String(value)
            )}
          </Fact>
        ))}
      </dl>
    </div>
  );
}
