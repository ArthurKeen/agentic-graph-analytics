# Changelog

All notable changes to the AI-Assisted Graph Analytics Platform will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

Changes merged since the version was set to 3.1.0 (#33, 2026-11-19). The 3.1.0 release
itself, and the work between 3.0.0 and it, are not yet recorded in this file; see
`git log`.

### Added
- The workspace opens on a start page. A new workspace gets its next setup step. One with a
  graph gets a box to type a question in, what is running, the latest findings and recent
  runs. `?runId=` still opens a run directly
- Hint bubbles on hover or keyboard focus say what a control does or what a term means
- A run's reports are saved with the run and listed under it. Runs started in the
  workspace used to discard their reports when they finished. Runs that finished before
  this change have no reports to recover
- Scheduled health probe for the deployed service, `scripts/healthz-probe.sh` (#37)
- Schema discovery calls the configured LLM when the database leaves its types unclear, or
  when asked to with `force_llm`. The graph profile shows what was unclear and whether the
  LLM resolved it. Only names, indexes, counts and type names are sent, never document
  values. The deployed bundle now includes `arangodb-schema-analyzer`, which this needs
- On the Arango platform, a run on a connection that uses the platform login now runs its
  graph analyses as the person who started it, in that connection's database. They used the
  deployment's own login and database. Verified on a platform for `root` only
- The Requirements Copilot shows how many of each entity and relationship type a graph has,
  suggests analyses for specific types ("PageRank on Person via KNOWS"), describes the other
  graphs in the workspace, and marks where every statement in the draft came from. It asks
  about anything the schema analysis could not settle
- On a graph that keeps many types in one collection, a run can analyze just the types a
  use case names ("PageRank on Person via KNOWS"), and the autonomous planner is shown those
  types. Vertices are narrowed only where the schema analysis knows what a relationship
  connects. Needs an engine that supports `loaddataaql`; others load whole collections.
  Not yet run against a live engine
- Every row in the workspace's asset panel has a "More actions" button, so deleting a
  connection, graph profile or run, and retrying a run, no longer need a right-click

- `AgenticWorkflowRunner(industry=...)` and `gaai run-agentic --industry` choose the
  industry vertical for a run: built-in, platform, or the project's own
  `.graph-analytics/industry_vertical.json`

### Changed
- The app's address on the Arango platform ends in `graph-analytics` instead of `aga`.
  Browsers kept showing a stored page from before 3.1.0-8 at the old address. Open the app
  from the platform's app list; bookmarks of the old address stop working
- A run analyzes what you asked for first: your objectives, then the high-priority
  requirements they do not cover. The system's own suggestions used to be queued ahead of
  requirements, so a run limited to three analyses could skip them. Suggestions are now used
  only when you gave no requirements, or none that can be analyzed, so a run with one
  objective makes one analysis instead of three. Constraints are no longer turned into
  analyses
- The run page opens with what the run found: findings, reports and analyses, with its
  steps beside them and step details opening in place. It replaces the diagram-first page
- The workspace sidebar has one "New analysis" menu in place of four cards, and shows each
  run's status and start time
- Pages are served with `Cache-Control: no-cache`, so a browser picks up a new deployment
  without a hard reload. Hashed assets are cached for a year
- The ad-tech demo scripts read their requirements document from `ADTECH_REQUIREMENTS_DOC`,
  or `docs/AdTech_business_requirements.md` when it is unset. They used a path that existed
  on one machine only. `seed_adtech_workspace.py` now stops when the document is missing;
  it used to delete the workspace database first and fail afterwards
- Docs, examples and comments use neutral project names
- Workspace layout: the status line is a bar above the canvas and no longer covers the page
  title, runs are named by the start of their ID, counts show words and grouped digits, each
  asset's actions are always visible, and the page works on a phone
- `run_async(enable_parallelism=False)` runs analyses and reports one at a time. It used
  to order the workflow steps but still run analyses side by side within one
- The MCP tool `cleanup_engines` deletes only the engines named in the new `engine_ids`
  argument. It was meant to pick idle ones, but the platform does not report which
  engines are idle, so it never could
- An unknown industry name is now an error that lists the valid ones. It used to produce
  a generic report without saying so
- `get_or_refresh_token()` no longer prompts on the terminal when `oasisctl` fails
  unless called with `interactive=True`; the CLI passes it when run in a terminal.
  `scripts/oasis_token_helper.py` is now a wrapper around the package module
- `gaai --version` and `gaai version` report the package version (they said 3.0.0 and
  2.0.0). `graph_analytics_ai.ai.__version__` and `graph_analytics_ai.catalog.__version__`
  are now aliases of it, not separate numbers
- Workspace UI shell restyled on the Arango design system: self-hosted Inter and
  Geist Mono, design-system palette and type scale (#54)
- `graph_analytics_ai/product/service.py` split into modules with no change to the
  import surface: `views.py` (#50), `RetentionMixin` (#51), `UseCaseMixin` and
  `GraphSetMixin` (#52), `DiscoveryMixin` (#55), `ConnectionsMixin` (#56)
- BYOC deploy tool pin bumped to `arango-byoc-deploy` 0df20e4, which refuses a stale
  bundle (#39); BYOC deploy config `arango-byoc.toml` restored (#35)
- Contributing guide: a signed Contributor License Agreement is required before a
  pull request can merge (#53)
- A run deletes only the engine it started. On Arango Managed Platform it used to delete
  every running engine first, and on self-managed deployments it took over a running
  engine and then deleted it, even if someone else was using it. It now names those
  engines in the log, leaves them alone and starts its own. **An engine left behind by a
  crashed run is therefore no longer removed by the next one**; see
  `docs/ENVIRONMENT_VARIABLES.md` for how to find and delete it.
  `GAE_AUTO_CLEANUP_EXISTING=true` no longer deletes anything; `false` still refuses to
  start while other engines are up, on Arango Managed Platform

### Fixed
- Reports count components and communities over all results. They counted the rows they were
  given, all from the largest component, so a report on a graph of 3,322 components said
  there was one. Findings, charts, metrics and the LLM's prompt now give the real number of
  groups, the largest ones and the nodes that are alone. SCC reports say how many groups
  are circular. Betweenness shares and averages cover all nodes. When the figures cannot be
  read, a report says nothing about the whole graph, and the findings made for an industry
  without an LLM are left out unless the report has all the results
- The rows given to a report come from each of the 10 largest components or communities
- The LLM is given the comparisons between scores, worked out, and told to do no arithmetic.
  A report called a score 2.2 times as high "45% higher"
- A report's execution time is that of the analysis. It was always 0.00s
- Reports on components and communities end with a table of the largest ones, in place of
  scores they do not have. The table of top results gives the names of nodes, not their keys
- Each run started in the workspace stores its results in collections of its own, such as
  `uc_001_results_b454e34e3eb0`. All runs shared `uc_001_results`, so a new run replaced the
  results of earlier ones, and a report could quote a score another run had left there.
  Deleting a run, or the retention sweep removing it, now deletes its results too. Runs use
  more disk space until then. Collections from earlier runs are left alone. The library and
  the command line keep the shared names, but a report no longer shows another algorithm's
  scores
- Schema analysis leaves out the collections that analyses store their results in. They
  were shown as part of the graph
- The HTML download of a report shows bold text, lists, tables and code as such. It showed
  the Markdown marks, such as `**Algorithm:**`
- PageRank reports describe the whole graph, not the rows they were given. Shares of the
  total came from the 10 rows the LLM sees or the 1,000 highest-ranked nodes. The chart of
  total influence did the same, and always reached 100%. The scores of all nodes are now
  added up. The LLM is told not to work out shares or averages from the rows it sees, for
  any algorithm. The findings used when there is no LLM looked for the scores under the
  wrong name and never appeared
- A report gives the number of results an analysis stored. It gave the number of rows
  fetched, 1,000 at most
- Correct SCC results are no longer rejected. The check looked at 100 nodes and failed the
  analysis when each was in a component of its own, which is the right answer for nodes on
  no cycle. WCC is still rejected when no two nodes share a component, but only after all
  results are searched
- HTML reports and the Markdown files `export_reports` writes say why an algorithm ran when
  the request did not ask for it: a default, or a replacement for one the engine does not
  have. Only the other report formats said so. The Markdown files now also name the
  algorithm. The MCP tool `get_workflow_status` returns all of this for each report, and
  the analyses the run's limit left out. A suggestion from the schema analysis that names
  no algorithm is now reported as a default too
- Analyses that run at once no longer bring down the engine of a large graph. Each loaded
  its own copy of the graph, and a third copy ran the engine out of memory. Analyses of the
  same graph now share one copy, and an engine is given two different graphs at most. They
  also take turns to run their algorithms, because engine 0.2.0 sometimes hung when two
  started close together. Checked on an engine with 3.1M nodes and 17.5M edges
- A result reports how many nodes and edges its graph has. The numbers were always 0,
  because the engine's answer was read by the wrong names
- Analyses that run at the same time no longer affect each other. When two engines gave
  their jobs the same number, one analysis could be reported with the other's success or
  failure, or recorded with the types the other was run on
- Every analysis keeps its own time limit. When two ran at once, the first to finish
  removed the other's limit, so a stuck job was waited on for ever while its engine
  kept billing. `GAEOrchestrator.current_analysis` is removed
- A run keeps every report it wrote. Each engine numbers its own jobs, and a second report
  with the same number was dropped without a warning. This could happen when a run used
  several engines, as betweenness and label propagation do, or when a finished run was
  started again. The report that was kept could be linked to another analysis's results.
  Each report now links to its own. Reports already saved keep the link they have, and lost
  ones cannot be recovered; run the analysis again
- A report lists the analyses that were planned but left out because the run reached its
  limit (three by default). A request naming four algorithms used to run three without
  saying so
- Betweenness and label propagation failed on every run on the platform. Betweenness was
  sent to an address the engine does not have, and label propagation started from `_key`,
  which was never loaded. It now starts from `_id`, since keys can repeat across
  collections. Both now run on an engine of their own, because next to a second copy of a
  large graph they made the engine restart, losing every analysis on it
- Betweenness is exact up to 10,000 nodes. On larger graphs it is estimated from 1,000
  random start nodes, so scores vary a little between runs; `k` changes the number and
  `k=0` uses every node. `run_betweenness` takes `k`, `undirected`, `normalized` and
  `parallelism` instead of `maximum_supersteps`, which the engine never used
- When a report falls back to its built-in findings, the ones for communities and bridges
  read fields the results do not have, and said "1 community" or "0 critical bridges"
- A run uses the algorithm it was asked for. A request for "WCC", "connected components",
  "label propagation" or "betweenness" ran PageRank and reported success, because the
  planner knew none of those names. It also reads plain wording such as "cut off from the
  rest", runs each algorithm when a request names several, and the report's Overview says
  when the algorithm is a default or a stand-in
- A run saves every analysis it tried. One was dropped when two engines gave their jobs the
  same number, so a run with two failures showed one
- A browser that stored the workspace page from a release before 3.1.0-8 kept showing it,
  refresh included. The service now tells it to drop that page, so the new one appears on
  the second visit
- A run created with "Detailed" had no graph, so starting it always failed
- Runs are named after their question, or how they were started, not after their ID
- Opening any run but the newest showed no steps, and a running run's steps never updated
- "Retry" on a finished agentic run did nothing. "Run again" now starts it, and clears the
  earlier steps, times and errors
- Exporting a report with charts to HTML failed
- A run's execution step read as completed when some of its analyses had failed. It now
  names them and says why. When none succeeded, the step and the run are marked failed
- Reports from the deployed service had no charts, because its bundle lacked `plotly`
- On a small graph, connected-component and community analyses left out every collection with
  fewer than 100 documents, so most of the graph was missing from the result. A collection is
  now left out as too small only when it is also under 1% of the graph's vertices, and never
  when the remaining collections would have no edges between them
- A run no longer starts engines that cannot help it. Results rejected as wrong are not
  computed again on up to three more engines, and cancelling takes effect before the next
  analysis or retry instead of after all of them. The analysis under way still finishes
- A run on a connection that uses a password analyzes that connection's database. It read
  the deployment's own one. A connection to another cluster than the deployment's engines
  use is refused before an engine starts
- The deployed service never executed a run: it showed as running forever, because the
  bundle did not turn on the run supervisor. It now does, and it uses the self-managed
  engine API. Packaging also installs `aiohttp`, which parallel runs need with OpenRouter,
  and the deploy check refuses a bundle without the two settings
- The Arango logo was missing from the deployed workspace, whose sidebar menus were also
  see-through and cut off. Packaging now refuses a bundle with an image that would not load
- Verifying a connection reported the self-managed Graph Analytics Engine as reachable even
  when its engines could not be listed
- Use cases built from a schema suggestion, and imported project bundles, no longer carry
  an algorithm the engine does not implement. When another one is substituted, the
  report's Overview says which was planned and which ran
- MCP tools that failed on every call now work: `describe_graph` (for any graph with
  edges), `analyze_schema`, `list_epochs`, `query_executions` with a `status`, and, on
  self-managed deployments, `list_gae_engines` and `cleanup_engines`.
  `get_catalog_stats` always returned nothing, `query_executions` left the start time and
  duration empty and counted only the current page in `total`, and `get_lineage` returned
  Python source text. Failures are now reported as MCP errors
- The MCP server no longer mixes the library's progress output into its replies, which
  could break the connection while a workflow was running
- The MCP tool `run_analysis` failed on every call: it passed arguments that
  `AnalysisConfig` and `GAEOrchestrator` do not accept. It now runs the analysis and
  **starts a billable engine**. Bad input is rejected before the engine starts, the
  engine is always deleted afterwards (the result says so if that fails), and the tool
  refuses to run while another engine is up, so it never deletes one it did not start.
  Its result keys changed: `duration_seconds` and `vertex_count` replace
  the documented `duration_ms` and `node_count`, which were never returned
- `export_results_to_csv()` failed on every call without a custom `query`, and
  `export_results_to_json()` failed when joining with `vertex_fields`: the queries
  they built were invalid AQL (`RETURN *`, `{vertex_id: r.id, *, , ...}`, a doubled
  comma). Both now build valid queries with every name as a bind parameter, and run
  against a real ArangoDB in CI (`tests/test_export_arango.py`). `fields` now reads
  the named result fields (it used to name variables), `vertex_collection` resolves
  results whose `id` is a bare key (it was ignored), and CSV rows that do not share
  fields no longer abort the export
- `get_top_influential_connected()` returned an empty list for results written with
  the orchestrator's default field names: it read `pagerank_influence` and
  `component_id`, and the orchestrator writes `rank` and `component`. It now finds
  either pair, takes `rank_field`/`component_field` for any other name, and raises
  `ValueError` when a collection has neither. Its output keys are unchanged
- The OASIS token helper and `GAEManager` now share one token flow. `GAEManager`
  takes its token from `ARANGO_GRAPH_TOKEN`, then the helper's cache, then
  `oasisctl`, and caches every token it mints, so a token pasted into the helper
  when `oasisctl` fails is the one the library uses. Before, the helper read
  `OASIS_KEY_ID`/`OASIS_KEY_SECRET`/`OASIS_TOKEN` and wrote a cache `GAEManager`
  never read. Those names still work as deprecated aliases, in the helper and in
  `GAEConfig`
- The industry prompt never reached the LLM: it was stored on the reporting agent, but
  insight requests are built elsewhere. Reports for `adtech`, `corporate_disclosure` and
  the auto-selected `eda_ic_design` were therefore written with the generic instructions
- Non-editable installs lacked the platform verticals (`verticals/*.json`)
- Workflow traces recorded no LLM calls, tokens or cost: only `Agent.reason()`
  recorded them, no workflow agent calls it, and it read token fields `LLMResponse`
  does not have. Every call an agent or its helpers make is now traced, structured
  calls included. Cost is what the provider billed, or its price for the model,
  instead of a fixed GPT-4 rate; calls that cannot be priced are counted as such
- `oasis_token_helper --quiet` printed status lines before the token, so
  `export X=$(... --quiet)` captured them too; diagnostics and prompts now go to
  stderr
- A token's expiry is read from its `exp` claim, so a token supplied in
  `ARANGO_GRAPH_TOKEN` is no longer assumed to be fresh and is renewed before it
  lapses; an expired one is skipped by the helper
- The token cache file is created mode 0600, written atomically, and ignored when
  it holds a token minted for a different API key
- `cross_reference_results` and `get_results_with_details` (and the `GAEManager`
  methods that wrap them) placed `LIMIT` after the query's `RETURN`, so every call
  passing `limit=` failed with an AQL syntax error; the limit is now bound and applied
  before `RETURN`, and tests run the queries on a real ArangoDB in CI
- Every hard-delete path writes its audit event before deleting, and records a
  `<action>_failed` event if the delete then fails (FR-53) (#57)
- AMP mode demanded an API key even when `ARANGO_GRAPH_TOKEN` or the token cache
  supplied a token. The key is now needed only to mint one; without it a token is
  used until it expires, then the error says how to supply another

- `.env.example` no longer sets `ARANGO_TIMEOUT=30`, which overrode the 300 s
  default with a value too low for large graphs; `mcp_config.example.json` uses
  OpenRouter, the only implemented LLM provider; `.env.test` is gitignored
- Documentation checked against the code: README, contributor and onboarding docs,
  feature guides, API reference and the published article, one-pager and deck
- An analysis that succeeded on a retry was reported as failed, and the agentic workflow
  left it out of the reports: the first attempt's error stayed on the result. It is now
  cleared when a later attempt succeeds
- `GAEOrchestrator.run_batch()` reported every successful analysis as failed. A finished
  analysis was left with the status `CLEANING_UP`; it now ends as `COMPLETED`, which is
  what the documentation says to check for
- Analyses that run at the same time, two by default in a parallel workflow, deleted each
  other's engines, and could each open a separate connection and lose track of the
  engine. Analyses then failed or were retried. They now share one engine, and the last
  to finish deletes it
- `GAEOrchestrator(reuse_engine=True)` deleted its own engine before the second analysis
  on Arango Managed Platform, and retried on an engine it had just deleted

### Removed
- The `openai` and `anthropic` options of `create_llm_provider()`. Neither provider was
  ever in the package, so both always failed, advising a `pip install` that could not
  help. The error now says how to select those models through OpenRouter
- Superseded `scripts/byoc_deploy.py` and its tests (#41)
- Uncollected root-level `test_connection.py` and `test_custom_vertical.py`, and
  `scripts/patch_empty_adtech_reports.py` (#49); use
  `python -m graph_analytics_ai.cli.test_connection` to test a connection

---

## [3.0.0] - 2025-12-12 - MAJOR RELEASE 

### Added - Complete Platform (All 10 Phases)

**Phase 1: LLM Foundation**
- Multi-provider LLM abstraction (OpenAI, Anthropic, Gemini, OpenRouter)
- Cost tracking and token management
- Error handling and retry logic
- 11 unit tests

**Phase 2: Schema Analysis**
- ArangoDB schema extraction
- LLM-powered schema analysis
- Graph complexity assessment
- 45 unit tests

**Phase 3: Document Processing**
- Multi-format document parsing (TXT, MD, PDF, DOCX, HTML)
- LLM-based requirements extraction
- Stakeholder and objective identification
- 50 unit tests

**Phase 4: PRD Generation**
- Automated Product Requirements Document generation
- Business context integration
- Technical specification creation

**Phase 5: Use Case Generation**
- Business requirements to analytics mapping
- Graph algorithm recommendations
- Priority-based use case ranking

**Phase 6: Workflow Orchestration**
- Complete workflow state management
- Checkpointing and resume capability
- Error handling and recovery
- Progress tracking

**Phase 7: Template Generation**
- GAE analysis template creation
- Algorithm parameter optimization
- Engine sizing recommendations
- Template validation

**Phase 8: Analysis Execution**
- Real GAE cluster integration
- ArangoDB AMP support
- Job monitoring and status tracking
- Result retrieval

**Phase 9: Report Generation**
- Actionable intelligence reports
- LLM-powered insight extraction
- Business impact analysis
- Multi-format output (MD, JSON, HTML, Text)

**Phase 10: Agentic Workflow** 
- 6 specialized autonomous agents
- Supervisor pattern orchestration
- Inter-agent communication
- Self-healing error recovery
- Explainable AI decisions

### Added - Infrastructure

- CLI interface (`gaai` command)
- Complete test suite (90%+ coverage)
- Comprehensive documentation
- Example workflows
- Real cluster integration
- Type hints throughout
- Logging infrastructure

### Added - Code Quality Improvements

- Agent constants module (type safety)
- Error handling decorator (~200 lines saved)
- Message helper methods (~50 lines saved)
- SSL production validation
- ~300 lines of duplicate code eliminated

### Features

- **Two Workflow Modes:**
  - Linear: Simple, predictable, easy to learn
  - Agentic: Autonomous, intelligent, adaptive

- **Complete Automation:**
  - Requirements (PDF/DOCX) → Actionable Intelligence
  - Zero manual configuration
  - End-to-end workflow

- **Production Ready:**
  - Real ArangoDB cluster support
  - GAE (Graph Analytics Engine) integration
  - Enterprise-grade error handling
  - Security best practices

### Statistics

- **~15,000+ lines** of production code
- **6 autonomous agents**
- **10 complete implementation phases**
- **90%+ test coverage**
- **Multiple LLM providers supported**
- **Code quality score: 88/100**

---

## [2.0.0] - 2025-12-11

### Added

- Phases 1-3 complete
- LLM abstraction layer
- Schema analysis
- Document processing
- Initial test suite

---

## [1.0.0] - 2025-12-10

### Added

- Initial project structure
- Database connection
- GAE orchestrator
- Basic functionality

---

## Release Notes

### v3.0.0 Highlights

** Complete Platform Delivered!**

This is the first complete release with all 10 planned phases implemented. The platform can now:

1.  Accept business requirements in any format
2.  Analyze graph databases automatically
3.  Generate optimal analytics use cases
4.  Create GAE templates with parameter optimization
5.  Execute on real ArangoDB clusters
6.  Generate actionable intelligence reports
7.  **Do it all autonomously with intelligent agents!**

**Key Features:**
- Two workflow modes (linear and agentic)
- Real cluster integration (ArangoDB AMP with GAE)
- Multi-LLM support
- Complete automation
- Production-ready code quality

**Perfect For:**
- Data scientists needing graph analytics automation
- Analysts wanting actionable intelligence
- Enterprises requiring scalable graph analytics
- Developers building on graph databases

---

## Upgrade Guide

### From v2.x to v3.0.0

**Breaking Changes:**
- None! Backward compatible with v2.x

**New Features:**
- Agentic workflow (optional, linear workflow still available)
- Report generation
- Template optimization
- Execution monitoring

**Recommended Steps:**
1. Update dependencies: `pip install --upgrade graph-analytics-ai`
2. Try new agentic workflow: See `examples/agentic_workflow_demo.py`
3. Explore report generation: See `examples/report_generation_example.py`

### From v1.x to v3.0.0

Significant changes. Recommend fresh installation:
```bash
pip install --upgrade graph-analytics-ai
```

Review new documentation in `docs/` for updated usage patterns.

---

## Contributors

- Arthur Keen (@ArthurKeen)
- AI Code Assistant

---

## Links

- **Repository:** https://github.com/arango-solutions-org/agentic-graph-analytics
- **Documentation:** [docs/README.md](docs/README.md)
- **Issues:** https://github.com/arango-solutions-org/agentic-graph-analytics/issues
- **Changelog:** This file

---

**For detailed phase completion notes, see:** `docs/archive/phase-completions/`

