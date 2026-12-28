"""
Setup script for Graph Analytics AI library.
"""

import re
from pathlib import Path

from setuptools import setup, find_packages

# Read README for long description
readme_file = Path(__file__).parent / "README.md"
long_description = readme_file.read_text() if readme_file.exists() else ""

# Single source of truth for the version: graph_analytics_ai/__init__.py.
# Read rather than imported, because importing the package at build time would
# pull in its dependencies. Duplicating the literal here let the packaged
# version drift from what the running service reports, which is precisely what
# makes a deployed build impossible to identify.
version_file = Path(__file__).parent / "graph_analytics_ai" / "__init__.py"
version_match = re.search(
    r'^__version__\s*=\s*["\']([^"\']+)["\']',
    version_file.read_text(encoding="utf-8"),
    re.MULTILINE,
)
if not version_match:
    raise RuntimeError(f"no __version__ found in {version_file}")
VERSION = version_match.group(1)

setup(
    name="graph-analytics-ai",
    version=VERSION,
    description="AI-assisted graph analytics platform with automated workflow orchestration",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="Arthur Keen",
    author_email="",
    url="https://github.com/arango-solutions-org/agentic-graph-analytics",
    packages=find_packages(),
    package_data={"graph_analytics_ai.ai.reporting": ["verticals/*.json"]},
    python_requires=">=3.10",
    install_requires=[
        "python-arango>=7.0.0",
        "requests>=2.28.0",
        "python-dotenv>=0.19.0",
        "click>=8.0.0",
        # FR-49/FR-50 vertical project bundles are YAML (parsed with
        # yaml.safe_load). Previously only available transitively, so a clean
        # install could import graph_analytics_ai and fail at import time.
        "PyYAML>=6.0",
    ],
    extras_require={
        "dev": [
            "pytest>=7.0.0",
            "pytest-cov>=4.0.0",
            "pytest-mock>=3.10.0",
            "black>=22.0.0",
            "flake8>=5.0.0",
            "mypy>=0.991",
            # tests/test_async_agents.py is written with @pytest.mark.asyncio;
            # without this plugin those tests are uncollectable under
            # --strict-markers and the whole suite aborts.
            "pytest-asyncio>=0.21",
        ],
        "mcp": [
            # mcp 2.x removed mcp.server.fastmcp, which this package imports.
            "mcp[cli]>=1.0.0,<2",
        ],
        "api": [
            "fastapi>=0.110.0",
            "uvicorn[standard]>=0.27.0",
        ],
        # Schema analyzer (PRD v0.6 — FR-56). The analyzer powers the
        # algorithmic-then-LLM acquisition path that distinguishes PG
        # vs LPG vs hybrid schemas. Without it, the heuristic fallback
        # in graph_analytics_ai.ai.schema.acquire is used and emits an
        # ANALYZER_NOT_INSTALLED warning. The product API server
        # (`pip install ".[api,analyzer]"`) should always include it.
        "analyzer": [
            "arangodb-schema-analyzer>=0.6.1,<0.7",
        ],
    },
    entry_points={
        "console_scripts": [
            "gaai=graph_analytics_ai.ai.cli:main",
            "gaai-mcp=graph_analytics_ai.mcp.server:main",
            "gaai-product-api=graph_analytics_ai.product.cli:main",
        ],
    },
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Topic :: Database",
        "Topic :: Scientific/Engineering",
        "Topic :: Software Development :: Libraries",
    ],
    keywords="arangodb graph analytics gae orchestration ai llm automation workflow",
)
