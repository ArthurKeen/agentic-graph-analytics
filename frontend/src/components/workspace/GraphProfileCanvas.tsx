"use client";

import { ACTION_HINTS } from "@/lib/hints";
import type {
  GraphProfileSummary,
  SchemaEscalation,
  SchemaEscalationTrigger,
  ShardingProfile
} from "@/lib/product-api/types";

interface GraphProfileCanvasProps {
  graphProfile: GraphProfileSummary;
  isStartingRequirementsCopilot: boolean;
  onStartRequirementsCopilot: (graphProfileId: string) => void;
}

export function GraphProfileCanvas({
  graphProfile,
  isStartingRequirementsCopilot,
  onStartRequirementsCopilot
}: GraphProfileCanvasProps) {
  return (
    <section className="graph-profile-canvas" aria-label="Graph profile">
      <header>
        <h3>Version {graphProfile.version}</h3>
        <div className="graph-profile-header-actions">
          <span>{graphProfile.status}</span>
          {graphProfile.shardingProfile ? (
            <ShardingBadge sharding={graphProfile.shardingProfile} />
          ) : null}
          <button
            className="primary-button"
            type="button"
            disabled={isStartingRequirementsCopilot}
            data-hint={ACTION_HINTS["start-requirements-copilot"]}
            onClick={() => onStartRequirementsCopilot(graphProfile.graphProfileId)}
          >
            {isStartingRequirementsCopilot ? "Starting" : "Start requirements copilot"}
          </button>
        </div>
      </header>

      {graphProfile.shardingProfile?.warnings.length ? (
        <p className="error-text" role="status">
          {graphProfile.shardingProfile.warnings.join(" ")}
        </p>
      ) : null}

      <div className="graph-profile-grid">
        <CollectionList
          title="Vertex collections"
          collections={graphProfile.vertexCollections}
        />
        <CollectionList
          title="Edge collections"
          collections={graphProfile.edgeCollections}
        />
      </div>

      <section className="graph-profile-card">
        <h4>Counts</h4>
        {Object.keys(graphProfile.counts).length > 0 ? (
          <dl className="detail-list detail-list--columns">
            {Object.entries(graphProfile.counts).map(([key, value]) => (
              <div key={key}>
                <dt>{countLabel(key)}</dt>
                <dd>{value.toLocaleString("en-US")}</dd>
              </div>
            ))}
          </dl>
        ) : (
          <p className="muted">No collection counts have been captured yet.</p>
        )}
      </section>

      {graphProfile.shardingProfile ? (
        <ShardingCard sharding={graphProfile.shardingProfile} />
      ) : null}

      {graphProfile.schemaEscalation ? (
        <SchemaEscalationCard escalation={graphProfile.schemaEscalation} />
      ) : null}

      <section className="graph-profile-card">
        <h4>Edge definitions</h4>
        {graphProfile.edgeDefinitions.length > 0 ? (
          <pre>{JSON.stringify(graphProfile.edgeDefinitions, null, 2)}</pre>
        ) : (
          <p className="muted">No edge definitions available.</p>
        )}
      </section>
    </section>
  );
}

