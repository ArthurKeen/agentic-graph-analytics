"use client";

import { useState } from "react";
import { sentenceCase } from "@/lib/runView";
import { TERM_HINTS } from "@/lib/hints";
import type { CreateWorkflowRunInput } from "@/lib/product-api/types";

interface CreateWorkflowRunOverlayProps {
  isCreating: boolean;
  errorMessage: string | null;
  onCancel: () => void;
  onSubmit: (input: CreateWorkflowRunInput) => Promise<void>;
}

const TRADITIONAL_DEFAULT_STEPS = [
  "Requirements Review",
  "Schema Discovery",
  "Agent Analysis",
  "Dynamic Report"
].join("\n");

// FR-31a Phase 1 (PRD v0.4 decision 1): the backend ignores user-typed
// step labels for agentic runs and seeds the canonical six-step layout
// instead. The overlay mirrors that contract by showing the canonical
// labels read-only when "Agentic" is selected, so the visualizer the
// user sees during the run lines up with what they see in this preview.
//
// The strings are duplicated (rather than imported from a Python file)
// because the frontend can't import from the backend; keeping the list
// centralized in this constant means a backend change to AGENTIC_STEP_LAYOUT
// only requires editing this constant in lockstep.
const CANONICAL_AGENTIC_STEP_LABELS: ReadonlyArray<string> = [
  "Schema Analysis",
  "Requirements Extraction",
  "Use Case Generation",
  "Template Generation",
  "Execution",
  "Reporting"
];

export function CreateWorkflowRunOverlay({
  isCreating,
  errorMessage,
  onCancel,
  onSubmit
}: CreateWorkflowRunOverlayProps) {
  const [workflowMode, setWorkflowMode] = useState("agentic");
  const [stepText, setStepText] = useState(TRADITIONAL_DEFAULT_STEPS);

  const isAgentic =
    workflowMode === "agentic" || workflowMode === "parallel_agentic";
  const traditionalStepLabels = stepText
    .split("\n")
    .map((step) => step.trim())
    .filter(Boolean);
  // In agentic mode we still pass step labels for resilience, but the
  // backend will discard them and seed the canonical six. Sending the
  // canonical labels here keeps the request body honest and means
  // intermediate proxies / network logs see the labels that will end
  // up persisted, not the user's stale free-form text.
  const stepLabels = isAgentic
    ? Array.from(CANONICAL_AGENTIC_STEP_LABELS)
    : traditionalStepLabels;

  const submitDisabled =
    isCreating || (!isAgentic && traditionalStepLabels.length === 0);

  return (
    <div className="confirmation-backdrop" role="presentation">
      <section className="confirmation-overlay" aria-label="Create workflow run">
        <h3>Create a run</h3>
        <p className="muted">
          {isAgentic
            ? workflowMode === "parallel_agentic"
              ? "Agents run the six steps below, with several analyses at a time."
              : "Agents run the six steps below, one analysis at a time."
            : "A checklist for work done elsewhere. Creating it runs no analysis, and a step changes status only when someone updates it."}
        </p>
        <label data-hint={TERM_HINTS.workflowMode}>
          How it runs
          <select
            value={workflowMode}
            disabled={isCreating}
            onChange={(event) => setWorkflowMode(event.target.value)}
          >
            <option value="traditional">Checklist, no analysis</option>
            <option value="agentic">One analysis at a time</option>
            <option value="parallel_agentic">Several analyses at once</option>
          </select>
        </label>

        {isAgentic ? (
          <div
            className="agentic-step-preview"
            role="group"
            aria-label="Agentic canonical steps"
          >
            <ol className="agentic-step-list">
              {CANONICAL_AGENTIC_STEP_LABELS.map((label) => (
                <li key={label}>{sentenceCase(label)}</li>
              ))}
            </ol>
          </div>
        ) : (
          <label>
            Steps, one per line
            <textarea
              value={stepText}
              disabled={isCreating}
              onChange={(event) => setStepText(event.target.value)}
            />
          </label>
        )}

        {errorMessage ? <p className="error-text">{errorMessage}</p> : null}
        <div className="confirmation-actions">
          <button className="secondary-button" type="button" onClick={onCancel}>
            Cancel
          </button>
          <button
            className="primary-button"
            type="button"
            disabled={submitDisabled}
            onClick={() =>
              void onSubmit({
                workflowMode,
                stepLabels
              })
            }
          >
            {isCreating ? "Creating" : "Create run"}
          </button>
        </div>
      </section>
    </div>
  );
}
