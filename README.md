# AI-Powered Graph Analytics Platform - Experimental

**Autonomous AI agents transform business requirements into graph insights**

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Version](https://img.shields.io/badge/version-3.1.0-green.svg)](https://github.com/arango-solutions-org/agentic-graph-analytics)

Transform business requirements into actionable graph analytics insights with AI-powered automation. An autonomous agentic system goes from requirements documents to intelligence reports in minutes, not weeks. A traditional orchestrator covers the planning half on its own, for when you want to review the use cases before anything runs.

---

##  Key Features

**Three Workflow Modes** 

```mermaid
graph LR
    A[Choose Your Workflow Mode]
    
    A --> B[Traditional<br/>Orchestrator<br/>Planning only:<br/>stops at use cases]
    A --> C[Agentic<br/>Workflow<br/>Autonomous AI<br/>+ Vertical + Catalog]
    A --> D[ Parallel Agentic<br/>40-60% Faster<br/>Best Performance<br/>+ Vertical + Catalog]
    
    style A fill:#e3f2fd,stroke:#1976d2,stroke-width:2px
    style B fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px
    style C fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
    style D fill:#fff9c4,stroke:#f57f17,stroke-width:3px
```

- **Traditional Orchestrator**: Planning only. Writes a PRD and use cases for you to review, then stops; it runs no analysis
- **Agentic System**: The whole pipeline, from requirements to reports, run by autonomous AI agents with self-healing and intelligent routing
- ** Parallel Agentic** (v3.1.0): All benefits of agentic PLUS 40-60% faster execution

**Complete AI-Powered Pipeline**
- Requirements (PDF/DOCX/Text) → Schema Analysis → Use Cases → Templates → Execution → Intelligence Reports
- LLM-powered decision making at every step
- Algorithm-aware collection selection (WCC excludes satellites, PageRank uses full graph)
- Fully automated or manually controlled - your choice

**Production Ready**
- Real ArangoDB AMP cluster integration
- Graph Analytics Engine (GAE) support
- Multiple LLMs via OpenRouter (OpenAI, Anthropic, Gemini models)
- Enterprise-grade error handling and checkpointing

**Intelligent Output**
- Actionable intelligence reports with business context
- **Interactive HTML reports with embedded Plotly charts** 
- Insights with confidence scores and supporting evidence
- Prioritized recommendations with effort/impact estimates
- Multiple formats (Markdown, JSON, HTML, Text)

**Workspace UI**

A point-and-click surface over the same engine, for people who will not
drive it from Python.
- Per-project asset explorer: connections, graph profiles, requirements,
  documents, runs, reports
- Operational DAG with live status, retry, and cooperative cancel
- Dynamic reports with interactive Plotly charts, exportable to HTML/Markdown
- Requirements lifecycle: upload a BRD → promote extracted requirements to a
  draft → approve
- Light/dark themes, light by default
- See [Product UI / Workspace](#product-ui--workspace)

**Analysis Catalog** (NEW v3.1.0)

Comprehensive tracking system for all analysis executions with complete lineage and time-series capabilities.

**Core Features:**
- **Execution Tracking**: Every analysis run with algorithm, parameters, results, and performance metrics
- **Complete Lineage**: Full chain tracking from Requirements → Use Cases → Templates → Executions
- **Time-Series Analysis**: Track graph evolution over time with epochs (e.g., weekly/monthly snapshots)
- **Impact Analysis**: Understand what changes when requirements change
- **Performance Comparison**: Compare algorithm performance across runs and configurations
- **Workflow Support**: Works with both agentic modes (sequential and parallel). The traditional orchestrator runs no analyses, so it records nothing here

**Data Model:**
- 5 document collections + 2 edge collections (named graph `analysis_catalog_graph`) with optimized indexes
- Star schema design for fast queries
- Complete foreign key relationships for lineage
- Flexible metadata storage

**Use Cases:**
- Track PageRank changes as your graph evolves
- Compare algorithm performance across different configurations
- Audit which analyses have been run and when
- Understand the impact of requirement changes
- Generate time-series reports on graph metrics

**Documentation:**
- [Catalog Quick Start](docs/catalog/ANALYSIS_CATALOG_SUMMARY.md)
- [Complete Graph Schema](docs/catalog/ANALYSIS_CATALOG_GRAPH_SCHEMA.md)
- [API overview](graph_analytics_ai/catalog/__init__.py) (package docstring)
- [Custom Industry Verticals Quick Start](docs/guides/CUSTOM_VERTICALS_QUICKSTART.md) (generate per-project verticals)

---

##  Quick Start

### Installation

```bash
# Clone repository
git clone https://github.com/arango-solutions-org/agentic-graph-analytics.git
cd agentic-graph-analytics

# Install dependencies
pip install -e .

# Configure environment
cp .env.example .env
# Edit .env with your credentials
```

### Configuration

Create a `.env` file:

```env
# ArangoDB Configuration
ARANGO_ENDPOINT=https://your-cluster.arangodb.cloud:8529
ARANGO_DATABASE=your_database
ARANGO_USER=root
ARANGO_PASSWORD=your_password

# For GAE (ArangoDB Managed Platform)
GAE_DEPLOYMENT_MODE=amp
ARANGO_GRAPH_API_KEY_ID=your_api_key_id
ARANGO_GRAPH_API_KEY_SECRET=your_api_key_secret

# LLM Configuration (OpenRouter is the implemented provider)
LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=your_openrouter_key
# Any OpenRouter model id, e.g. openai/gpt-4o, anthropic/claude-3.5-sonnet
OPENROUTER_MODEL=google/gemini-2.5-flash
```

### Run Your First Workflow

The platform offers three workflows. **Only the agentic ones run analyses and write reports:**

1. **Traditional Workflow** - Plans, then stops. Produces a PRD and use cases without deploying an engine. Best for reviewing the plan first, learning the platform, or feeding a custom pipeline.
2. **Agentic Workflow** - Autonomous AI agents handle everything automatically, through to reports. Best for production deployments and hands-off automation.
3. **Parallel Agentic Workflow** - Same autonomous execution but 40-60% faster with parallel processing. Best for performance-critical applications.

Choose the approach that fits your needs:

**Option 1: Traditional Workflow (planning only)**

```python
from graph_analytics_ai.ai.workflow import WorkflowOrchestrator

# Initialize orchestrator
orchestrator = WorkflowOrchestrator(output_dir="./workflow_output")

# Plan: writes the PRD and use cases, and runs no analysis
result = orchestrator.run_complete_workflow(
    business_requirements=["requirements.pdf"],
    database_endpoint="https://your-cluster:8529",
    database_name="your_database",
    database_password="your_password",
)

# Access results
print(f"Status: {result.status}")
print(f"Use cases: {result.use_cases_path}")
```

**Option 2: Agentic Workflow (Autonomous)**

```python
from graph_analytics_ai.ai.agents import AgenticWorkflowRunner

# One-line autonomous execution
runner = AgenticWorkflowRunner(graph_name="your_graph")
state = runner.run()

# AI agents handle everything automatically
print(f"Generated {len(state.reports)} reports")
```

**Option 3: Parallel Agentic Workflow (Fastest) **

```python
import asyncio
from graph_analytics_ai.ai.agents import AgenticWorkflowRunner

async def main():
    runner = AgenticWorkflowRunner(graph_name="your_graph")
    # 40-60% faster with parallel execution!
    state = await runner.run_async(enable_parallelism=True)
    print(f"Generated {len(state.reports)} reports")

asyncio.run(main())
```

**What each workflow does:**

| Step | Traditional | Agentic (both) |
|------|:-----------:|:--------------:|
| Analyze your graph schema | ✓ | ✓ |
| Extract business requirements | ✓ | ✓ |
| Write a PRD | ✓ | |
| Generate analytics use cases | ✓ | ✓ |
| Create optimized GAE templates | | ✓ |
| Execute analyses on your cluster | | ✓ |
| Generate actionable intelligence reports | | ✓ |

---

##  Choosing Your Workflow Mode

### Traditional Orchestrator - Planning Only

It parses the requirements, analyzes the schema, writes a PRD and use cases, and stops.
To run the analyses, use an agentic workflow, or call the template, execution and
reporting modules yourself (below).

**When to use:**
- Reviewing the PRD and use cases before spending engine time
- Learning the platform
- Building custom pipelines
- Integrating specific steps into existing systems

**Running it:**

```python
from graph_analytics_ai.ai.workflow import WorkflowOrchestrator

# Initialize with configuration
orchestrator = WorkflowOrchestrator(
    output_dir="./workflow_output",  # outputs and checkpoints
    enable_checkpoints=True,
    max_retries=3
)

# Runs up to the use cases, with checkpointing
result = orchestrator.run_complete_workflow(
    business_requirements=["requirements.pdf"],
    database_endpoint="https://your-cluster:8529",
    database_name="ecommerce_db",
    database_password="your_password",
)

# Access detailed results
for step_name in result.completed_steps:
    print(f"completed: {step_name}")

print(f"\nPRD: {result.prd_path}")
print(f"Use cases: {result.use_cases_path}")
```

**Individual module usage:**

```python
# Or use modules individually for custom pipelines
from graph_analytics_ai.ai.schema import SchemaExtractor, SchemaAnalyzer
from graph_analytics_ai.ai.generation import UseCaseGenerator
from graph_analytics_ai.ai.templates import TemplateGenerator
from graph_analytics_ai.ai.execution import AnalysisExecutor
from graph_analytics_ai.ai.reporting import ReportGenerator

# Build your own workflow
extractor = SchemaExtractor(db_connection)
schema = extractor.extract()

analyzer = SchemaAnalyzer()
analysis = analyzer.analyze(schema)

# ... continue with your custom logic
```

**Benefits:**
- No engine is deployed, so the only cost is the LLM calls
- Easy to understand and debug
- Checkpoint and resume support
- Integrate into existing pipelines
- Explicit error handling

---

### Agentic Workflow - Autonomous Intelligence

**When to use:**
- Production deployments
- Hands-off automation
- Complex multi-step scenarios
- Need self-healing workflows
- Want explainable AI decisions

**Complete autonomous execution:**

```python
from graph_analytics_ai.ai.agents import AgenticWorkflowRunner

# One-line autonomous execution
runner = AgenticWorkflowRunner(graph_name="ecommerce_graph")
state = runner.run()

# Agents handle everything:
# - SchemaAnalyst: Analyzes graph structure
# - RequirementsAnalyst: Extracts business needs
# - UseCaseExpert: Generates analytics use cases
# - TemplateEngineer: Creates GAE configurations
# - ExecutionSpecialist: Runs analyses on cluster
# - ReportingSpecialist: Generates insights

print(f"Completed steps: {state.completed_steps}")
for report in state.reports:
    print(f"\n{report.title}")
    for insight in report.insights:
        print(f"  - {insight.title} (confidence: {insight.confidence:.0%})")
```

**Agent communication example:**
```
[Orchestrator] Starting workflow
[SchemaAnalyst] Extracted: 3 vertex collections, 5 edge collections
[RequirementsAnalyst] Extracted: 1 objective, 3 requirements
[UseCaseExpert] Generated 2 use cases (PageRank, Community Detection)
[TemplateEngineer] Created 2 optimized templates
[ExecutionSpecialist] Completed analyses in 2.8s
[ReportingSpecialist] Generated 2 intelligence reports
[Orchestrator] Workflow complete - Success!
```

**Benefits:**
- Autonomous decision-making
- Self-healing error recovery
- Explainable AI (agent messages)
- Adaptive workflow routing
- Domain expertise per agent
- Minimal configuration required

---

## Architecture

### Core Pipeline

The agentic workflows run this whole pipeline. The traditional orchestrator stops after
**Use Cases** and does not use the catalog:

```mermaid
graph TB
    Input[Business Requirements<br/>PDF/DOCX/Text]

    Vertical["Industry Vertical Resolver<br/>Built-in / Platform / Project Custom<br/>Loads the domain prompt"]
    
    Schema[Schema Extract<br/>Extract graph structure]
    Req[Requirements<br/>Parse business needs]
    UseCase[Use Cases<br/>Map to algorithms]
    Template[Templates<br/>Generate GAE configs]
    Execute[Execute<br/>Run on ArangoDB GAE]
    Report[Report<br/>Generate insights]

    Catalog[("Analytics Catalog<br/>Epochs + lineage + time-series<br/>Requirements to Use Cases to Templates to Executions")]
    
    Output["Actionable Intelligence Reports<br/>Business insights with confidence scores<br/>Prioritized recommendations<br/>Multiple output formats"]
    
    Input --> Vertical
    Input --> Schema
    Input --> Req
    Schema --> UseCase
    Req --> UseCase
    UseCase --> Template
    Template --> Execute
    Execute --> Report
    Report --> Output

    Req -.->|track_requirements| Catalog
    UseCase -.->|track_use_case| Catalog
    Template -.->|track_template| Catalog
    Execute -.->|track_execution| Catalog
    
    style Input fill:#e3f2fd,stroke:#1976d2,stroke-width:2px
    style Output fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
    style Vertical fill:#bbdefb,stroke:#1565c0,stroke-width:2px
    style Schema fill:#fff9c4,stroke:#f57f17,stroke-width:2px
    style Req fill:#fff9c4,stroke:#f57f17,stroke-width:2px
    style UseCase fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px
    style Template fill:#e0f2f1,stroke:#00796b,stroke-width:2px
    style Execute fill:#ffe0b2,stroke:#e65100,stroke-width:2px
    style Report fill:#c5e1a5,stroke:#558b2f,stroke-width:2px
    style Catalog fill:#ede7f6,stroke:#4527a0,stroke-width:2px
```

### Workflow Mode Comparison

**Traditional Orchestrator**
- Stops after generating use cases; runs no analysis and writes no reports
- Sequential step execution with checkpointing
- Easy to debug and customize
- A starting point for custom pipelines

**Agentic System**
- 6 specialized AI agents with domain expertise
- Supervisor pattern for intelligent coordination
- Self-healing error recovery
- Explainable AI decision-making
- Autonomous workflow adaptation

**Parallel Agentic Workflow** (v3.1.0) 
- All benefits of agentic system PLUS:
- 40-60% faster execution
- Parallel schema + requirements analysis
- Concurrent template execution (bounded by `GAE_MAX_CONCURRENT_ANALYSES`, default 2)
- Simultaneous report generation

### Agentic Workflow Architecture

The agentic system uses 6 specialized AI agents coordinated by a supervisor:

```mermaid
graph TB
    subgraph "Agentic Workflow System"
        Orch[Orchestrator Agent<br/>Supervisor Pattern<br/>• Coordinates all agents<br/>• Intelligent routing<br/>• Error recovery]

        Vertical[Industry Vertical Resolver<br/>• Built-in verticals<br/>• Platform verticals<br/>• Project custom verticals<br/>• Provides the domain prompt]
        
        Schema[Schema Analyst<br/>Graph DB Expert<br/>• Extracts structure<br/>• Analyzes patterns]
        
        Req[Requirements Analyst<br/>Business Expert<br/>• Parses documents<br/>• Extracts needs]
        
        UseCase[Use Case Expert<br/>Analytics Consultant<br/>• Maps to algorithms<br/>• Prioritizes value]
        
        Template[Template Engineer<br/>Configuration Expert<br/>• Optimizes parameters<br/>• Validates templates]
        
        Exec[Execution Specialist<br/>Operations Expert<br/>• Runs analyses<br/>• Monitors progress]
        
        Report[Reporting Specialist<br/>BI Expert<br/>• Generates insights<br/>• Creates reports]
    end

    Catalog[(Analytics Catalog<br/>Epochs + lineage + time-series)]
    
    Orch --> Vertical
    Orch --> Schema
    Orch --> Req
    Schema --> UseCase
    Req --> UseCase
    UseCase --> Template
    Template --> Exec
    Exec --> Report

    Vertical -.->|domain prompt| Orch
    
    Schema -.->|result| Orch
    Req -.->|result| Orch
    UseCase -.->|result| Orch
    Template -.->|result| Orch
    Exec -.->|result| Orch
    Report -.->|result| Orch

    Orch -.->|create/reuse epoch| Catalog
    Req -.->|track_requirements| Catalog
    UseCase -.->|track_use_case| Catalog
    Template -.->|track_template| Catalog
    Exec -.->|track_execution| Catalog
    
    style Orch fill:#e1f5ff,stroke:#01579b,stroke-width:3px
    style Vertical fill:#bbdefb,stroke:#1565c0,stroke-width:2px
    style Schema fill:#fff9c4,stroke:#f57f17,stroke-width:2px
    style Req fill:#fff9c4,stroke:#f57f17,stroke-width:2px
    style UseCase fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px
    style Template fill:#e0f2f1,stroke:#00796b,stroke-width:2px
    style Exec fill:#ffe0b2,stroke:#e65100,stroke-width:2px
    style Report fill:#c5e1a5,stroke:#558b2f,stroke-width:2px
    style Catalog fill:#ede7f6,stroke:#4527a0,stroke-width:2px
```

### Parallel Execution Architecture (v3.1.0)

**40-60% performance improvement** through intelligent parallelization:

```mermaid
graph TB
    subgraph Stage0[" Industry Vertical (built-in / platform / project)"]
        Vertical[Resolve industry prompt]
    end

    subgraph Stage1[" Initial Analysis: Parallel (2x speedup)"]
        Schema[Schema Analysis]
        Req[Requirements Extraction]
    end
    
    subgraph Stage2["Use Case Generation: Sequential"]
        UseCase[Use Case Generation]
    end
    
    subgraph Stage3["Template Generation: Sequential"]
        Template[Template Generation]
    end
    
    subgraph Stage4[" Template Execution: Parallel (Nx speedup)"]
        E1[Execute Template 1]
        E2[Execute Template 2]
        E3[Execute Template N...]
    end
    
    subgraph Stage5[" Report Generation: Parallel (Nx speedup)"]
        R1[Generate Report 1]
        R2[Generate Report 2]
        R3[Generate Report N...]
    end

    Catalog[(Analytics Catalog<br/>epoch + lineage)]
    
    Vertical --> Schema
    Vertical --> Req
    Schema --> UseCase
    Req --> UseCase
    UseCase --> Template
    Template --> E1
    Template --> E2
    Template --> E3
    E1 --> R1
    E2 --> R2
    E3 --> R3

    UseCase -.->|track_use_case| Catalog
    Template -.->|track_template| Catalog
    E1 -.->|track_execution| Catalog
    E2 -.->|track_execution| Catalog
    E3 -.->|track_execution| Catalog
    
    style Stage0 fill:#bbdefb,stroke:#1565c0,stroke-width:3px
    style Stage1 fill:#c8e6c9,stroke:#2e7d32,stroke-width:3px
    style Stage4 fill:#c8e6c9,stroke:#2e7d32,stroke-width:3px
    style Stage5 fill:#c8e6c9,stroke:#2e7d32,stroke-width:3px
    style Stage2 fill:#e3f2fd,stroke:#1976d2,stroke-width:2px
    style Stage3 fill:#e3f2fd,stroke:#1976d2,stroke-width:2px
    style Catalog fill:#ede7f6,stroke:#4527a0,stroke-width:2px
```

**Performance Gains:**
-  **Initial Analysis**: Schema + Requirements run in parallel → 2x faster
-  **Template Execution**: Templates execute concurrently, up to `GAE_MAX_CONCURRENT_ANALYSES` at a time (default 2)
-  **Report Generation**: All reports generate simultaneously → Nx faster
-  **Overall**: 40-60% total time reduction

**Usage:**
```python
import asyncio
from graph_analytics_ai.ai.agents import AgenticWorkflowRunner

async def main():
    runner = AgenticWorkflowRunner(
        graph_name="your_graph",
        enable_tracing=True  # See performance metrics
    )
    
    # Parallel execution (default)
    state = await runner.run_async(enable_parallelism=True)
    
    # View performance improvements
    runner.print_trace_summary()

asyncio.run(main())
```

**Agent Responsibilities:**

| Agent | Role | Tools |
|-------|------|-------|
| **Orchestrator** | Supervisor, routing, error recovery | All agent coordination |
| **Schema Analysis** | Extract graph structure | Database queries, LLM analysis |
| **Requirements** | Parse business needs | Document parsing, LLM extraction |
| **Use Case** | Map needs to algorithms | LLM reasoning, algorithm selection |
| **Template** | Generate GAE configurations | Collection selection, parameter optimization |
| **Execution** | Run analyses on GAE | GAE API, result validation |
| **Reporting** | Generate insights | LLM interpretation, chart generation |

### Technology Stack

**AI & Agent Layer**

| Layer | Technology | Role |
|-------|-----------|------|
| **Agent Orchestration** | Custom supervisor (`OrchestratorAgent`, `graph_analytics_ai/ai/agents/orchestrator.py`) | Stateful multi-agent supervisor — coordinates 6 specialized agents with conditional routing, self-healing, and parallel execution |
| **LLM Providers** | OpenRouter (OpenAI / Anthropic / Gemini models) | Inference at every pipeline step (schema analysis, use-case generation, report synthesis) |
| **Tool Protocol** | [MCP (Model Context Protocol)](https://modelcontextprotocol.io) | Exposes the platform as callable tools to any MCP-compatible AI host (Claude Desktop, Cursor, etc.) |

**Infrastructure Layer**

| Layer | Technology | Role |
|-------|-----------|------|
| **Graph Database** | ArangoDB | Stores the business graph and analytics catalog |
| **Graph Analytics Engine** | ArangoDB GAE | Executes algorithms (PageRank, WCC, SCC, Label Propagation, Betweenness) on the cluster |
| **Async Runtime** | Python asyncio + aiohttp | Powers parallel agent execution (40-60% speedup) |
| **Database Driver** | python-arango | ArangoDB Python client |
| **CLI** | Click | Command-line interfaces (`gaai`, `gaai-mcp`, `gaai-product-api`) |

---

##  CLI Interface

The platform includes a comprehensive CLI supporting both workflow modes:

```bash
# Check version
gaai version

# Run traditional workflow: PRD and use cases only (checkpoints are written to --output-dir;
# add --resume to continue from the last one)
gaai run-workflow \
  --database-endpoint https://your-cluster:8529 \
  --database-name graph_db \
  --database-password your_password \
  --requirements requirements.pdf \
  --output-dir results/

# Run agentic workflow (autonomous; parallel by default)
gaai run-agentic \
  --database-endpoint https://your-cluster:8529 \
  --database-name graph_db \
  --database-password your_password \
  --graph-name my_graph \
  --requirements requirements.pdf

# Use individual modules
gaai analyze-schema \
  --database-endpoint https://your-cluster:8529 \
  --database-name graph_db \
  --output schema.md

gaai parse-requirements requirements.pdf \
  --output requirements.md

# Check workflow status
gaai status --output-dir results/
```

### 🛠️ CLI Utilities (NEW in v3.0+)

The library now includes reusable command-line utilities for common tasks:

**Token Management (AMP):** `GAEManager` gets its token from
`ARANGO_GRAPH_TOKEN`, then a cache in `~/.cache/oasis`, then `oasisctl`, so with
`ARANGO_GRAPH_API_KEY_ID`/`_SECRET` set there is nothing to run. The helper is for
when `oasisctl` fails, and it writes to the same cache
([guide](docs/OASIS_TOKEN_HELPER_GUIDE.md)):
```bash
# Get or refresh the token, and cache it (offers to take one by hand if oasisctl fails)
python -m graph_analytics_ai.auth.oasis_token_helper

# Check where the token comes from and when it expires
python -m graph_analytics_ai.auth.oasis_token_helper --status

# Force refresh
python -m graph_analytics_ai.auth.oasis_token_helper --refresh
```

**Connection Testing:**
```bash
# Test and verify database connection
python -m graph_analytics_ai.cli.test_connection
```

**GAE Management:**
```bash
# List and cleanup GAE engines
python -m graph_analytics_ai.cli.gae_cleanup
```

**Python API:**
```python
from graph_analytics_ai.auth import get_or_refresh_token
from graph_analytics_ai.cli.test_connection import test_connection

# Get authentication token
token = get_or_refresh_token()

# Test connection
if test_connection():
    print("Ready to run workflow!")
```

📖 **Full Documentation:** [CLI Utilities Guide](docs/CLI_UTILITIES_GUIDE.md)

---

##  Product UI / Workspace

The platform ships with a Next.js workspace UI backed by a FastAPI
adapter (`graph_analytics_ai.product.fastapi_app`). Where the library
sections above are for driving the pipeline from Python, the workspace
is the point-and-click surface over the same engine.

**What the workspace gives you**

- **Asset explorer** — connection profiles, graph profiles, requirements,
  source documents, runs, and reports for a customer project, each with
  its own canvas.
- **Operational DAG** — the agentic run rendered as its canonical steps
  with live status, retry, and cooperative cancel.
- **Dynamic reports** — report sections plus interactive Plotly charts
  rendered from stored records, exportable to HTML or Markdown.
- **Requirements lifecycle** — upload a BRD, promote its extracted
  requirements into a draft version, approve it to supersede the prior
  active set (FR-15).
- **Artifact links** — a step's detail panel links to what that step
  produced; clicking a report opens its canvas (FR-37).
- **Light and dark themes** — light by default, with a toggle at the
  top right whose choice is remembered per device.

The API mirrors those assets and exposes three endpoints that wire the
agentic pipeline end to end:

| Endpoint                              | Purpose                                                                     |
| ------------------------------------- | --------------------------------------------------------------------------- |
| `POST /api/runs/{run_id}/start`       | Flips the run to RUNNING and dispatches it to the in-process supervisor.    |
| `POST /api/runs/{run_id}/cancel`      | Cooperative cancel — stops the run after the current orchestrator step.     |
| `GET  /api/runs/{run_id}/status`      | Lightweight snapshot (`executor_kind`, supervisor outcome, cancel intent).  |

### Enabling the agentic supervisor

The supervisor is **off by default** so the API can be used purely as
a UI surface in environments without LLM credentials. Enable it for
your dev session by either:

```bash
# Option 1: env var (recommended for shells/CI)
export AGA_ENABLE_AGENTIC_SUPERVISOR=1

# Option 2: programmatic toggle when constructing the app
from graph_analytics_ai.product.fastapi_app import create_product_fastapi_app
app = create_product_fastapi_app(enable_agentic_supervisor=True)
```

When enabled, `POST /api/runs/{id}/start` for an `agentic` (or
`parallel_agentic`) run will:

1. Replace any user-supplied step labels with the canonical six-step
   layout (Schema Analysis → Requirements Extraction → Use Case
   Generation → Template Generation → Execution → Reporting).
2. Submit the run to a `ThreadPoolExecutor` that constructs an
   `AgenticWorkflowRunner` per request.
3. Stream `STEP_START` / `STEP_END` / `AGENT_ERROR` trace events into
   per-step status updates the UI sees on its next `/status` poll.
4. Emit `start_workflow_run` and `execute_workflow` audit events.

On startup, the supervisor sweeps any orphan `RUNNING` rows left over
from a previous process (Phase 1's executor is in-process, so an API
restart is by definition a death sentence for in-flight runs). On
shutdown it signals cancel and drains the worker pool best-effort.

> **Production note** — Phase 1 is single-process and loses in-flight
> runs on restart. Customer-facing deployments should wait for
> FR-31b's durable executor migration. See
> [`docs/PRD_AGENTIC_GRAPH_ANALYTICS_UI.md`](docs/PRD_AGENTIC_GRAPH_ANALYTICS_UI.md)
> §FR-31a/Decision 2 for the migration plan.

### Running the API + UI locally

The workspace keeps its **own metadata database**, separate from the
graph you are analysing. `ARANGO_DATABASE` in `.env` points at the
analytics graph (e.g. `addtech-knowledge-graph`); the product API must
be started against the workspace database instead, or it will come up
empty:

```bash
# Backend (terminal 1) — bypass any sandbox proxy that might block ArangoDB
env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy \
    ARANGO_DATABASE=aga_workspace \
    AGA_ENABLE_AGENTIC_SUPERVISOR=1 \
    gaai-product-api serve

# Frontend (terminal 2)
cd frontend && npm run dev
```

The UI defaults to the API at `http://127.0.0.1:8000`; override with
`NEXT_PUBLIC_PRODUCT_API_BASE_URL`. When it finds a live run in
`agentic` mode it polls `/status` every ~3 seconds and shows executor
+ supervisor metadata in a panel above the DAG.

> **If the UI shows "Failed to fetch. Showing demo data."** the API is
> reachable but rejecting the browser's origin. CORS is allow-listed to
> `localhost`/`127.0.0.1` on ports **3000** and **3010** only, so a
> frontend that landed on any other port (Next picks the next free one
> when 3000 is taken) is blocked. Either free port 3000 or tell the API
> about the port you got:
>
> ```bash
> AGA_PRODUCT_CORS_ORIGINS="http://localhost:3002,http://127.0.0.1:3002" gaai-product-api serve
> ```
>
> The banner at the top of the workspace reads `LIVE` when it is really
> talking to the API, and `DEMO`/`ERROR` when it has fallen back — check
> it before concluding the data is wrong.

---

## 🔌 MCP Server (NEW)

Expose the platform as an **[MCP (Model Context Protocol)](https://modelcontextprotocol.io)** server so any MCP-compatible AI host — Claude Desktop, Cursor, etc. — can call graph analytics directly as tools.

### Installation

```bash
pip install ".[mcp]"
```

### Quick Start

```bash
# Start the MCP server
gaai-mcp

# Or via module
python -m graph_analytics_ai.mcp
```

### Claude Desktop / Cursor Configuration

Copy this into your `mcp_servers.json` (see [`mcp_config.example.json`](mcp_config.example.json) for a full template):

```json
{
  "graph-analytics-ai": {
    "command": "python",
    "args": ["-m", "graph_analytics_ai.mcp"],
    "env": {
      "ARANGO_ENDPOINT": "https://your-cluster:8529",
      "ARANGO_DATABASE": "your_db",
      "ARANGO_USER": "root",
      "ARANGO_PASSWORD": "...",
      "LLM_PROVIDER": "openrouter",
      "OPENROUTER_API_KEY": "..."
    }
  }
}
```

### Available Tools

| Group | Tool | Description |
|-------|------|-------------|
| **Graph** | `get_connection_info` | Returns ArangoDB endpoint + database (no password) |
| | `list_graphs` | Lists named graphs in the configured database |
| | `describe_graph` | Vertex and edge collections of a graph, and which connect to which |
| | `analyze_schema` | Full schema extraction + LLM analysis |
| **Workflow** | `start_workflow` | Launch an agentic workflow; returns `job_id` immediately. **Starts billable engines**, and deletes them when done; leaves other engines alone |
| | `get_workflow_status` | Poll status of a running workflow by `job_id` |
| | `list_workflow_jobs` | List all jobs in the current server session |
| **Catalog** | `list_epochs` | Recent analysis epochs |
| | `get_epoch` | Full detail for one epoch |
| | `query_executions` | Paginated execution search with filters |
| | `get_lineage` | Complete lineage chain for an execution |
| | `get_catalog_stats` | Summary statistics |
| **GAE** | `list_gae_engines` | Active GAE engine instances |
| | `run_analysis` | Run a single algorithm directly (no AI planning needed). **Starts a billable engine**, and deletes it when done; refuses if another engine is running |
| | `cleanup_engines` | Delete the engines you name in `engine_ids` (dry-run by default) |

### Interactive Testing (MCP Inspector)

```bash
# Inspector launches a browser UI at http://localhost:5173
mcp dev graph_analytics_ai/mcp/server.py
```

---

##  Examples

### Example 1: Planning Workflow (Traditional)

```python
from graph_analytics_ai.ai.workflow import WorkflowOrchestrator

# Initialize orchestrator
orchestrator = WorkflowOrchestrator(output_dir="./workflow_output")

# Plan: writes the PRD and use cases, and runs no analysis
result = orchestrator.run_complete_workflow(
    business_requirements=["business_requirements.pdf"],
    database_endpoint="https://your-cluster:8529",
    database_name="ecommerce_db",
    database_password="your_password",
)

# Check status and access results
from graph_analytics_ai.ai.workflow import WorkflowStatus

if result.status == WorkflowStatus.COMPLETED:
    print(f"Workflow completed successfully!")
    print(f"  PRD: {result.prd_path}")
    print(f"  Use cases: {result.use_cases_path}")
    print(f"  Schema analysis: {result.schema_path}")
    print(f"  Requirements: {result.requirements_path}")
else:
    print(f"Workflow failed: {result.error_message}")
```

### Example 2: E-commerce Analytics (Agentic)

```python
from graph_analytics_ai.ai.agents import AgenticWorkflowRunner

# One-line autonomous execution
runner = AgenticWorkflowRunner(graph_name="ecommerce_graph")
state = runner.run()

# Results: Customer influence analysis, product recommendations, etc.
for report in state.reports:
    print(f"\n{report.title}")
    for insight in report.insights:
        print(f"  - {insight.title} (confidence: {insight.confidence*100:.0f}%)")
```

### Example 3: Custom Module Integration

Build your own pipeline using individual modules:

```python
from graph_analytics_ai.db_connection import get_db_connection
from graph_analytics_ai.ai.schema import SchemaExtractor, SchemaAnalyzer
from graph_analytics_ai.ai.generation import UseCaseGenerator
from graph_analytics_ai.ai.templates import TemplateGenerator
from graph_analytics_ai.ai.execution import AnalysisExecutor
from graph_analytics_ai.ai.reporting import ReportGenerator

# Step 1: Extract schema
db = get_db_connection()
extractor = SchemaExtractor(db)
schema = extractor.extract()

# Step 2: Analyze schema
analyzer = SchemaAnalyzer()
analysis = analyzer.analyze(schema)

# Step 3: Create custom requirements
from graph_analytics_ai.ai.documents.models import (
    ExtractedRequirements, Objective, Priority
)

requirements = ExtractedRequirements(
    documents=[],
    domain="Social Network",
    summary="Find key influencers",
    objectives=[
        Objective(
            id="OBJ-001",
            title="Identify Top Influencers",
            description="Rank users by influence in the social graph",
            priority=Priority.CRITICAL
        )
    ]
)

# Step 4: Generate use cases
uc_generator = UseCaseGenerator()
use_cases = uc_generator.generate(requirements, analysis)

# Step 5: Generate templates
template_gen = TemplateGenerator(graph_name="social_network")
templates = template_gen.generate_templates(use_cases, schema, analysis)

# Step 6: Execute and report
executor = AnalysisExecutor()
report_gen = ReportGenerator()

for template in templates:
    result = executor.execute_template(template, wait=True)
    if result.success:
        report = report_gen.generate_report(result)
        print(f"\n{report.title}")
        print(report.summary)
```

### Example 4: Report Generation

```python
from graph_analytics_ai.ai.reporting import ReportGenerator, ReportFormat

generator = ReportGenerator()
report = generator.generate_report(execution_result)

# Export in different formats
markdown = generator.format_report(report, ReportFormat.MARKDOWN)
json_output = generator.format_report(report, ReportFormat.JSON)
html = generator.format_report(report, ReportFormat.HTML)

# Save
with open('report.md', 'w') as f:
    f.write(markdown)
```

### Example 5: Interactive HTML Reports with Charts  NEW

```python
from graph_analytics_ai.ai.reporting import (
    ReportGenerator, 
    HTMLReportFormatter,
    is_plotly_available
)

# Check if charts are available
if is_plotly_available():
    # Generate report with interactive charts
    generator = ReportGenerator(enable_charts=True)
    report = generator.generate_report(execution_result, context={
        "use_case": {"title": "Network Analysis"},
        "requirements": {"domain": "social network"}
    })
    
    # Format as HTML with embedded Plotly charts
    html_formatter = HTMLReportFormatter()
    charts = report.metadata.get('charts', {})
    html_content = html_formatter.format_report(report, charts=charts)
    
    # Save interactive HTML report
    with open('report.html', 'w') as f:
        f.write(html_content)
    
    print(f" Generated report with {len(charts)} interactive charts!")
    # Charts include:
    # - Top influencers/components bar charts
    # - Distribution histograms (log-scale)
    # - Connectivity pie charts
    # - Fully interactive (hover, zoom, pan)
else:
    print("Install plotly for interactive charts: pip install plotly")
```

**Chart Types by Algorithm:**
- **PageRank**: Top influencers, rank distribution, cumulative influence
- **WCC**: Component sizes, distribution, connectivity overview
- **Betweenness**: Bridge nodes, centrality distribution
- **Label Propagation**: Community sizes, distribution

See [Interactive Report Generation Guide](docs/INTERACTIVE_REPORT_GENERATION.md) for details.

---

##  Advanced Configuration

### Custom LLM Configuration

```python
from graph_analytics_ai.ai.llm import create_llm_provider

# Custom provider
provider = create_llm_provider(
    provider="openrouter",
    model="openai/gpt-4o",
    temperature=0.7,
    max_tokens=2000
)

# Use in agents
from graph_analytics_ai.ai.agents import AgenticWorkflowRunner
runner = AgenticWorkflowRunner(llm_provider=provider)
```

### Custom Agent Configuration

```python
from graph_analytics_ai.ai.agents import OrchestratorAgent
from graph_analytics_ai.ai.agents.specialized import SchemaAnalysisAgent

# Create custom agents
schema_agent = SchemaAnalysisAgent(
    llm_provider=provider,
    db_connection=db
)

# Build custom orchestrator
orchestrator = OrchestratorAgent(
    llm_provider=provider,
    agents={"SchemaAnalyst": schema_agent, ...}
)
```

### Workflow Customization

```python
from graph_analytics_ai.ai.workflow import WorkflowOrchestrator

orchestrator = WorkflowOrchestrator(
    output_dir="./workflow_output",
    llm_provider=provider,
    enable_checkpoints=True,
    max_retries=3
)

result = orchestrator.run_complete_workflow(
    business_requirements=["requirements.pdf"],
    database_endpoint="https://your-cluster:8529",
    database_name="my_database",
    database_password="your_password",
)
```

### Algorithm-Specific Collection Selection

Different algorithms require different graph subsets. The platform automatically selects appropriate collections:

```python
from graph_analytics_ai.ai.templates import TemplateGenerator

# Specify which collections are satellite/core
generator = TemplateGenerator(
    graph_name="my_graph",
    satellite_collections=["metadata", "configs", "lookup_tables"],
    core_collections=["users", "products", "orders"]
)

# WCC will exclude satellites (find core components)
# PageRank will include everything (full graph importance)
# Betweenness will include everything (accurate centrality)
templates = generator.generate_templates(use_cases, schema)

# Check what was selected
for template in templates:
    print(f"{template.name}: {template.config.vertex_collections}")
    print(f"Reasoning: {template.metadata['collection_selection_reasoning']}")
```

**See the [Collection Selection Guide](docs/COLLECTION_SELECTION_GUIDE.md) for details.**

---

##  Example Output

### Intelligence Report

```markdown
# Analysis Report: Customer Influence Analysis

*Generated: 2025-12-12 18:00:00*

## Executive Summary

Analysis of 500 customers using PageRank algorithm. 
Identified 50 high-influence customers (top 10%).
Generated 3 key insights and 2 high-priority recommendations.

## Key Insights

### 1. Top Influencers Identified (Confidence: 95%)

Discovered 50 customers with exceptional influence scores.
Average score: 0.0234. Top influencer: customer_42 (0.0456).

**Business Impact:** Focus engagement campaigns on these 50 
customers for maximum ROI. Estimated 25% increase in conversion.

### 2. Power-Law Distribution Detected (Confidence: 88%)

Influence follows power-law: top 20% accounts for 80% of 
total influence.

**Business Impact:** Implement tiered engagement strategy.
Optimize resources by focusing on high-value segments.

## Recommendations

### High Priority

**1. Launch VIP Program**
Create exclusive program for top 50 influencers.
- Priority: High
- Effort: Medium  
- Expected Impact: 25% engagement increase

**2. Monitor Influence Changes**
Track influence scores monthly to detect shifts.
- Priority: High
- Effort: Low
- Expected Impact: Early trend detection, proactive engagement
```

---

## 🧪 Testing

```bash
# Run all tests
pytest

# Run specific test suite
pytest tests/unit/ai/agents/

# Run with coverage
pytest --cov=graph_analytics_ai tests/

# Run integration tests (requires cluster)
pytest tests/integration/
```

---

##  Performance

### Parallel Execution Performance (v3.1.0)

** 40-60% faster** with parallel agentic workflow:

```mermaid
gantt
    title Workflow Execution Time Comparison
    dateFormat X
    axisFormat %s
    
    section Sequential v3.0
    Schema Analysis       :done, 0, 20s
    Requirements          :done, 20s, 40s
    Use Case Generation   :done, 40s, 65s
    Template Generation   :done, 65s, 85s
    Execute Template 1    :done, 85s, 100s
    Execute Template 2    :done, 100s, 115s
    Execute Template 3    :done, 115s, 130s
    Execute Template 4    :done, 130s, 145s
    Execute Template 5    :done, 145s, 160s
    Report 1              :done, 160s, 167s
    Report 2              :done, 167s, 174s
    Report 3              :done, 174s, 181s
    Report 4              :done, 181s, 188s
    Report 5              :done, 188s, 195s
    
    section Parallel v3.1
    Schema Analysis       :done, p1, 0, 22s
    Requirements          :done, p2, 0, 22s
    Use Case Generation   :done, 22s, 47s
    Template Generation   :done, 47s, 67s
    Execute (all 5)       :crit, 67s, 87s
    Reports (all 5)       :crit, 87s, 97s
```

**Performance Comparison** (5 templates, 5 reports):

| Metric | Sequential v3.0 | Parallel v3.1 | Improvement |
|--------|----------------|---------------|-------------|
| **Phase 1** (Schema + Reqs) | 40s | 22s | **45% faster** |
| **Phase 4** (5 Executions) | 75s | 20s | **73% faster** |
| **Phase 5** (5 Reports) | 35s | 10s | **71% faster** |
| **Total Time** | 195s | 97s | ** 50% faster** |
| **LLM Calls** | 15 | 15 | Same |
| **Cost** | $0.045 | $0.045 | Same |

**Key Benefits:**
-  **Faster results**: Get insights in half the time
-  **Same cost**: No additional LLM or compute costs
-  **Same quality**: Identical outputs, just faster
-  **Scalable**: Benefit increases with more templates

### Scalability

-  Handles graphs up to 10M+ nodes
-  **Parallel agent execution (v3.1.0)**
-  Batch analysis support
-  Checkpointing for long-running workflows

**Enable Parallel Execution:**
```python
import asyncio
from graph_analytics_ai.ai.agents import AgenticWorkflowRunner

async def main():
    runner = AgenticWorkflowRunner(enable_tracing=True)
    state = await runner.run_async(enable_parallelism=True)
    
    # View performance metrics
    runner.print_trace_summary()

asyncio.run(main())
```

---

##  Development

### Project Structure

```
agentic-graph-analytics/
├── graph_analytics_ai/          # Main package
│   ├── ai/                       # AI components
│   │   ├── agents/              # Agentic workflow (Phase 10)
│   │   │   ├── base.py          # Agent framework
│   │   │   ├── orchestrator.py  # Supervisor agent
│   │   │   ├── specialized.py   # Domain agents
│   │   │   └── runner.py        # Workflow runner
│   │   ├── llm/                 # LLM abstraction (Phase 1)
│   │   ├── schema/              # Schema analysis (Phase 2)
│   │   ├── documents/           # Document processing (Phase 3)
│   │   ├── generation/          # PRD (prd.py) + use case generation (Phases 4-5)
│   │   ├── workflow/            # Workflow orchestration (Phase 6)
│   │   ├── templates/           # Template generation (Phase 7)
│   │   ├── execution/           # Analysis execution (Phase 8)
│   │   ├── reporting/           # Report generation (Phase 9)
│   │   └── cli.py               # `gaai` CLI
│   ├── catalog/                 # Analysis Catalog
│   ├── mcp/                     # MCP server (`gaai-mcp`)
│   ├── product/                 # Workspace API (`gaai-product-api`)
│   ├── cli/                     # CLI utilities (test_connection, gae_cleanup)
│   └── db_connection.py         # Database utilities
├── frontend/                    # Next.js workspace UI
├── tests/                       # Test suite
├── examples/                    # Example scripts
├── docs/                        # Documentation
└── scripts/                     # Utility scripts
```

### Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

### Coding Standards

- **PEP 8** compliance
- **Type hints** for all functions
- **Docstrings** for all public APIs
- **Tests** for all new features
- **90%+ test coverage**

---

##  Documentation

**Reference**

- **[Documentation index](docs/README.md)** - Everything below, organised
- **[Product PRD](docs/PRD_AGENTIC_GRAPH_ANALYTICS_UI.md)** - Source of truth for what the workspace must do
- **[API Reference](docs/api-reference/)** - Result management, collection selection, orchestration
- **[Workflow Guide](docs/api-reference/WORKFLOW_ORCHESTRATION.md)** - Workflow details
- **[Agentic Workflow](docs/user-guide/AGENTIC_WORKFLOW.md)** - Agent system and autonomous execution
- **[Parallel Execution Guide](docs/PARALLEL_EXECUTION_GUIDE.md)** - Async/parallel workflow (40-60% faster!)
- **[Custom Verticals Quick Start](docs/guides/CUSTOM_VERTICALS_QUICKSTART.md)** - Per-project industry verticals
- **[Examples](examples/)** - Code examples

**Explaining it to other people**

- **[One-pager](docs/one-pager-agentic-graph-analytics.md)** - What it is, who it is for, what it costs to try
- **[Medium article draft](docs/medium-draft-agentic-graph-analytics.md)** - Long-form narrative for a non-graph audience
- **[Intro deck](docs/deck-agentic-graph-analytics.html)** - Slides ([editable PowerPoint](docs/agentic-graph-analytics.pptx))

---

##  Platform Features by Phase

| Phase | Feature | Status |
|-------|---------|--------|
| 1 | LLM Foundation |  Complete |
| 2 | Schema Analysis |  Complete |
| 3 | Document Processing |  Complete |
| 4 | PRD Generation |  Complete |
| 5 | Use Case Generation |  Complete |
| 6 | Workflow Orchestration |  Complete |
| 7 | Template Generation |  Complete |
| 8 | Analysis Execution |  Complete |
| 9 | Report Generation |  Complete |
| 10 | Agentic Workflow |  Complete |

**Progress: 100% (10/10 phases)** 

---

##  Use Cases

### 1. E-commerce
- Customer influence analysis
- Product recommendation optimization
- Purchase pattern detection
- Churn prediction

### 2. Social Networks
- Influencer identification
- Community detection
- Content propagation analysis
- Network growth modeling

### 3. Fraud Detection
- Transaction network analysis
- Anomaly detection
- Risk scoring
- Pattern recognition

### 4. Knowledge Graphs
- Entity relationship analysis
- Path discovery
- Semantic similarity
- Knowledge extraction

---

##  License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

##  Acknowledgments

- **ArangoDB** - Graph database and GAE platform
- **OpenAI** - GPT models
- **Anthropic** - Claude models
- **Google** - Gemini models

---

##  Support

- **Issues**: [GitHub Issues](https://github.com/arango-solutions-org/agentic-graph-analytics/issues)
- **Discussions**: [GitHub Discussions](https://github.com/arango-solutions-org/agentic-graph-analytics/discussions)
- **Email**: support@graph-analytics-ai.com

---

##  Roadmap

### Completed 
- [x] LLM abstraction layer
- [x] Schema analysis
- [x] Document processing
- [x] PRD generation
- [x] Use case generation
- [x] Workflow orchestration
- [x] Template generation
- [x] Analysis execution
- [x] Report generation
- [x] Agentic workflow
- [x] Parallel agent execution

### Future Enhancements 
- [ ] Agent learning from history
- [ ] Human-in-the-loop workflows
- [ ] Advanced visualization
- [ ] Real-time monitoring dashboard
- [ ] Multi-tenant support
- [ ] Cloud deployment templates

---

##  Statistics

- **~50,000** lines of Python in `graph_analytics_ai/`
- **3** workflow modes (agentic, parallel agentic, and the planning-only traditional orchestrator)
- **6** specialized AI agents (for agentic mode)
- **7** core modules (schema, documents, PRD, use cases, templates, execution, reporting)
- **10** complete implementation phases
- **90%+** test coverage
- **1** LLM provider implemented (OpenRouter, which serves OpenAI, Anthropic, Gemini and other models)
- **Multiple** output formats (Markdown, JSON, HTML, Text)

---

##  Star History

If you find this project useful, please consider giving it a star! 

---

**Built with  by the Graph Analytics AI team**

**Version 3.1.0** | **100% Complete** | **Production Ready** 

---

