import type {
  ConnectionProfileSummary,
  GraphProfileSummary,
  ReportBundle,
  SourceDocumentSummary,
  WorkflowDAGView,
  WorkspaceAsset
} from "./types";

export const demoAssets: WorkspaceAsset[] = [
  {
    id: "connection-demo",
    kind: "connection-profile",
    label: "Demo ArangoDB",
    description: "local connection (unknown)"
  },
  {
    id: "run-demo",
    kind: "run",
    label: "Run demo",
    description: "Completed, customer_graph",
    status: "completed",
    target: "customer_graph"
  },
  {
    id: "graph-profile-demo",
    kind: "graph-profile",
    label: "Customer Graph Profile",
    description: "Discovered graph schema"
  },
  {
    id: "document-demo",
    kind: "document",
    label: "requirements.md",
    description: "text/markdown"
  },
  {
    id: "report-demo",
    kind: "report",
    label: "Account influence",
    description: "Draft, customer_graph",
    status: "draft",
    target: "customer_graph"
  },
  // The three consolidated workspace rows. `workspaceAssetsFromOverview`
  // always appends these in live mode; demo mode omitted them, which left the
  // Analysis Catalog (FR-45..48), Use Cases & Templates (FR-19..26), and
  // Retention (FR-54) canvases unreachable without a backend.
  {
    id: "analysis-catalog:workspace-demo",
    kind: "analysis-catalog",
    label: "Analysis Catalog",
    description: "Executions, epochs, comparison, and lineage"
  },
  {
    id: "use-cases:workspace-demo",
    kind: "use-cases",
    label: "Use Cases & Templates",
    description: "Author, review, and version analysis templates"
  },
  {
    id: "retention:workspace-demo",
    kind: "retention",
    label: "Retention",
    description: "Configure retention windows and preview a sweep"
  }
];

export const demoConnectionProfile: ConnectionProfileSummary = {
  connectionProfileId: "connection-demo",
  workspaceId: "workspace-demo",
  name: "Demo ArangoDB",
  deploymentMode: "local",
  endpoint: "http://localhost:8529",
  database: "customer_graph",
  username: "root",
  verifySsl: false,
  secretRefs: { password: { kind: "env", ref: "ARANGO_PASSWORD" } },
  lastVerificationStatus: "unknown",
  lastVerifiedAt: null,
  metadata: { source: "demo" }
};

export const demoDag: WorkflowDAGView = {
  runId: "run-demo",
  workspaceId: "workspace-demo",
  status: "completed",
  workflowMode: "agentic",
  nodes: [
    {
      id: "schema_analysis",
      label: "Schema Analysis",
      status: "completed",
      agentName: "SchemaAnalyst",
      artifactCount: 1,
      warningCount: 0,
      errorCount: 0,
      startedAt: "2026-07-01T09:00:00Z",
      completedAt: "2026-07-01T09:00:18Z",
      durationMs: 18000,
      retryCount: 0,
      artifactRefs: [{ type: "graph_profile", id: "graph-profile-demo" }]
    },
    {
      id: "requirements_extraction",
      label: "Requirements Extraction",
      status: "completed",
      agentName: "RequirementsAnalyst",
      artifactCount: 1,
      warningCount: 0,
      errorCount: 0,
      startedAt: "2026-07-01T09:00:18Z",
      completedAt: "2026-07-01T09:00:41Z",
      durationMs: 23000,
      retryCount: 0,
      artifactRefs: [{ type: "requirement_version", id: "requirement-version-demo" }]
    },
    {
      id: "use_case_generation",
      label: "Use Case Generation",
      status: "completed",
      agentName: "UseCaseExpert",
      artifactCount: 0,
      warningCount: 0,
      errorCount: 0,
      startedAt: "2026-07-01T09:00:41Z",
      completedAt: "2026-07-01T09:01:12Z",
      durationMs: 31000,
      retryCount: 0
    },
    {
      id: "template_generation",
      label: "Template Generation",
      status: "completed",
      agentName: "TemplateEngineer",
      artifactCount: 2,
      warningCount: 0,
      errorCount: 0,
      startedAt: "2026-07-01T09:01:12Z",
      completedAt: "2026-07-01T09:01:20Z",
      durationMs: 8000,
      retryCount: 0,
      artifactRefs: [
        { type: "analysis_template", id: "analysis-template-demo-1" },
        { type: "analysis_template", id: "analysis-template-demo-2" }
      ]
    },
    {
      id: "execution",
      label: "Execution",
      status: "completed",
      agentName: "ExecutionSpecialist",
      artifactCount: 2,
      warningCount: 0,
      errorCount: 0,
      startedAt: "2026-07-01T09:01:20Z",
      completedAt: "2026-07-01T09:03:47Z",
      durationMs: 147000,
      retryCount: 0,
      artifactRefs: [
        { type: "analysis_execution", id: "analysis-execution-demo-1" },
        { type: "analysis_execution", id: "analysis-execution-demo-2" }
      ]
    },
    {
      id: "reporting",
      label: "Reporting",
      status: "completed",
      agentName: "ReportingSpecialist",
      artifactCount: 1,
      warningCount: 0,
      errorCount: 0,
      startedAt: "2026-07-01T09:03:47Z",
      completedAt: "2026-07-01T09:04:29Z",
      durationMs: 42000,
      retryCount: 0,
      artifactRefs: [{ type: "report", id: "report-demo", label: "Account influence" }]
    },
    {
      id: "catalog_persistence",
      label: "Catalog Persistence",
      status: "completed",
      artifactCount: 0,
      warningCount: 0,
      errorCount: 0,
      startedAt: "2026-07-01T09:04:29Z",
      completedAt: "2026-07-01T09:04:30Z",
      durationMs: 900,
      retryCount: 0
    }
  ],
  edges: [
    { id: "schema_analysis-requirements_extraction", from: "schema_analysis", to: "requirements_extraction" },
    { id: "requirements_extraction-use_case_generation", from: "requirements_extraction", to: "use_case_generation" },
    { id: "use_case_generation-template_generation", from: "use_case_generation", to: "template_generation" },
    { id: "template_generation-execution", from: "template_generation", to: "execution" },
    { id: "execution-reporting", from: "execution", to: "reporting" },
    { id: "reporting-catalog_persistence", from: "reporting", to: "catalog_persistence" }
  ],
  warnings: [],
  errors: []
};

