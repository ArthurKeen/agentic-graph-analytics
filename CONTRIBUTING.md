# Contributing to Graph Analytics AI

Thank you for your interest in contributing to Graph Analytics AI! This document provides guidelines and instructions for contributing.

## Contributor License Agreement

Contributions from outside Arango are welcome. Before we can accept a pull request, you must have signed the applicable agreement:

- [Individual Contributor License Agreement](https://arango.ai/contributor-license)
- [Corporate Contributor License Agreement](https://arango.ai/corporate-cla), if you contribute on behalf of your employer

These are the same agreements as for ArangoDB itself. To sign, fill in and sign the agreement, then email a scan of it as a PDF to [cla@arangodb.com](mailto:cla@arangodb.com). The agreement itself lists the fax and postal alternatives. Sign before you open the pull request, and mention in the pull request that you have sent it. We cannot merge a pull request from a contributor who has not signed.

## Getting Started

1. Fork the repository ([arango-solutions-org/agentic-graph-analytics](https://github.com/arango-solutions-org/agentic-graph-analytics))
2. Clone your fork: `git clone https://github.com/<your-username>/agentic-graph-analytics.git`
3. Create a branch: `git checkout -b feature/your-feature-name`
4. Install in development mode: `pip install -e ".[dev]"`

## Development Setup

```bash
# Install dependencies
pip install -r requirements.txt
pip install -e ".[dev]"

# Run tests
pytest

# Run the CI lint gates (.github/workflows/ci.yml)
black --check graph_analytics_ai tests
flake8 graph_analytics_ai tests --count --select=E9,F63,F7,F82 --show-source --statistics
mypy graph_analytics_ai --ignore-missing-imports   # advisory in CI
```

The frontend lives in `frontend/` (Next.js, tested with vitest). CI does not build it,
so run these yourself when you change it:

```bash
cd frontend
npm run typecheck
npm test
npm run build
```

See [AGENTS.md](AGENTS.md) for the engineering rules that apply to every change.

## Code Style

- Follow PEP 8 style guidelines
- Use `black` for code formatting
- Use type hints where possible
- Write docstrings for all public functions and classes

## Testing

- Write tests for new features
- Ensure all tests pass: `pytest`
- Aim for high test coverage

## Submitting Changes

1. Ensure your code passes all tests and linting
2. Update documentation if needed
3. Commit your changes with clear commit messages
4. Push to your fork
5. Open a pull request with a clear description

## Pull Request Guidelines

- Provide a clear description of changes
- Reference any related issues
- Ensure all tests pass
- Update documentation as needed
- Follow the existing code style

## Areas for Contribution

- Additional graph algorithms
- Performance improvements
- Documentation improvements
- Bug fixes
- Test coverage improvements

## Questions?

Open an issue or contact the maintainers.

