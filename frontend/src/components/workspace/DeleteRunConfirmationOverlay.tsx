"use client";

import type { WorkspaceAsset } from "@/lib/product-api/types";

interface DeleteRunConfirmationOverlayProps {
  run: WorkspaceAsset;
  isDeleting: boolean;
  errorMessage: string | null;
  /** Set once the run is deleted but its stored results could not be. */
  resultsKept: string | null;
  onCancel: () => void;
  onConfirm: () => void;
}

export function DeleteRunConfirmationOverlay({
  run,
  isDeleting,
  errorMessage,
  resultsKept,
  onCancel,
  onConfirm
}: DeleteRunConfirmationOverlayProps) {
  if (resultsKept) {
    return (
      <div className="confirmation-backdrop" role="presentation">
        <section
          className="confirmation-overlay"
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="delete-run-title"
        >
          <h2 id="delete-run-title">Run deleted, results left behind</h2>
          <p>
            The results <strong>{run.label}</strong> stored in your database could not be
            deleted. Delete them there to free the space.
          </p>
          <p className="error-text">{resultsKept}</p>
          <div className="confirmation-actions">
            <button type="button" className="secondary-button" onClick={onCancel}>
              Close
            </button>
          </div>
        </section>
      </div>
    );
  }
  return (
    <div className="confirmation-backdrop" role="presentation">
      <section
        className="confirmation-overlay"
        role="dialog"
        aria-modal="true"
        aria-labelledby="delete-run-title"
      >
        <h2 id="delete-run-title">Delete Run</h2>
        <p>
          Permanently delete <strong>{run.label}</strong>? This removes the run
          with its reports, executions and stored results. It cannot be undone.
        </p>
        <p className="muted">
          Older runs shared their storage, so their stored results stay in the
          database. If any of its reports has been published, the delete is refused —
          published reports are never removed.
        </p>
        <dl className="detail-list">
          <div>
            <dt>Run ID</dt>
            <dd>{run.id}</dd>
          </div>
          <div>
            <dt>Description</dt>
            <dd>{run.description ?? "No description available."}</dd>
          </div>
        </dl>
        {errorMessage ? <p className="error-text">{errorMessage}</p> : null}
        <div className="confirmation-actions">
          <button
            type="button"
            className="secondary-button"
            disabled={isDeleting}
            onClick={onCancel}
          >
            Cancel
          </button>
          <button
            type="button"
            className="danger-button"
            disabled={isDeleting}
            onClick={onConfirm}
          >
            {isDeleting ? "Deleting..." : "Delete Run"}
          </button>
        </div>
      </section>
    </div>
  );
}
