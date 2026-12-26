"""Retired desktop installers stay out of releases and the source tree."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

NATIVE_PATHS = (
    "packaging/windows/installer.nsi",
    "packaging/macos/create_app.sh",
    "packaging/linux/create_appimage.sh",
    "paydirt.spec",
    "paydirt_dir.spec",
    "paydirt_onefile.spec",
    "__main__.spec",
    "scripts/smoke_published_app.py",
    ".github/workflows/post-release-smoke.yml",
    "paydirt_runner.py",
)


def release_workflow() -> dict:
    return yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())


def test_release_workflow_has_no_native_build_or_smoke_jobs() -> None:
    jobs = release_workflow()["jobs"]
    assert set(jobs) == {"verify-ci", "chart-quality", "release"}


def test_release_workflow_does_not_build_or_publish_native_artifacts() -> None:
    text = (ROOT / ".github/workflows/release.yml").read_text().lower()
    for token in (
        "pyinstaller", "nsis", "create-dmg", "appimage", "paydirtsetup.exe",
        "paydirt.exe", ".dmg", "post-release-smoke",
    ):
        assert token not in text, token
    publish = next(
        step for step in release_workflow()["jobs"]["release"]["steps"]
        if step.get("uses", "").startswith("softprops/")
    )
    assert "files" not in publish["with"]
    assert "fail_on_unmatched_files" not in publish["with"]


def test_native_packaging_sources_are_removed() -> None:
    present = [relative for relative in NATIVE_PATHS if (ROOT / relative).exists()]
    assert not present, present


def test_workflows_do_not_reference_retired_native_files() -> None:
    for workflow in sorted((ROOT / ".github/workflows").glob("*.yml")):
        text = workflow.read_text()
        for relative in NATIVE_PATHS:
            assert relative not in text, f"{workflow.name} references {relative}"


def test_workflows_reference_only_existing_test_files() -> None:
    missing = []
    for workflow in sorted((ROOT / ".github/workflows").glob("*.yml")):
        text = workflow.read_text()
        yaml.safe_load(text)
        for reference in re.findall(r"tests/[A-Za-z0-9_./-]+\.py", text):
            if not ((ROOT / reference).exists()
                    or (ROOT / "paydirt-web/backend" / reference).exists()):
                missing.append(f"{workflow.name}: {reference}")
    assert not missing, missing


def test_packaging_helpers_are_source_only() -> None:
    from paydirt import packaging

    for retired in ("is_bundled", "get_user_data_path", "get_user_seasons_path"):
        assert not hasattr(packaging, retired)
