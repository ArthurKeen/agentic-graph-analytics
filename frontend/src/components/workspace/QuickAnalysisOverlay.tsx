"use client";

import { useMemo, useState, type FormEvent } from "react";
import { ACTION_HINTS, TERM_HINTS } from "@/lib/hints";
import type {
  ConnectionProfileSummary,
  GraphProfileSummary,
  QuickAnalysisInput
} from "@/lib/product-api/types";

interface QuickAnalysisOverlayProps {
  graphProfiles: GraphProfileSummary[];
  connectionProfiles: ConnectionProfileSummary[];
  defaultGraphProfileId?: string | null;
  /** True when the workspace is showing demo data (no live Product API
   * workspace). Runs in this mode are simulated, not executed. */
  isDemo: boolean;
  isRunning: boolean;
  errorMessage: string | null;
  onCancel: () => void;
  onSubmit: (input: QuickAnalysisInput) => Promise<void>;
}

/**
 * FR-73 Quick Analysis: a single natural-language prompt against a graph
 * profile runs the agentic pipeline once and produces a report, with no
 * requirement, use case or template to approve. The run is created and started
 * in one call; the shell then opens its run DAG.
 *
 * Uses the `connection-profile-overlay` form layout (grid + stacked labels)
 * rather than `confirmation-overlay`, whose inline labels crowded the inputs.
 */
export function QuickAnalysisOverlay({
  graphProfiles,
  connectionProfiles,
  defaultGraphProfileId,
  isDemo,
  isRunning,
  errorMessage,
  onCancel,
  onSubmit
}: QuickAnalysisOverlayProps) {
  const initialGraphProfileId = useMemo(() => {
    if (
      defaultGraphProfileId &&
      graphProfiles.some((profile) => profile.graphProfileId === defaultGraphProfileId)
    ) {
      return defaultGraphProfileId;
    }
    return graphProfiles[0]?.graphProfileId ?? "";
  }, [defaultGraphProfileId, graphProfiles]);

  const [graphProfileId, setGraphProfileId] = useState(initialGraphProfileId);
  const [prompt, setPrompt] = useState("");
  const [workflowMode, setWorkflowMode] = useState("agentic");

  const selectedProfile = useMemo(
    () => graphProfiles.find((profile) => profile.graphProfileId === graphProfileId) ?? null,
    [graphProfiles, graphProfileId]
  );
  const selectedConnection = useMemo(
    () =>
      selectedProfile
        ? connectionProfiles.find(
            (connection) =>
              connection.connectionProfileId === selectedProfile.connectionProfileId
          ) ?? null
        : null,
    [connectionProfiles, selectedProfile]
  );

  const trimmedPrompt = prompt.trim();
  const hasGraph = Boolean(graphProfileId);
  const hasPrompt = trimmedPrompt.length > 0;
  const submitDisabled = isRunning || !hasGraph || !hasPrompt;

  const disabledReason = !hasGraph
    ? "Choose a graph."
    : !hasPrompt
      ? "Type a question."
      : null;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitDisabled) {
      return;
    }
    await onSubmit({ graphProfileId, prompt: trimmedPrompt, workflowMode });
  }

  return (
    <div className="confirmation-backdrop" role="presentation" onClick={onCancel}>
      <form
        className="connection-profile-overlay"
        aria-label="Quick analysis"
        onClick={(event) => event.stopPropagation()}
        onSubmit={handleSubmit}
      >
        <header>
          <div>
            <h2>Ask a question</h2>
          </div>
          <button
            className="secondary-button"
            type="button"
            disabled={isRunning}
            onClick={onCancel}
          >
            Close
          </button>
        </header>

        {isDemo ? (
          <p className="error-text" role="alert">
            Sample data: this run is simulated. Create a workspace and connect a
            database to analyze a real graph.
          </p>
        ) : null}

        <label data-hint={TERM_HINTS.graphChoice}>
          Graph
          <select
            value={graphProfileId}
            disabled={isRunning || graphProfiles.length === 0}
            onChange={(event) => setGraphProfileId(event.target.value)}
          >
            {graphProfiles.length === 0 ? (
              <option value="">No graphs in this workspace</option>
            ) : null}
            {graphProfiles.map((profile) => (
              <option key={profile.graphProfileId} value={profile.graphProfileId}>
                {profile.graphName === "default"
                  ? `${profile.graphName} (all collections)`
                  : profile.graphName}
              </option>
            ))}
          </select>
        </label>

        {selectedProfile ? (
          <p className="muted" aria-live="polite" style={{ margin: 0 }}>
            {selectedProfile.vertexCollections.length} vertex and{" "}
            {selectedProfile.edgeCollections.length} edge collections
            {selectedConnection ? (
              <>
                {" in "}
                <code>{selectedConnection.database}</code>
              </>
            ) : null}
          </p>
        ) : null}

        <label>
          Question
          <textarea
            value={prompt}
            placeholder="Type a question in your own words"
            disabled={isRunning}
            rows={4}
            onChange={(event) => setPrompt(event.target.value)}
          />
        </label>

        <label data-hint={TERM_HINTS.workflowMode}>
          How it runs
          <select
            value={workflowMode}
            disabled={isRunning}
            onChange={(event) => setWorkflowMode(event.target.value)}
          >
            <option value="agentic">One analysis at a time</option>
            <option value="parallel_agentic">Several analyses at once</option>
          </select>
        </label>

        {errorMessage ? <p className="error-text">{errorMessage}</p> : null}
        {disabledReason ? <p className="muted" style={{ margin: 0 }}>{disabledReason}</p> : null}

        <div className="confirmation-actions">
          <button
            className="secondary-button"
            type="button"
            disabled={isRunning}
            onClick={onCancel}
          >
            Cancel
          </button>
          <button
            className="primary-button"
            type="submit"
            disabled={submitDisabled}
            data-hint={disabledReason ?? ACTION_HINTS["quick-analysis"]}
          >
            {isRunning ? "Starting" : "Get report"}
          </button>
        </div>
      </form>
    </div>
  );
}
