# Quick Reference Guide

**Last Updated**: December 26, 2026

Complete quick reference for the Graph Analytics AI Platform. For detailed documentation, see the [Documentation Index](README.md).

---

## Installation

```bash
# Basic installation
pip install -e .

# With interactive charts (recommended)
pip install -e . plotly

# Development dependencies
pip install -r requirements-dev.txt
```

---

## Environment Setup

### Quick Setup

```bash
# Copy example environment file
cp .env.example .env

# Edit with your credentials
vim .env
```

### Required Variables

```env
# ArangoDB Connection
ARANGO_DATABASE=your_database
ARANGO_USER=root
ARANGO_PASSWORD=your_password
ARANGO_ENDPOINT=https://your-cluster.arangodb.cloud:8529

# For GAE (Graph Analytics Engine)
GAE_DEPLOYMENT_MODE=amp
ARANGO_GRAPH_API_KEY_ID=your_api_key_id
ARANGO_GRAPH_API_KEY_SECRET=your_api_key_secret

# LLM Provider (OpenRouter is the implemented provider)
LLM_PROVIDER=openrouter

# Any OpenRouter model id, e.g. openai/gpt-4o, anthropic/claude-3.5-sonnet
OPENROUTER_API_KEY=your_key
OPENROUTER_MODEL=google/gemini-2.5-flash

# Full list with defaults: ENVIRONMENT_VARIABLES.md
```

### Test Connection

```bash
python -m graph_analytics_ai.cli.test_connection

# Expected output:
# Successfully connected to ArangoDB!
# Database Name: your_database
```

### For Customer Projects

See [Environment Setup Guide](getting-started/ENV_SETUP_GUIDE.md) for detailed instructions on separating test and production credentials.

---

## Quick Start

### Agentic Workflow (Recommended)

```python
from graph_analytics_ai.ai.agents import AgenticWorkflowRunner

# Initialize runner
runner = AgenticWorkflowRunner(
 db_connection=db,
 llm_provider=llm,
 core_collections=["users", "products"], # Main entities
 satellite_collections=["metadata"] # Reference data
)

# Run complete workflow (requirement documents as paths)
state = runner.run(
 input_documents=["requirements.md"],
 max_executions=3
)

# Reports with interactive charts automatically generated!
print(f"Generated {len(state.reports)} reports")
```

### Traditional Workflow

Planning only: it writes a PRD and use cases, and runs no analysis.

```python
from graph_analytics_ai.ai.workflow import WorkflowOrchestrator

orchestrator = WorkflowOrchestrator(output_dir="./workflow_output")

result = orchestrator.run_complete_workflow(
 business_requirements=["requirements.pdf"],
 database_endpoint="https://your-cluster.arangodb.cloud:8529",
 database_name="your_database",
 database_password="your_password"
)

print(f"Status: {result.status}, outputs in {result.output_dir}")
```

---

## Interactive HTML Reports

### Generate Reports with Charts

```python
from graph_analytics_ai.ai.reporting import ReportGenerator, HTMLReportFormatter

# Charts enabled by default
generator = ReportGenerator(enable_charts=True)
report = generator.generate_report(execution_result, context={
 "use_case": {"title": "Your Analysis"},
 "requirements": {"domain": "your domain"}
})

# Format as HTML
html_formatter = HTMLReportFormatter()
charts = report.metadata.get('charts', {})
html_content = html_formatter.format_report(report, charts=charts)

# Save
with open('report.html', 'w') as f:
 f.write(html_content)
```

### Chart Types by Algorithm

| Algorithm | Charts Generated |
|-----------|-----------------|
| **PageRank** | Top influencers, distribution, cumulative influence |
| **WCC** | Component sizes, distribution, connectivity pie chart |
| **Betweenness** | Bridge nodes, centrality distribution |
| **Label Propagation** | Communities, size distribution |

### Disable Charts

```python
# Generate markdown only
generator = ReportGenerator(enable_charts=False)
```

**Full Guide**: [Interactive Report Generation](INTERACTIVE_REPORT_GENERATION.md)

---

## Collection Selection

### Specify Core vs Satellite Collections

```python
from graph_analytics_ai.ai.templates import TemplateGenerator

generator = TemplateGenerator(
 graph_name="your_graph",
 satellite_collections=["metadata", "configs", "lookups"], # Exclude from WCC/SCC
 core_collections=["users", "products", "orders"] # Main entities
)

templates = generator.generate_templates(use_cases, schema)
```

### What Gets Selected?

| Algorithm | Satellites? | Collections Used | Why |
|-----------|-------------|------------------|-----|
| **WCC** | Excluded | Core only | Find meaningful components |
| **SCC** | Excluded | Core only | Strongly connected core |
| **PageRank** | Included | Everything | Full graph importance |
| **Betweenness** | Included | Everything | Accurate centrality |
| **Label Propagation** | Excluded | Core only | Community detection |

### Test Before Executing

