# Analysis Catalog - Quick Start

The Analysis Catalog records what each analysis run did: which algorithm ran, with which
parameters, on which graph, how long it took, and which requirement it came from. Records
are stored in ArangoDB, in 5 document collections and 2 edge collections. Tracking is
optional: a workflow run without a catalog behaves the same and records nothing.

- [Graph schema](ANALYSIS_CATALOG_GRAPH_SCHEMA.md): every collection and field
- [Named graph](ANALYSIS_CATALOG_GRAPH.md): traversing the catalog as a graph
- [Requirements index](ANALYSIS_CATALOG_REQUIREMENTS_INDEX.md) and
  [catalog PRD](PRD_ANALYSIS_CATALOG.md): what was planned, including items not built

## Set up

```python
from graph_analytics_ai.catalog import AnalysisCatalog
from graph_analytics_ai.catalog.storage import ArangoDBStorage
from graph_analytics_ai.db_connection import get_db_connection

db = get_db_connection()
storage = ArangoDBStorage(db)  # creates the collections if they are missing
catalog = AnalysisCatalog(storage)
```

The examples below use this `storage` and `catalog`.

## Track an agentic run

An epoch groups the runs you want to compare, such as one snapshot of the graph. Epoch
names must be unique.

```python
from graph_analytics_ai.ai.agents.runner import AgenticWorkflowRunner

epoch = catalog.create_epoch(name="2026-01-snapshot")

runner = AgenticWorkflowRunner(graph_name="my_graph", catalog=catalog)
state = runner.run(
    input_documents=["requirements.md"], epoch_id=epoch.epoch_id
)
```

## Trace a run back to its requirements

```python
from graph_analytics_ai.catalog import CatalogQueries, ExecutionFilter

queries = CatalogQueries(storage)
page = queries.query_with_pagination(
    filter=ExecutionFilter(epoch_id=epoch.epoch_id)
)

for execution in page.items:
    lineage = catalog.get_execution_lineage(execution.execution_id)
    print(f"Execution: {lineage.execution.algorithm}")
    # Each of these is None if that step was not tracked
    if lineage.template:
        print(f"Template: {lineage.template.name}")
    if lineage.use_case:
        print(f"Use case: {lineage.use_case.title}")
    if lineage.requirements:
        print(f"Requirements: {lineage.requirements.summary}")
```

## Track a single template

Without the agentic workflow, pass the catalog to the executor. `template` is an
`AnalysisTemplate` from `graph_analytics_ai.ai.templates`. This runs the analysis on a
graph engine.

```python
from graph_analytics_ai.ai.execution.executor import AnalysisExecutor

executor = AnalysisExecutor(catalog=catalog)
result = executor.execute_template(template, epoch_id=epoch.epoch_id)
```

## Query, sort and page

```python
from graph_analytics_ai.catalog import CatalogQueries, ExecutionFilter, SortOption

queries = CatalogQueries(storage)
page = queries.query_with_pagination(
    filter=ExecutionFilter(algorithm="pagerank"),
    sort=SortOption(field="execution_time", ascending=False),
    page=1,
    page_size=20,
)
print(f"Showing {len(page.items)} of {page.total_count} executions")
print(f"Page {page.page}/{page.total_pages}")
```

`field` can be `timestamp`, `execution_time`, `cost`, `algorithm` or `result_count`.
A query reads at most 10,000 executions, so counts stop there.

## Find slow runs

```python
from datetime import datetime

for execution in queries.get_slowest_executions(algorithm="pagerank", limit=5):
    seconds = execution.performance_metrics.execution_time_seconds
    print(f"{execution.algorithm}: {seconds}s")

stats = queries.get_statistics(
    filter=ExecutionFilter(start_date=datetime(2026, 1, 1))
)
print(f"Total: {stats.total_count}")
print(f"Average time: {stats.avg_execution_time}s")
print(f"Total cost: ${stats.total_cost}")
```

## See what a requirement change affects

```python
from graph_analytics_ai.catalog import LineageTracker

tracker = LineageTracker(storage)

# The second argument is "requirement", "use_case" or "template"
impact = tracker.analyze_impact("req-123", "requirement")
print(f"Would affect {impact.total_affected} entities:")
print(f"  {len(impact.affected_use_cases)} use cases")
print(f"  {len(impact.affected_templates)} templates")
print(f"  {len(impact.affected_executions)} executions")

graph = tracker.build_lineage_graph(epoch_id=epoch.epoch_id)
```

## Maintain the catalog

These calls only report what they would do until you pass `dry_run=False`.
`cleanup_failed_executions` deletes records; `archive_old_epochs` only changes their
status.

```python
from graph_analytics_ai.catalog import CatalogManager

manager = CatalogManager(storage)

integrity = manager.validate_catalog_integrity()
if not integrity["healthy"]:
    print(f"Found {integrity['error_count']} errors")

failed = manager.cleanup_failed_executions(older_than_days=30)
print(f"Would delete {failed['count']} failed executions")

old = manager.archive_old_epochs(older_than_days=180)
print(f"Would archive {old['count']} epochs")
```

## History

The reports written while the catalog was being built are in
[`docs/archive/catalog/`](../archive/catalog/).
