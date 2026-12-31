import type { ContextMenuItem } from "./types";

interface BuildGraphProfileContextMenuArgs {
  onOpenInCanvas: () => void;
  onStartRequirementsCopilot: () => void;
  onViewInfo: () => void;
  onCopyId: () => void;
  onDelete: () => void;
}

export function buildGraphProfileContextMenu({
  onOpenInCanvas,
  onStartRequirementsCopilot,
  onViewInfo,
  onCopyId,
  onDelete
}: BuildGraphProfileContextMenuArgs): ContextMenuItem[] {
  return [
    {
      id: "open-in-canvas",
      label: "Open",
      onSelect: onOpenInCanvas
    },
    {
      id: "start-requirements-copilot",
      label: "Start requirements copilot",
      onSelect: onStartRequirementsCopilot
    },
    {
      id: "view-info",
      label: "View info",
      onSelect: onViewInfo
    },
    {
      id: "copy-id",
      label: "Copy ID",
      onSelect: onCopyId
    },
    {
      id: "delete-graph-profile",
      danger: true,
      label: "Delete graph profile",
      onSelect: onDelete
    }
  ];
}