```python
from graph_analytics_ai.ai.templates import select_collections_for_algorithm, AlgorithmType

# Preview WCC selection
wcc = select_collections_for_algorithm(
 AlgorithmType.WCC,
 schema,
 satellite_collections=["metadata"]
)

print(f"WCC uses: {wcc.vertex_collections}")
print(f"WCC excludes: {wcc.excluded_vertices}")
```

**Full Guide**: [Collection Selection Guide](COLLECTION_SELECTION_GUIDE.md)

---

## Workflow Tracing

### Enable Tracing

```python
from graph_analytics_ai.ai.agents import AgenticWorkflowRunner

runner = AgenticWorkflowRunner(
 db_connection=db,
 llm_provider=llm,
 enable_tracing=True, # Enable comprehensive tracing
 enable_debug_mode=True # Extra verbose logging
)

state = runner.run(input_documents=["use_cases.md"])

# Print trace summary
runner.print_trace_summary()

# Export trace (formats: json, html, svg, markdown; default: all)
runner.export_trace("./traces", formats=["json", "html"])
```

### Trace Formats

- **JSON** - Structured data for analysis
- **HTML** - Interactive timeline visualization
- **SVG** - Workflow diagram
- **Debug Log** - Detailed text log

**Full Guide**: [Workflow Tracing Guide](WORKFLOW_TRACING_GUIDE.md)

---

## Common Tasks

### Run Tests

```bash
# All tests
pytest

# Specific module
pytest tests/unit/ai/templates/

# With coverage
pytest --cov=graph_analytics_ai

# Integration tests (requires DB, LLM key; skipped without the flag)
pytest tests/integration/ --run-integration
```

### Run Examples

```bash
# Agentic workflow demo
python examples/agentic_workflow_example.py

# Chart generation
python examples/chart_report_example.py

# Basic usage
python examples/basic_usage.py
```

---

## Troubleshooting

### Connection Issues

```bash
# Test database connection
python -m graph_analytics_ai.cli.test_connection

# Check environment variables
python -c "import os; from dotenv import load_dotenv; load_dotenv(); \
 print(f'DB: {os.getenv(\"ARANGO_DATABASE\")}'); \
 print(f'Endpoint: {os.getenv(\"ARANGO_ENDPOINT\")}')"
```

### Module Not Found

```bash
# Install in editable mode
pip install -e .

# Or reinstall
pip uninstall graph-analytics-ai
pip install -e .
```

### Charts Not Generating

```bash
# Check if plotly is installed
python -c "import plotly; print(' Plotly available')"

# If not, install it
pip install plotly
```

### LLM API Errors

```bash
# Check API key is set
python -c "import os; from dotenv import load_dotenv; load_dotenv(); \
 print(f'LLM Provider: {os.getenv(\"LLM_PROVIDER\")}'); \
 print(f'API Key Set: {bool(os.getenv(\"OPENROUTER_API_KEY\"))}')"
```

---

## Documentation Links

### Getting Started
- [Project Overview](getting-started/PROJECT_OVERVIEW.md)
- [Quick Start](getting-started/QUICK_START.md)
- [Environment Setup Guide](getting-started/ENV_SETUP_GUIDE.md)

### User Guides
- [Agentic Workflow](user-guide/AGENTIC_WORKFLOW.md)
- [Interactive Reports](INTERACTIVE_REPORT_GENERATION.md)
- [Collection Selection](COLLECTION_SELECTION_GUIDE.md)
- [Workflow Tracing](WORKFLOW_TRACING_GUIDE.md)
- [Execution Reporting](EXECUTION_REPORTING_GUIDE.md)

### For Customer Projects
- [Customer Project Instructions](customer-projects/INSTRUCTIONS.md)
- [Quick Start for Customers](customer-projects/QUICK_START.md)

### Development
- [Contributing](development/CONTRIBUTING.md)
- [Testing](development/TESTING.md)
- [Code Quality](development/CODE_QUALITY.md)
- [Roadmap](development/ROADMAP.md)

### API Reference
- [Result Management](api-reference/RESULT_MANAGEMENT_API.md)
- [Workflow Orchestration](api-reference/WORKFLOW_ORCHESTRATION.md)

---

## Quick Commands

```bash
# Development
pytest # Run tests
pytest --cov # With coverage
python setup.py sdist # Build distribution

# Testing
python -m graph_analytics_ai.cli.test_connection # Test DB connection
python examples/agentic_workflow_example.py # Run demo
python examples/chart_report_example.py # Generate charts

# Git
git status # Check status
git add . # Stage changes
git commit -m "msg" # Commit
git push # Push to remote
```

---

## Support

- **Documentation**: See [docs/README.md](README.md)
- **Issues**: Report bugs on GitHub
- **Examples**: See [examples/](../examples/) directory
- **Tests**: See [tests/](../tests/) directory

---

**Version**: 1.1.0 
**Last Updated**: December 26, 2026
**Status**: Production Ready 

