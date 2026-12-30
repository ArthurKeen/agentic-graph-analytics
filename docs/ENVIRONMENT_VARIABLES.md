# Environment Variables for Graph Analytics AI Platform

This file documents all environment variables that can be used to configure the platform.

Test-only variables (`ARANGO_TEST_URL` and friends) are covered in
[TESTING.md](development/TESTING.md) and `tests/integration/README.md`; one-off scripts
under `scripts/` read their own.

## Database Configuration

Read by `ArangoConfig` (`graph_analytics_ai/config.py`).

```bash
# ArangoDB connection (required)
ARANGO_ENDPOINT=https://your-cluster.arangodb.cloud:8529
ARANGO_PASSWORD=your_password
ARANGO_DATABASE=your_database

# Optional
ARANGO_USER=root                 # default: root
ARANGO_VERIFY_SSL=true           # default: true
ARANGO_TIMEOUT=300               # seconds, default: 300

# Disabling SSL verification is refused when ENVIRONMENT is production/prod
# (the default). Set ENVIRONMENT=development to allow ARANGO_VERIFY_SSL=false.
ENVIRONMENT=production
```

## GAE Connection

Read by `GAEConfig` (`graph_analytics_ai/config.py`).

```bash
# amp (default; also managed, arangograph) or self_managed (also self-managed, genai)
GAE_DEPLOYMENT_MODE=amp

# Required when GAE_DEPLOYMENT_MODE=amp, unless a token is supplied below
ARANGO_GRAPH_API_KEY_ID=your-api-key-id
ARANGO_GRAPH_API_KEY_SECRET=your-api-key-secret

# Optional (amp only)
ARANGO_GRAPH_TOKEN=              # use this token; else the token cache, else oasisctl.
                                 # Without an API key it cannot be renewed when it expires
ARANGO_GAE_PORT=8829             # default: 8829
```

Self-managed mode needs no extra GAE credentials; it uses the ArangoDB connection above.

## LLM Configuration

Read by `graph_analytics_ai/ai/llm/factory.py`.

```bash
# Provider: openrouter is the only one. To use an OpenAI or Anthropic model, set
# OPENROUTER_MODEL (below), not this.
LLM_PROVIDER=openrouter

# API key: <PROVIDER>_API_KEY first, then LLM_API_KEY
OPENROUTER_API_KEY=your_api_key_here

# Model: <PROVIDER>_MODEL first, then LLM_MODEL, then the provider default
# (openrouter: google/gemini-2.5-flash). Any OpenRouter model id works.
OPENROUTER_MODEL=google/gemini-2.5-flash

# LLM Provider settings
LLM_TEMPERATURE=0.7              # default: 0.7
LLM_MAX_TOKENS=4000              # default: 4000
LLM_TIMEOUT=60                   # seconds, default: 60
LLM_MAX_RETRIES=3                # default: 3
```

## GAE Engine Management

These settings control how Graph Analytics Engines are managed and cleaned up.

```bash
# Automatically cleanup engines after workflow completion (default: true)
# Set to "false" to leave engines running for inspection/debugging
GAE_AUTO_CLEANUP=true

# Whether to start while engines from elsewhere are already up (default: true)
# Set to "false" to refuse instead, on Arango Managed Platform (prevents accidental double billing)
# Despite the name, neither value deletes them
GAE_AUTO_CLEANUP_EXISTING=true

# How a graph is loaded into the engine: auto (default), inline_aql or collections
GAE_LOAD_STRATEGY=auto

# Set to 1/true/yes to force whole-collection loading instead of loaddataaql
GAE_DISABLE_LOADDATAAQL=

# Analyses run at once on the shared engine in the agentic workflow (default: 2)
GAE_MAX_CONCURRENT_ANALYSES=2

# Retries for transient engine API errors during rollout (default: 5)
GAE_ENGINE_API_RETRIES=5

# Log transient engine API errors after retries are exhausted (default: false)
GAE_LOG_TRANSIENT_ERRORS=false

# Seconds a just-submitted job may report "not found" before it counts as failed (default: 15)
GAE_JOB_NOT_FOUND_GRACE_SECONDS=15

# Silence urllib3 insecure-request warnings when SSL verification is off (default: true)
ARANGO_SUPPRESS_INSECURE_WARNINGS=true
```

