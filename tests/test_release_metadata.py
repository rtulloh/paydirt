"""Keep release version metadata consistent across packages and interfaces."""

import ast
import json
import re
from pathlib import Path

from paydirt import __version__

ROOT = Path(__file__).resolve().parent.parent


def test_package_version_matches() -> None:
    """The Python package version must match the project metadata."""
    match = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.MULTILINE)
    assert match is not None, "Version metadata missing from pyproject.toml"
    assert match.group(1) == __version__


def test_frontend_versions_match() -> None:
    """The frontend manifest and both root lockfile versions must agree."""
    frontend = ROOT / "paydirt-web" / "frontend"
    manifest = json.loads((frontend / "package.json").read_text())
    lock = json.loads((frontend / "package-lock.json").read_text())
    assert manifest["version"] == __version__
    assert lock["version"] == __version__
    assert lock["packages"][""]["version"] == __version__


def test_api_versions_match() -> None:
    """Check both FastAPI entry points without importing optional web dependencies."""
    for path in ("paydirt/__main__.py", "paydirt-web/backend/main.py"):
        tree = ast.parse((ROOT / path).read_text())
        versions = [
            keyword.value.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "FastAPI"
            for keyword in node.keywords
            if keyword.arg == "version" and isinstance(keyword.value, ast.Constant)
        ]
        assert versions == [__version__]
