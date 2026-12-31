"use client";

import { FloatingDetailPanel } from "./FloatingDetailPanel";

interface WorkspaceHelpOverlayProps {
  onClose: () => void;
}

export function WorkspaceHelpOverlay({ onClose }: WorkspaceHelpOverlayProps) {
  return (
    <FloatingDetailPanel
      title="Help"
      placement="viewportTopRight"
      stackIndex={1}
      onClose={onClose}
    >
      <div className="help-content">
        <dl className="detail-list">
          <div>
            <dt>Home</dt>
            <dd>Ask a question about your graph. The answer comes back as a report.</dd>
          </div>
          <div>
            <dt>Runs</dt>
            <dd>One run for each analysis you start: what it found and the steps it took.</dd>
          </div>
          <div>
            <dt>Reports</dt>
            <dd>What the runs wrote. Export one, or publish it to make it final.</dd>
          </div>
          <div>
            <dt>Setup</dt>
            <dd>Your databases and graphs, and how long results are kept.</dd>
          </div>
          <div>
            <dt>Hints</dt>
            <dd>
              Rest the pointer on a control or an underlined word, or move to it with
              Tab, to see what it does.
            </dd>
          </div>
        </dl>
      </div>
    </FloatingDetailPanel>
  );
}