**Important Notes**:
- **`GAE_AUTO_CLEANUP=true`** (Recommended): A run deletes the engine it started as soon as none of its analyses is using it
- **Engines the run did not start are never deleted**, because they may be in use. The run names them in its log and starts its own
- **After a crash**: a run that is killed can leave its engine up and billing, and later runs will not remove it. List leftovers and delete them with `python -m graph_analytics_ai.cli.gae_cleanup` (Arango Managed Platform) or `python scripts/cleanup_gae_engines.py` (self-managed). Both can delete engines that are in use, so check the list first
- **Cost Impact**: Leaving engines running (`GAE_AUTO_CLEANUP=false`) will continue to incur hourly charges
- **Debugging**: Set `GAE_AUTO_CLEANUP=false` only when you need to inspect engine state after execution

## Reporting Agent Configuration

These settings control LLM-based insight generation for reports.

```bash
# Enable or disable LLM interpretation in reports (default: true)
# Set to "false" to use only heuristic insights (faster, cheaper)
GAE_PLATFORM_USE_LLM_REPORTING=true

# Minimum confidence threshold for insights (default: 0.3)
# Insights below this threshold will be filtered out
# Range: 0.0 to 1.0
# Lower values = more insights but potentially lower quality
# Higher values = fewer insights but higher quality
GAE_PLATFORM_REPORTING_MIN_CONFIDENCE=0.3

# Enable chain-of-thought reasoning for insight generation (default: false)
# This improves quality but increases LLM costs and latency
GAE_PLATFORM_REPORTING_USE_REASONING=false

# Maximum number of LLM insights per report (default: 5)
# Limits the number of insights to control cost and report length
GAE_PLATFORM_MAX_LLM_INSIGHTS_PER_REPORT=5

# Timeout for LLM calls in seconds (default: 30)
# If LLM doesn't respond within this time, falls back to heuristics
GAE_PLATFORM_LLM_REPORTING_TIMEOUT=30
```

## Cost Optimization Tips

### High Quality (Higher Cost)
```bash
GAE_PLATFORM_USE_LLM_REPORTING=true
GAE_PLATFORM_REPORTING_USE_REASONING=true
GAE_PLATFORM_REPORTING_MIN_CONFIDENCE=0.7
GAE_PLATFORM_MAX_LLM_INSIGHTS_PER_REPORT=6
```

### Balanced (Recommended)
```bash
GAE_PLATFORM_USE_LLM_REPORTING=true
GAE_PLATFORM_REPORTING_USE_REASONING=false
GAE_PLATFORM_REPORTING_MIN_CONFIDENCE=0.5
GAE_PLATFORM_MAX_LLM_INSIGHTS_PER_REPORT=5
```

### Fast & Cost-Effective
```bash
GAE_PLATFORM_USE_LLM_REPORTING=false
# When LLM is disabled, other settings are ignored
# Reports will use improved heuristic insights
```

## Schema Acquisition

```bash
# Schema acquisition strategy used by the agentic workflow (default: auto).
# auto escalates to the LLM on hard collections; heuristic is fast and LLM-free.
AGA_SCHEMA_STRATEGY=auto
```

## Product API

Read by `graph_analytics_ai/product/` (the `gaai-product-api` server).

