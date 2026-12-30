/** A run's display name. Ids are "run-" plus a UUID; its first block is enough
 * to tell runs apart, and "Copy Run ID" still gives the whole id. */
export function runLabel(runId: string): string {
  const short = /^run-([0-9a-f]{8})-/.exec(runId)?.[1];
  return `Run ${short ?? runId}`;
}
