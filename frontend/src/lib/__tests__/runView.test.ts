import { describe, expect, it } from "vitest";
import type {
  AnalysisExecution,
  ReportBundle,
  WorkflowDAGNode,
  WorkflowDAGView
} from "@/lib/product-api/types";
import {
  analysisTally,
  artifactSummary,
  formatDuration,
  runFindings,
  runTiming,
  sentenceCase,
  stepLevels,
  plainError,
  plainText,
  reportTitle,
  typicalRunMs
} from "../runView";

function node(id: string, extra: Partial<WorkflowDAGNode> = {}): WorkflowDAGNode {
  return {
    id,
    label: id,
    status: "completed",
    artifactCount: 0,
    warningCount: 0,
    errorCount: 0,
    ...extra
  };
}

function dag(ids: string[], edges: Array<[string, string]>, status = "completed"): WorkflowDAGView {
  return {
    runId: "run-1",
    workspaceId: "w",
    status,
    workflowMode: "agentic",
    nodes: ids.map((id) => node(id)),
    edges: edges.map(([from, to]) => ({ id: `${from}-${to}`, from, to })),
    warnings: [],
    errors: []
  };
}

const ids = (levels: WorkflowDAGNode[][]) => levels.map((level) => level.map((n) => n.id));

describe("stepLevels (FR-34)", () => {
  it("puts parallel roots on one level and what waits for them on the next", () => {
    const view = dag(["schema", "requirements", "use_cases"], [
      ["schema", "use_cases"],
      ["requirements", "use_cases"]
    ]);
    expect(ids(stepLevels(view))).toEqual([["schema", "requirements"], ["use_cases"]]);
  });

  it("keeps a chain in order whatever order the nodes arrive in", () => {
    const view = dag(["c", "a", "b"], [["a", "b"], ["b", "c"]]);
    expect(ids(stepLevels(view))).toEqual([["a"], ["b"], ["c"]]);
  });

  it("does not claim steps are parallel when no edges were recorded", () => {
    expect(ids(stepLevels(dag(["a", "b"], [])))).toEqual([["a"], ["b"]]);
  });

  it("survives a cycle and an edge to a missing step", () => {
    const view = dag(["a", "b"], [["a", "b"], ["b", "a"], ["gone", "a"]]);
    expect(stepLevels(view).flat()).toHaveLength(2);
  });
});

describe("times", () => {
  it.each([
    [null, null],
    [0, null],
    [400, "under 1 s"],
    [59_600, "1 min"],
    [147_000, "2 min 27 s"],
    [7_500_000, "2 h 5 min"]
  ])("formats %s ms as %s", (ms, text) => {
    expect(formatDuration(ms)).toBe(text);
  });

  it("counts a running run to now and ignores finished steps' end times", () => {
    const view = dag(["a"], [], "running");
    view.nodes[0].startedAt = "2026-01-01T00:00:00Z";
    view.nodes[0].completedAt = "2026-01-01T00:00:10Z";
    expect(runTiming(view, null, Date.parse("2026-01-01T00:01:00Z")).durationMs).toBe(60_000);
  });
});

describe("labels", () => {
  it("reads API labels as sentence case and leaves acronyms alone", () => {
    expect(sentenceCase("Use Case Generation")).toBe("Use case generation");
    expect(sentenceCase("run_aql_AQL")).toBe("Run aql AQL");
  });

  it("counts what a step produced", () => {
    expect(
      artifactSummary([
        { type: "report", id: "1" },
        { type: "report", id: "2" },
        { type: "graph_profile", id: "3" }
      ])
    ).toBe("2 reports");
  });
});

describe("runFindings", () => {
  it("ranks insights across reports by confidence and skips other sections", () => {
    const report = (id: string, sections: Array<[string, string, number]>) =>
      ({
        manifest: { reportId: id, title: `Analysis Report: ${id}` },
        sections: sections.map(([type, title, confidence]) => ({
          sectionId: title,
          type,
          title,
          content: { text: "t", confidence },
          evidenceRefs: []
        })),
        charts: []
      }) as unknown as ReportBundle;
    const findings = runFindings([
      report("r1", [["insight", "low", 0.5], ["text", "overview", 1]]),
      report("r2", [["insight", "high", 0.9]])
    ]);
    expect(findings.map((f) => [f.title, f.reportTitle])).toEqual([["high", "r2"], ["low", "r1"]]);
  });
});

describe("text people read at a glance", () => {
  it("drops use case codes and Markdown marks", () => {
    expect(reportTitle("Analysis Report: UC-A01: Central companies")).toBe("Central companies");
    expect(plainText("`Berkshire` leads **both** lists")).toBe("Berkshire leads both lists");
  });

  it("says what an engine error means instead of showing its request", () => {
    expect(
      plainError("404 Client Error: Not Found for url: https://h/gral/x1/v1/betweenness")
    ).toBe("The analytics engine does not offer this algorithm.");
    // A missing job is a different fault.
    expect(plainError("404 Client Error: Not Found for url: https://h/v1/jobs/7")).toBe(
      "404 Client Error: Not Found"
    );
    expect(plainError("Out of memory")).toBe("Out of memory");
  });

  it("takes the middle run, so one stuck run does not set the estimate", () => {
    const run = (minutes: number, status = "completed") => ({
      status,
      startedAt: "2026-12-31T10:00:00Z",
      completedAt: new Date(Date.UTC(2026, 11, 31, 10, minutes)).toISOString()
    });
    expect(typicalRunMs([run(17), run(20), run(600), run(1, "failed")])).toBe(20 * 60000);
    expect(typicalRunMs([])).toBeNull();
  });
});

describe("analysisTally", () => {
  const executions = [{ status: "completed" }, { status: "failed" }] as AnalysisExecution[];

  it("trusts the step's count when the catalog misses an analysis", () => {
    const view = dag([], []);
    view.nodes = [node("execution", { outputs: { total: 3, successful: 1, failed: 2 } })];
    expect(analysisTally(view, executions)).toEqual({ total: 3, failed: 2 });
  });

  it("counts the recorded analyses when the step kept no count", () => {
    expect(analysisTally(dag(["execution"], []), executions)).toEqual({ total: 2, failed: 1 });
  });
});