export const demoGraphProfile: GraphProfileSummary = {
  graphProfileId: "graph-profile-demo",
  workspaceId: "workspace-demo",
  connectionProfileId: "connection-demo",
  graphName: "Customer Graph Profile",
  status: "discovered",
  version: 1,
  vertexCollections: ["accounts", "devices", "transactions"],
  edgeCollections: ["uses_device", "sent_transaction"],
  edgeDefinitions: [
    {
      edge_collection: "uses_device",
      from_vertex_collections: ["accounts"],
      to_vertex_collections: ["devices"]
    },
    {
      edge_collection: "sent_transaction",
      from_vertex_collections: ["accounts"],
      to_vertex_collections: ["transactions"]
    }
  ],
  collectionRoles: {
    accounts: ["entity"],
    devices: ["entity"],
    transactions: ["event"]
  },
  counts: {
    accounts: 1250,
    devices: 780,
    transactions: 6240
  },
  // FR-65: the demo deployment is deliberately a tenant-sharded cluster so the
  // sharding badge and the cross-tenant run confirmation are both reachable
  // without a real cluster to connect to.
  shardingProfile: {
    deploymentKind: "cluster",
    isOneShard: false,
    isMultitenant: true,
    tenantKey: "tenant_id",
    shardKeys: ["tenant_id"],
    smartGraphAttributes: [],
    maxNumberOfShards: 6,
    minReplicationFactor: 2,
    satelliteCollections: ["currency_lookup"],
    warnings: [
      "Collections are sharded by 'tenant_id'; a cross-tenant analysis will span shards and may mix tenants. Scope the analysis to one tenant unless that is intended."
    ]
  }
};

export const demoSourceDocument: SourceDocumentSummary = {
  documentId: "document-demo",
  workspaceId: "workspace-demo",
  filename: "requirements.md",
  mimeType: "text/markdown",
  sha256: "demo-sha256",
  storageMode: "inline_text",
  storageUri: null,
  extractedText:
    "Analyze the customer graph for entity risk, workflow status, and report-ready findings.",
  uploadedAt: "2026-01-01T00:00:00Z",
  metadata: {
    source: "demo",
    vertical: "example"
  }
};

export const demoReport: ReportBundle = {
  manifest: {
    reportId: "report-demo",
    workspaceId: "workspace-demo",
    runId: "run-demo",
    title: "Account influence",
    status: "draft",
    summary: "Influence and connectivity across 1,250 accounts.",
    version: 1
  },
  sections: [
    {
      sectionId: "insight-concentration",
      order: 1,
      type: "insight",
      title: "12 accounts hold 41% of the influence",
      content: {
        text: "PageRank is concentrated in 12 of 1,250 accounts. The highest, accounts/4471, scores 18 times the median.",
        confidence: 0.94
      },
      evidenceRefs: []
    },
    {
      sectionId: "insight-component",
      order: 2,
      type: "insight",
      title: "Three groups share a device but no transaction",
      content: {
        text: "The accounts in each group use the same devices without ever sending money to each other.",
        confidence: 0.81
      },
      evidenceRefs: []
    },
    {
      sectionId: "recommendation",
      order: 3,
      type: "recommendation",
      title: "Review the 12 most influential accounts",
      content: {
        text: "Start with accounts/4471 and accounts/0932, which also share a device.",
        priority: "high"
      },
      evidenceRefs: []
    }
  ],
  charts: [
    {
      chartId: "status-counts",
      title: "Workflow Status Counts",
      chartType: "table",
      dataSource: { kind: "demo" },
      data: {
        rows: [
          { status: "completed", count: 2 },
          { status: "running", count: 1 },
          { status: "pending", count: 1 }
        ]
      },
      encoding: {}
    }
  ],
  snapshots: []
};
