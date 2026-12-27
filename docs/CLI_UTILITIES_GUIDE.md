# CLI Utilities Guide

The graph-analytics-ai library includes command-line utilities for common database and authentication tasks.

---

## Available Utilities

### 1. OASIS Token Helper
**Module:** `graph_analytics_ai.auth.oasis_token_helper`  
**Purpose:** Manage ArangoDB AMP authentication tokens with intelligent caching

### 2. GAE Cleanup
**Module:** `graph_analytics_ai.cli.gae_cleanup`  
**Purpose:** List and delete Graph Analytics Engine (GAE) instances

### 3. Connection Tester
**Module:** `graph_analytics_ai.cli.test_connection`  
**Purpose:** Test and verify ArangoDB database connections

---

## 1. OASIS Token Helper

Gets and caches the access token the Graph Analytics Engine needs on the
Arango Managed Platform (AMP). `GAEManager` uses it for every token, in this
order: `ARANGO_GRAPH_TOKEN`, then the cache (`~/.cache/oasis/token.json`),
then `oasisctl login` with `ARANGO_GRAPH_API_KEY_ID` and
`ARANGO_GRAPH_API_KEY_SECRET`. With the API key in `.env` there is nothing
to run; the CLI is for when `oasisctl` fails.

```bash
python -m graph_analytics_ai.auth.oasis_token_helper            # get or refresh, and cache
python -m graph_analytics_ai.auth.oasis_token_helper --status
python -m graph_analytics_ai.auth.oasis_token_helper --refresh
python -m graph_analytics_ai.auth.oasis_token_helper --clear

# --quiet prints only the token, for another tool
export ARANGO_GRAPH_TOKEN=$(python -m graph_analytics_ai.auth.oasis_token_helper --quiet)
```

```python
from graph_analytics_ai.auth import get_or_refresh_token

token = get_or_refresh_token()   # None if every source failed
```

See the [OASIS Token Helper Guide](OASIS_TOKEN_HELPER_GUIDE.md) for the
cache, pasting a token by hand when `oasisctl` fails, and the older
`OASIS_*` variable names.

---

## 2. GAE Cleanup

List and delete Graph Analytics Engine (GAE) instances to manage resources and costs.

### Command Line Usage

```bash
# Run cleanup utility
python -m graph_analytics_ai.cli.gae_cleanup
```

### What It Does

1. Lists all GAE engines in your AMP deployment
2. Shows engine ID, size, and status
3. Prompts for confirmation before deletion
4. Deletes all engines if confirmed

### Example Output

```
🔍 Checking for running GAE engines...

Found 2 engine(s):

  Engine ID: 12345-abcde
  Size: s
  Status: running

  Engine ID: 67890-fghij
  Size: m
  Status: stopped

🗑️  Delete all engines? (yes/no): yes

Deleting engines...
  Deleting 12345-abcde...
  ✓ Deleted 12345-abcde
  Deleting 67890-fghij...
  ✓ Deleted 67890-fghij

✅ Cleanup complete!
```

### Python API

```python
from graph_analytics_ai.gae_connection import GAEManager

# Initialize manager
gae = GAEManager()

# List engines
engines = gae.list_engines()
for engine in engines:
    print(f"Engine: {engine['id']} - {engine['status']}")

# Delete specific engine
gae.delete_engine(engine_id)
```

### Use Cases

- Clean up after analysis runs
- Manage costs by removing unused engines
- Reset environment for testing
- Troubleshoot stuck engines

---

## 3. Connection Tester

Test and verify ArangoDB database connections with detailed diagnostics.

### Command Line Usage

```bash
# Test connection
python -m graph_analytics_ai.cli.test_connection
```

### What It Checks

1. ✅ Current directory
2. ✅ .env file exists
3. ✅ Environment variables loaded
4. ✅ Database connection successful
5. ✅ Collections accessible
6. ✅ User vs system collections count

### Example Output

```
======================================================================
DATABASE CONNECTION TEST
======================================================================

📁 Current Directory: /Users/you/my-project

✅ .env file found

📋 Environment Configuration:
   Database: my_database
   Endpoint: https://cluster.arangodb.cloud:8529
   User: root

======================================================================
ATTEMPTING CONNECTION...
======================================================================

✅ Successfully connected to ArangoDB!
   Database Name: my_database
   Total Collections: 15
     - User Collections: 10
     - System Collections: 5

   Sample User Collections:
      - Device
      - IP
      - AppProduct
      - Site
      - InstalledApp
      - household_components
      - uc_001_results
      - uc_s01_results
      - uc_s02_results
      - uc_s03_results

✅ ✅ SUCCESS! Connected to database: my_database

======================================================================
✅ CONNECTION TEST PASSED
======================================================================
```

### Python API

```python
from graph_analytics_ai.cli.test_connection import test_connection

# Run connection test
success = test_connection()

if success:
    print("Connection verified!")
else:
    print("Connection failed - check configuration")
```

### Troubleshooting

**Error: .env file not found**
```bash
# Create .env file with credentials
cp .env.example .env
# Edit with your credentials
```

