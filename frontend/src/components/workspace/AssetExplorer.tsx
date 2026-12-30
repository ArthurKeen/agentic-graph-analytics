"use client";

import arangoLogo from "@/assets/arango-logo.png";
import { useMemo, useState } from "react";
import type { ReactNode } from "react";

import type { WorkspaceAsset, WorkspaceHealth } from "@/lib/product-api/types";
import { sentenceCase } from "@/lib/runView";
import { buildAssetMenuItems } from "./contextMenus/forAsset";
import { WorkspaceMenuButton } from "./WorkspaceMenuButton";
import type { ContextMenuItem } from "./contextMenus/types";
import type { AssetMenuHandlers } from "./contextMenus/forAsset";
import type { ContextMenuState } from "./contextMenus/types";
import {
  ChevronDownIcon,
  ChevronRightIcon,
  DatabaseIcon,
  FileTextIcon,
  GraphIcon,
  ListIcon,
  MoreIcon,
  SettingsIcon,
  StatusIcon
} from "./icons";

/** Sidebar groups, in reading order.
 *
 * Grouped by the role an object plays rather than by its type. The flat list
 * this replaces mixed setup objects, inputs, outputs and admin panels as
 * equals, so ten reports pushed the connection you needed off-screen and two
 * empty admin canvases sat among real content looking equally significant.
 *
 * "Analysing" is first and never hidden: "what am I pointed at" was the
 * question asked most often, and it was previously answerable only from a
 * dropdown embedded in the status banner.
 */
const GROUPS: Array<{
  key: AssetGroupKey;
  title: string;
  empty: string;
  collapsible?: boolean;
  alwaysShow?: boolean;
}> = [
  {
    key: "analysing",
    title: "Analyzing",
    empty: "No graph yet.",
    alwaysShow: true
  },
  { key: "results", title: "Results", empty: "No runs or reports yet." },
  { key: "inputs", title: "Inputs", empty: "No requirements or documents yet." },
  {
    key: "setup",
    title: "Setup",
    empty: "Nothing configured yet.",
    collapsible: true
  }
];

type AssetGroupKey = "analysing" | "results" | "inputs" | "setup";

/** Which group an asset belongs to. The active graph profile is promoted out
 * of Setup into Analysing; every other profile stays configuration. */
function groupOf(asset: WorkspaceAsset, activeGraphProfileId: string | null): AssetGroupKey {
  switch (asset.kind) {
    case "graph-profile":
      return asset.id === activeGraphProfileId ? "analysing" : "setup";
    case "run":
    case "report":
      return "results";
    case "requirements":
    case "document":
      return "inputs";
    default:
      // connection-profile, analysis-catalog, use-cases, retention
      return "setup";
  }
}

interface AssetExplorerProps {
  assets: WorkspaceAsset[];
  /** The asset open on the canvas, marked in the list. */
  selectedAssetId?: string | null;
  health: WorkspaceHealth | null;
  auditEvents: Array<Record<string, unknown>>;
  onSelectAsset: (asset: WorkspaceAsset) => void;
  onOpenConnectionProfile: (connectionProfileId: string) => void;
  onVerifyConnectionProfile: (connectionProfileId: string) => void;
  onRequestDeleteConnectionProfile: (asset: WorkspaceAsset) => void;
  onRequestDeleteGraphProfile: (asset: WorkspaceAsset) => void;
  onRequestDiscoverGraph: (asset: WorkspaceAsset) => void;
  onOpenDocument: (documentId: string) => void;
  onOpenGraphProfile: (graphProfileId: string) => void;
  onRequestStartRequirementsCopilot: (asset: WorkspaceAsset) => void;
  /** Reopen the Requirements Copilot pre-populated from the workspace's active
   * RequirementVersion. The Assets panel surfaces ONE consolidated
   * "Requirements" row, so this handler always implies "reopen from active";
   * the shell resolves the active version id from its own state. */
  onRequestReopenRequirementsCopilot: (asset: WorkspaceAsset) => void;
  onRequestAssetInfo: (asset: WorkspaceAsset) => void;
  onOpenRun: (runId: string) => void;
  onStartRun: (asset: WorkspaceAsset) => void;
  onOpenReport: (reportId: string) => void;
  onRequestPublishReport: (asset: WorkspaceAsset) => void;
  onRequestDeleteRun: (asset: WorkspaceAsset) => void;
  onOpenMenu: (menu: ContextMenuState) => void;
  /** Primary "where do I start" actions surfaced at the top of the panel. */
  onRequestConnectDatabase: () => void;
  /** Three analysis modes (fast → comprehensive). */
  onRequestQuickAnalysis: () => void;
  /** Workspace-level actions (FR-1, FR-13). Built by buildWorkspaceActions
   * in the shell so the canvas menu and these menus cannot disagree. */
  workspaceActions: ContextMenuItem[];
  /** FR-75: starts immediately. There is nothing to ask the user for. */
  onRequestAutonomousAnalysis: () => void;
  isStartingAutonomousAnalysis?: boolean;
  onRequestGuidedAnalysis: () => void;
  onRequestDetailedAnalysis: () => void;
  /** Whether the workspace has at least one graph profile (gates the three
   * analysis modes, which need a graph to run against). */
  hasGraphProfile: boolean;
  /** Which graph profile the workspace is pointed at, so it can be promoted
   * out of Setup into its own group. */
  activeGraphProfileId: string | null;
}