```bash
# Start the agentic run supervisor so AGENTIC runs actually execute (default: off;
# scripts/platform/package.sh turns it on in the platform bundle)
AGA_ENABLE_AGENTIC_SUPERVISOR=1

# Supervisor limits
AGA_AGENTIC_MAX_WORKERS=2        # concurrent runs, default: 2
AGA_AGENTIC_MAX_EXECUTIONS=3     # executions per run, 1-5, default: 3

# Permitted CORS origins, comma-separated
# (default: http://localhost:3000, http://127.0.0.1:3000)
AGA_PRODUCT_CORS_ORIGINS=http://localhost:3000

# Directory of the exported frontend served by the BYOC app
AGA_STATIC_DIR=
```

## Arango Platform (BYOC) Deployment

Read by `graph_analytics_ai/platform_auth.py` and `scripts/platform/entrypoint`.
`ARANGO_DEPLOYMENT_ENDPOINT`, `ARANGO_DEPLOYMENT_CA` and
`INTEGRATION_HTTP_ADDRESS(_FULL)` are injected by the platform; the rest are
overrides.

```bash
AGA_PLATFORM_AUTH=auto           # set off/0/false/no to disable platform login
AGA_SERVICE_USER=aga-service     # default: aga-service
AGA_SIDECAR_TOKEN_LIFETIME_S=3600  # default: 3600
AGA_PLATFORM_VERIFY_TLS=auto     # auto, on or off
AGA_PLATFORM_CA_BUNDLE=          # CA bundle path for platform TLS

# Entrypoint
PORT=8000                        # default: 8000
SERVICE_URL_PATH_PREFIX=
AGA_ALLOW_LOOPBACK_ARANGO=       # 1/true/yes allows a localhost ARANGO_ENDPOINT
AGA_SKIP_INSTALL=                # 1/true/yes skips the dependency install
UV_BINARY=                       # path to a uv binary
```

## Oasis Token Helper

`graph_analytics_ai/auth/oasis_token_helper.py` is how `GAEManager` gets its token,
so it reads the AMP variables above (`ARANGO_GRAPH_API_KEY_ID`,
`ARANGO_GRAPH_API_KEY_SECRET`, `ARANGO_GRAPH_TOKEN`) and one of its own:

```bash
OASIS_TOKEN_CACHE_DIR=~/.cache/oasis  # default: ~/.cache/oasis
```

`OASIS_KEY_ID`, `OASIS_KEY_SECRET` and `OASIS_TOKEN` are deprecated aliases, read only
when the `ARANGO_GRAPH_*` name is unset. See the
[OASIS Token Helper Guide](OASIS_TOKEN_HELPER_GUIDE.md).

## Example .env File

Copy `.env.example` to `.env` in the project root and fill in your configuration:

```bash
# Database
ARANGO_ENDPOINT=https://your-cluster.arangodb.cloud:8529
ARANGO_USER=root
ARANGO_PASSWORD=your_secure_password
ARANGO_DATABASE=graph_analytics

# GAE
GAE_DEPLOYMENT_MODE=amp
ARANGO_GRAPH_API_KEY_ID=your-api-key-id
ARANGO_GRAPH_API_KEY_SECRET=your-api-key-secret

# LLM
OPENROUTER_API_KEY=sk-or-v1-xxxxxxxxxxxxx
LLM_MODEL=google/gemini-2.5-flash

# Reporting (use defaults or customize)
GAE_PLATFORM_USE_LLM_REPORTING=true
GAE_PLATFORM_REPORTING_MIN_CONFIDENCE=0.5
GAE_PLATFORM_REPORTING_USE_REASONING=false
GAE_PLATFORM_MAX_LLM_INSIGHTS_PER_REPORT=5
GAE_PLATFORM_LLM_REPORTING_TIMEOUT=30
```

## Loading Environment Variables

The platform automatically loads environment variables from:
1. System environment variables
2. `.env` in the current working directory, or else in the project root (using python-dotenv); variables already set in the environment win

To use a custom .env file location:
```python
from dotenv import load_dotenv
load_dotenv('/path/to/your/.env')
```
