import type { WorkspaceAsset } from "@/lib/product-api/types";
import { sentenceCase } from "./runView";

/** A run's display name. Ids are "run-" plus a UUID; its first block is enough
 * to tell runs apart, and "Copy Run ID" still gives the whole id. */
export function runLabel(runId: string): string {
  const short = /^run-([0-9a-f]{8})-/.exec(runId)?.[1];
  return `Run ${short ?? runId}`;
}

/** Status first, then what it was about: the order people scan a list in. */
export function describeAsset(status: string, target?: string): string {
  return target ? `${sentenceCase(status)}, ${target}` : sentenceCase(status);
}

export function runAsset(runId: string, status: string, target?: string): WorkspaceAsset {
  return {
    id: runId,
    kind: "run",
    label: runLabel(runId),
    description: describeAsset(status, target),
    status,
    target
  };
}

/** The same asset after its run or report changed status. */
export function withStatus(asset: WorkspaceAsset, status: string): WorkspaceAsset {
  return { ...asset, status, description: describeAsset(status, asset.target) };
}
