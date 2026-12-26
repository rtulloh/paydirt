# Release Verification

[Documentation index](README.md) · [Development guide](development.md)

Paydirt releases are browser-and-source releases. The
[release workflow](../.github/workflows/release.yml) validates an immutable tag and
publishes a GitHub Release with generated notes; it does not build, download, or
upload desktop installers.

## Automated release gates

- The workflow runs on `v*` tags and also supports manual dispatch with `release_tag`.
- `verify-ci` requires a completed, successful `test.yml` run on the exact commit the
  tag resolves to; an explicitly dispatched `hotfix.yml` run is the only alternative.
- `chart-quality` revalidates every committed public chart cohort against the engine
  decoder and preserves its JSON evidence.
- Before publication, the release job rechecks that the existing immutable tag still
  resolves to the tested commit.
- The release job refuses to overwrite an existing GitHub Release, preserving
  published releases and their historical assets.
- The GitHub Release is created with generated notes and no binary package assets.

The browser edition is built, tested, and deployed by the
[Browser spike workflow](../.github/workflows/browser-spike.yml). Its build stages
only reviewed public assets, three browser shards complete real-engine games without
a backend, and GitHub Pages deploys from `main` only after those shards pass. The
Tests workflow covers the source CLI, source web backend, frontend, and release
qualification on the exact commit.

## Post-publication checks

After a release is published, verify the release itself, not a source checkout:

- Confirm the release workflow completed, `verify-ci` and `chart-quality` passed, and
  the release page references the intended immutable tag.
- Confirm the release page lists no DMG, NSIS installer, AppImage, or portable
  Windows executable assets.
- Confirm the browser edition at <https://rtulloh.github.io/paydirt/> loads, lists the
  expected public teams, starts a new game, and loads both chart books.
- For a source check, check out the release tag, install Python 3.10+ and PyYAML, and
  start a CLI game; for the source web interface, follow the
  [web development guide](../paydirt-web/README.md).

Older releases remain immutable and may still publish historical desktop packages;
those assets are not part of a new release and must not be deleted or replaced. If a
new release check fails, retain the failed tag as immutable history and use the next
unused tag for the correction.

Before any push or tag, complete the full AGENTS.md regression.
[Released-chart regression](released-chart-regression.md) requires immutable published
inputs and the exact owner-reviewed DATA-047 metadata corrections where applicable.
Engine and backend changes are reported separately and qualified by full regression
and code review. New or regenerated charts retain strict source, reproduction and
applicable fit gates.
