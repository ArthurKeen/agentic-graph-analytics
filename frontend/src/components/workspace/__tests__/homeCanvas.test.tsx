import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { demoReport } from "@/lib/product-api/demoData";
import type { WorkspaceAsset } from "@/lib/product-api/types";
import { runAsset } from "@/lib/runLabel";
import { HomeCanvas } from "../HomeCanvas";
import type { HomeCanvasProps } from "../HomeCanvas";
import { buildAnalysisModes } from "../contextMenus/analysisModes";

const connection: WorkspaceAsset = { id: "c1", kind: "connection-profile", label: "Demo" };

function render(props: Partial<HomeCanvasProps> = {}) {
  return renderToStaticMarkup(
    <HomeCanvas
      status="ready"
      graphName="Companies"
      runs={[]}
      reports={[]}
      connection={connection}
      otherModes={buildAnalysisModes({
        onAutonomous: vi.fn(),
        onQuick: vi.fn(),
        onGuided: vi.fn(),
        onDetailed: vi.fn()
      })}
      isStarting={false}
      errorMessage={null}
      onAsk={vi.fn()}
      onOpenRun={vi.fn()}
      onOpenReport={vi.fn()}
      onCreateWorkspace={vi.fn()}
      onConnectDatabase={vi.fn()}
      onDiscoverGraph={vi.fn()}
      {...props}
    />
  );
}

/** The one step with a button is the one to do next. */
function currentStep(html: string): string {
  return /<li data-state="current".*?<\/li>/.exec(html)?.[0] ?? "";
}

describe("start page", () => {
  it("walks a new workspace through setup, one step at a time", () => {
    expect(currentStep(render({ status: "demo" }))).toContain("Create workspace");
    expect(currentStep(render({ graphName: null, connection: null }))).toContain(
      "Connect database"
    );
    expect(currentStep(render({ graphName: null }))).toContain("Discover graph");
  });

  it("leads with a question once there is a graph", () => {
    const html = render();
    expect(html).toContain("What do you want to know about Companies?");
    expect(html).toContain("Get report");
    expect(html).not.toContain("Set up your first analysis");
  });

  it("does not offer setup when the workspace failed to load", () => {
    expect(render({ status: "error", graphName: null })).toBe("");
  });

  it("puts running work first, then the newest findings", () => {
    const runs = [
      runAsset({
        runId: demoReport.manifest.runId ?? "",
        status: "completed",
        workflowMode: "agentic",
        metadata: { prompt: "Who holds the money?" },
        startedAt: "2026-12-30T10:00:00Z",
        completedAt: "2026-12-30T10:18:10Z"
      }),
      runAsset({
        runId: "r2",
        status: "running",
        workflowMode: "agentic",
        metadata: { origin: "autonomous" },
        startedAt: "2026-12-31T10:00:00Z"
      })
    ];
    const html = render({ runs, reports: [demoReport] });
    const order = ["home-running", "home-ask", "Latest findings", "12 accounts hold 41%"].map(
      (text) => html.indexOf(text)
    );
    expect(order).not.toContain(-1);
    expect(order).toEqual([...order].sort((a, b) => a - b));
    expect(html).toContain("Recent runs took about 18 min.");
  });
});
