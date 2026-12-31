import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { ACTION_HINTS, ALGORITHM_HINTS, STATUS_HINTS, STEP_HINTS, TERM_HINTS } from "@/lib/hints";
import { placeHint } from "@/lib/hintPlacement";
import type { WorkspaceAsset } from "@/lib/product-api/types";
import { buildAnalysisModes } from "../contextMenus/analysisModes";
import { buildCanvasContextMenu } from "../contextMenus/canvas";
import { buildAssetMenuItems } from "../contextMenus/forAsset";
import type { AssetMenuHandlers } from "../contextMenus/forAsset";
import { buildPipelineStepContextMenu } from "../contextMenus/pipelineStep";

const handlers = new Proxy({}, { get: () => vi.fn() });

describe("hints", () => {
  it("cover every action in every menu", () => {
    const kinds: WorkspaceAsset["kind"][] = [
      "run",
      "report",
      "graph-profile",
      "connection-profile",
      "requirements",
      "document",
      "analysis-catalog"
    ];
    const items = [
      ...kinds.flatMap((kind) =>
        buildAssetMenuItems({ id: "a", kind, label: "A" }, handlers as AssetMenuHandlers)
      ),
      ...buildCanvasContextMenu(
        handlers as unknown as Parameters<typeof buildCanvasContextMenu>[0]
      ),
      ...buildAnalysisModes(handlers as unknown as Parameters<typeof buildAnalysisModes>[0]),
      ...["paused", "failed"].flatMap((stepStatus) =>
        buildPipelineStepContextMenu({
          onViewStepDetails: vi.fn(),
          onCopyError: vi.fn(),
          onViewRunResults: vi.fn(),
          onRetryRun: vi.fn(),
          isAgenticRun: false,
          stepStatus
        })
      )
    ];
    const missing = items.filter((item) => !ACTION_HINTS[item.id]).map((item) => item.id);

    expect(items.length).toBeGreaterThan(30);
    expect(missing).toEqual([]);
  });

  it("cover every step the supervisor runs", () => {
    const source = readFileSync(
      join(process.cwd(), "../graph_analytics_ai/product/agentic_run_supervisor.py"),
      "utf8"
    );
    const steps = [...source.matchAll(/CanonicalStep\(\s*"(\w+)"/g)].map((match) => match[1]);

    expect(steps.length).toBeGreaterThan(5);
    expect(steps.filter((step) => !STEP_HINTS[step])).toEqual([]);
  });

  it("stay short enough to read at a glance", () => {
    for (const hint of [
      ACTION_HINTS,
      ALGORITHM_HINTS,
      STATUS_HINTS,
      STEP_HINTS,
      TERM_HINTS
    ].flatMap((hints) => Object.values<string>(hints))) {
      expect(hint.length, hint).toBeLessThanOrEqual(130);
    }
  });

  it("replace the browser's own tooltips, which are slow and skip the keyboard", () => {
    const root = join(__dirname, "..");
    // An iframe's title is its accessible name, and components take a title prop.
    const offenders = readdirSync(root)
      .filter((file) => file.endsWith(".tsx"))
      .filter((file) =>
        /<(?!iframe)[a-z][a-z0-9]*\b(?:=>|[^<>])*\stitle=/.test(
          readFileSync(join(root, file), "utf8")
        )
      );

    expect(offenders).toEqual([]);
  });
});

describe("where a hint opens", () => {
  const viewport = { width: 400, height: 300 };
  const bubble = { width: 200, height: 60 };

  it("is under the control", () => {
    expect(
      placeHint({ left: 150, right: 250, top: 20, bottom: 50, width: 100 }, bubble, viewport)
    ).toEqual({ left: 100, top: 58 });
  });

  it("is above it at the bottom of the screen, and never past an edge", () => {
    expect(
      placeHint({ left: 380, right: 400, top: 260, bottom: 290, width: 20 }, bubble, viewport)
    ).toEqual({ left: 192, top: 192 });
    expect(
      placeHint({ left: 0, right: 20, top: 20, bottom: 50, width: 20 }, bubble, viewport).left
    ).toBe(8);
  });

  it("is beside a menu item, where under would cover the next one", () => {
    const item = { left: 10, right: 120, top: 20, bottom: 50, width: 110 };
    expect(placeHint(item, bubble, viewport, true)).toEqual({ left: 128, top: 20 });
    // No room at the side of a phone.
    expect(placeHint(item, bubble, { width: 300, height: 300 }, true).top).toBe(58);
  });
});
