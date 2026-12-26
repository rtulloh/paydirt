# Release 1.14.0 Plan

Status: implemented for issue
[#315](https://github.com/rtulloh/paydirt/issues/315), retiring desktop
installers and native package builds; release prepared for v1.14.0.

## Scope

- Stop building and publishing the macOS DMG, Windows NSIS installer, Windows
  portable executable, and Linux AppImage.
- Remove PyInstaller specs, platform packaging scripts, the post-release native
  smoke workflow, `paydirt_runner.py`, and native-only test coverage.
- Keep browser play, source/CLI installation, and the published-release history
  intact. Existing tags and release assets are immutable.
- Update installation, browser, seasons, saved-games, release verification,
  development, contributor, and release-note documentation.

## Verification

- Removal regressions live in `tests/test_desktop_installer_removal.py` and the
  rewritten `tests/test_release_workflow_gate.py`; browser staging and source
  launcher coverage remain in `tests/test_browser_spike_build.py` and
  `paydirt-web/backend/tests/test_launcher.py`.
- Run focused tests and documentation checks, then the applicable full
  regression, frontend build, Ruff, and browser checks before cutting a tag.
- The #315 implementation commit did not create a version bump or tag; release
  preparation bumps metadata to `1.14.0`.
