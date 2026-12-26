# Installation

[Documentation index](README.md) · Next: [browser interface](web-interface.md) or [CLI play](playing.md)

## Play Without Installing

[Play Paydirt in your browser](https://rtulloh.github.io/paydirt/) as the primary
play option. Internet access is needed to load the Python engine. Games and
seasons save in that browser profile and site; export important saves for backup
or transfer. See [browser controls](web-interface.md) and
[save storage boundaries](saved-games-and-standings.md).

## Python Installation

The CLI requires **Python 3.10+** and **PyYAML**. From the repository root:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install pyyaml
python -m paydirt --play --compact
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1` instead.
Use `python` in place of `python3` when that is your Python launcher.
These commands run directly from the checkout, where the sample season files are available.

**Use `--play` for the CLI.** Running `python -m paydirt` without arguments launches web mode,
which needs backend packages and a built frontend, not just PyYAML.
For that setup, see [web development](../paydirt-web/README.md).

Desktop installers are no longer published. The supported ways to play are the
browser edition and the source checkout. Older GitHub releases keep their
historical desktop assets unchanged; see [release verification](release-testing.md).
The browser edition includes only the public bundled seasons. Custom or
additional historical charts require a source checkout; see
[season data locations](seasons.md#season-data-locations).

## Installation Troubleshooting

- **No module named yaml:** install PyYAML with the same interpreter used to launch the game.
- **No teams appear:** check the [season directory structure](seasons.md), including its rules YAML.
- **Historical or custom season missing:** the browser edition and default source
  checkout include only the public bundled seasons; add authorized charts in a
  source checkout. See [season data locations](seasons.md#season-data-locations).
- **Source web interface unavailable:** use `--play` for terminal play, or follow the separate web setup guide.
- **Charts in Excel:** the app reads CSV charts. Use the [chart generator](chart-generator.md) first.
