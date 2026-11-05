"""Week-0 smoke tests: the package imports and the CLI answers --version."""

import importlib
import json

import pytest

from explain.cli import main

MODULES = [
    "errors", "gitops", "harness", "profiles", "config", "install", "plan", "lock",
    "state", "scoping", "window", "verdict", "attest", "cli",
]


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name):
    importlib.import_module(f"explain.{name}")


def test_version_json(capsys):
    assert main(["--version", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["contract"] == 3

