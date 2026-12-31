"use client";

import { useEffect, useState, type FormEvent } from "react";
import type {
  ConnectionGraphSummary,
  ConnectionGraphsResult,
  DiscoverGraphProfileInput,
  WorkspaceAsset
} from "@/lib/product-api/types";

interface DiscoverGraphProfileOverlayProps {
  connectionProfile: WorkspaceAsset;
  isDiscovering: boolean;
  errorMessage: string | null;
  onCancel: () => void;
  onSubmit: (input: DiscoverGraphProfileInput) => Promise<void>;
  onLoadGraphs?: (
    connectionProfileId: string
  ) => Promise<ConnectionGraphsResult>;
}

const CUSTOM_GRAPH_VALUE = "__custom__";
// FR-67b: sentinel for "discover the whole database, not a named
// graph". The backend creates a profile named "default" with
// scope=database when force_database_scope is set; we map this
// sentinel onto that flag in handleSubmit so the picker stays
// declarative.
const DEFAULT_GRAPH_VALUE = "__default__";

export function DiscoverGraphProfileOverlay({
  connectionProfile,
  isDiscovering,
  errorMessage,
  onCancel,
  onSubmit,
  onLoadGraphs
}: DiscoverGraphProfileOverlayProps) {
  const [form, setForm] = useState<DiscoverGraphProfileInput>({
    graphName: "",
    sampleSize: 100,
    maxSamplesPerCollection: 3,
    verifySystem: true
  });
  const [graphs, setGraphs] = useState<ConnectionGraphSummary[] | null>(null);
  const [isLoadingGraphs, setIsLoadingGraphs] = useState(false);
  const [graphsError, setGraphsError] = useState<string | null>(null);
  const [graphSelection, setGraphSelection] = useState<string>("");

  useEffect(() => {
    if (!onLoadGraphs) {
      return;
    }
    let cancelled = false;
    setIsLoadingGraphs(true);
    setGraphsError(null);
    onLoadGraphs(connectionProfile.id)
      .then((result) => {
        if (cancelled) {
          return;
        }
        const visible = result.graphs.filter((graph) => !graph.isSystem);
        setGraphs(visible);
        // Deliberately does NOT pre-select the first graph. Scope is the
        // user's decision, and silently choosing one named graph out of
        // several hides that "all collections" was ever an option — the
        // dialog then reads as "which graph?" instead of "what should I
        // analyse?". Default to the whole database and let them narrow it.
        setGraphSelection(DEFAULT_GRAPH_VALUE);
        setForm((current) => ({ ...current, graphName: "" }));
      })
      .catch((error) => {
        if (cancelled) {
          return;
        }
        setGraphsError(
          error instanceof Error ? error.message : "Failed to enumerate graphs"
        );
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoadingGraphs(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [connectionProfile.id, onLoadGraphs]);

  const updateField = <K extends keyof DiscoverGraphProfileInput>(
    key: K,
    value: DiscoverGraphProfileInput[K]
  ) => setForm((current) => ({ ...current, [key]: value }));

  function handleGraphSelectionChange(value: string) {
    setGraphSelection(value);
    if (value === CUSTOM_GRAPH_VALUE || value === "") {
      updateField("graphName", "");
    } else if (value === DEFAULT_GRAPH_VALUE) {
      // graphName is irrelevant when forceDatabaseScope wins server-side
      updateField("graphName", "");
    } else {
      updateField("graphName", value);
    }
  }

  const selectedGraph =
    graphs?.find((graph) => graph.name === graphSelection) ?? null;
  const isCustomSelection = graphSelection === CUSTOM_GRAPH_VALUE;
  const isDefaultSelection = graphSelection === DEFAULT_GRAPH_VALUE;
  const showDropdown = Boolean(onLoadGraphs);
  const hasGraphs = (graphs?.length ?? 0) > 0;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // FR-67b: turn the sentinel into an explicit flag for the API.
    await onSubmit({ ...form, forceDatabaseScope: isDefaultSelection });
  }

  return (
    <div className="confirmation-backdrop" role="presentation" onClick={onCancel}>
      <form
        className="connection-profile-overlay"
        aria-label="Discover graph profile"
        onClick={(event) => event.stopPropagation()}
        onSubmit={handleSubmit}
      >
        <header>
          <div>
            <p className="muted">Connection Profile</p>
            <h2>Discover Graph Profile</h2>
          </div>
          <button
            className="secondary-button"
            type="button"
            disabled={isDiscovering}
            onClick={onCancel}
          >
            Close
          </button>
        </header>

        <p className="muted">
          Discover schema metadata from {connectionProfile.label}. Choose what to
          analyse: a single named graph (scoped to its vertex and edge
          collections), or every collection in the database.
        </p>

        {showDropdown ? (
          <label>
            Analyse
            {isLoadingGraphs ? (
              <span className="muted">Loading graphs...</span>
            ) : graphsError ? (
              <span className="error-text">{graphsError}</span>
            ) : hasGraphs ? (
              <select
                value={graphSelection}
                onChange={(event) => handleGraphSelectionChange(event.target.value)}
              >
                <option value={DEFAULT_GRAPH_VALUE}>
                  default (all collections in database)
                </option>
                {graphs?.map((graph) => (
                  <option key={graph.name} value={graph.name}>
                    {graph.name}
                    {graph.vertexCount !== null && graph.vertexCount !== undefined
                      ? ` — ${graph.vertexCount.toLocaleString()} vertices`
                      : ""}
                    {graph.edgeCount !== null && graph.edgeCount !== undefined
                      ? `, ${graph.edgeCount.toLocaleString()} edges`
                      : ""}
                  </option>
                ))}
                <option value={CUSTOM_GRAPH_VALUE}>Custom (enter manually)</option>
              </select>
            ) : (
              <span className="muted">
                No named graphs found in this database. The discover sweep will
                create the <strong>default</strong> (all-collections) profile, or
                you can enter a graph name manually below.
              </span>
            )}
          </label>
        ) : null}

        {graphs && graphs.length > 1 ? (
          <p className="muted" role="note">
            This database contains {graphs.length} named graphs. The graph profile will
            be scoped to <strong>{form.graphName || graphSelection || "(none)"}</strong>{" "}
            only.
          </p>
        ) : null}

        {selectedGraph ? (
          <p className="muted">
            <strong>{selectedGraph.name}</strong> — {selectedGraph.vertexCollections.length}{" "}
            vertex / {selectedGraph.edgeCollections.length} edge collections.
          </p>
        ) : isDefaultSelection ? (
          <p className="muted">
            <strong>default</strong> — schema will cover every collection in this
            database (no named-graph scoping).
          </p>
        ) : null}

        {(!showDropdown || isCustomSelection || (!hasGraphs && !isLoadingGraphs)) ? (
          <label data-hint="Leave empty to use every collection.">
            Graph name
            <input
              placeholder="Optional graph name"
              value={form.graphName}
              onChange={(event) => updateField("graphName", event.target.value)}
            />
          </label>
        ) : null}
        <label data-hint="Documents read to work out the schema. More is slower and more accurate.">
          Sample size
          <input
            min={1}
            type="number"
            value={form.sampleSize}
            onChange={(event) => updateField("sampleSize", Number(event.target.value))}
          />
        </label>
        <label data-hint="Example documents kept for each collection.">
          Examples per collection
          <input
            min={1}
            type="number"
            value={form.maxSamplesPerCollection}
            onChange={(event) =>
              updateField("maxSamplesPerCollection", Number(event.target.value))
            }
          />
        </label>
        <label data-hint="Checks the credentials before reading anything." className="checkbox-row">
          <input
            type="checkbox"
            checked={form.verifySystem}
            onChange={(event) => updateField("verifySystem", event.target.checked)}
          />
          Verify system database access first
        </label>
        <label data-hint="Useful when names in the data are unclear. Costs an extra AI call." className="checkbox-row">
          <input
            type="checkbox"
            checked={form.forceLlm ?? false}
            onChange={(event) => updateField("forceLlm", event.target.checked)}
          />
          Use the LLM even if the schema is clear
        </label>

        {errorMessage ? <p className="error-text">{errorMessage}</p> : null}

        <div className="confirmation-actions">
          <button
            className="secondary-button"
            type="button"
            disabled={isDiscovering}
            onClick={onCancel}
          >
            Cancel
          </button>
          <button
            className="primary-button"
            type="submit"
            disabled={isDiscovering || isLoadingGraphs}
            data-hint={
              isLoadingGraphs
                ? "Waiting for the list of graphs in this database"
                : "Discover schema metadata for the selected scope"
            }
          >
            {isDiscovering
              ? "Discovering..."
              : isLoadingGraphs
                ? "Loading graphs..."
                : "Discover Graph"}
          </button>
        </div>
      </form>
    </div>
  );
}