**Error: Cannot import graph_analytics_ai**
```bash
# Install library
pip install graph-analytics-ai
# Or for local development:
pip install -e /path/to/agentic-graph-analytics
```

**Error: Connection failed**
- Check .env credentials
- Verify endpoint is reachable
- Confirm database name exists
- Test username/password

---

## Common Workflows

### Complete Setup and Test

```bash
# 1. Install library
pip install graph-analytics-ai

# 2. Configure environment
cp .env.example .env
# Edit .env with your credentials

# 3. AMP only: check a token can be obtained (GAEManager does this itself)
python -m graph_analytics_ai.auth.oasis_token_helper --status

# 4. Test connection
python -m graph_analytics_ai.cli.test_connection

# 5. Run your analysis
python your_workflow.py
```

### CI/CD Integration

```yaml
# .github/workflows/analysis.yml
env:
  ARANGO_GRAPH_API_KEY_ID: ${{ secrets.ARANGO_GRAPH_API_KEY_ID }}
  ARANGO_GRAPH_API_KEY_SECRET: ${{ secrets.ARANGO_GRAPH_API_KEY_SECRET }}
  ARANGO_ENDPOINT: ${{ secrets.ARANGO_ENDPOINT }}
  ARANGO_DATABASE: ${{ secrets.ARANGO_DATABASE }}
  ARANGO_USER: ${{ secrets.ARANGO_USER }}
  ARANGO_PASSWORD: ${{ secrets.ARANGO_PASSWORD }}

steps:
  - name: Test Connection
    run: python -m graph_analytics_ai.cli.test_connection
    
  - name: Run Analysis
    run: python scripts/run_analysis.py
    
  - name: Cleanup GAE
    if: always()
    run: python -m graph_analytics_ai.cli.gae_cleanup
```

### Development Script Template

```python
#!/usr/bin/env python3
"""
My Analysis Script with built-in utilities
"""
import sys
from graph_analytics_ai.auth import get_or_refresh_token
from graph_analytics_ai.cli.test_connection import test_connection

def main():
    print("="*70)
    print("MY ANALYSIS WORKFLOW")
    print("="*70)
    
    # 1. Check an AMP token can be obtained. GAEManager reads the same
    #    cache, so there is nothing to pass on.
    print("\n1. Authenticating...")
    if not get_or_refresh_token():
        print("❌ Failed to obtain token")
        return 1
    print("✅ Token obtained")
    
    # 2. Test connection
    print("\n2. Testing database connection...")
    if not test_connection():
        print("❌ Connection test failed")
        return 1
    print("✅ Connection verified")
    
    # 3. Run your analysis
    print("\n3. Running analysis...")
    from graph_analytics_ai.ai.agents.runner import run_agentic_workflow
    
    result = run_agentic_workflow(graph_name="my_graph")
    
    print("✅ Analysis complete!")
    return 0

if __name__ == "__main__":
    sys.exit(main())
```

---

## Best Practices

### Token Management

1. **Cache tokens locally** - Reduces API calls and avoids rate limits
2. **Use environment variables in CI/CD** - Don't generate tokens in pipelines
3. **Check token status regularly** - Avoid expired token errors
4. **Secure your cache directory** - Default `~/.cache/oasis` is created with your default permissions (umask); restrict it yourself if needed

### Connection Testing

1. **Test before long-running workflows** - Catch configuration errors early
2. **Use in setup scripts** - Verify environment before deployment
3. **Add to CI/CD pipelines** - Ensure infrastructure is ready

### GAE Cleanup

1. **Clean up after workflows** - Avoid unnecessary costs
2. **Use in CI/CD cleanup steps** - Don't leave engines running
3. **Check before starting** - Avoid conflicts with existing engines

---

## Troubleshooting

### Issue: "Operation not permitted" on .env file

**Solution**: Run with proper permissions or outside sandbox
```bash
python -m graph_analytics_ai.cli.test_connection
```

### Issue: Certificate verification error (macOS)

**Solution**: Use manual token input or set certificate path
```bash
export SSL_CERT_FILE=$(python -c "import certifi; print(certifi.where())")
python -m graph_analytics_ai.auth.oasis_token_helper
```

### Issue: GAE engines not found

**Solution**: Check your AMP deployment and credentials
```python
from graph_analytics_ai.gae_connection import GAEManager
gae = GAEManager()
print(f"Deployment URL: {gae.deployment_url}")
print(f"Management API: {gae.base_url}")
```

---

## Summary

The graph-analytics-ai CLI utilities provide:

✅ **Token Management** - Automatic caching and refresh  
✅ **Connection Testing** - Verify setup before running workflows  
✅ **Resource Cleanup** - Manage GAE engines and costs  
✅ **Developer Friendly** - Easy to integrate into scripts and CI/CD  
✅ **Production Ready** - Error handling and helpful diagnostics

For more examples and advanced usage, see:
- [OASIS Token Helper Guide](OASIS_TOKEN_HELPER_GUIDE.md)
- [Environment Variables](ENVIRONMENT_VARIABLES.md)
- [Quick Reference](QUICK_REFERENCE.md)
