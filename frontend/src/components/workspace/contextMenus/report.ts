import type { ContextMenuItem } from "./types";

interface BuildReportContextMenuArgs {
  onViewReport: () => void;
  onCopyReportId: () => void;
  onPublishReport: () => void;
}

export function buildReportContextMenu({
  onViewReport,
  onCopyReportId,
  onPublishReport
}: BuildReportContextMenuArgs): ContextMenuItem[] {
  return [
    {
      id: "view-report",
      label: "View report",
      onSelect: onViewReport
    },
    {
      id: "copy-report-id",
      label: "Copy report ID",
      onSelect: onCopyReportId
    },
    {
      id: "publish-report",
      label: "Publish",
      onSelect: onPublishReport
    }
  ];
}
