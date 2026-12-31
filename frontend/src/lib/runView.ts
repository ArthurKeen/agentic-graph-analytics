import type {
  AnalysisExecution,
  ReportBundle,
  WorkflowArtifactRef,
  WorkflowDAGNode,
  WorkflowDAGView
} from "@/lib/product-api/types";

/** What the run screen shows, worked out from the API's records. Pure, so the
 * rules can be tested without rendering. */

export type StatusTone = "success" | "danger" | "warning" | "info" | "neutral";

const TONES: Record<string, StatusTone> = {
  completed: "success",
  succeeded: "success",
  running: "info",
  cancelling: "warning",
  paused: "warning",
  cancelled: "warning",
  interrupted: "warning",
  failed: "danger"
};

export function statusTone(status: string): StatusTone {
  return TONES[status] ?? "neutral";
}

export function isActiveRun(status: string | undefined): boolean {
  return status === "running" || status === "queued";
}

export function isFinishedRun(status: string | undefined): boolean {
  return ["completed", "failed", "cancelled", "interrupted"].includes(status ?? "");
}

/** "Schema Analysis" and "schema_analysis" both become "Schema analysis".
 * Words the API sends in capitals (AQL, ID) keep them. */
export function sentenceCase(text: string): string {
  const words = text.replace(/_/g, " ").trim().split(/\s+/);
  return words
    .map((word, index) => {
      if (word.length > 1 && word === word.toUpperCase()) {
        return word;
      }
      return index === 0
        ? word.charAt(0).toUpperCase() + word.slice(1)
        : word.charAt(0).toLowerCase() + word.slice(1);
    })
    .join(" ");
}

export function formatDuration(ms: number | null | undefined): string | null {
  if (ms === null || ms === undefined || !Number.isFinite(ms) || ms <= 0) {
    return null;
  }
  if (ms < 1000) {
    return "under 1 s";
  }
  const seconds = Math.round(ms / 1000);
  if (seconds < 60) {
    return `${seconds} s`;
  }
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) {
    return seconds % 60 ? `${minutes} min ${seconds % 60} s` : `${minutes} min`;
  }
  const hours = Math.floor(minutes / 60);
  return minutes % 60 ? `${hours} h ${minutes % 60} min` : `${hours} h`;
}

function span(start?: string | null, end?: string | null, now?: number): number | null {
  if (!start) {
    return null;
  }
  const from = Date.parse(start);
  const to = end ? Date.parse(end) : now;
  return to === undefined || Number.isNaN(from) || Number.isNaN(to) ? null : to - from;
}

/** A step's own measurement wins: its timestamps include time spent queued. */
export function stepDurationMs(node: WorkflowDAGNode, now?: number): number | null {
  if (typeof node.durationMs === "number") {
    return node.durationMs;
  }
  if (typeof node.cost?.duration_ms === "number") {
    return node.cost.duration_ms;
  }
  return span(node.startedAt, node.completedAt, node.status === "running" ? now : undefined);
}

export interface RunTiming {
  startedAt: string | null;
  durationMs: number | null;
}

/** Start and length of a run. The steps are the fallback for runs that have no
 * status snapshot (demo and non-agentic runs). */
export function runTiming(
  dag: WorkflowDAGView,
  snapshot: { startedAt: string | null; completedAt: string | null } | null,
  now: number
): RunTiming {
  const starts = dag.nodes.flatMap((node) => (node.startedAt ? [node.startedAt] : []));
  const ends = dag.nodes.flatMap((node) => (node.completedAt ? [node.completedAt] : []));
  const startedAt = snapshot?.startedAt ?? starts.sort()[0] ?? null;
  const completedAt = snapshot?.completedAt ?? ends.sort()[ends.length - 1] ?? null;
  return {
    startedAt,
    durationMs: isActiveRun(dag.status)
      ? span(startedAt, null, now)
      : span(startedAt, completedAt)
  };
}

/** Steps in dependency order. Steps that wait for the same things share a
 * level, which is how parallel branches (FR-34) reach the screen. */
export function stepLevels(dag: WorkflowDAGView): WorkflowDAGNode[][] {
  const known = new Set(dag.nodes.map((node) => node.id));
  const parents = new Map<string, string[]>();
  for (const edge of dag.edges) {
    if (known.has(edge.from) && known.has(edge.to)) {
      parents.set(edge.to, [...(parents.get(edge.to) ?? []), edge.from]);
    }
  }
  if (parents.size === 0) {
    // No edges recorded: the list order is all there is to go on.
    return dag.nodes.map((node) => [node]);
  }

  const depths = new Map<string, number>();
  const depthOf = (id: string, path: Set<string>): number => {
    const cached = depths.get(id);
    if (cached !== undefined) {
      return cached;
    }
    if (path.has(id)) {
      return 0; // A cycle is bad data, not a reason to hang.
    }
    const above = parents.get(id) ?? [];
    const next = new Set(path).add(id);
    const depth = above.length
      ? 1 + Math.max(...above.map((parent) => depthOf(parent, next)))
      : 0;
    depths.set(id, depth);
    return depth;
  };

  const levels: WorkflowDAGNode[][] = [];
  for (const node of dag.nodes) {
    const depth = depthOf(node.id, new Set());
    (levels[depth] ??= []).push(node);
  }
  return levels.filter(Boolean);
}

