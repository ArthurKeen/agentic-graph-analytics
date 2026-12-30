import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { demoDag, demoReport } from "@/lib/product-api/demoData";
import { RunCanvas } from "../RunCanvas";
import type { RunCanvasProps } from "../RunCanvas";
import { rowDetail } from "../AssetExplorer";
import { buildRunContextMenu } from "../contextMenus/run";

function render(props: Partial<RunCanvasProps> = {}) {
  return renderToStaticMarkup(
    <RunCanvas
      dagView={demoDag}
      runStatus={null}
      reports={[]}
      executions={[]}
      openStepId={null}
      recoveryActions={[]}
      onOpenReport={vi.fn()}
      onToggleStep={vi.fn()}
      onRecoverStep={vi.fn()}
      onStepContextMenu={vi.fn()}
      {...props}
    />
  );
}

describe("run screen", () => {
  it("puts findings before steps once a run has results", () => {
    const html = render({ reports: [demoReport] });
    expect(html.indexOf("12 accounts hold 41%")).toBeGreaterThan(-1);
    expect(html.indexOf("12 accounts hold 41%")).toBeLessThan(html.indexOf(">Steps<"));
  });

  it("says so when a completed run left no report", () => {
    expect(render()).toContain("finished without a report");
  });

  it("shows only the steps while a run is going", () => {
    const html = render({ dagView: { ...demoDag, status: "running" }, reports: [demoReport] });
    expect(html).toContain(">Steps<");
    expect(html).not.toContain(">Findings<");
  });

  it("names the failed step and why", () => {
    const nodes = demoDag.nodes.map((n) =>
      n.id === "execution"
        ? { ...n, status: "failed" as const, errorMessages: ["Out of memory"] }
        : n
    );
    const html = render({ dagView: { ...demoDag, status: "failed", nodes } });
    expect(html).toContain("Failed at execution");
    expect(html).toContain("Out of memory");
  });

  it("says which analysis failed on a step that otherwise completed", () => {
    const message = "Bridge companies failed: not supported";
    const nodes = demoDag.nodes.map((n) =>
      n.id === "execution" ? { ...n, warningCount: 1, warningMessages: [message] } : n
    );
    expect(render({ dagView: { ...demoDag, nodes } })).toContain(message);
  });

  it("opens a step with its FR-36 details and FR-37 links", () => {
    const html = render({
      openStepId: "reporting",
      canOpenArtifact: () => true,
      onOpenArtifact: vi.fn()
    });
    expect(html).toContain("ReportingSpecialist");
    expect(html).toContain('class="artifact-link"');
  });

  it("offers step retry where the API allows it, never on agentic runs (FR-38)", () => {
    const open = { openStepId: "execution", recoveryActions: ["retry", "open_logs"] };
    expect(render({ ...open, dagView: { ...demoDag, workflowMode: "traditional" } })).toContain(
      "Retry step"
    );
    expect(render(open)).not.toContain("Retry step");
  });
});

describe("run actions follow its status", () => {
  const ids = (status?: string) =>
    buildRunContextMenu({
      status,
      onViewPipeline: vi.fn(),
      onCopyRunId: vi.fn(),
      onStartRun: vi.fn(),
      onRetryRun: vi.fn(),
      onDeleteRun: vi.fn()
    })
      .map((item) => item.id)
      .filter((id) => id === "start-run" || id === "retry-run");

  it.each([
    ["queued", ["start-run"]],
    ["running", []],
    ["completed", ["retry-run"]],
    ["failed", ["retry-run"]],
    [undefined, ["start-run", "retry-run"]]
  ])("%s offers %j", (status, expected) => {
    expect(ids(status)).toEqual(expected);
  });
});

describe("sidebar rows", () => {
  it("name the graph only when there is more than one", () => {
    const run = { id: "r", kind: "run" as const, label: "Run", status: "failed", target: "G" };
    expect(rowDetail(run, false)).toBe("Failed");
    expect(rowDetail(run, true)).toBe("Failed, G");
  });
});