export function AssetExplorer({
  assets,
  selectedAssetId = null,
  health,
  auditEvents,
  onSelectAsset,
  onOpenConnectionProfile,
  onVerifyConnectionProfile,
  onRequestDeleteConnectionProfile,
  onRequestDeleteGraphProfile,
  onRequestDiscoverGraph,
  onOpenDocument,
  onOpenGraphProfile,
  onRequestStartRequirementsCopilot,
  onRequestReopenRequirementsCopilot,
  onRequestAssetInfo,
  onOpenRun,
  onStartRun,
  onOpenReport,
  onRequestPublishReport,
  onRequestDeleteRun,
  onOpenMenu,
  onRequestConnectDatabase,
  onRequestQuickAnalysis,
  workspaceActions,
  onRequestAutonomousAnalysis,
  isStartingAutonomousAnalysis = false,
  onRequestGuidedAnalysis,
  onRequestDetailedAnalysis,
  hasGraphProfile,
  activeGraphProfileId
}: AssetExplorerProps) {
  // Setup collapses once the workspace is set up, because it is configuration
  // consulted occasionally and it holds the two empty admin canvases that used
  // to sit among results looking equally significant.
  //
  // But it starts OPEN while there is no active graph, because that is where
  // "Discover graph" lives — the step that unblocks everything else. Collapsing
  // it for a new workspace would hide the only way forward, which is the same
  // dead end as the disabled analysis buttons.
  // Only explicit user choices live in state. The default is derived at render
  // time because the workspace loads AFTER first render: initialising from
  // activeGraphProfileId captured it while still null, so Setup opened and
  // stayed open forever.
  const [groupOverrides, setGroupOverrides] = useState<
    Partial<Record<AssetGroupKey, boolean>>
  >({});
  const isGroupOpen = (key: AssetGroupKey) =>
    groupOverrides[key] ?? (key === "setup" ? activeGraphProfileId === null : true);

  const grouped = useMemo(() => {
    const buckets: Record<AssetGroupKey, WorkspaceAsset[]> = {
      analysing: [],
      results: [],
      inputs: [],
      setup: []
    };
    for (const asset of assets) {
      buckets[groupOf(asset, activeGraphProfileId)].push(asset);
    }
    return buckets;
  }, [assets, activeGraphProfileId]);

  /** The ways to analyse, least effort first. */
  const analysisModes: ContextMenuItem[] = [
    {
      id: "autonomous-analysis",
      label: "Autonomous",
      description: "Picks the analyses from the schema",
      disabled: isStartingAutonomousAnalysis,
      onSelect: onRequestAutonomousAnalysis
    },
    {
      id: "quick-analysis",
      label: "Quick",
      description: "One question, one report",
      onSelect: onRequestQuickAnalysis
    },
    {
      id: "guided-analysis",
      label: "Guided",
      description: "Answer a few questions first",
      onSelect: onRequestGuidedAnalysis
    },
    {
      id: "detailed-analysis",
      label: "Detailed",
      description: "From full business requirements",
      onSelect: onRequestDetailedAnalysis
    }
  ];

  // Naming the graph on every row says nothing when there is only one.
  const showsTarget =
    new Set(assets.flatMap((asset) => asset.target ?? [])).size > 1;

  const handlers: RowHandlers = {
    onDiscoverGraph: onRequestDiscoverGraph,
    onVerifyConnection: onVerifyConnectionProfile,
    onStartCopilot: onRequestStartRequirementsCopilot,
    onReopenCopilot: onRequestReopenRequirementsCopilot,
    onStartRun: onStartRun,
    onPublishReport: onRequestPublishReport
  };

  /** Full action set, behind the row's "More actions" button and on
   * right-click.
   *
   * The items themselves come from buildAssetMenuItems, which the canvas
   * action bar also renders. One definition, every surface (NFR-23).
   */
  const assetMenuHandlers: AssetMenuHandlers = {
    onOpenInCanvas: (asset) => {
      if (asset.kind === "run") {
        onOpenRun(asset.id);
        return;
      }
      if (asset.kind === "connection-profile") {
        onOpenConnectionProfile(asset.id);
        return;
      }
      if (asset.kind === "graph-profile") {
        onOpenGraphProfile(asset.id);
        return;
      }
      if (asset.kind === "document") {
        onOpenDocument(asset.id);
        return;
      }
      onSelectAsset(asset);
    },
    onViewInfo: (asset) => {
      onSelectAsset(asset);
      onRequestAssetInfo(asset);
    },
    onCopyId: (asset) => void navigator.clipboard?.writeText(asset.id),
    onVerifyConnection: (asset) => onVerifyConnectionProfile(asset.id),
    onDiscoverGraph: onRequestDiscoverGraph,
    onDeleteConnectionProfile: onRequestDeleteConnectionProfile,
    onStartCopilot: onRequestStartRequirementsCopilot,
    onDeleteGraphProfile: onRequestDeleteGraphProfile,
    onReopenCopilot: onRequestReopenRequirementsCopilot,
    onStartRun: onStartRun,
    onRetryRun: (asset) => onOpenRun(asset.id),
    onDeleteRun: onRequestDeleteRun,
    onViewReport: (asset) => onOpenReport(asset.id),
    onPublishReport: onRequestPublishReport
  };

  const openContextMenu = (asset: WorkspaceAsset, event: React.MouseEvent) => {
    event.preventDefault();
    onOpenMenu({
      x: event.clientX,
      y: event.clientY,
      items: buildAssetMenuItems(asset, assetMenuHandlers)
    });
  };

  const openRowMenu = (
    asset: WorkspaceAsset,
    event: React.MouseEvent<HTMLButtonElement>
  ) => {
    // The shell closes any open menu on click, so this click must not reach it.
    event.stopPropagation();
    // Anchored to the button, not the pointer: Enter and Space produce a click
    // with no coordinates.
    const rect = event.currentTarget.getBoundingClientRect();
    onOpenMenu({
      x: rect.left,
      y: rect.bottom + 4,
      items: buildAssetMenuItems(asset, assetMenuHandlers)
    });
  };

  return (
    <aside className="asset-explorer" aria-label="Workspace assets">
      <div className="workspace-brand">
        {/* Imported, not a "/arango-logo.png" string: Next adds the mount
            prefix to an imported file's URL but not to a string, so the string
            404s once deployed (NFR-21). */}
        <img
          className="workspace-brand-logo"
          src={arangoLogo.src}
          alt="Arango"
          width={343}
          height={76}
        />
        <h1>Graph Analytics Workspace</h1>
      </div>

      <section className="workspace-menus" aria-label="Workspace">
        {hasGraphProfile ? (
          <WorkspaceMenuButton
            primary
            label={isStartingAutonomousAnalysis ? "Starting" : "New analysis"}
            items={analysisModes}
          />
        ) : (
          // Every analysis needs a graph, and a graph needs a database.
          <button
            type="button"
            className="workspace-menu-trigger"
            data-primary="true"
            onClick={onRequestConnectDatabase}
          >
            <DatabaseIcon />
            Connect database
          </button>
        )}
        <div className="workspace-menus-secondary">
          <WorkspaceMenuButton
            label="Add"
            items={workspaceActions.filter((item) => item.group === "create")}
          />
          <WorkspaceMenuButton
            label="Workspace"
            items={workspaceActions.filter((item) => item.group === "workspace")}
          />
        </div>
      </section>

      {GROUPS.map((group) => {
        const rows = grouped[group.key];
        if (rows.length === 0 && !group.alwaysShow) {
          return null;
        }
        const collapsed = group.collapsible && !isGroupOpen(group.key);
        return (
          <section className="asset-section" key={group.key}>
            {group.collapsible ? (
              <button
                type="button"
                className="asset-group-toggle"
                aria-expanded={!collapsed}
                onClick={() =>
                  setGroupOverrides((current) => ({
                    ...current,
                    [group.key]: !isGroupOpen(group.key)
                  }))
                }
              >
                {collapsed ? <ChevronRightIcon /> : <ChevronDownIcon />}
                <h2>{group.title}</h2>
                <span className="muted">{rows.length}</span>
              </button>
            ) : (
              <div className="asset-group-head">
                <h2>{group.title}</h2>
              </div>
            )}
            {collapsed ? null : rows.length === 0 ? (
              <p className="muted asset-group-empty">{group.empty}</p>
            ) : (
              <div
                className="asset-list"
                // Setup rows hold the step that unblocks everything else, so
                // their verbs are never behind a hover.
                data-verbs={group.key === "setup" ? "shown" : undefined}
              >
                {rows.map((asset) => (
                  <AssetRow
                    key={asset.id}
                    asset={asset}
                    detail={rowDetail(asset, showsTarget)}
                    isSelected={asset.id === selectedAssetId}
                    actions={primaryActions(asset, handlers)}
                    onSelect={() => onSelectAsset(asset)}
                    onContextMenu={(event) => openContextMenu(asset, event)}
                    onOpenMenu={(event) => openRowMenu(asset, event)}
                  />
                ))}
              </div>
            )}
          </section>
        );
      })}

      {/* Status, not navigation. Below the groups so "what am I analysing"
          is the first thing in the panel rather than a screen down. */}
      <WorkspaceHealthSummary health={health} />
      <RecentAuditEvents events={auditEvents} />
    </aside>
  );
}

