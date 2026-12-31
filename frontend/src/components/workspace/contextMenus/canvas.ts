import type { ContextMenuItem } from "./types";

interface BuildWorkspaceActionsArgs {
  onCreateWorkspace: () => void;
  /** When provided, surfaces an "Edit Workspace" item. Hidden in demo mode
   * or when no workspace is loaded so we don't expose dead actions. */
  onEditWorkspace?: () => void;
  /** When provided, surfaces an "Archive Workspace" item. Hidden when the
   * workspace is already archived. */
  onArchiveWorkspace?: () => void;
  onCreateConnectionProfile: () => void;
  onCreateWorkflowRun: () => void;
  onExportWorkspace: () => void;
  onImportWorkspace: () => void;
  /** FR-13: when provided, surfaces an "Upload Document" item. Omitted
   * when no workspace is loaded so we don't expose a dead action. */
  onUploadDocument?: () => void;
}

interface BuildCanvasViewMenuArgs {
  onGoHome: () => void;
  onShowHelp: () => void;
}

type BuildCanvasContextMenuArgs = BuildWorkspaceActionsArgs &
  BuildCanvasViewMenuArgs;

/** Actions that belong to the workspace, not to the canvas you right-clicked.
 *
 * Split out so the sidebar can render them as visible New and Workspace
 * menus (NFR-23). Creating a workspace, uploading a document and archiving
 * are capabilities requirements grant; they were reachable only by
 * right-clicking empty canvas, which is the one gesture a new user never
 * tries. The canvas menu still carries them as an accelerator.
 */
export function buildWorkspaceActions({
  onCreateWorkspace,
  onEditWorkspace,
  onArchiveWorkspace,
  onCreateConnectionProfile,
  onCreateWorkflowRun,
  onExportWorkspace,
  onImportWorkspace,
  onUploadDocument
}: BuildWorkspaceActionsArgs): ContextMenuItem[] {
  const items: ContextMenuItem[] = [
    {
      id: "create-workspace",
      label: "Create workspace",
      group: "create",
      onSelect: onCreateWorkspace
    },
    {
      id: "create-connection-profile",
      label: "Create connection profile",
      group: "create",
      onSelect: onCreateConnectionProfile
    },
    {
      id: "create-workflow-run",
      label: "Create workflow run",
      group: "create",
      onSelect: onCreateWorkflowRun
    }
  ];

  if (onUploadDocument) {
    items.push({
      id: "upload-document",
      label: "Upload document",
      group: "create",
      onSelect: onUploadDocument
    });
  }

  items.push({
    id: "import-workspace",
    label: "Import workspace bundle",
    group: "create",
    onSelect: onImportWorkspace
  });

  if (onEditWorkspace) {
    items.push({
      id: "edit-workspace",
      label: "Edit workspace",
      group: "workspace",
      onSelect: onEditWorkspace
    });
  }

  items.push({
    id: "export-workspace",
    label: "Export workspace bundle",
    group: "workspace",
    onSelect: onExportWorkspace
  });

  if (onArchiveWorkspace) {
    items.push({
      id: "archive-workspace",
      label: "Archive workspace",
      group: "workspace",
      danger: true,
      onSelect: onArchiveWorkspace
    });
  }

  return items;
}

/** Where to go from here, whatever is open. */
export function buildCanvasViewMenu({
  onGoHome,
  onShowHelp
}: BuildCanvasViewMenuArgs): ContextMenuItem[] {
  return [
    {
      id: "go-home",
      label: "Go to home",
      group: "view",
      onSelect: onGoHome
    },
    {
      id: "show-help",
      label: "Show workspace help",
      group: "help",
      onSelect: onShowHelp
    }
  ];
}

export function buildCanvasContextMenu(
  args: BuildCanvasContextMenuArgs
): ContextMenuItem[] {
  return [...buildWorkspaceActions(args), ...buildCanvasViewMenu(args)];
}
