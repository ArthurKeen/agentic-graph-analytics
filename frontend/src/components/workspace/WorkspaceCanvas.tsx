"use client";

import { AnalysisCatalogCanvas } from "./AnalysisCatalogCanvas";
import { RetentionAdminCanvas } from "./RetentionAdminCanvas";
import { UseCaseTemplateCanvas } from "./UseCaseTemplateCanvas";
import { ConnectionProfileCanvas } from "./ConnectionProfileCanvas";
import { DynamicReportCanvas } from "./DynamicReportCanvas";
import { EmptyCanvasState } from "./EmptyCanvasState";
import { GraphProfileCanvas } from "./GraphProfileCanvas";
import { RequirementsCopilotPanel } from "./RequirementsCopilotPanel";
import { RequirementVersionCanvas } from "./RequirementVersionCanvas";
import { SourceDocumentCanvas } from "./SourceDocumentCanvas";
import { AssetInfoPanel } from "./AssetInfoPanel";
import { WorkspaceHelpOverlay } from "./WorkspaceHelpOverlay";
import { ObjectActionBar } from "./ObjectActionBar";
import { RunCanvas, RunSkeleton, useRunExecutions } from "./RunCanvas";
import { StatusBadge } from "./StatusBadge";
import { visibleActions } from "./contextMenus/forAsset";
import type { ContextMenuItem } from "./contextMenus/types";
import { buildCanvasContextMenu } from "./contextMenus/canvas";
import { buildPipelineStepContextMenu } from "./contextMenus/pipelineStep";
import type { ContextMenuState } from "./contextMenus/types";
import type {
  AnalysisCatalogView,
  AnalysisTemplate,
  CreateAnalysisTemplateInput,
  CreateUseCaseInput,
  UseCase,
  UseCaseStatus,
  AnalysisExecution,
  AnalysisExecutionComparison,
  AnalysisExecutionFilters,
  AnalysisLineage,
  ConnectionProfileSummary,
  ConnectionVerificationResult,
  ReportBundle,
  ReportExportFormat,
  GraphProfileSummary,
  RequirementInterview,
  RequirementVersion,
  SourceDocumentSummary,
  WorkflowArtifactRef,
  WorkflowDAGNode,
  WorkflowDAGView,
  WorkflowRunStatusView,
  WorkspaceAsset,
  RetentionPolicy,
  RetentionSweepResult,
  SetRetentionPolicyInput,
  VerticalProjectImportResult
} from "@/lib/product-api/types";

// Not repeated in the header: the first three open what is already open, and
// the graph profile's own card carries the copilot button.
const HEADER_OMITTED_ACTIONS = [
  "open-in-canvas",
  "view-pipeline",
  "view-report",
  "start-requirements-copilot"
];

