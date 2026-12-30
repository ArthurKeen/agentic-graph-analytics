import { isFinishedRun } from "@/lib/runView";
import type { ContextMenuItem } from "./types";

interface BuildRunContextMenuArgs {
  /** The run's status. Unknown offers everything: a refused action beats a
   * missing one. */
  status?: string;
  onViewPipeline: () => void;
  onCopyRunId: () => void;
  onStartRun: () => void;
  onRetryRun: () => void;
  onDeleteRun: () => void;
}

/** Only what the run can do next. A completed run used to offer both Start and
 * Retry, and a running one still does nothing useful with either. */
export function buildRunContextMenu({
  status,
  onViewPipeline,
  onCopyRunId,
  onStartRun,
  onRetryRun,
  onDeleteRun
}: BuildRunContextMenuArgs): ContextMenuItem[] {
  const items: ContextMenuItem[] = [
    { id: "view-pipeline", label: "Open run", onSelect: onViewPipeline },
    { id: "copy-run-id", label: "Copy run ID", onSelect: onCopyRunId }
  ];
  if (!status || status === "queued") {
    items.push({
      id: "start-run",
      label: "Start run",
      primary: status === "queued",
      onSelect: onStartRun
    });
  }
  if (!status || isFinishedRun(status)) {
    items.push({
      id: "retry-run",
      label: "Run again",
      primary: status === "failed",
      onSelect: onRetryRun
    });
  }
  items.push({
    id: "delete-run",
    label: "Delete run",
    danger: true,
    onSelect: onDeleteRun
  });
  return items;
}