/** "total_documents" -> "Total documents" */
export function countLabel(key: string): string {
  const words = key.replace(/_/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function CollectionList({
  title,
  collections
}: {
  title: string;
  collections: string[];
}) {
  return (
    <section className="graph-profile-card">
      <h4>{title}</h4>
      {collections.length > 0 ? (
        <ul>
          {collections.map((collection) => (
            <li key={collection}>{collection}</li>
          ))}
        </ul>
      ) : (
        <p className="muted">No collections discovered.</p>
      )}
    </section>
  );
}

const ESCALATION_STATUS: Record<string, string> = {
  llm_used: "An LLM worked out the mapping.",
  llm_failed: "The LLM call failed, so these are guesses. Discover again to retry.",
  no_llm_configured: "No LLM is configured, so these are guesses."
};

function describeTrigger(trigger: SchemaEscalationTrigger): string {
  const fields = (trigger.fields ?? []).join(", ");
  switch (trigger.reason) {
    case "competing_type_fields":
      return `${trigger.collection}: more than one field could name the type (${fields})`;
    case "rejected_type_field":
      return `${trigger.collection}: ${fields} looks like free text, not a type`;
    case "unresolved_endpoints":
      return `${trigger.collection}: unclear what ${(trigger.relationships ?? []).join(", ")} connects`;
    case "requested":
      return "The LLM was requested for this discovery";
    default:
      return [trigger.collection, trigger.reason].filter(Boolean).join(": ");
  }
}

/** FR-58: a mapping that was guessed, or that a model produced, must not look
 * like one read from the database. */
export function SchemaEscalationCard({ escalation }: { escalation: SchemaEscalation }) {
  return (
    <section className="graph-profile-card">
      <h4>Schema mapping</h4>
      <ul>
        {escalation.triggers.map((trigger, index) => (
          <li key={index}>{describeTrigger(trigger)}</li>
        ))}
      </ul>
      <p>{ESCALATION_STATUS[escalation.status] ?? escalation.status}</p>
      {escalation.backfilledCollections.length > 0 ? (
        <p>
          Left out by the LLM and added back:{" "}
          {escalation.backfilledCollections.join(", ")}
        </p>
      ) : null}
    </section>
  );
}

export const DEPLOYMENT_LABELS: Record<string, string> = {
  single_server: "Single server",
  cluster: "Cluster",
  one_shard: "OneShard",
  unknown: "Sharding unknown"
};

function ShardingBadge({ sharding }: { sharding: ShardingProfile }) {
  const label = DEPLOYMENT_LABELS[sharding.deploymentKind] ?? sharding.deploymentKind;
  return (
    <span
      className={
        sharding.isMultitenant ? "sharding-badge is-multitenant" : "sharding-badge"
      }
      data-hint={
        sharding.isMultitenant
          ? `Sharded by ${sharding.tenantKey}. An analysis can span tenants.`
          : "How the database spreads its data over servers."
      }
    >
      {label}
      {sharding.isMultitenant ? `, multi-tenant (${sharding.tenantKey})` : ""}
    </span>
  );
}

function ShardingCard({ sharding }: { sharding: ShardingProfile }) {
  return (
    <section className="graph-profile-card">
      <h4>Sharding and tenants</h4>
      <dl className="detail-list detail-list--columns">
        <div>
          <dt>Deployment</dt>
          <dd>
            {DEPLOYMENT_LABELS[sharding.deploymentKind] ?? sharding.deploymentKind}
          </dd>
        </div>
        <div>
          <dt>Multi-tenant</dt>
          <dd>{sharding.isMultitenant ? `yes (${sharding.tenantKey})` : "no"}</dd>
        </div>
        <div>
          <dt>Max shards</dt>
          <dd>{sharding.maxNumberOfShards || "n/a"}</dd>
        </div>
        <div>
          <dt>Replication factor</dt>
          <dd>{sharding.minReplicationFactor ?? "n/a"}</dd>
        </div>
        {sharding.shardKeys.length > 0 ? (
          <div>
            <dt>Shard keys</dt>
            <dd>{sharding.shardKeys.join(", ")}</dd>
          </div>
        ) : null}
        {sharding.smartGraphAttributes.length > 0 ? (
          <div>
            <dt>SmartGraph attributes</dt>
            <dd>{sharding.smartGraphAttributes.join(", ")}</dd>
          </div>
        ) : null}
        {sharding.satelliteCollections.length > 0 ? (
          <div>
            <dt>Satellite collections</dt>
            <dd>{sharding.satelliteCollections.join(", ")}</dd>
          </div>
        ) : null}
      </dl>
    </section>
  );
}
