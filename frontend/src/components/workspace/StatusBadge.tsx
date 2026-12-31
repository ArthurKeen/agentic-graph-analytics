import { sentenceCase, statusTone } from "@/lib/runView";
import { STATUS_HINTS } from "@/lib/hints";
import { StatusIcon } from "./icons";

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className="status-badge" data-tone={statusTone(status)} data-hint={STATUS_HINTS[status]}>
      <StatusIcon status={status} />
      {sentenceCase(status)}
    </span>
  );
}
