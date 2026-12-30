import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { GraphProfileCanvas } from "../GraphProfileCanvas";
import { runLabel } from "@/lib/runLabel";
import type { GraphProfileSummary } from "@/lib/product-api/types";

describe("run labels", () => {
  it("shortens a generated id and leaves any other id alone", () => {
    expect(runLabel("run-2e0fa8a9-13ad-41a5-8b5e-24fbb6118f58")).toBe("Run 2e0fa8a9");
    expect(runLabel("run-1")).toBe("Run run-1");
  });
});

describe("graph profile counts", () => {
  it("shows words and grouped digits, not field names", () => {
    const html = renderToStaticMarkup(
      GraphProfileCanvas({
        graphProfile: {
          graphProfileId: "g1",
          graphName: "FinReflectKgTemporal",
          version: 1,
          status: "draft",
          vertexCollections: ["Node"],
          edgeCollections: ["relations"],
          edgeDefinitions: [],
          counts: { total_documents: 3099773 }
        } as unknown as GraphProfileSummary,
        isStartingRequirementsCopilot: false,
        onStartRequirementsCopilot: vi.fn()
      })
    );

    expect(html).toContain("Total documents");
    expect(html).toContain("3,099,773");
    expect(html).not.toContain("total_documents");
  });
});

describe("images (NFR-21)", () => {
  it("are imported, since a root path misses the mount prefix", () => {
    const root = join(__dirname, "../../..");
    const offenders = readdirSync(root, { recursive: true, encoding: "utf8" })
      .filter((file) => file.endsWith(".tsx") && !file.includes("__tests__"))
      .filter((file) => /src="\//.test(readFileSync(join(root, file), "utf8")));

    expect(offenders).toEqual([]);
  });
});