function RecentAuditEvents({ events }: { events: Array<Record<string, unknown>> }) {
  if (events.length === 0) {
    return null;
  }
  return (
    <details className="rail-details" aria-label="Recent audit activity">
      <summary>Recent activity</summary>
      <ul>
        {events.slice(0, 6).map((event, index) => (
          <li
            key={String(event.audit_event_id ?? event.event_id ?? index)}
            title={String(event.entity_id ?? event.target_id ?? "")}
          >
            {sentenceCase(String(event.action ?? event.type ?? "event"))}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Setup problems, when there are any. A healthy workspace needs no card. */
function WorkspaceHealthSummary({ health }: { health: WorkspaceHealth | null }) {
  if (!health || health.issues.length === 0) {
    return null;
  }
  return (
    <section className="health-card" data-status={health.status} aria-label="Workspace health">
      <strong>Needs attention</strong>
      <ul>
        {health.issues.slice(0, 3).map((issue) => (
          <li key={issue.code}>{issue.message}</li>
        ))}
      </ul>
    </section>
  );
}

/** A row's one or two most useful actions, shown on the row itself.
 *
 * Every one of these already existed — reachable only by right-clicking the
 * correct object, which is why 32 actions were effectively undiscoverable.
 * This is the visible path for the verbs people actually reach for.
 * Deliberately capped at two: a row with five buttons is its own kind of
 * unreadable. The full set, deletes included, is behind the row's "More
 * actions" button.
 */
function primaryActions(
  asset: WorkspaceAsset,
  handlers: RowHandlers
): RowAction[] {
  switch (asset.kind) {
    case "connection-profile":
      return [
        // The step that unblocks everything else: without a graph profile the
        // database cannot be analysed or selected.
        { label: "Discover graph", onClick: () => handlers.onDiscoverGraph(asset) },
        { label: "Verify", onClick: () => handlers.onVerifyConnection(asset.id) }
      ];
    case "graph-profile":
      return [
        { label: "Start copilot", onClick: () => handlers.onStartCopilot(asset) }
      ];
    case "requirements":
      return [
        { label: "Reopen copilot", onClick: () => handlers.onReopenCopilot(asset) }
      ];
    case "run":
      // A run that has started has nothing left to start.
      return !asset.status || asset.status === "queued"
        ? [{ label: "Start", onClick: () => handlers.onStartRun(asset) }]
        : [];
    case "report":
      return asset.status === "published"
        ? []
        : [{ label: "Publish", onClick: () => handlers.onPublishReport(asset) }];
    default:
      return [];
  }
}

interface RowAction {
  label: string;
  onClick: () => void;
}

interface RowHandlers {
  onDiscoverGraph: (asset: WorkspaceAsset) => void;
  onVerifyConnection: (connectionProfileId: string) => void;
  onStartCopilot: (asset: WorkspaceAsset) => void;
  onReopenCopilot: (asset: WorkspaceAsset) => void;
  onStartRun: (asset: WorkspaceAsset) => void;
  onPublishReport: (asset: WorkspaceAsset) => void;
}

/** One asset row: a select target plus its visible actions.
 *
 * The row used to be a single <button>, which is why the actions could not
 * live on it — nesting a button inside a button is invalid. The wrapper is now
 * a div carrying the context menu, with the label as the button so click and
 * keyboard selection behave as before.
 */
export function AssetRow({
  asset,
  detail = asset.description ?? asset.kind,
  isSelected = false,
  actions,
  onSelect,
  onContextMenu,
  onOpenMenu
}: {
  asset: WorkspaceAsset;
  detail?: string;
  isSelected?: boolean;
  actions: RowAction[];
  onSelect: () => void;
  onContextMenu: (event: React.MouseEvent) => void;
  onOpenMenu: (event: React.MouseEvent<HTMLButtonElement>) => void;
}) {
  return (
    <div
      className="asset-row"
      data-selected={isSelected ? "true" : undefined}
      onContextMenu={onContextMenu}
    >
      <button
        type="button"
        className="asset-row-main"
        aria-current={isSelected ? "true" : undefined}
        title={[asset.label, asset.description].filter(Boolean).join("\n")}
        onClick={onSelect}
      >
        <AssetIcon asset={asset} />
        <span className="asset-row-text">
          <strong>{asset.label}</strong>
          <span className="muted" suppressHydrationWarning>
            {detail}
          </span>
        </span>
      </button>
      {actions.length > 0 ? (
        <div className="asset-row-actions">
          {actions.map((action) => (
            <button
              key={action.label}
              type="button"
              className="asset-row-action"
              onClick={(event) => {
                // The wrapper is not a button, but the canvas listens for
                // clicks to dismiss menus; keep the action from selecting too.
                event.stopPropagation();
                action.onClick();
              }}
            >
              {action.label}
            </button>
          ))}
        </div>
      ) : null}
      {/* Opens the full menu, for the actions that are not on the row (NFR-23). */}
      <button
        type="button"
        className="asset-row-more"
        aria-haspopup="menu"
        aria-label={`More actions for ${asset.label}`}
        title="More actions"
        onClick={onOpenMenu}
      >
        <MoreIcon />
      </button>
    </div>
  );
}

/** A run's or report's second line. Other assets keep their description. */
export function rowDetail(asset: WorkspaceAsset, showsTarget: boolean): string {
  if (!asset.status) {
    return asset.description ?? asset.kind;
  }
  const started = asset.startedAt ? new Date(asset.startedAt) : null;
  return [
    sentenceCase(asset.status),
    started && !Number.isNaN(started.getTime())
      ? new Intl.DateTimeFormat(undefined, {
          month: "short",
          day: "numeric",
          hour: "numeric",
          minute: "2-digit"
        }).format(started)
      : null,
    showsTarget ? asset.target : null
  ]
    .filter(Boolean)
    .join(", ");
}

/** A run shows how it ended; everything else shows what it is. */
function AssetIcon({ asset }: { asset: WorkspaceAsset }): ReactNode {
  switch (asset.kind) {
    case "run":
      return <StatusIcon status={asset.status ?? "queued"} />;
    case "report":
    case "document":
      return <FileTextIcon />;
    case "graph-profile":
      return <GraphIcon />;
    case "connection-profile":
      return <DatabaseIcon />;
    case "requirements":
      return <ListIcon />;
    default:
      return <SettingsIcon />;
  }
}
