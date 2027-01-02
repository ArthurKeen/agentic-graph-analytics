"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArchiveWorkspaceConfirmationOverlay } from "./ArchiveWorkspaceConfirmationOverlay";
import { AssetExplorer } from "./AssetExplorer";
import { ContextMenu } from "./ContextMenu";
import { CreateConnectionProfileOverlay } from "./CreateConnectionProfileOverlay";
import { CreateWorkspaceOverlay } from "./CreateWorkspaceOverlay";
import { CreateWorkflowRunOverlay } from "./CreateWorkflowRunOverlay";
import { CrossTenantRunConfirmationOverlay } from "./CrossTenantRunConfirmationOverlay";
import { DeleteConnectionProfileConfirmationOverlay } from "./DeleteConnectionProfileConfirmationOverlay";
import { DeleteRunConfirmationOverlay } from "./DeleteRunConfirmationOverlay";
import { DiscoverGraphProfileOverlay } from "./DiscoverGraphProfileOverlay";
import { EditWorkspaceOverlay } from "./EditWorkspaceOverlay";
import { HintLayer } from "./HintLayer";
import { HomeCanvas } from "./HomeCanvas";
import { FloatingDetailPanel } from "./FloatingDetailPanel";
import { ImportWorkspaceBundleOverlay } from "./ImportWorkspaceBundleOverlay";
import { UploadSourceDocumentOverlay } from "./UploadSourceDocumentOverlay";
import { PublishReportConfirmationOverlay } from "./PublishReportConfirmationOverlay";
import { QuickAnalysisOverlay } from "./QuickAnalysisOverlay";
import { StartRequirementsCopilotOverlay } from "./StartRequirementsCopilotOverlay";
import { ThemeToggle } from "./ThemeToggle";
import { WorkspaceCanvas } from "./WorkspaceCanvas";
import { useWorkspaceData } from "./useWorkspaceData";
import { buildAnalysisModes } from "./contextMenus/analysisModes";
import { buildAssetMenuItems } from "./contextMenus/forAsset";
import { buildWorkspaceActions } from "./contextMenus/canvas";
import type { ContextMenuItem, ContextMenuState } from "./contextMenus/types";
import type {
  ConnectionVerificationResult,
  GraphProfileSummary,
  QuickAnalysisInput,
  RequirementInterview,
  RequirementVersion,
  WorkflowDAGNode,
  WorkflowRunStatusView,
  WorkflowRunSummary,
  WorkspaceAsset,
  WorkspaceSummary
} from "@/lib/product-api/types";
import { graphTarget, resolveArtifactAsset } from "@/lib/product-api/client";
import { TERM_HINTS } from "@/lib/hints";
import { runAsset, withStatus } from "@/lib/runLabel";
import { isActiveRun } from "@/lib/runView";

interface WorkspaceShellProps {
  initialWorkspaceId?: string;
  initialRunId?: string;
  /** Deep-link target: render the Requirements canvas with this specific
   * version selected (read-only history mode if it isn't the active version).
   * Sourced from `?requirementVersion=` in the URL; once the user changes the
   * dropdown the URL is rewritten to match. */
  initialRequirementVersionId?: string;
}

