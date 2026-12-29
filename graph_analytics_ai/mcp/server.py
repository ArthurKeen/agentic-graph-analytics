"""
MCP Server entry point.

Creates the FastMCP server instance and registers all tool groups.
"""

import contextlib
import sys
from typing import AsyncIterator

from mcp.server.fastmcp import FastMCP


@contextlib.asynccontextmanager
async def _print_to_stderr(_server: FastMCP) -> AsyncIterator[None]:
    """Send print() output to stderr while the server runs.

    On the stdio transport stdout carries the protocol, and the library reports
    progress with print(), from background threads too. The transport takes its
    own handle on stdout before this runs, so only stray output is redirected.
    """
    with contextlib.redirect_stdout(sys.stderr):
        yield


mcp = FastMCP(
    "graph-analytics-ai",
    lifespan=_print_to_stderr,
    dependencies=["python-arango", "python-dotenv", "requests"],
)

# Register tool groups (imports trigger @mcp.tool() decorators)
from .tools import graph, workflow, catalog, gae  # noqa: F401, E402


def create_server() -> FastMCP:
    """Return the configured MCP server instance."""
    return mcp


def main() -> None:
    """Entry point for gaai-mcp console script."""
    mcp.run()


if __name__ == "__main__":
    main()