interface WorkspaceCanvasProps {
  selectedAsset: WorkspaceAsset | null;
  /** The selected object's actions, built by buildAssetMenuItems so the
   * header and the context menu cannot disagree (NFR-23). */
  selectedAssetActions: ContextMenuItem[];
  selectedStep: WorkflowDAGNode | null;
  connectionProfile: ConnectionProfileSummary | null;
  connectionVerificationResult: ConnectionVerificationResult | null;
  dagView: WorkflowDAGView | null;
  selectedStepRecoveryActions: string[];
  graphProfile: GraphProfileSummary | null;
  sourceDocument: SourceDocumentSummary | null;
  /** All requirement versions known to the workspace. The canvas computes
   * the active and currently-displayed versions itself based on
   * `selectedRequirementVersionId`. */
  requirementVersions: RequirementVersion[];
  /** Which version the user has selected in the canvas dropdown. `null` means
   * "follow the active version" — useful so that approving a new version
   * automatically advances the view without forcing the user to re-pick. */
  selectedRequirementVersionId: string | null;
  reportBundle: ReportBundle | null;
  /** The selected run's reports. */
  runReports: ReportBundle[];
  /** Why the selected run could not be fetched. */
  runLoadError: string | null;
  onOpenReport: (reportId: string) => void;
  dataErrorMessage?: string;
  isVerifyingConnection: boolean;
  isDiscoveringGraph: boolean;
  /** Graph profiles belonging to the currently selected connection
   * profile, so its canvas can say whether the database is analysable. */
  graphProfilesForSelectedConnection?: number;
  isStartingRequirementsCopilot: boolean;
  isSavingCopilotAnswer: boolean;
  isGeneratingRequirementsDraft: boolean;
  isApprovingRequirementsDraft: boolean;
  connectionVerificationErrorMessage: string | null;
  requirementsCopilotErrorMessage: string | null;
  activeRequirementInterview: RequirementInterview | null;
  approvedRequirementVersion: RequirementVersion | null;
  showHelp: boolean;
  isAssetInfoOpen: boolean;
  /** FR-37: whether an artifact ref resolves to an asset this workspace can
   * show. Kept separate from `onOpenArtifact` so render stays side-effect
   * free — the predicate decides link-vs-text, the handler does the work. */
  /** FR-15: promote a document's extracted requirements into a draft. */
  onPromoteRequirements?: (documentId: string) => void;
  isPromotingRequirements?: boolean;
  promoteRequirementsErrorMessage?: string | null;
  canOpenArtifact?: (ref: WorkflowArtifactRef) => boolean;
  /** FR-37: open the asset a step artifact refers to. Optional so the canvas
   * still renders (as plain text) where the shell has not wired routing. */
  onOpenArtifact?: (ref: WorkflowArtifactRef) => void;
  onSelectStep: (step: WorkflowDAGNode) => void;
  onRetryWorkflowStep: (step: WorkflowDAGNode) => void;
  /** FR-31a: cooperative cancel for the currently displayed agentic
   * run. The shell wires this to ``cancelWorkflowRun(runId)``. The
   * canvas only renders the cancel button when the run is agentic
   * AND status is ``running``. */
  onCancelWorkflowRun?: () => void;
  /** FR-31a: live supervisor snapshot for the displayed agentic run. ``null``
   * outside agentic mode, or before the first poll lands. */
  agenticRunStatus?: WorkflowRunStatusView | null;
  onClearAssetSelection: () => void;
  onClearSelection: () => void;
  onRequestCreateWorkspace: () => void;
  /** When omitted, the "Edit Workspace" canvas action is hidden. The shell
   * passes ``undefined`` in demo mode or when no workspace is loaded so we
   * never expose dead actions. */
  onRequestEditWorkspace?: () => void;
  /** When omitted, the "Archive Workspace" canvas action is hidden. The
   * shell passes ``undefined`` for already-archived workspaces. */
  onRequestArchiveWorkspace?: () => void;
  onRequestCreateConnectionProfile: () => void;
  onRequestCreateWorkflowRun: () => void;
  onExportWorkspace: () => void;
  onRequestImportWorkspace: () => void;
  /** FR-13: omitted when no workspace is loaded (demo mode included), so
   * the canvas hides the action rather than rendering a dead entry. */
  onRequestUploadDocument?: () => void;
  /** FR-45..FR-48: Analysis Catalog data access. All four are supplied
   * together by the shell; the catalog view renders only when present. */
  onBrowseAnalysisCatalog?: () => Promise<AnalysisCatalogView>;
  onSearchAnalysisExecutions?: (
    filters: AnalysisExecutionFilters
  ) => Promise<AnalysisExecution[]>;
  onCompareAnalysisExecutions?: (
    ids: string[]
  ) => Promise<AnalysisExecutionComparison>;
  onGetAnalysisLineage?: (id: string) => Promise<AnalysisLineage>;
  /** FR-19..FR-26: use case + template authoring and review. Supplied as a
   * group by the shell; the view renders only when all are present. */
  onCreateUseCase?: (input: CreateUseCaseInput) => Promise<UseCase>;
  onSetUseCaseStatus?: (
    useCaseId: string,
    status: UseCaseStatus,
    reviewNote?: string
  ) => Promise<UseCase>;
  onSetUseCasePriority?: (useCaseId: string, priority: string) => Promise<UseCase>;
  onCreateAnalysisTemplate?: (
    input: CreateAnalysisTemplateInput
  ) => Promise<AnalysisTemplate>;
  onUpdateAnalysisTemplate?: (
    analysisTemplateId: string,
    patch: { parameters?: Record<string, unknown> }
  ) => Promise<AnalysisTemplate>;
  onApproveAnalysisTemplate?: (id: string) => Promise<AnalysisTemplate>;
  onGetAnalysisTemplateVersions?: (id: string) => Promise<AnalysisTemplate[]>;
  onImportVerticalProject?: (
    document: string,
    documentFormat?: string
  ) => Promise<VerticalProjectImportResult>;
  onGetRetentionPolicy?: () => Promise<RetentionPolicy>;
  onSetRetentionPolicy?: (
    input: SetRetentionPolicyInput
  ) => Promise<RetentionPolicy>;
  onApplyRetentionPolicy?: (dryRun?: boolean) => Promise<RetentionSweepResult>;
  onImportAnalysisTemplates?: (
    templates: Array<Record<string, unknown>>
  ) => Promise<AnalysisTemplate[]>;
  onFitCanvas: () => void;
  onCenterCanvas: () => void;
  onViewOperationalDAG: () => void;
  onVerifyConnectionProfile: (connectionProfileId: string) => void;
  onRequestDiscoverGraph: (connectionProfileId: string) => void;
  onRequestStartRequirementsCopilot: (graphProfileId: string) => void;
  /** Reopen the Requirements Copilot pre-populated from a prior approved
   * RequirementVersion. The current AdtechGraph profile is used as the
   * graph context. */
  onRequestReopenRequirementsCopilot: (basedOnVersionId: string) => void;
  /** Change the version displayed by `RequirementVersionCanvas`. Pass `null`
   * to revert to "follow active". */
  onSelectRequirementVersion: (versionId: string | null) => void;
  onAnswerRequirementsCopilotQuestion: (
    requirementInterviewId: string,
    questionId: string,
    answer: string
  ) => Promise<void>;
  onGenerateRequirementsDraft: (requirementInterviewId: string) => Promise<void>;
  onApproveRequirementsDraft: (
    requirementInterviewId: string,
    version: number | null
  ) => Promise<void>;
  onCloseRequirementsCopilot: () => void;
  onShowHelp: () => void;
  onCloseHelp: () => void;
  onOpenMenu: (menu: ContextMenuState) => void;
  /** Trigger an HTML or Markdown export of the currently displayed report.
   * The shell handles the actual download (Blob → object URL → anchor click)
   * so the canvas stays purely declarative. */
  onExportReport: (reportId: string, format: ReportExportFormat) => Promise<void>;
}