export function WorkspaceShell({
  initialWorkspaceId,
  initialRunId,
  initialRequirementVersionId
}: WorkspaceShellProps) {
  const {
    assets,
    connectionProfileById,
    graphProfileById,
    documentById,
    dagByRunId,
    recoveryActionsByRunId,
    reportById,
    overview,
    health,
    status,
    errorMessage,
    createWorkspace,
    updateWorkspace,
    archiveWorkspace,
    setActiveGraphProfile,
    createConnectionProfile,
    listClusterDatabases,
    listDefaultClusterDatabases,
    deleteConnectionProfile,
    deleteGraphProfile,
    deleteWorkflowRun,
    getConnectionDefaults,
    uploadSourceDocument,
    browseAnalysisCatalog,
    createUseCase,
    setUseCaseStatus,
    setUseCasePriority,
    createAnalysisTemplate,
    updateAnalysisTemplate,
    approveAnalysisTemplate,
    getAnalysisTemplateVersions,
    importAnalysisTemplates,
    importVerticalProject,
    getRetentionPolicy,
    setRetentionPolicy,
    applyRetentionPolicy,
    listAnalysisExecutions,
    compareAnalysisExecutions,
    getAnalysisLineage,
    listConnectionProfileGraphs,
    discoverGraphProfile,
    startRequirementsCopilot,
    answerRequirementsCopilotQuestion,
    generateRequirementsCopilotDraft,
    approveRequirementsCopilotDraft,
    verifyConnectionProfile,
    publishReport,
    exportReport,
    exportWorkspaceBundle,
    importWorkspaceBundle,
    createWorkflowRun,
    quickAnalysis,
    autonomousAnalysis,
    startWorkflowRun,
    cancelWorkflowRun,
    getWorkflowRunStatus,
    updateWorkflowStep,
    requirementVersions,
    approvedRequirementVersion: activeApprovedRequirementVersion,
    promoteExtractedRequirements,
    refreshOverview,
    refreshRun
  } = useWorkspaceData({
    initialWorkspaceId,
    initialRunId
  });
  const [selectedAsset, setSelectedAsset] = useState<WorkspaceAsset | null>(null);
  const [selectedStep, setSelectedStep] = useState<WorkflowDAGNode | null>(null);
  // The asset info panel is opt-in (right-click → View Info) so it does not
  // obscure per-canvas action buttons like "Start Requirements Copilot".
  const [isAssetInfoOpen, setIsAssetInfoOpen] = useState(false);
  const [menu, setMenu] = useState<ContextMenuState | null>(null);
  const [showHelp, setShowHelp] = useState(false);
  const [pendingDeleteRun, setPendingDeleteRun] = useState<WorkspaceAsset | null>(null);
  const [pendingDeleteConnectionProfile, setPendingDeleteConnectionProfile] =
    useState<WorkspaceAsset | null>(null);
  const [pendingDeleteGraphProfile, setPendingDeleteGraphProfile] =
    useState<WorkspaceAsset | null>(null);
  const [isDeletingRun, setIsDeletingRun] = useState(false);
  const [deleteRunResultsKept, setDeleteRunResultsKept] = useState<string | null>(null);
  const [deleteRunErrorMessage, setDeleteRunErrorMessage] = useState<string | null>(
    null
  );
  const [isDeletingConnectionProfile, setIsDeletingConnectionProfile] = useState(false);
  const [deleteConnectionProfileError, setDeleteConnectionProfileError] = useState<
    string | null
  >(null);
  const [pendingPublishReport, setPendingPublishReport] = useState<WorkspaceAsset | null>(null);
  const [pendingDiscoverGraph, setPendingDiscoverGraph] = useState<WorkspaceAsset | null>(null);
  const [pendingStartCopilot, setPendingStartCopilot] = useState<WorkspaceAsset | null>(null);
  // FR-65: a run on a tenant-sharded deployment is confirmed once before it
  // launches; `null` means no confirmation is pending.
  const [pendingCrossTenantRun, setPendingCrossTenantRun] =
    useState<WorkspaceAsset | null>(null);
  // When non-null, the start overlay is invoked in "reopen" mode; the
  // basedOnVersion is passed through to the backend so the new interview is
  // pre-populated from this approved RequirementVersion and the prior version
  // gets flipped to SUPERSEDED on approve.
  const [pendingReopenVersion, setPendingReopenVersion] = useState<{
    requirementVersionId: string;
    version: number;
  } | null>(null);
  const [showCreateWorkspace, setShowCreateWorkspace] = useState(false);
  const [showEditWorkspace, setShowEditWorkspace] = useState(false);
  const [showArchiveWorkspace, setShowArchiveWorkspace] = useState(false);
  const [editWorkspaceErrorMessage, setEditWorkspaceErrorMessage] = useState<string | null>(null);
  const [archiveWorkspaceErrorMessage, setArchiveWorkspaceErrorMessage] = useState<string | null>(
    null
  );
  const [isSavingWorkspaceEdit, setIsSavingWorkspaceEdit] = useState(false);
  const [isArchivingWorkspace, setIsArchivingWorkspace] = useState(false);
  const [showCreateConnectionProfile, setShowCreateConnectionProfile] = useState(false);
  const [showCreateWorkflowRun, setShowCreateWorkflowRun] = useState(false);
  const [showQuickAnalysis, setShowQuickAnalysis] = useState(false);
  const [isRunningQuickAnalysis, setIsRunningQuickAnalysis] = useState(false);
  const [quickAnalysisErrorMessage, setQuickAnalysisErrorMessage] = useState<string | null>(null);
  const [isStartingAutonomous, setIsStartingAutonomous] = useState(false);
  const [createConnectionErrorMessage, setCreateConnectionErrorMessage] = useState<string | null>(
    null
  );
  const [createWorkspaceErrorMessage, setCreateWorkspaceErrorMessage] = useState<string | null>(
    null
  );
  const [createWorkflowRunErrorMessage, setCreateWorkflowRunErrorMessage] = useState<
    string | null
  >(null);
  const [isCreatingConnectionProfile, setIsCreatingConnectionProfile] = useState(false);
  const [isCreatingWorkspace, setIsCreatingWorkspace] = useState(false);
  const [isCreatingWorkflowRun, setIsCreatingWorkflowRun] = useState(false);
  const [verifyingConnectionProfileId, setVerifyingConnectionProfileId] = useState<string | null>(
    null
  );
  const [connectionVerificationById, setConnectionVerificationById] = useState<
    Record<string, ConnectionVerificationResult>
  >({});
  const [connectionVerificationErrorMessage, setConnectionVerificationErrorMessage] = useState<
    string | null
  >(null);
  const [discoverGraphErrorMessage, setDiscoverGraphErrorMessage] = useState<string | null>(null);
  const [discoveringGraphConnectionProfileId, setDiscoveringGraphConnectionProfileId] = useState<
    string | null
  >(null);
  const [startingCopilotGraphProfileId, setStartingCopilotGraphProfileId] = useState<string | null>(
    null
  );
  const [startCopilotErrorMessage, setStartCopilotErrorMessage] = useState<string | null>(null);
  const [requirementsCopilotErrorMessage, setRequirementsCopilotErrorMessage] = useState<
    string | null
  >(null);
  const [isSavingCopilotAnswer, setIsSavingCopilotAnswer] = useState(false);
  const [isGeneratingRequirementsDraft, setIsGeneratingRequirementsDraft] = useState(false);
  const [isApprovingRequirementsDraft, setIsApprovingRequirementsDraft] = useState(false);
  const [activeRequirementInterview, setActiveRequirementInterview] =
    useState<RequirementInterview | null>(null);
  const [approvedRequirementVersion, setApprovedRequirementVersion] =
    useState<RequirementVersion | null>(null);
  const [publishErrorMessage, setPublishErrorMessage] = useState<string | null>(null);
  const [publishingReportId, setPublishingReportId] = useState<string | null>(null);
  const [startingRunId, setStartingRunId] = useState<string | null>(null);
  const [updatingStepId, setUpdatingStepId] = useState<string | null>(null);
  const [runActionMessage, setRunActionMessage] = useState<string | null>(null);
  const [runActionErrorMessage, setRunActionErrorMessage] = useState<string | null>(null);
  // FR-31a: live status snapshot for the currently-selected agentic
  // run. Polled every few seconds while the run is RUNNING so the
  // canvas can reflect supervisor-side transitions (e.g. cancel
  // delivered → cancelled, runner crash → failed) without a manual
  // refresh. ``null`` means we have nothing to show yet (demo mode,
  // non-agentic run, or first poll hasn't returned).
  const [agenticRunStatus, setAgenticRunStatus] =
    useState<WorkflowRunStatusView | null>(null);
  const [canvasActionMessage, setCanvasActionMessage] = useState<string | null>(null);
  const [exportMessage, setExportMessage] = useState<string | null>(null);
  const [exportErrorMessage, setExportErrorMessage] = useState<string | null>(null);
  const [showImportWorkspaceBundle, setShowImportWorkspaceBundle] = useState(false);
  const [isImportingWorkspaceBundle, setIsImportingWorkspaceBundle] = useState(false);
  const [importWorkspaceErrorMessage, setImportWorkspaceErrorMessage] = useState<string | null>(
    null
  );
  const [importWorkspaceMessage, setImportWorkspaceMessage] = useState<string | null>(null);
  const [showUploadDocument, setShowUploadDocument] = useState(false);
  const [isUploadingDocument, setIsUploadingDocument] = useState(false);
  const [uploadDocumentErrorMessage, setUploadDocumentErrorMessage] = useState<
    string | null
  >(null);
  const [uploadDocumentMessage, setUploadDocumentMessage] = useState<string | null>(null);
  const [publishedReportIds, setPublishedReportIds] = useState<Set<string>>(() => new Set());
  // No local "deleted runs" set any more: deleting a run now removes it
  // server-side and refreshOverview() drops it from `assets`. The old set only
  // hid the row, so the run came back on refresh while the dialog claimed an
  // irreversible action (NFR-19).
  const visibleAssets = useMemo(
    () =>
      assets.map((asset) =>
        asset.kind === "report" && publishedReportIds.has(asset.id)
          ? withStatus(asset, "published")
          : asset
      ),
    [assets, publishedReportIds]
  );

  const linkedRunRef = useRef<string | null>(initialRunId ?? null);
  useEffect(() => {
    const current = visibleAssets.find((asset) => asset.id === selectedAsset?.id);
    if (current) {
      // The selection is a copy. Swap in the listed asset once its status or
      // graph has moved on, or the header keeps offering last minute's actions.
      if (current.description !== selectedAsset?.description) {
        setSelectedAsset(current);
      }
      return;
    }

    // A link to a run opens that run, once. Everything else starts at home.
    const linked = visibleAssets.find((asset) => asset.id === linkedRunRef.current);
    if (linked) {
      linkedRunRef.current = null;
    }
    if (linked || selectedAsset) {
      setSelectedAsset(linked ?? null);
      setSelectedStep(null);
    }
  }, [selectedAsset, visibleAssets]);

  const dagView = useMemo(
    () => (selectedAsset?.kind === "run" ? dagByRunId[selectedAsset.id] ?? null : null),
    [dagByRunId, selectedAsset]
  );
  const selectedStepRecoveryActions = useMemo(() => {
    if (!selectedStep || selectedAsset?.kind !== "run") {
      return [];
    }
    return recoveryActionsByRunId[selectedAsset.id]?.[selectedStep.id] ?? [];
  }, [recoveryActionsByRunId, selectedAsset, selectedStep]);
  const reportBundle = useMemo(
    () => (selectedAsset?.kind === "report" ? reportById[selectedAsset.id] ?? null : null),
    [reportById, selectedAsset]
  );
  const runReports = useMemo(
    () =>
      selectedAsset?.kind === "run"
        ? Object.values(reportById).filter(
            (report) => report.manifest.runId === selectedAsset.id
          )
        : [],
    [reportById, selectedAsset]
  );
  const connectionProfile = useMemo(
    () =>
      selectedAsset?.kind === "connection-profile"
        ? connectionProfileById[selectedAsset.id] ?? null
        : null,
    [connectionProfileById, selectedAsset]
  );
  const graphProfile = useMemo(
    () =>
      selectedAsset?.kind === "graph-profile"
        ? graphProfileById[selectedAsset.id] ?? null
        : null,
    [graphProfileById, selectedAsset]
  );
  const sourceDocument = useMemo(
    () =>
      selectedAsset?.kind === "document"
        ? documentById[selectedAsset.id] ?? null
        : null,
    [documentById, selectedAsset]
  );
  const requirementVersionById = useMemo(
    () =>
      Object.fromEntries(
        requirementVersions.map((version) => [
          version.requirementVersionId,
          version
        ])
      ),
    [requirementVersions]
  );
  // The Assets panel exposes ONE consolidated "Requirements" row per
  // workspace; the canvas owns version selection via a dropdown. `null` means
  // "follow the active version" — newly approved versions auto-advance the
  // view without forcing the user to re-pick. URL deep-links seed this with
  // an explicit id; the URL is rewritten whenever the user picks a different
  // version (see effect below).
  const [isPromotingRequirements, setIsPromotingRequirements] = useState(false);
  const [promoteRequirementsErrorMessage, setPromoteRequirementsErrorMessage] =
    useState<string | null>(null);
  const [selectedRequirementVersionId, setSelectedRequirementVersionId] = useState<
    string | null
  >(initialRequirementVersionId ?? null);

  // Keep the URL in sync with the dropdown so the current view is shareable
  // and the back/forward buttons make sense. We use replaceState (not push)
  // so the dropdown doesn't pollute browser history with one entry per
  // version pick. SSR guards: only touch `window` on the client.
  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const url = new URL(window.location.href);
    if (selectedRequirementVersionId) {
      url.searchParams.set("requirementVersion", selectedRequirementVersionId);
    } else {
      url.searchParams.delete("requirementVersion");
    }
    if (url.toString() !== window.location.href) {
      window.history.replaceState(null, "", url.toString());
    }
  }, [selectedRequirementVersionId]);

  // Pre-fill value for the StartRequirementsCopilotOverlay's "Domain" input.
  // Priority:
  //   1. The prior version's metadata.domain (set by the service when the
  //      version was approved through the Copilot — see service.py).
  //   2. The workspace's customer_name with a trailing " Demo" stripped
  //      (covers seeded demos like "AdTech Demo" → "AdTech").
  //   3. Empty string (first-time interview, no signal — user types it).
  // The user can always overwrite the prefilled value in the form.
  const startCopilotDefaultDomain = useMemo(() => {
    if (pendingReopenVersion) {
      const priorVersion = requirementVersionById[pendingReopenVersion.requirementVersionId];
      const priorDomain = priorVersion?.metadata?.domain;
      if (typeof priorDomain === "string" && priorDomain.trim().length > 0) {
        return priorDomain;
      }
    }
    const customerName = overview?.workspace?.customer_name?.trim();
    if (customerName) {
      return customerName.replace(/\s+demo$/i, "").trim();
    }
    return "";
  }, [pendingReopenVersion, requirementVersionById, overview]);

  // Project the loaded overview into a `WorkspaceSummary` so the edit
  // overlay and archive confirmation can render current values without
  // round-tripping through the API. ``null`` means we have nothing to edit
  // (no workspace loaded, or the loader is still resolving) and the
  // canvas hides the action.
  const currentWorkspaceSummary: WorkspaceSummary | null = useMemo(() => {
    const ws = overview?.workspace;
    if (!ws?.workspace_id) {
      return null;
    }
    return {
      workspaceId: ws.workspace_id,
      customerName: ws.customer_name,
      projectName: ws.project_name,
      environment: ws.environment,
      description: ws.description ?? "",
      status: ws.status ?? "active",
      activeGraphProfileId: ws.active_graph_profile_id ?? null,
      tags: ws.tags ?? []
    };
  }, [overview]);

  // The hook rebuilds these on every render. Read through a ref, so that the
  // poll below restarts when the run changes and not each time it sets state.
  const runApiRef = useRef({ getWorkflowRunStatus, refreshRun, refreshOverview });
  useEffect(() => {
    runApiRef.current = { getWorkflowRunStatus, refreshRun, refreshOverview };
  });

  const selectedRunId = selectedAsset?.kind === "run" ? selectedAsset.id : null;
  // `assets` changes the moment the workspace loads, but `selectedAsset` holds
  // the demo seed for a tick after that, and polling it asked a real backend
  // for a run that does not exist. Covers a run deleted in another tab too.
  const selectedRunPresent =
    selectedRunId !== null &&
    assets.some((asset) => asset.kind === "run" && asset.id === selectedRunId);
  const selectedRunIsActive = isActiveRun(
    selectedRunId !== null ? dagByRunId[selectedRunId]?.status : undefined
  );
  const [runLoadError, setRunLoadError] = useState<string | null>(null);

  // Load the open run, and keep loading it while it is going (FR-31a, FR-39).
  // A setTimeout chain, so a slow response cannot queue overlapping requests.
  useEffect(() => {
    setRunLoadError(null);
    if (selectedRunId === null || !selectedRunPresent || status !== "ready") {
      setAgenticRunStatus(null);
      return;
    }
    const runId = selectedRunId;
    let cancelled = false;
    let timeoutId: ReturnType<typeof setTimeout> | null = null;

    async function poll() {
      let keepPolling = true;
      try {
        const dag = await runApiRef.current.refreshRun(runId);
        const isAgentic =
          dag?.workflowMode === "agentic" || dag?.workflowMode === "parallel_agentic";
        const snapshot = isAgentic
          ? await runApiRef.current.getWorkflowRunStatus(runId)
          : null;
        keepPolling = isActiveRun(dag?.status);
        if (selectedRunIsActive && !keepPolling) {
          // It finished while we watched. Its reports are new to this page.
          await runApiRef.current.refreshOverview();
        }
        if (!cancelled) {
          setAgenticRunStatus(snapshot);
          setRunLoadError(null);
        }
      } catch (error) {
        // Keep what is on screen and try again: an API restart is over in
        // seconds. The message shows only when there is nothing to keep.
        if (!cancelled) {
          setRunLoadError(error instanceof Error ? error.message : "Unknown error");
        }
      }
      if (!cancelled && keepPolling) {
        timeoutId = setTimeout(poll, 3000);
      }
    }

    void poll();
    return () => {
      cancelled = true;
      if (timeoutId !== null) {
        clearTimeout(timeoutId);
      }
    };
  }, [selectedRunId, selectedRunPresent, selectedRunIsActive, status]);

  // The start page lists running work, so keep it current while there is some.
  const watchesRuns =
    selectedAsset === null &&
    status === "ready" &&
    assets.some((asset) => asset.kind === "run" && asset.status === "running");
  useEffect(() => {
    if (!watchesRuns) {
      return;
    }
    const interval = setInterval(() => void runApiRef.current.refreshOverview(), 10000);
    return () => clearInterval(interval);
  }, [watchesRuns]);

  useEffect(() => {
    function closePanels(event: KeyboardEvent) {
      if (event.key !== "Escape") {
        return;
      }
      setMenu(null);
      setShowHelp(false);
      setSelectedStep(null);
      setPendingDeleteRun(null);
      setDeleteRunResultsKept(null);
      setPendingPublishReport(null);
      setPendingDiscoverGraph(null);
      setPendingStartCopilot(null);
      setShowCreateWorkspace(false);
      setShowCreateConnectionProfile(false);
      setCreateWorkspaceErrorMessage(null);
      setShowCreateWorkflowRun(false);
      setCreateConnectionErrorMessage(null);
      setCreateWorkflowRunErrorMessage(null);
      setConnectionVerificationErrorMessage(null);
      setDiscoverGraphErrorMessage(null);
      setStartCopilotErrorMessage(null);
      setRequirementsCopilotErrorMessage(null);
      setPublishErrorMessage(null);
      setRunActionMessage(null);
      setRunActionErrorMessage(null);
      setCanvasActionMessage(null);
      setExportMessage(null);
      setExportErrorMessage(null);
      setShowImportWorkspaceBundle(false);
      setImportWorkspaceErrorMessage(null);
      setImportWorkspaceMessage(null);
    }

    window.addEventListener("keydown", closePanels);
    return () => window.removeEventListener("keydown", closePanels);
  }, []);

  function verifySelectedConnectionProfile(connectionProfileId: string) {
    setConnectionVerificationErrorMessage(null);
    setVerifyingConnectionProfileId(connectionProfileId);
    void verifyConnectionProfile(connectionProfileId)
      .then((result) =>
        setConnectionVerificationById((current) => ({
          ...current,
          [connectionProfileId]: result
        }))
      )
      .catch((error) =>
        setConnectionVerificationErrorMessage(
          error instanceof Error ? error.message : "Failed to verify connection profile"
        )
      )
      .finally(() => setVerifyingConnectionProfileId(null));
  }

  // FR-67b: prefer the workspace's explicitly-chosen active graph
  // profile so the banner is stable across re-orderings (e.g. a tag
  // patch on a *different* profile no longer steals focus). Fall back
  // to the legacy positional rule (latest-updated wins) when the
  // workspace hasn't picked one yet so older snapshots keep rendering.
  const activeGraphProfile = useMemo(() => {
    const activeId = overview?.workspace?.active_graph_profile_id ?? null;
    if (activeId) {
      const picked = graphProfileById[activeId] ?? overview?.latestGraphProfiles?.find(
        (profile) => profile.graphProfileId === activeId
      );
      if (picked) {
        return picked;
      }
    }
    const fromOverview = overview?.latestGraphProfiles?.[0];
    if (fromOverview) {
      return fromOverview;
    }
    const profiles = Object.values(graphProfileById);
    return profiles.length > 0 ? profiles[0] : null;
  }, [graphProfileById, overview]);

  const selectableGraphProfiles = useMemo(() => {
    // De-dupe by id while preserving overview order so the picker
    // shows the same sort the assets panel does. `default` (database
    // scope) is pinned to the top so it's the obvious entry point
    // for users who haven't yet decided on a named-graph scope.
    const ordered = [
      ...(overview?.latestGraphProfiles ?? []),
      ...Object.values(graphProfileById)
    ];
    const seen = new Set<string>();
    const deduped = ordered.filter((profile) => {
      if (!profile || seen.has(profile.graphProfileId)) return false;
      seen.add(profile.graphProfileId);
      return true;
    });
    return deduped.sort((a, b) => {
      const aDefault = a.graphName === "default" ? 0 : 1;
      const bDefault = b.graphName === "default" ? 0 : 1;
      if (aDefault !== bDefault) return aDefault - bDefault;
      return a.graphName.localeCompare(b.graphName);
    });
  }, [graphProfileById, overview]);

  const launchWorkflowRun = useCallback(
    (asset: WorkspaceAsset) => {
      setRunActionMessage(null);
      setRunActionErrorMessage(null);
      setStartingRunId(asset.id);
      void startWorkflowRun(asset.id)
        .then((workflowRun) => {
          setSelectedAsset(withStatus(asset, workflowRun.status));
          setRunActionMessage("Run started.");
        })
        .catch((error) =>
          setRunActionErrorMessage(
            error instanceof Error ? error.message : "Failed to start workflow run"
          )
        )
        .finally(() => setStartingRunId(null));
    },
    [startWorkflowRun]
  );
  // Start and retry are the same request, so both get the FR-65 check: a run
  // on a tenant-sharded deployment is confirmed before it launches.
  const spansTenants = activeGraphProfile?.shardingProfile?.isMultitenant ?? false;
  const requestStartRun = useCallback(
    (asset: WorkspaceAsset) => {
      if (spansTenants) {
        setPendingCrossTenantRun(asset);
        return;
      }
      launchWorkflowRun(asset);
    },
    [launchWorkflowRun, spansTenants]
  );

  const [activeGraphSelectorErrorMessage, setActiveGraphSelectorErrorMessage] =
    useState<string | null>(null);
  const [isSettingActiveGraphProfile, setIsSettingActiveGraphProfile] = useState(false);
  const handleSelectActiveGraphProfile = useCallback(
    async (graphProfileId: string) => {
      if (!overview?.workspace?.workspace_id) return;
      const currentActive = overview.workspace.active_graph_profile_id ?? "";
      if (graphProfileId === currentActive) {
        return;
      }
      setIsSettingActiveGraphProfile(true);
      setActiveGraphSelectorErrorMessage(null);
      try {
        await setActiveGraphProfile(
          overview.workspace.workspace_id,
          graphProfileId || null,
          "workspace-ui"
        );
      } catch (error) {
        setActiveGraphSelectorErrorMessage(
          error instanceof Error
            ? error.message
            : "Failed to update active graph profile"
        );
      } finally {
        setIsSettingActiveGraphProfile(false);
      }
    },
    [overview, setActiveGraphProfile]
  );
  const activeConnectionProfile = useMemo(() => {
    if (!activeGraphProfile) {
      return null;
    }
    return (
      connectionProfileById[activeGraphProfile.connectionProfileId] ??
      overview?.latestConnectionProfiles?.find(
        (profile) => profile.connectionProfileId === activeGraphProfile.connectionProfileId
      ) ??
      null
    );
  }, [activeGraphProfile, connectionProfileById, overview]);

  // FR-1 / FR-13: the same items the canvas right-click menu carries, so the
  // sidebar can render them as visible New and Workspace menus.
  // buildCanvasContextMenu composes buildWorkspaceActions, which is what
  // keeps the two surfaces from drifting apart.
  const workspaceActions = useMemo<ContextMenuItem[]>(
    () =>
      buildWorkspaceActions({
        onCreateWorkspace: () => {
          setCreateWorkspaceErrorMessage(null);
          setShowCreateWorkspace(true);
        },
        onEditWorkspace: currentWorkspaceSummary
          ? () => {
              setEditWorkspaceErrorMessage(null);
              setShowEditWorkspace(true);
            }
          : undefined,
        onArchiveWorkspace:
          currentWorkspaceSummary && currentWorkspaceSummary.status !== "archived"
            ? () => {
                setArchiveWorkspaceErrorMessage(null);
                setShowArchiveWorkspace(true);
              }
            : undefined,
        onCreateConnectionProfile: () => {
          setCreateConnectionErrorMessage(null);
          setShowCreateConnectionProfile(true);
        },
        onCreateWorkflowRun: () => {
          setCreateWorkflowRunErrorMessage(null);
          setShowCreateWorkflowRun(true);
        },
        onExportWorkspace: () => {
          setExportMessage(null);
          setExportErrorMessage(null);
          void exportWorkspaceBundle()
            .then((bundle) => {
              const workspaceId = String(
                bundle.workspace.workspace_id ?? bundle.workspace._key ?? "workspace"
              );
              const filename = `${workspaceId}-aga-workspace-bundle.json`;
              downloadJSON(filename, bundle);
              setExportMessage(`Exported ${filename}`);
            })
            .catch((error) =>
              setExportErrorMessage(
                error instanceof Error
                  ? error.message
                  : "Failed to export workspace bundle"
              )
            );
        },
        onImportWorkspace: () => {
          setImportWorkspaceErrorMessage(null);
          setImportWorkspaceMessage(null);
          setShowImportWorkspaceBundle(true);
        },
        onUploadDocument: currentWorkspaceSummary
          ? () => {
              setUploadDocumentErrorMessage(null);
              setUploadDocumentMessage(null);
              setShowUploadDocument(true);
            }
          : undefined
      }),
    [currentWorkspaceSummary, exportWorkspaceBundle]
  );

  // NFR-23: the canvas header renders these as buttons, the explorer renders
  // them on right-click. Both call buildAssetMenuItems, so an action cannot
  // exist on one surface and not the other.
  const selectedAssetActions = useMemo<ContextMenuItem[]>(() => {
    if (!selectedAsset) {
      return [];
    }
    const select = (asset: WorkspaceAsset) => {
      setSelectedAsset(asset);
      setSelectedStep(null);
    };
    return buildAssetMenuItems(selectedAsset, {
      onOpenInCanvas: select,
      onViewInfo: (asset) => {
        select(asset);
        setIsAssetInfoOpen(true);
      },
      onCopyId: (asset) => void navigator.clipboard?.writeText(asset.id),
      onVerifyConnection: (asset) => {
        select(asset);
        verifySelectedConnectionProfile(asset.id);
      },
      onDiscoverGraph: (asset) => {
        setDiscoverGraphErrorMessage(null);
        setPendingDiscoverGraph(asset);
      },
      onDeleteConnectionProfile: (asset) => {
        setDeleteConnectionProfileError(null);
        setPendingDeleteConnectionProfile(asset);
      },
      onStartCopilot: (asset) => {
        setStartCopilotErrorMessage(null);
        setPendingReopenVersion(null);
        setPendingStartCopilot(asset);
      },
      onDeleteGraphProfile: (asset) => {
        setDeleteConnectionProfileError(null);
        setPendingDeleteGraphProfile(asset);
      },
      onReopenCopilot: (asset) => {
        const graphProfileAsset =
          visibleAssets.find((profile) => profile.kind === "graph-profile") ?? null;
        const priorVersion = activeApprovedRequirementVersion;
        if (!graphProfileAsset || !priorVersion) {
          setStartCopilotErrorMessage(
            "Cannot reopen the Requirements Copilot without an active version and a graph profile in this workspace."
          );
          return;
        }
        setStartCopilotErrorMessage(null);
        select(asset);
        setPendingReopenVersion({
          requirementVersionId: priorVersion.requirementVersionId,
          version: priorVersion.version
        });
        setPendingStartCopilot(graphProfileAsset);
      },
      onStartRun: requestStartRun,
      onRetryRun: requestStartRun,
      onDeleteRun: (asset) => setPendingDeleteRun(asset),
      onViewReport: select,
      onPublishReport: (asset) => setPendingPublishReport(asset)
    });
  }, [
    selectedAsset,
    visibleAssets,
    activeApprovedRequirementVersion,
    requestStartRun,
    verifySelectedConnectionProfile
  ]);

  const openAsset = (asset: WorkspaceAsset) => {
    setSelectedAsset(asset);
    setSelectedStep(null);
  };
  const openReport = (reportId: string) => {
    const report = visibleAssets.find((asset) => asset.id === reportId);
    if (report) {
      openAsset(report);
    }
  };
  const goHome = () => {
    setSelectedAsset(null);
    setSelectedStep(null);
    setIsAssetInfoOpen(false);
  };
  const activeGraphProfileId =
    activeGraphProfile?.graphProfileId ?? selectableGraphProfiles[0]?.graphProfileId ?? null;

  /** Start a run, then show it. Every way to analyze that starts at once ends
   * up here. */
  const openStartedRun = (workflowRun: WorkflowRunSummary) =>
    openAsset(
      runAsset(
        workflowRun,
        activeGraphProfile
          ? graphTarget(activeGraphProfile, activeConnectionProfile?.database)
          : undefined
      )
    );

  const askQuestion = async (input: QuickAnalysisInput) => {
    setQuickAnalysisErrorMessage(null);
    setIsRunningQuickAnalysis(true);
    try {
      const result = await quickAnalysis(input);
      openStartedRun(result.workflowRun);
      setShowQuickAnalysis(false);
    } catch (error) {
      setQuickAnalysisErrorMessage(
        error instanceof Error ? error.message : "The analysis could not be started."
      );
    } finally {
      setIsRunningQuickAnalysis(false);
    }
  };
  const startAutonomous = async () => {
    if (!activeGraphProfileId) {
      setRunActionErrorMessage("Connect a database and discover a graph first.");
      return;
    }
    setRunActionErrorMessage(null);
    setIsStartingAutonomous(true);
    try {
      const result = await autonomousAnalysis({ graphProfileId: activeGraphProfileId });
      openStartedRun(result.workflowRun);
    } catch (error) {
      setRunActionErrorMessage(
        error instanceof Error ? error.message : "The analysis could not be started."
      );
    } finally {
      setIsStartingAutonomous(false);
    }
  };

  const analysisModes = buildAnalysisModes({
    isStartingAutonomous: isStartingAutonomous,
    onAutonomous: () => void startAutonomous(),
    onQuick: () => {
      setQuickAnalysisErrorMessage(null);
      setShowQuickAnalysis(true);
    },
    // The Requirements Copilot interview, on the active graph.
    onGuided: () => {
      const graphAsset =
        visibleAssets.find((asset) => asset.id === activeGraphProfileId) ??
        visibleAssets.find((asset) => asset.kind === "graph-profile");
      if (!graphAsset) {
        setStartCopilotErrorMessage("Connect a database and discover a graph first.");
        return;
      }
      setStartCopilotErrorMessage(null);
      setPendingReopenVersion(null);
      setPendingStartCopilot(graphAsset);
    },
    onDetailed: () => {
      setCreateWorkflowRunErrorMessage(null);
      setShowCreateWorkflowRun(true);
    }
  });

  return (
    <div className="workspace-shell" onClick={() => setMenu(null)}>
      <HintLayer />
      {/* Fixed to the viewport rather than placed in the canvas header, so the
          toggle is reachable in every canvas state including the empty one. */}
      <ThemeToggle />
      <button
        className="help-button"
        type="button"
        aria-label="Help"
        data-hint={TERM_HINTS.help}
        onClick={(event) => {
          event.stopPropagation();
          setShowHelp(true);
        }}
      >
        ?
      </button>
      <DataSourceBanner
        status={status}
        errorMessage={errorMessage}
        workspaceName={overview?.workspace?.customer_name}
        graphName={activeGraphProfile?.graphName ?? null}
        databaseName={activeConnectionProfile?.database ?? null}
        selectableGraphProfiles={selectableGraphProfiles}
        activeGraphProfileId={overview?.workspace?.active_graph_profile_id ?? null}
        onSelectActiveGraphProfile={handleSelectActiveGraphProfile}
        isSettingActiveGraphProfile={isSettingActiveGraphProfile}
        activeGraphSelectorErrorMessage={activeGraphSelectorErrorMessage}
      />
      <AssetExplorer
        assets={visibleAssets}
        selectedAssetId={selectedAsset?.id ?? null}
        workspaceActions={workspaceActions}
        health={health}
        auditEvents={overview?.latestAuditEvents ?? []}
        onSelectAsset={(asset) => {
          setSelectedAsset(asset);
          setSelectedStep(null);
        }}
        onOpenConnectionProfile={(connectionProfileId) => {
          const connectionAsset = visibleAssets.find((asset) => asset.id === connectionProfileId);
          if (connectionAsset) {
            setSelectedAsset(connectionAsset);
            setSelectedStep(null);
          }
        }}
        onRequestDeleteGraphProfile={(asset) => {
          setDeleteConnectionProfileError(null);
          setPendingDeleteGraphProfile(asset);
        }}
        onRequestDeleteConnectionProfile={(asset) => {
          setDeleteConnectionProfileError(null);
          setPendingDeleteConnectionProfile(asset);
        }}
        onVerifyConnectionProfile={(connectionProfileId) => {
          const connectionAsset = visibleAssets.find((asset) => asset.id === connectionProfileId);
          if (connectionAsset) {
            setSelectedAsset(connectionAsset);
            setSelectedStep(null);
          }
          verifySelectedConnectionProfile(connectionProfileId);
        }}
        onRequestDiscoverGraph={(asset) => {
          setDiscoverGraphErrorMessage(null);
          setPendingDiscoverGraph(asset);
        }}
        onOpenDocument={(documentId) => {
          const documentAsset = visibleAssets.find((asset) => asset.id === documentId);
          if (documentAsset) {
            setSelectedAsset(documentAsset);
            setSelectedStep(null);
          }
        }}
        onOpenGraphProfile={(graphProfileId) => {
          const graphProfileAsset = visibleAssets.find((asset) => asset.id === graphProfileId);
          if (graphProfileAsset) {
            setSelectedAsset(graphProfileAsset);
            setSelectedStep(null);
          }
        }}
        onRequestStartRequirementsCopilot={(asset) => {
          setStartCopilotErrorMessage(null);
          setPendingStartCopilot(asset);
        }}
        onRequestAssetInfo={(asset) => {
          setSelectedAsset(asset);
          setSelectedStep(null);
          setIsAssetInfoOpen(true);
        }}
        onRequestReopenRequirementsCopilot={(asset) => {
          // The Assets panel surfaces the consolidated "Requirements" row, so
          // `asset.id` is `requirements:<workspaceId>` and reopen always means
          // "produce v(N+1) from the current ACTIVE version" — historical
          // versions are read-only via the canvas dropdown. We resolve the
          // active version here and anchor the new interview on the
          // workspace's first graph profile (BRD-seeded workspaces have one).
          const graphProfileAsset =
            visibleAssets.find((profile) => profile.kind === "graph-profile") ?? null;
          const priorVersion = activeApprovedRequirementVersion;
          if (!graphProfileAsset || !priorVersion) {
            setStartCopilotErrorMessage(
              "Cannot reopen the Requirements Copilot without an active version and a graph profile in this workspace."
            );
            return;
          }
          setStartCopilotErrorMessage(null);
          setSelectedAsset(asset);
          setSelectedStep(null);
          setPendingReopenVersion({
            requirementVersionId: priorVersion.requirementVersionId,
            version: priorVersion.version
          });
          setPendingStartCopilot(graphProfileAsset);
        }}
        onOpenRun={(runId) => {
          const run = visibleAssets.find((asset) => asset.id === runId);
          if (run) {
            setSelectedAsset(run);
            setSelectedStep(null);
          }
        }}
        onStartRun={requestStartRun}
        onOpenReport={openReport}
        onRequestPublishReport={(asset) => setPendingPublishReport(asset)}
        onRequestDeleteRun={(asset) => setPendingDeleteRun(asset)}
        onOpenMenu={setMenu}
        onRequestConnectDatabase={() => {
          setCreateConnectionErrorMessage(null);
          setShowCreateConnectionProfile(true);
        }}
        analysisModes={analysisModes}
        onGoHome={goHome}
        activeGraphProfileId={overview?.workspace?.active_graph_profile_id ?? null}
        hasGraphProfile={selectableGraphProfiles.length > 0}
      />
      <WorkspaceCanvas
        home={
          <HomeCanvas
            status={status}
            graphName={
              activeGraphProfile
                ? graphDisplayName(activeGraphProfile, activeConnectionProfile?.database)
                : null
            }
            runs={visibleAssets.filter((asset) => asset.kind === "run")}
            reports={Object.values(reportById)}
            connection={
              visibleAssets.find((asset) => asset.kind === "connection-profile") ?? null
            }
            // Asking a question is the box itself.
            otherModes={analysisModes.filter((mode) => mode.id !== "quick-analysis")}
            isStarting={isRunningQuickAnalysis || isStartingAutonomous}
            errorMessage={showQuickAnalysis ? null : quickAnalysisErrorMessage}
            onAsk={(prompt) => {
              if (activeGraphProfileId) {
                void askQuestion({ graphProfileId: activeGraphProfileId, prompt });
              }
            }}
            onOpenRun={openAsset}
            onOpenReport={openReport}
            onCreateWorkspace={() => {
              setCreateWorkspaceErrorMessage(null);
              setShowCreateWorkspace(true);
            }}
            onConnectDatabase={() => {
              setCreateConnectionErrorMessage(null);
              setShowCreateConnectionProfile(true);
            }}
            onDiscoverGraph={(asset) => {
              setDiscoverGraphErrorMessage(null);
              setPendingDiscoverGraph(asset);
            }}
          />
        }
        onGoHome={goHome}
        parentRun={
          reportBundle
            ? visibleAssets.find((asset) => asset.id === reportBundle.manifest.runId) ?? null
            : null
        }
        onOpenAsset={openAsset}
        selectedAsset={selectedAsset}
        selectedAssetActions={selectedAssetActions}
        selectedStep={selectedStep}
        connectionProfile={connectionProfile}
        connectionVerificationResult={
          selectedAsset?.kind === "connection-profile"
            ? connectionVerificationById[selectedAsset.id] ?? null
            : null
        }
        dagView={dagView}
        selectedStepRecoveryActions={selectedStepRecoveryActions}
        graphProfile={graphProfile}
        sourceDocument={sourceDocument}
        requirementVersions={requirementVersions}
        selectedRequirementVersionId={selectedRequirementVersionId}
        reportBundle={reportBundle}
        runReports={runReports}
        runLoadError={runLoadError}
        onOpenReport={openReport}
        dataErrorMessage={errorMessage}
        isVerifyingConnection={
          selectedAsset?.kind === "connection-profile" &&
          verifyingConnectionProfileId === selectedAsset.id
        }
        isDiscoveringGraph={
          selectedAsset?.kind === "connection-profile" &&
          discoveringGraphConnectionProfileId === selectedAsset.id
        }
        graphProfilesForSelectedConnection={
          selectedAsset?.kind === "connection-profile"
            ? Object.values(graphProfileById).filter(
                (profile) => profile.connectionProfileId === selectedAsset.id
              ).length
            : 0
        }
        isStartingRequirementsCopilot={
          (selectedAsset?.kind === "graph-profile" &&
            startingCopilotGraphProfileId === selectedAsset.id) ||
          (selectedAsset?.kind === "requirements" &&
            startingCopilotGraphProfileId !== null)
        }
        isSavingCopilotAnswer={isSavingCopilotAnswer}
        isGeneratingRequirementsDraft={isGeneratingRequirementsDraft}
        isApprovingRequirementsDraft={isApprovingRequirementsDraft}
        connectionVerificationErrorMessage={connectionVerificationErrorMessage}
        requirementsCopilotErrorMessage={requirementsCopilotErrorMessage}
        activeRequirementInterview={activeRequirementInterview}
        approvedRequirementVersion={approvedRequirementVersion}
        showHelp={showHelp}
        isPromotingRequirements={isPromotingRequirements}
        promoteRequirementsErrorMessage={promoteRequirementsErrorMessage}
        onPromoteRequirements={(documentId) => {
          setPromoteRequirementsErrorMessage(null);
          setIsPromotingRequirements(true);
          promoteExtractedRequirements(documentId)
            .then((version) => {
              // Land the user on the draft they just created, rather than
              // leaving them on the document wondering whether it worked.
              setSelectedRequirementVersionId(version.requirementVersionId);
              const requirementsAsset = visibleAssets.find(
                (asset) => asset.kind === "requirements"
              );
              if (requirementsAsset) {
                setSelectedAsset(requirementsAsset);
                setSelectedStep(null);
              }
            })
            .catch((error: unknown) => {
              setPromoteRequirementsErrorMessage(
                error instanceof Error ? error.message : String(error)
              );
            })
            .finally(() => setIsPromotingRequirements(false));
        }}
        canOpenArtifact={(ref) => resolveArtifactAsset(ref, visibleAssets) !== null}
        onOpenArtifact={(ref) => {
          const target = resolveArtifactAsset(ref, visibleAssets);
          if (!target) {
            return;
          }
          setSelectedAsset(target);
          setSelectedStep(null);
          // Requirements is one consolidated row covering every version, so
          // selecting it is not enough — point the canvas dropdown at the
          // version the step actually produced.
          if (ref.type === "requirement_version") {
            setSelectedRequirementVersionId(ref.id);
          }
        }}
        onSelectStep={setSelectedStep}
        onRetryWorkflowStep={(step) => {
          if (selectedAsset?.kind !== "run") {
            return;
          }
          // FR-30: same PAUSED/FAILED -> RUNNING transition either way; only
          // the user-facing wording differs (resume vs retry).
          const isResume = step.status === "paused";
          setRunActionMessage(null);
          setRunActionErrorMessage(null);
          setUpdatingStepId(step.id);
          void updateWorkflowStep(selectedAsset.id, step.id, "running")
            .then((result) => {
              setSelectedStep(
                result.dagView.nodes.find((node) => node.id === step.id) ?? null
              );
              setSelectedAsset(withStatus(selectedAsset, result.workflowRun.status));
              setRunActionMessage(
                `${isResume ? "Resumed" : "Retried"} step ${step.label}.`
              );
            })
            .catch((error) =>
              setRunActionErrorMessage(
                error instanceof Error
                  ? error.message
                  : `Failed to ${isResume ? "resume" : "retry"} workflow step`
              )
            )
            .finally(() => setUpdatingStepId(null));
        }}
        agenticRunStatus={agenticRunStatus}
        onCancelWorkflowRun={
          selectedAsset?.kind === "run"
            ? () => {
                if (selectedAsset.kind !== "run") {
                  return;
                }
                setRunActionMessage(null);
                setRunActionErrorMessage(null);
                void cancelWorkflowRun(selectedAsset.id)
                  .then((workflowRun) => {
                    setSelectedAsset(withStatus(selectedAsset, workflowRun.status));
                    setRunActionMessage(
                      "The run stops when its current step ends."
                    );
                  })
                  .catch((error) =>
                    setRunActionErrorMessage(
                      error instanceof Error
                        ? error.message
                        : "Failed to cancel workflow run"
                    )
                  );
              }
            : undefined
        }
        onClearAssetSelection={() => setIsAssetInfoOpen(false)}
        isAssetInfoOpen={isAssetInfoOpen}
        onClearSelection={() => setSelectedStep(null)}
        onRequestCreateWorkspace={() => {
          setCreateWorkspaceErrorMessage(null);
          setShowCreateWorkspace(true);
        }}
        onRequestEditWorkspace={
          // Hide the action when there is nothing to edit so the menu
          // never lists a dead entry.
          currentWorkspaceSummary
            ? () => {
                setEditWorkspaceErrorMessage(null);
                setShowEditWorkspace(true);
              }
            : undefined
        }
        onRequestArchiveWorkspace={
          currentWorkspaceSummary && currentWorkspaceSummary.status !== "archived"
            ? () => {
                setArchiveWorkspaceErrorMessage(null);
                setShowArchiveWorkspace(true);
              }
            : undefined
        }
        onRequestCreateConnectionProfile={() => {
          setCreateConnectionErrorMessage(null);
          setShowCreateConnectionProfile(true);
        }}
        onRequestCreateWorkflowRun={() => {
          setCreateWorkflowRunErrorMessage(null);
          setShowCreateWorkflowRun(true);
        }}
        onExportWorkspace={() => {
          setExportMessage(null);
          setExportErrorMessage(null);
          void exportWorkspaceBundle()
            .then((bundle) => {
              const workspaceId = String(
                bundle.workspace.workspace_id ?? bundle.workspace._key ?? "workspace"
              );
              const filename = `${workspaceId}-aga-workspace-bundle.json`;
              downloadJSON(filename, bundle);
              setExportMessage(`Exported ${filename}`);
            })
            .catch((error) =>
              setExportErrorMessage(
                error instanceof Error ? error.message : "Failed to export workspace bundle"
              )
            );
        }}
        onRequestImportWorkspace={() => {
          setImportWorkspaceErrorMessage(null);
          setImportWorkspaceMessage(null);
          setShowImportWorkspaceBundle(true);
        }}
        onRequestUploadDocument={
          // FR-13: a document has to land in some workspace, so hide the
          // action entirely when none is loaded.
          currentWorkspaceSummary
            ? () => {
                setUploadDocumentErrorMessage(null);
                setUploadDocumentMessage(null);
                setShowUploadDocument(true);
              }
            : undefined
        }
        onBrowseAnalysisCatalog={browseAnalysisCatalog}
        onSearchAnalysisExecutions={listAnalysisExecutions}
        onCompareAnalysisExecutions={compareAnalysisExecutions}
        onGetAnalysisLineage={getAnalysisLineage}
        onCreateUseCase={createUseCase}
        onSetUseCaseStatus={setUseCaseStatus}
        onSetUseCasePriority={setUseCasePriority}
        onCreateAnalysisTemplate={createAnalysisTemplate}
        onUpdateAnalysisTemplate={updateAnalysisTemplate}
        onApproveAnalysisTemplate={approveAnalysisTemplate}
        onGetAnalysisTemplateVersions={getAnalysisTemplateVersions}
        onImportAnalysisTemplates={importAnalysisTemplates}
        onImportVerticalProject={importVerticalProject}
        onGetRetentionPolicy={getRetentionPolicy}
        onSetRetentionPolicy={setRetentionPolicy}
        onApplyRetentionPolicy={applyRetentionPolicy}
        onVerifyConnectionProfile={verifySelectedConnectionProfile}
        onRequestDiscoverGraph={(connectionProfileId) => {
          const connectionAsset = visibleAssets.find((asset) => asset.id === connectionProfileId);
          if (connectionAsset) {
            setDiscoverGraphErrorMessage(null);
            setPendingDiscoverGraph(connectionAsset);
          }
        }}
        onRequestStartRequirementsCopilot={(graphProfileId) => {
          const graphProfileAsset = visibleAssets.find((asset) => asset.id === graphProfileId);
          if (graphProfileAsset) {
            setStartCopilotErrorMessage(null);
            setPendingReopenVersion(null);
            setPendingStartCopilot(graphProfileAsset);
          }
        }}
        onRequestReopenRequirementsCopilot={(basedOnVersionId) => {
          const priorVersion = requirementVersionById[basedOnVersionId];
          // Reopen requires a graph profile to anchor the copilot session.
          // Prefer the graph profile referenced by the prior interview if we
          // can resolve it; otherwise fall back to the first graph profile in
          // the workspace (typical AdTech / BRD-driven workspaces have only
          // one anyway).
          const graphProfileAsset =
            visibleAssets.find((asset) => asset.kind === "graph-profile") ?? null;
          if (!priorVersion || !graphProfileAsset) {
            setStartCopilotErrorMessage(
              "Cannot reopen the Requirements Copilot without a graph profile in this workspace."
            );
            return;
          }
          setStartCopilotErrorMessage(null);
          setPendingReopenVersion({
            requirementVersionId: priorVersion.requirementVersionId,
            version: priorVersion.version
          });
          setPendingStartCopilot(graphProfileAsset);
        }}
        onSelectRequirementVersion={setSelectedRequirementVersionId}
        onAnswerRequirementsCopilotQuestion={async (
          requirementInterviewId,
          questionId,
          answer
        ) => {
          setRequirementsCopilotErrorMessage(null);
          setIsSavingCopilotAnswer(true);
          try {
            const interview = await answerRequirementsCopilotQuestion(
              requirementInterviewId,
              questionId,
              answer
            );
            setActiveRequirementInterview(interview);
          } catch (error) {
            setRequirementsCopilotErrorMessage(
              error instanceof Error ? error.message : "Failed to save Copilot answer"
            );
          } finally {
            setIsSavingCopilotAnswer(false);
          }
        }}
        onGenerateRequirementsDraft={async (requirementInterviewId) => {
          setRequirementsCopilotErrorMessage(null);
          setIsGeneratingRequirementsDraft(true);
          try {
            const result = await generateRequirementsCopilotDraft(requirementInterviewId);
            setActiveRequirementInterview(result.requirementInterview);
          } catch (error) {
            setRequirementsCopilotErrorMessage(
              error instanceof Error ? error.message : "Failed to generate requirements draft"
            );
          } finally {
            setIsGeneratingRequirementsDraft(false);
          }
        }}
        onApproveRequirementsDraft={async (requirementInterviewId, version) => {
          setRequirementsCopilotErrorMessage(null);
          setIsApprovingRequirementsDraft(true);
          try {
            const requirementVersion = await approveRequirementsCopilotDraft(
              requirementInterviewId,
              version
            );
            setApprovedRequirementVersion(requirementVersion);
            setActiveRequirementInterview((current) =>
              current?.requirementInterviewId === requirementInterviewId
                ? { ...current, status: "approved" }
                : current
            );
            // Re-fetch the overview so the consolidated "Requirements" row
            // reflects the new version count + active label, and clear the
            // canvas's pinned version so it follows the new active by default
            // (avoids the user being stuck looking at v1 after they just
            // approved v2).
            setSelectedRequirementVersionId(null);
            await refreshOverview();
          } catch (error) {
            setRequirementsCopilotErrorMessage(
              error instanceof Error ? error.message : "Failed to approve requirements draft"
            );
          } finally {
            setIsApprovingRequirementsDraft(false);
          }
        }}
        onCloseRequirementsCopilot={() => setActiveRequirementInterview(null)}
        onShowHelp={() => setShowHelp(true)}
        onCloseHelp={() => setShowHelp(false)}
        onOpenMenu={setMenu}
        onExportReport={async (reportId, format) => {
          // The shell owns the actual file download because it has a stable
          // place in the React tree across canvas reloads — handing it to a
          // child means the click can be aborted by an unrelated rerender.
          const download = await exportReport(reportId, format);
          triggerBrowserDownload(download.blob, download.filename);
        }}
      />
      <ContextMenu menu={menu} onClose={() => setMenu(null)} />
      {showCreateWorkspace ? (
        <CreateWorkspaceOverlay
          isCreating={isCreatingWorkspace}
          errorMessage={createWorkspaceErrorMessage}
          onCancel={() => setShowCreateWorkspace(false)}
          onSubmit={async (input) => {
            setCreateWorkspaceErrorMessage(null);
            setIsCreatingWorkspace(true);
            try {
              const workspace = await createWorkspace(input);
              setSelectedAsset(null);
              setSelectedStep(null);
              setCanvasActionMessage(
                `Created workspace ${workspace.customerName} / ${workspace.projectName}.`
              );
              setShowCreateWorkspace(false);
            } catch (error) {
              setCreateWorkspaceErrorMessage(
                error instanceof Error ? error.message : "Failed to create workspace"
              );
            } finally {
              setIsCreatingWorkspace(false);
            }
          }}
        />
      ) : null}
      {showEditWorkspace && currentWorkspaceSummary ? (
        <EditWorkspaceOverlay
          workspace={currentWorkspaceSummary}
          isSaving={isSavingWorkspaceEdit}
          errorMessage={editWorkspaceErrorMessage}
          onCancel={() => setShowEditWorkspace(false)}
          onSubmit={async (input) => {
            setEditWorkspaceErrorMessage(null);
            setIsSavingWorkspaceEdit(true);
            try {
              const updated = await updateWorkspace(
                currentWorkspaceSummary.workspaceId,
                input
              );
              setShowEditWorkspace(false);
              setCanvasActionMessage(
                `Updated workspace ${updated.customerName} / ${updated.projectName}.`
              );
            } catch (error) {
              setEditWorkspaceErrorMessage(
                error instanceof Error ? error.message : "Failed to update workspace"
              );
            } finally {
              setIsSavingWorkspaceEdit(false);
            }
          }}
        />
      ) : null}
      {showArchiveWorkspace && currentWorkspaceSummary ? (
        <ArchiveWorkspaceConfirmationOverlay
          workspace={currentWorkspaceSummary}
          isArchiving={isArchivingWorkspace}
          errorMessage={archiveWorkspaceErrorMessage}
          onCancel={() => setShowArchiveWorkspace(false)}
          onConfirm={() => {
            setArchiveWorkspaceErrorMessage(null);
            setIsArchivingWorkspace(true);
            void archiveWorkspace(currentWorkspaceSummary.workspaceId)
              .then((archived) => {
                setShowArchiveWorkspace(false);
                setCanvasActionMessage(
                  `Archived workspace ${archived.customerName} / ${archived.projectName}.`
                );
              })
              .catch((error) =>
                setArchiveWorkspaceErrorMessage(
                  error instanceof Error ? error.message : "Failed to archive workspace"
                )
              )
              .finally(() => setIsArchivingWorkspace(false));
          }}
        />
      ) : null}
      {canvasActionMessage ? (
        <FloatingDetailPanel
          title="Workspace"
          stackIndex={2}
          onClose={() => setCanvasActionMessage(null)}
        >
          <p className="muted">{canvasActionMessage}</p>
        </FloatingDetailPanel>
      ) : null}
      {showCreateWorkflowRun ? (
        <CreateWorkflowRunOverlay
          isCreating={isCreatingWorkflowRun}
          errorMessage={createWorkflowRunErrorMessage}
          onCancel={() => setShowCreateWorkflowRun(false)}
          onSubmit={async (input) => {
            setCreateWorkflowRunErrorMessage(null);
            setIsCreatingWorkflowRun(true);
            try {
              const result = await createWorkflowRun({
                ...input,
                graphProfileId: activeGraphProfileId ?? undefined,
                requirementVersionId: activeApprovedRequirementVersion?.requirementVersionId
              });
              openStartedRun(result.workflowRun);
              setShowCreateWorkflowRun(false);
            } catch (error) {
              setCreateWorkflowRunErrorMessage(
                error instanceof Error ? error.message : "Failed to create workflow run"
              );
            } finally {
              setIsCreatingWorkflowRun(false);
            }
          }}
        />
      ) : null}
      {showQuickAnalysis ? (
        <QuickAnalysisOverlay
          graphProfiles={selectableGraphProfiles}
          connectionProfiles={[
            ...(overview?.latestConnectionProfiles ?? []),
            ...Object.values(connectionProfileById)
          ]}
          isDemo={status === "demo"}
          defaultGraphProfileId={
            overview?.workspace?.active_graph_profile_id ??
            activeGraphProfile?.graphProfileId ??
            null
          }
          isRunning={isRunningQuickAnalysis}
          errorMessage={quickAnalysisErrorMessage}
          onCancel={() => setShowQuickAnalysis(false)}
          onSubmit={askQuestion}
        />
      ) : null}
      {runActionMessage || runActionErrorMessage || startingRunId || updatingStepId ? (
        <FloatingDetailPanel
          title="Run"
          stackIndex={2}
          onClose={() => {
            setRunActionMessage(null);
            setRunActionErrorMessage(null);
          }}
        >
          {startingRunId ? <p className="muted">Starting the run</p> : null}
          {updatingStepId ? <p className="muted">Updating the step</p> : null}
          {runActionMessage ? <p className="success-text">{runActionMessage}</p> : null}
          {runActionErrorMessage ? <p className="error-text">{runActionErrorMessage}</p> : null}
        </FloatingDetailPanel>
      ) : null}
      {exportMessage || exportErrorMessage ? (
        <FloatingExportStatusPanel
          message={exportMessage}
          errorMessage={exportErrorMessage}
          onClose={() => {
            setExportMessage(null);
            setExportErrorMessage(null);
          }}
        />
      ) : null}
      {importWorkspaceMessage ? (
        <FloatingDetailPanel
          title="Workspace import"
          stackIndex={2}
          onClose={() => setImportWorkspaceMessage(null)}
        >
          <p className="success-text">{importWorkspaceMessage}</p>
        </FloatingDetailPanel>
      ) : null}
      {uploadDocumentMessage ? (
        <FloatingDetailPanel
          title="Document upload"
          stackIndex={2}
          onClose={() => setUploadDocumentMessage(null)}
        >
          <p className="success-text">{uploadDocumentMessage}</p>
        </FloatingDetailPanel>
      ) : null}
      {showImportWorkspaceBundle ? (
        <ImportWorkspaceBundleOverlay
          isImporting={isImportingWorkspaceBundle}
          errorMessage={importWorkspaceErrorMessage}
          onCancel={() => setShowImportWorkspaceBundle(false)}
          onSubmit={async (bundle) => {
            setImportWorkspaceErrorMessage(null);
            setIsImportingWorkspaceBundle(true);
            try {
              const result = await importWorkspaceBundle(bundle);
              const importedTotal = Object.values(result.counts).reduce(
                (sum, count) => sum + count,
                0
              );
              setImportWorkspaceMessage(
                `Imported workspace ${result.workspaceId} (${importedTotal} records).`
              );
              setShowImportWorkspaceBundle(false);
            } catch (error) {
              setImportWorkspaceErrorMessage(
                error instanceof Error ? error.message : "Failed to import workspace bundle"
              );
            } finally {
              setIsImportingWorkspaceBundle(false);
            }
          }}
        />
      ) : null}
      {showUploadDocument ? (
        <UploadSourceDocumentOverlay
          isUploading={isUploadingDocument}
          errorMessage={uploadDocumentErrorMessage}
          onCancel={() => setShowUploadDocument(false)}
          onSubmit={async (input) => {
            setUploadDocumentErrorMessage(null);
            setIsUploadingDocument(true);
            try {
              const document = await uploadSourceDocument(input);
              setUploadDocumentMessage(`Uploaded ${document.filename}.`);
              setShowUploadDocument(false);
            } catch (error) {
              setUploadDocumentErrorMessage(
                error instanceof Error ? error.message : "Failed to upload document"
              );
            } finally {
              setIsUploadingDocument(false);
            }
          }}
        />
      ) : null}
      {showCreateConnectionProfile ? (
        <CreateConnectionProfileOverlay
          isCreating={isCreatingConnectionProfile}
          errorMessage={createConnectionErrorMessage}
          onCancel={() => setShowCreateConnectionProfile(false)}
          onListDatabases={listClusterDatabases}
          onListDefaultClusterDatabases={listDefaultClusterDatabases}
          onLoadDefaults={getConnectionDefaults}
          onSubmit={async (input) => {
            setCreateConnectionErrorMessage(null);
            setIsCreatingConnectionProfile(true);
            try {
              const profile = await createConnectionProfile(input);
              const connectionAsset: WorkspaceAsset = {
                id: profile.connectionProfileId,
                kind: "connection-profile",
                label: profile.name,
                description: `${profile.deploymentMode} connection (${profile.lastVerificationStatus})`
              };
              setSelectedAsset(connectionAsset);
              setSelectedStep(null);
              setShowCreateConnectionProfile(false);
              // Chain straight into graph selection so the flow reads
              // Connect → pick database → pick graph → Analyze, instead of
              // leaving the user on a connection with no obvious next step.
              setDiscoverGraphErrorMessage(null);
              setPendingDiscoverGraph(connectionAsset);
            } catch (error) {
              setCreateConnectionErrorMessage(
                error instanceof Error ? error.message : "Failed to create connection profile"
              );
            } finally {
              setIsCreatingConnectionProfile(false);
            }
          }}
        />
      ) : null}
      {pendingDiscoverGraph ? (
        <DiscoverGraphProfileOverlay
          connectionProfile={pendingDiscoverGraph}
          isDiscovering={discoveringGraphConnectionProfileId === pendingDiscoverGraph.id}
          errorMessage={discoverGraphErrorMessage}
          onCancel={() => setPendingDiscoverGraph(null)}
          onLoadGraphs={listConnectionProfileGraphs}
          onSubmit={async (input) => {
            setDiscoverGraphErrorMessage(null);
            setDiscoveringGraphConnectionProfileId(pendingDiscoverGraph.id);
            try {
              const discovery = await discoverGraphProfile(pendingDiscoverGraph.id, input);
              setSelectedAsset({
                id: discovery.graphProfile.graphProfileId,
                kind: "graph-profile",
                label: discovery.graphProfile.graphName,
                description: `Graph profile (${discovery.graphProfile.status})`
              });
              setSelectedStep(null);
              setPendingDiscoverGraph(null);
            } catch (error) {
              setDiscoverGraphErrorMessage(
                error instanceof Error ? error.message : "Failed to discover graph profile"
              );
            } finally {
              setDiscoveringGraphConnectionProfileId(null);
            }
          }}
        />
      ) : null}
      {pendingStartCopilot ? (
        <StartRequirementsCopilotOverlay
          graphProfile={pendingStartCopilot}
          isStarting={startingCopilotGraphProfileId === pendingStartCopilot.id}
          errorMessage={startCopilotErrorMessage}
          basedOnVersion={pendingReopenVersion}
          defaultDomain={startCopilotDefaultDomain}
          onCancel={() => {
            setPendingStartCopilot(null);
            setPendingReopenVersion(null);
          }}
          onSubmit={async (input) => {
            setStartCopilotErrorMessage(null);
            setStartingCopilotGraphProfileId(pendingStartCopilot.id);
            try {
              const interview = await startRequirementsCopilot(
                pendingStartCopilot.id,
                {
                  ...input,
                  basedOnVersionId:
                    input.basedOnVersionId ??
                    pendingReopenVersion?.requirementVersionId
                }
              );
              setActiveRequirementInterview(interview);
              setApprovedRequirementVersion(null);
              setSelectedAsset(pendingStartCopilot);
              setSelectedStep(null);
              setPendingStartCopilot(null);
              setPendingReopenVersion(null);
            } catch (error) {
              setStartCopilotErrorMessage(
                error instanceof Error
                  ? error.message
                  : "Failed to start Requirements Copilot"
              );
            } finally {
              setStartingCopilotGraphProfileId(null);
            }
          }}
        />
      ) : null}
      {pendingCrossTenantRun && activeGraphProfile?.shardingProfile ? (
        <CrossTenantRunConfirmationOverlay
          asset={pendingCrossTenantRun}
          sharding={activeGraphProfile.shardingProfile}
          onCancel={() => setPendingCrossTenantRun(null)}
          onConfirm={() => {
            const asset = pendingCrossTenantRun;
            setPendingCrossTenantRun(null);
            launchWorkflowRun(asset);
          }}
        />
      ) : null}
      {pendingDeleteRun ? (
        <DeleteRunConfirmationOverlay
          run={pendingDeleteRun}
          onCancel={() => {
            setPendingDeleteRun(null);
            setDeleteRunResultsKept(null);
          }}
          isDeleting={isDeletingRun}
          errorMessage={deleteRunErrorMessage}
          resultsKept={deleteRunResultsKept}
          onConfirm={async () => {
            setDeleteRunErrorMessage(null);
            setIsDeletingRun(true);
            try {
              const { resultsKept } = await deleteWorkflowRun(pendingDeleteRun.id);
              if (selectedAsset?.id === pendingDeleteRun.id) {
                setSelectedAsset(null);
                setSelectedStep(null);
              }
              // Stay open to say what is left in the database.
              if (resultsKept) setDeleteRunResultsKept(resultsKept);
              else setPendingDeleteRun(null);
            } catch (error) {
              // Stay open: the server refuses for reasons the user needs to
              // read — a published report, or a run still in flight.
              setDeleteRunErrorMessage(
                error instanceof Error ? error.message : "Failed to delete run"
              );
            } finally {
              setIsDeletingRun(false);
            }
          }}
        />
      ) : null}
      {pendingDeleteGraphProfile ? (
        <DeleteConnectionProfileConfirmationOverlay
          kind="graph profile"
          connectionProfile={pendingDeleteGraphProfile}
          isDeleting={isDeletingConnectionProfile}
          errorMessage={deleteConnectionProfileError}
          onCancel={() => {
            setPendingDeleteGraphProfile(null);
            setDeleteConnectionProfileError(null);
          }}
          onConfirm={async () => {
            setDeleteConnectionProfileError(null);
            setIsDeletingConnectionProfile(true);
            try {
              await deleteGraphProfile(pendingDeleteGraphProfile.id);
              if (selectedAsset?.id === pendingDeleteGraphProfile.id) {
                setSelectedAsset(null);
                setSelectedStep(null);
              }
              setPendingDeleteGraphProfile(null);
            } catch (error) {
              setDeleteConnectionProfileError(
                error instanceof Error ? error.message : "Failed to delete profile"
              );
            } finally {
              setIsDeletingConnectionProfile(false);
            }
          }}
        />
      ) : null}
      {pendingDeleteConnectionProfile ? (
        <DeleteConnectionProfileConfirmationOverlay
          connectionProfile={pendingDeleteConnectionProfile}
          isDeleting={isDeletingConnectionProfile}
          errorMessage={deleteConnectionProfileError}
          onCancel={() => {
            setPendingDeleteConnectionProfile(null);
            setDeleteConnectionProfileError(null);
          }}
          onConfirm={async () => {
            setDeleteConnectionProfileError(null);
            setIsDeletingConnectionProfile(true);
            try {
              await deleteConnectionProfile(pendingDeleteConnectionProfile.id);
              if (selectedAsset?.id === pendingDeleteConnectionProfile.id) {
                setSelectedAsset(null);
                setSelectedStep(null);
              }
              setPendingDeleteConnectionProfile(null);
            } catch (error) {
              // Keep the dialog open: the server refuses while a graph profile
              // still uses this connection, and that reason is the useful part.
              setDeleteConnectionProfileError(
                error instanceof Error ? error.message : "Failed to delete profile"
              );
            } finally {
              setIsDeletingConnectionProfile(false);
            }
          }}
        />
      ) : null}
      {pendingPublishReport ? (
        <PublishReportConfirmationOverlay
          report={pendingPublishReport}
          isPublishing={publishingReportId === pendingPublishReport.id}
          errorMessage={publishErrorMessage}
          onCancel={() => setPendingPublishReport(null)}
          onConfirm={async () => {
            setPublishErrorMessage(null);
            setPublishingReportId(pendingPublishReport.id);
            try {
              const publishedReport = await publishReport(pendingPublishReport.id);
              setPublishedReportIds(
                (current) => new Set([...current, publishedReport.manifest.reportId])
              );
              setSelectedAsset(withStatus(pendingPublishReport, publishedReport.manifest.status));
              setPendingPublishReport(null);
            } catch (error) {
              setPublishErrorMessage(
                error instanceof Error ? error.message : "Failed to publish report"
              );
            } finally {
              setPublishingReportId(null);
            }
          }}
        />
      ) : null}
    </div>
  );
}

