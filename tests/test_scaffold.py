"""Week-0 smoke tests: the package imports and the CLI answers --version."""

import importlib
import json

import pytest

from explain.cli import main

MODULES = [
    "errors", "gitops", "harness", "profiles", "signals", "config", "install", "plan", "lock",
    "state", "scoping", "window", "verdict", "attest", "checks", "mcp_server", "cli",
]


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name):
    importlib.import_module(f"explain.{name}")


def test_version_json(capsys):
    assert main(["--version", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["contract"] == 2


def test_unimplemented_command_is_a_usage_error():
    assert main(["status"]) == 2
