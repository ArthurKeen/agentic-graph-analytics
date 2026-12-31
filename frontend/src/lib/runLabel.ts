import type { WorkspaceAsset } from "@/lib/product-api/types";
import { sentenceCase } from "./runView";

/** Ids are "run-" plus a UUID; its first block is enough to tell runs apart,
 * and "Copy run ID" still gives the whole id. */
export function runLabel(runId: string): string {
  const short = /^run-([0-9a-f]{8})-/.exec(runId)?.[1];
  return `Run ${short ?? runId}`;
}

export interface NamedRun {
  runId: string;
  status: string;
  workflowMode?: string;
  metadata?: Record<string, unknown>;
  startedAt?: string | null;
  completedAt?: string | null;
}

/** What a run was for. A question names its own run; an id names nothing, so
 * it is used only when there is nothing else to go on. */
export function runName({ runId, workflowMode, metadata }: NamedRun): string {
  const prompt = metadata?.prompt;
  if (typeof prompt === "string" && prompt.trim()) {
    return prompt.trim().split("\n")[0];
  }
  if (metadata?.origin === "autonomous") {
    return "Autonomous analysis";
  }
  if (workflowMode === "traditional") {
    return "Checklist";
  }
  return workflowMode ? "Detailed analysis" : runLabel(runId);
}

/** Status first, then what it was about: the order people scan a list in. */
export function describeAsset(status: string, target?: string): string {
  return target ? `${sentenceCase(status)}, ${target}` : sentenceCase(status);
}

export function runAsset(run: NamedRun, target?: string): WorkspaceAsset {
  return {
    id: run.runId,
    kind: "run",
    label: runName(run),
    description: describeAsset(run.status, target),
    status: run.status,
    target,
    startedAt: run.startedAt,
    completedAt: run.completedAt
  };
}

/** The same asset after its run or report changed status. */
export function withStatus(asset: WorkspaceAsset, status: string): WorkspaceAsset {
  return { ...asset, status, description: describeAsset(status, asset.target) };
}