function FloatingExportStatusPanel({
  message,
  errorMessage,
  onClose
}: {
  message: string | null;
  errorMessage: string | null;
  onClose: () => void;
}) {
  return (
    <FloatingDetailPanel title="Workspace export" stackIndex={2} onClose={onClose}>
      {message ? <p className="success-text">{message}</p> : null}
      {errorMessage ? <p className="error-text">{errorMessage}</p> : null}
      <p className="muted">
        Exports include product metadata only. Runtime secrets remain referenced, not resolved.
      </p>
    </FloatingDetailPanel>
  );
}

/** "default" is the whole database, which its own name says better. */
function graphDisplayName(profile: GraphProfileSummary, database?: string): string {
  return profile.graphName && profile.graphName !== "default"
    ? profile.graphName
    : database || "your graph";
}

function DataSourceBanner({
  status,
  errorMessage,
  workspaceName,
  graphName,
  databaseName,
  selectableGraphProfiles,
  activeGraphProfileId,
  onSelectActiveGraphProfile,
  isSettingActiveGraphProfile,
  activeGraphSelectorErrorMessage
}: {
  status: "demo" | "loading" | "ready" | "error";
  errorMessage?: string;
  workspaceName?: string;
  graphName?: string | null;
  databaseName?: string | null;
  selectableGraphProfiles?: GraphProfileSummary[];
  activeGraphProfileId?: string | null;
  onSelectActiveGraphProfile?: (graphProfileId: string) => void;
  isSettingActiveGraphProfile?: boolean;
  activeGraphSelectorErrorMessage?: string | null;
}) {
  if (status === "ready") {
    // FR-67b: when the workspace has more than one graph profile, render
    // an inline <select> so the user can switch the analysed graph
    // without leaving the banner. With ≤1 profile we fall back to the
    // simple read-only label to keep the chrome minimal for trivial
    // workspaces. The currently-active profile is selected so the
    // <select> survives re-renders.
    const profiles = selectableGraphProfiles ?? [];
    const showSelector = profiles.length > 1 && Boolean(onSelectActiveGraphProfile);
    return (
      <div className="data-source-banner data-source-banner-ready" role="status">
        {workspaceName ? <strong>{workspaceName}</strong> : null}
        <span>
          {graphName ? (
            <>
              {/* "Analyzing" read as live context for whatever was on screen,
                   so opening a connection profile for another database looked
                   like it had failed to take effect. This is the workspace's
                   standing selection, which only the dropdown changes. */}
              {"Active graph "}
              {showSelector ? (
                <select
                  className="data-source-banner-graph-select"
                  value={activeGraphProfileId ?? ""}
                  disabled={isSettingActiveGraphProfile}
                  onChange={(event) => onSelectActiveGraphProfile?.(event.target.value)}
                  aria-label="Active graph profile"
                  data-hint={TERM_HINTS.activeGraph}
                >
                  {/* Empty option lets the user observe (but not pick)
                       the case where the workspace has no explicit
                       active selection yet; the actual displayed graph
                       is the fallback (latest-updated). Re-rendered as
                       an italicised hint via CSS. */}
                  {!activeGraphProfileId ? (
                    <option value="" disabled>
                      (auto: {graphName})
                    </option>
                  ) : null}
                  {profiles.map((profile) => {
                    const isDefault = profile.graphName === "default";
                    return (
                      <option key={profile.graphProfileId} value={profile.graphProfileId}>
                        {isDefault
                          ? `${profile.graphName} (all collections)`
                          : profile.graphName}
                      </option>
                    );
                  })}
                </select>
              ) : (
                <span className="data-source-banner-graph" data-hint={TERM_HINTS.activeGraph}>
                  {graphName}
                </span>
              )}
              {databaseName && databaseName !== graphName ? (
                <>
                  {" in "}
                  <code className="data-source-banner-database">{databaseName}</code>
                </>
              ) : null}
              {activeGraphSelectorErrorMessage ? (
                <>
                  {" · "}
                  <span className="data-source-banner-error-inline" role="alert">
                    {activeGraphSelectorErrorMessage}
                  </span>
                </>
              ) : null}
            </>
          ) : null}
        </span>
      </div>
    );
  }

  if (status === "loading") {
    return (
      <div className="data-source-banner data-source-banner-loading" role="status">
        <strong>Loading workspace</strong>
      </div>
    );
  }

  if (status === "error") {
    return (
      <div className="data-source-banner data-source-banner-error" role="alert">
        <strong>Workspace not loaded</strong>
        {/* No longer says "Showing demo data": the loader now clears the
            fixtures on failure, so the panel is empty rather than populated
            with a workspace nobody created. Retrying happens automatically. */}
        <span>
          {errorMessage ?? "The workspace could not be loaded"}. Nothing has been
          deleted. Trying again.
        </span>
        <button type="button" onClick={() => window.location.reload()}>
          Retry now
        </button>
      </div>
    );
  }

  return (
    <div className="data-source-banner data-source-banner-demo" role="status">
      <strong>Sample data</strong>
      <span>
        There is no workspace yet. What you see is an example.
      </span>
    </div>
  );
}

function triggerBrowserDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function downloadJSON(filename: string, data: unknown) {
  triggerBrowserDownload(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
    filename
  );
}
