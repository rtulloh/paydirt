"""Verify release chart data, attribution, and public chart gates."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_public_generated_seasons_are_not_ignored() -> None:
    """Generated release data is tracked while original and intermediate charts stay private."""
    ignore_text = (ROOT / ".gitignore").read_text()
    assert "seasons/1983-generated/" not in ignore_text
    assert "seasons/2024/" not in ignore_text
    assert "seasons/1983/" not in ignore_text
    assert "seasons/1983-pbp-joint-final/" in ignore_text


def test_chart_attribution_describes_generated_sources_and_license() -> None:
    """The distributed notice identifies both data sources and the chart license."""
    text = (ROOT / "CHART_ATTRIBUTION.md").read_text()
    assert "independent statistical reconstructions" in text
    assert "Pro Football Reference" in text
    assert "nflverse" in text
    assert "CC BY 4.0" in text
    assert "MIT License" in text
    assert "No original Paydirt team charts" in text

    in_app_notice = (ROOT / "docs/seasons.md").read_text()
    assert "archived Pro Football Reference" in in_app_notice
    assert "nflverse play-by-play is provided under CC BY 4.0" in in_app_notice


def test_ci_and_release_public_chart_matrices_cover_new_season() -> None:
    """Both publication stages must validate the added season's public structure."""
    import yaml

    for relative_path in (".github/workflows/test.yml", ".github/workflows/release.yml"):
        workflow = yaml.safe_load((ROOT / relative_path).read_text())
        matrix = workflow["jobs"]["chart-quality"]["strategy"]["matrix"]["include"]
        assert {"directory": "1977", "season": 1977, "teams": 28} in matrix, relative_path
