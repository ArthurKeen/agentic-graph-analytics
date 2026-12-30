import { sentenceCase, statusTone } from "@/lib/runView";
import { StatusIcon } from "./icons";

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className="status-badge" data-tone={statusTone(status)}>
      <StatusIcon status={status} />
      {sentenceCase(status)}
    </span>
  );
}