export function WorkspaceCanvas({
  selectedAsset,
  selectedAssetActions,
  selectedStep,
  connectionProfile,
  connectionVerificationResult,
  dagView,
  selectedStepRecoveryActions,
  graphProfile,
  sourceDocument,
  requirementVersions,
  selectedRequirementVersionId,
  reportBundle,
  runReports,
  runLoadError,
  onOpenReport,
  dataErrorMessage,
  isVerifyingConnection,
  isDiscoveringGraph,
  graphProfilesForSelectedConnection,
  isStartingRequirementsCopilot,
  isSavingCopilotAnswer,
  isGeneratingRequirementsDraft,
  isApprovingRequirementsDraft,
  connectionVerificationErrorMessage,
  requirementsCopilotErrorMessage,
  activeRequirementInterview,
  approvedRequirementVersion,
  showHelp,
  isAssetInfoOpen,
  onPromoteRequirements,
  isPromotingRequirements,
  promoteRequirementsErrorMessage,
  canOpenArtifact,
  onOpenArtifact,
  onSelectStep,
  onRetryWorkflowStep,
  onCancelWorkflowRun,
  agenticRunStatus,
  onClearAssetSelection,
  onClearSelection,
  onRequestCreateWorkspace,
  onRequestEditWorkspace,
  onRequestArchiveWorkspace,
  onRequestCreateConnectionProfile,
  onRequestCreateWorkflowRun,
  onExportWorkspace,
  onRequestImportWorkspace,
  onRequestUploadDocument,
  onBrowseAnalysisCatalog,
  onSearchAnalysisExecutions,
  onCompareAnalysisExecutions,
  onGetAnalysisLineage,
  onCreateUseCase,
  onSetUseCaseStatus,
  onSetUseCasePriority,
  onCreateAnalysisTemplate,
  onUpdateAnalysisTemplate,
  onApproveAnalysisTemplate,
  onGetAnalysisTemplateVersions,
  onImportAnalysisTemplates,
  onImportVerticalProject,
  onGetRetentionPolicy,
  onSetRetentionPolicy,
  onApplyRetentionPolicy,
  onFitCanvas,
  onCenterCanvas,
  onViewOperationalDAG,
  onVerifyConnectionProfile,
  onRequestDiscoverGraph,
  onRequestStartRequirementsCopilot,
  onRequestReopenRequirementsCopilot,
  onSelectRequirementVersion,
  onAnswerRequirementsCopilotQuestion,
  onGenerateRequirementsDraft,
  onApproveRequirementsDraft,
  onCloseRequirementsCopilot,
  onShowHelp,
  onCloseHelp,
  onOpenMenu,
  onExportReport
}: WorkspaceCanvasProps) {
  const isAgenticRun =
    dagView?.workflowMode === "agentic" || dagView?.workflowMode === "parallel_agentic";
  // Cancelling is cooperative: the run stays "running" until its current step
  // ends (FR-31a), so say what is happening in between.
  const isCancelling =
    dagView?.status === "running" && agenticRunStatus?.supervisor.cancelRequested === true;
  const runStatus = isCancelling ? "cancelling" : dagView?.status ?? null;
  const titleStatus =
    selectedAsset?.kind === "report" ? selectedAsset.status ?? null : runStatus;
  const canCancelRun =
    isAgenticRun && dagView?.status === "running" && Boolean(onCancelWorkflowRun);
  const runExecutions = useRunExecutions(
    dagView?.runId ?? null,
    dagView?.status,
    onSearchAnalysisExecutions ? () => onSearchAnalysisExecutions({}) : undefined
  );
  const lensName =
    selectedAsset?.kind === "report"
      ? "Dynamic Report"
      : selectedAsset?.kind === "connection-profile"
        ? "Connection Profile"
        : selectedAsset?.kind === "graph-profile"
          ? "Graph Profile"
          : selectedAsset?.kind === "document"
            ? "Source Document"
            : selectedAsset?.kind === "requirements"
              ? "Requirements"
              : selectedAsset?.kind === "analysis-catalog"
                ? "Analysis Catalog"
                : selectedAsset?.kind === "use-cases"
                  ? "Use Cases & Templates"
                  : selectedAsset?.kind === "retention"
                    ? "Retention"
                    : "Operational DAG";
  const canvasMenuItems = () =>
    buildCanvasContextMenu({
      onCreateWorkspace: onRequestCreateWorkspace,
      onEditWorkspace: onRequestEditWorkspace,
      onArchiveWorkspace: onRequestArchiveWorkspace,
      onCreateConnectionProfile: onRequestCreateConnectionProfile,
      onCreateWorkflowRun: onRequestCreateWorkflowRun,
      onExportWorkspace,
      onImportWorkspace: onRequestImportWorkspace,
      onUploadDocument: onRequestUploadDocument,
      onFitAll: onFitCanvas,
      onCenterView: onCenterCanvas,
      onViewAsOperational: onViewOperationalDAG,
      onShowHelp
    });

  if (!selectedAsset) {
    return (
      <main
        className="workspace-canvas"
        onContextMenu={(event) => {
          event.preventDefault();
          onOpenMenu({
            x: event.clientX,
            y: event.clientY,
            items: canvasMenuItems()
          });
        }}
      >
        <EmptyCanvasState />
        {showHelp ? <WorkspaceHelpOverlay onClose={onCloseHelp} /> : null}
      </main>
    );
  }

  return (
    <main
      className="workspace-canvas"
      onContextMenu={(event) => {
        event.preventDefault();
        onOpenMenu({
          x: event.clientX,
          y: event.clientY,
          items: canvasMenuItems()
        });
      }}
    >
      <header className="workspace-header">
        <div>
          <div className="workspace-title">
            <h2>{selectedAsset.label}</h2>
            {titleStatus ? <StatusBadge status={titleStatus} /> : null}
          </div>
          {selectedAsset.kind !== "run" &&
          selectedAsset.kind !== "report" &&
          lensName !== selectedAsset.label ? (
            <div className="lens-indicator">{lensName}</div>
          ) : null}
        </div>
        <div className="workspace-header-actions">
          {canCancelRun ? (
            <button
              type="button"
              className="button"
              disabled={isCancelling}
              onClick={(event) => {
                event.stopPropagation();
                onCancelWorkflowRun?.();
              }}
            >
              Cancel run
            </button>
          ) : null}
          <ObjectActionBar
            items={visibleActions(selectedAssetActions)}
            omitIds={HEADER_OMITTED_ACTIONS}
          />
          <button
            className="help-button"
            type="button"
            aria-label="Show workspace help"
            onClick={(event) => {
              event.stopPropagation();
              onShowHelp();
            }}
          >
            ?
          </button>
        </div>
      </header>
      {dataErrorMessage ? (
        <p className="error-text" role="alert">
          {dataErrorMessage}
        </p>
      ) : null}

      {connectionProfile && selectedAsset.kind === "connection-profile" ? (
        <ConnectionProfileCanvas
          connectionProfile={connectionProfile}
          verificationResult={connectionVerificationResult}
          isVerifying={isVerifyingConnection}
          isDiscovering={isDiscoveringGraph}
          verificationErrorMessage={connectionVerificationErrorMessage}
          onVerify={onVerifyConnectionProfile}
          onDiscoverGraph={onRequestDiscoverGraph}
          graphProfileCount={
            graphProfilesForSelectedConnection ?? 0
          }
        />
      ) : sourceDocument && selectedAsset.kind === "document" ? (
        <SourceDocumentCanvas
          document={sourceDocument}
          onPromoteRequirements={onPromoteRequirements}
          isPromotingRequirements={isPromotingRequirements}
          promoteRequirementsErrorMessage={promoteRequirementsErrorMessage}
        />
      ) : graphProfile && selectedAsset.kind === "graph-profile" ? (
        <GraphProfileCanvas
          graphProfile={graphProfile}
          isStartingRequirementsCopilot={isStartingRequirementsCopilot}
          onStartRequirementsCopilot={onRequestStartRequirementsCopilot}
        />
      ) : selectedAsset.kind === "requirements" ? (
        <RequirementVersionCanvas
          versions={requirementVersions}
          selectedVersionId={selectedRequirementVersionId}
          isStartingRequirementsCopilot={isStartingRequirementsCopilot}
          onSelectVersion={onSelectRequirementVersion}
          onReopenCopilot={onRequestReopenRequirementsCopilot}
        />
      ) : selectedAsset.kind === "analysis-catalog" &&
        onBrowseAnalysisCatalog &&
        onSearchAnalysisExecutions &&
        onCompareAnalysisExecutions &&
        onGetAnalysisLineage ? (
        <AnalysisCatalogCanvas
          onBrowse={onBrowseAnalysisCatalog}
          onSearch={onSearchAnalysisExecutions}
          onCompare={onCompareAnalysisExecutions}
          onLineage={onGetAnalysisLineage}
        />
      ) : selectedAsset.kind === "use-cases" &&
        onBrowseAnalysisCatalog &&
        onCreateUseCase &&
        onSetUseCaseStatus &&
        onSetUseCasePriority &&
        onCreateAnalysisTemplate &&
        onUpdateAnalysisTemplate &&
        onApproveAnalysisTemplate &&
        onGetAnalysisTemplateVersions &&
        onImportAnalysisTemplates &&
        onImportVerticalProject ? (
        <UseCaseTemplateCanvas
          onBrowse={onBrowseAnalysisCatalog}
          onCreateUseCase={onCreateUseCase}
          onSetUseCaseStatus={onSetUseCaseStatus}
          onSetUseCasePriority={onSetUseCasePriority}
          onCreateTemplate={onCreateAnalysisTemplate}
          onUpdateTemplate={onUpdateAnalysisTemplate}
          onApproveTemplate={onApproveAnalysisTemplate}
          onGetTemplateVersions={onGetAnalysisTemplateVersions}
          onImportTemplates={onImportAnalysisTemplates}
          onImportVerticalProject={onImportVerticalProject}
        />
      ) : selectedAsset.kind === "retention" &&
        onGetRetentionPolicy &&
        onSetRetentionPolicy &&
        onApplyRetentionPolicy ? (
        <RetentionAdminCanvas
          onLoad={onGetRetentionPolicy}
          onSave={onSetRetentionPolicy}
          onApply={onApplyRetentionPolicy}
        />
      ) : dagView && selectedAsset.kind === "run" ? (
        <RunCanvas
          dagView={dagView}
          runStatus={agenticRunStatus ?? null}
          target={selectedAsset.target}
          reports={runReports}
          executions={runExecutions}
          openStepId={selectedStep?.id ?? null}
          recoveryActions={selectedStepRecoveryActions}
          canOpenArtifact={canOpenArtifact}
          onOpenArtifact={onOpenArtifact}
          onOpenReport={onOpenReport}
          onToggleStep={(step) =>
            step.id === selectedStep?.id ? onClearSelection() : onSelectStep(step)
          }
          onRecoverStep={onRetryWorkflowStep}
          onStepContextMenu={(step, event) => {
            event.preventDefault();
            event.stopPropagation();
            onOpenMenu({
              x: event.clientX,
              y: event.clientY,
              items: buildPipelineStepContextMenu({
                onViewStepDetails: () => onSelectStep(step),
                onCopyError: () =>
                  void navigator.clipboard?.writeText(
                    step.errorMessages?.join("\n") || "No errors"
                  ),
                onViewRunResults: () => onSelectStep(step),
                onRetryRun: () => onRetryWorkflowStep(step),
                // Hide per-step retry on agentic runs: there is no checkpoint
                // to resume from in Phase 1.
                isAgenticRun,
                stepStatus: step.status
              })
            });
          }}
        />
      ) : selectedAsset.kind === "run" ? (
        runLoadError ? (
          <div className="alert" data-tone="danger" role="alert">
            <strong>This run could not be loaded</strong>
            <p>{runLoadError}</p>
            <p>Trying again.</p>
          </div>
        ) : (
          <RunSkeleton />
        )
      ) : reportBundle && selectedAsset.kind === "report" ? (
        <DynamicReportCanvas
          report={reportBundle}
          onExport={(format) => onExportReport(reportBundle.manifest.reportId, format)}
        />
      ) : (
        <EmptyCanvasState />
      )}

      {isAssetInfoOpen && !selectedStep ? (
        <AssetInfoPanel asset={selectedAsset} onClose={onClearAssetSelection} />
      ) : null}

      {activeRequirementInterview ? (
        <RequirementsCopilotPanel
          interview={activeRequirementInterview}
          stackIndex={0}
          isSavingAnswer={isSavingCopilotAnswer}
          isGeneratingDraft={isGeneratingRequirementsDraft}
          isApprovingDraft={isApprovingRequirementsDraft}
          errorMessage={requirementsCopilotErrorMessage}
          approvedRequirementVersion={approvedRequirementVersion}
          existingRequirementVersions={requirementVersions}
          onAnswerQuestion={(questionId, answer) =>
            onAnswerRequirementsCopilotQuestion(
              activeRequirementInterview.requirementInterviewId,
              questionId,
              answer
            )
          }
          onGenerateDraft={() =>
            onGenerateRequirementsDraft(activeRequirementInterview.requirementInterviewId)
          }
          onApproveDraft={(version) =>
            onApproveRequirementsDraft(
              activeRequirementInterview.requirementInterviewId,
              version
            )
          }
          onClose={onCloseRequirementsCopilot}
        />
      ) : null}

      {showHelp ? <WorkspaceHelpOverlay onClose={onCloseHelp} /> : null}
    </main>
  );
}
