import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { WorkspaceAsset } from "@/lib/product-api/types";
import { DeleteRunConfirmationOverlay } from "../DeleteRunConfirmationOverlay";

const run = { id: "run-1", label: "Influence run" } as WorkspaceAsset;

function render(resultsKept: string | null) {
  return renderToStaticMarkup(
    <DeleteRunConfirmationOverlay
      run={run}
      isDeleting={false}
      errorMessage={null}
      resultsKept={resultsKept}
      onCancel={vi.fn()}
      onConfirm={vi.fn()}
    />
  );
}

describe("deleting a run", () => {
  it("says before the delete that stored results go too", () => {
    const html = render(null);
    expect(html).toContain("stored results");
    expect(html).toContain("cannot be undone");
  });

  it("says what was left behind, and no longer offers to delete the run", () => {
    const html = render("Collections named uc_*_results_b454e34e3eb0 were not all deleted");
    expect(html).toContain("uc_*_results_b454e34e3eb0");
    expect(html).toContain("Run deleted, results left behind");
    expect(html).not.toContain("danger-button");
  });
});
