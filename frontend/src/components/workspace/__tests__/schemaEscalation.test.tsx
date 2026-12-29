import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { mapGraphProfileSummary } from "@/lib/product-api/client";
import { GraphProfileCanvas } from "../GraphProfileCanvas";

/** FR-58: a mapping that was guessed, or that a model produced, must not look
 * like one read from the database. */

function render(analyzer_metadata: Record<string, unknown>): string {
  const graphProfile = mapGraphProfileSummary({
    graph_profile_id: "g",
    workspace_id: "w",
    connection_profile_id: "c",
    graph_name: "demo",
    status: "discovered",
    analyzer_metadata
  });
  return renderToStaticMarkup(
    <GraphProfileCanvas
      graphProfile={graphProfile}
      isStartingRequirementsCopilot={false}
      onStartRequirementsCopilot={() => undefined}
    />
  );
}

describe("schema escalation on the graph profile", () => {
  it("names what was unclear and what the LLM left out", () => {
    const html = render({
      escalation: {
        status: "llm_used",
        triggers: [
          { reason: "rejected_type_field", collection: "Person", fields: ["label"] },
          {
            reason: "unresolved_endpoints",
            collection: "rel",
            relationships: ["KNOWS", "LIVES_IN"]
          }
        ]
      },
      reconciliation: { backfilled_collections: ["City"] }
    });

    expect(html).toContain("Person: label looks like free text, not a type");
    expect(html).toContain("rel: unclear what KNOWS, LIVES_IN connects");
    expect(html).toContain("An LLM worked out the mapping.");
    expect(html).toContain("added back: City");
  });

  it.each([
    ["no_llm_configured", "No LLM is configured, so these are guesses."],
    ["llm_failed", "The LLM call failed, so these are guesses."]
  ])("says the mapping is a guess when %s", (status, text) => {
    const html = render({
      escalation: {
        status,
        triggers: [
          {
            reason: "competing_type_fields",
            collection: "Node",
            fields: ["type", "entityType"]
          }
        ]
      },
      reconciliation: null
    });

    expect(html).toContain(text);
    expect(html).toContain("(type, entityType)");
  });

  it.each([
    ["a clear schema", { escalation: { status: "not_needed", triggers: [] } }],
    ["a profile discovered before the check existed", {}]
  ])("shows nothing for %s", (_, metadata) => {
    expect(render(metadata)).not.toContain("Schema Mapping");
  });
});