/** The steps a step waits for, by label. */
export function stepDependencies(dag: WorkflowDAGView, stepId: string): string[] {
  return dag.edges
    .filter((edge) => edge.to === stepId)
    .flatMap((edge) => dag.nodes.find((node) => node.id === edge.from)?.label ?? []);
}

const ARTIFACT_NOUNS: Record<string, [string, string]> = {
  analysis_template: ["template", "templates"],
  analysis_execution: ["analysis", "analyses"],
  report: ["report", "reports"],
  use_case: ["use case", "use cases"]
};

export function artifactSummary(refs: WorkflowArtifactRef[] | undefined): string | null {
  const counts = new Map<string, number>();
  for (const ref of refs ?? []) {
    if (ARTIFACT_NOUNS[ref.type]) {
      counts.set(ref.type, (counts.get(ref.type) ?? 0) + 1);
    }
  }
  const parts = [...counts].map(
    ([type, count]) => `${count} ${ARTIFACT_NOUNS[type][count === 1 ? 0 : 1]}`
  );
  return parts.length > 0 ? parts.join(", ") : null;
}

export interface Finding {
  id: string;
  title: string;
  description: string;
  confidence: number | null;
  reportId: string;
  reportTitle: string;
}

/** Report titles start "Analysis Report:" and then a use case code such as
 * "UC-A01:". Neither says anything in a list of reports. */
export function reportTitle(title: string): string {
  return title.replace(/^analysis report:\s*/i, "").replace(/^UC-\w+:\s*/i, "") || title;
}

/** Finding text without its Markdown marks: lists show it as plain text. */
export function plainText(markdown: string): string {
  return markdown.replace(/`([^`]*)`/g, "$1").replace(/\*\*([^*]+)\*\*/g, "$1");
}

/** The reason in an engine error, without the request it came from. The full
 * text stays available on the step. */
export function plainError(message: string): string {
  if (/\b404\b.*\bfor url\b\S*\s*\S*\/v1\/[a-z_]+\/?$/im.test(message)) {
    return "The analytics engine does not offer this algorithm.";
  }
  return message.replace(/\s*for url:?\s*\S+/gi, "").trim();
}

/** Not started first, since those wait for someone, then newest first. */
export function newestFirst<T extends { startedAt?: string | null }>(runs: T[]): T[] {
  return [...runs].sort((a, b) =>
    (b.startedAt ?? "9999").localeCompare(a.startedAt ?? "9999")
  );
}

/** The middle length of the finished runs, to say how long the next may take. */
export function typicalRunMs(
  runs: Array<{ status?: string; startedAt?: string | null; completedAt?: string | null }>
): number | null {
  const lengths = runs
    .filter((run) => run.status === "completed")
    .flatMap((run) => span(run.startedAt, run.completedAt) ?? [])
    .filter((ms) => ms > 0)
    .sort((a, b) => a - b);
  return lengths.length > 0 ? lengths[Math.floor(lengths.length / 2)] : null;
}

/** The insights of a run's reports, most certain first. */
export function runFindings(reports: ReportBundle[]): Finding[] {
  return reports
    .flatMap((report) =>
      report.sections
        .filter((section) => section.type === "insight")
        .map((section) => ({
          id: section.sectionId,
          title: plainText(section.title),
          description: plainText(
            String(section.content.description ?? section.content.text ?? "")
          ),
          confidence:
            typeof section.content.confidence === "number"
              ? section.content.confidence
              : null,
          reportId: report.manifest.reportId,
          reportTitle: reportTitle(report.manifest.title)
        }))
    )
    .sort((a, b) => (b.confidence ?? 0) - (a.confidence ?? 0));
}

const ALGORITHM_NAMES: Record<string, string> = {
  pagerank: "PageRank",
  wcc: "Connected components",
  scc: "Strongly connected components",
  label_propagation: "Label propagation",
  betweenness: "Betweenness",
  betweenness_centrality: "Betweenness"
};

export function algorithmName(algorithm: string): string {
  return ALGORITHM_NAMES[algorithm.toLowerCase()] ?? sentenceCase(algorithm);
}

/** How many analyses a run tried and how many of them failed. The step's own
 * count comes first: older runs can miss an analysis in the
 * catalog. */
export function analysisTally(
  dag: WorkflowDAGView,
  executions: AnalysisExecution[]
): { total: number; failed: number } {
  const outputs = dag.nodes.find((node) => node.id === "execution")?.outputs;
  const { total, failed } = outputs ?? {};
  if (typeof total === "number" && typeof failed === "number") {
    return { total, failed };
  }
  return {
    total: executions.length,
    failed: executions.filter((execution) => execution.status === "failed").length
  };
}

export function executionDurationMs(execution: AnalysisExecution): number | null {
  const metrics = execution.performanceMetrics;
  if (typeof metrics.execution_time_seconds === "number") {
    return metrics.execution_time_seconds * 1000;
  }
  return typeof metrics.duration_ms === "number" ? metrics.duration_ms : null;
}
