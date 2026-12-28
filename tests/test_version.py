"""The package has one version, defined in graph_analytics_ai/__init__.py."""

import re
from pathlib import Path

import pytest
from click.testing import CliRunner

import graph_analytics_ai
from graph_analytics_ai import __version__
from graph_analytics_ai.ai.cli import cli


@pytest.mark.parametrize("args", [["--version"], ["version"]])
def test_cli_reports_the_package_version(args):
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 0
    assert re.findall(r"\d+\.\d+\.\d+", result.output) == [__version__]


def test_no_module_defines_its_own_version():
    root = Path(graph_analytics_ai.__file__).parent
    literal = re.compile(
        r"""^__version__\s*=|version_option\(\s*(version=)?["']\d""", re.M
    )
    defining = {
        str(p.relative_to(root))
        for p in root.rglob("*.py")
        if literal.search(p.read_text())
    }
    assert defining == {"__init__.py"}
