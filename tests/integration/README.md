# Integration Tests

This directory contains integration tests that require real external services:
- LLM providers (OpenRouter/Gemini)
- ArangoDB database
- GAE (Graph Analytics Engine)

## Running Integration Tests

Every test in this directory is **skipped by default**: `conftest.py` here skips any
test whose keywords include `integration` — the `@pytest.mark.integration` marker or
this directory's name — unless `--run-integration` is passed.

The `--run-integration` option is registered by `tests/integration/conftest.py`, so
pytest only recognises it when the path you pass is this directory or a file in it.
`pytest tests/ --run-integration` fails with "unrecognized arguments".

### Run Only Integration Tests
```bash
pytest tests/integration/ --run-integration -v
```

### Run Specific Integration Test
```bash
pytest tests/integration/test_workflow_e2e.py::TestWorkflowE2E::test_complete_workflow_with_real_services --run-integration -v
```

Tests that use the `check_env_vars` fixture also skip themselves when
`OPENROUTER_API_KEY` or `ARANGO_PASSWORD` is unset.

## Test Categories

### E2E Workflow Tests (`test_workflow_e2e.py`)
Tests the complete agentic workflow from business requirements to generated outputs.

**Requirements:**
- `OPENROUTER_API_KEY` environment variable
- `ARANGO_ENDPOINT`, `ARANGO_DATABASE`, `ARANGO_PASSWORD` environment variables
- Test database with sample data

### GAE Execution Tests (`test_gae_execution_e2e.py`)
Tests actual GAE algorithm execution with real engines.

**Requirements:**
- `OPENROUTER_API_KEY` and `ARANGO_PASSWORD` (checked by the `check_env_vars` fixture)
- GAE credentials as read by `GAEConfig`: `GAE_DEPLOYMENT_MODE`, and for AMP
  `ARANGO_GRAPH_API_KEY_ID` / `ARANGO_GRAPH_API_KEY_SECRET` (`ARANGO_GRAPH_TOKEN` optional)
- GAE access (AMP or self-managed)
- Test database with graph data

### Report Quality Tests (`test_report_quality.py`)
Tests report generation and insight quality against a mocked LLM provider.

**Requirements:**
- None beyond `--run-integration` (the LLM is mocked)

## Test Configuration

Tests use environment variables for configuration. Create a `.env.test` file in the
repository root (if it is absent, the fixtures fall back to `.env`):

```bash
# LLM Configuration
OPENROUTER_API_KEY=your_key_here
LLM_MODEL=google/gemini-flash-1.5

# Database Configuration (for testing)
ARANGO_ENDPOINT=http://localhost:8529
ARANGO_DATABASE=graph-analytics-ai-test
ARANGO_USER=root
ARANGO_PASSWORD=test_password

# GAE Configuration (for GAE tests)
GAE_DEPLOYMENT_MODE=amp
ARANGO_GRAPH_API_KEY_ID=your_key_id
ARANGO_GRAPH_API_KEY_SECRET=your_key_secret
```

## Test Data

Test fixtures are in `fixtures/` directory:
- `test_use_case.md` - Sample business requirements
- `test_database_setup.py` - Script to create test database

## CI/CD Integration

To run integration tests in CI/CD:

1. Set environment variables as secrets
2. Use test database (not production!)
3. Run with appropriate markers:
   ```bash
   pytest tests/integration/ -m "not slow" --run-integration
   ```

These suites are not run by `.github/workflows/ci.yml`. CI does run the
database-backed storage suites (`tests/catalog/test_storage.py`,
`tests/product/test_storage.py`) against an ArangoDB service container; those skip
themselves when `ARANGO_TEST_URL` is unset, and CI fails the build if any of them skip.

## Best Practices

1. **Isolation**: Each test should be independent
2. **Cleanup**: Always clean up test data/engines
3. **Timeouts**: Set reasonable timeouts for external calls
4. **Retry**: Add retry logic for transient failures
5. **Cost**: Be mindful of API/engine costs in tests

## Troubleshooting

### Tests Skipped
- Check that `--run-integration` flag is set
- Verify environment variables are set

### Connection Errors
- Verify database is running and accessible
- Check credentials in environment variables
- Ensure network connectivity

### Timeout Errors
- Increase timeout values in test configuration
- Check service availability
- Review service logs

## Contributing

When adding new integration tests:
1. Mark with `@pytest.mark.integration`
2. Add docstring explaining what is being tested
3. Include setup/teardown for test resources
4. Document required environment variables
5. Add to this README

