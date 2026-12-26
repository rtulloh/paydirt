"""Tests for source data-path helpers in packaging.py."""

from paydirt.packaging import (
    get_all_season_paths,
    get_builtin_seasons_path,
    get_season_path,
    get_seasons_path,
    get_team_path,
)


class TestGetBuiltinSeasonsPath:
    """Tests for get_builtin_seasons_path() function."""

    def test_development_path(self):
        """Should return repo seasons/ directory in source mode."""
        result = get_builtin_seasons_path()
        assert result.name == "seasons"
        assert result.exists()


class TestGetSeasonsPath:
    """Tests for get_seasons_path() function (backwards compatibility)."""

    def test_returns_builtin_path(self):
        """Should return the built-in seasons path."""
        result = get_seasons_path()
        builtin = get_builtin_seasons_path()
        assert result == builtin


class TestGetAllSeasonPaths:
    """Tests for get_all_season_paths() function."""

    def test_returns_only_builtin(self):
        """Source runs search only the built-in seasons path."""
        result = get_all_season_paths()
        assert result == [get_builtin_seasons_path()]


class TestGetSeasonPath:
    """Tests for get_season_path() function."""

    def test_returns_year_subdirectory(self):
        """Should return seasons/YEAR path."""
        result = get_season_path(2026)
        assert result.name == "2026"
        assert result.parent == get_seasons_path()


class TestGetTeamPath:
    """Tests for get_team_path() function."""

    def test_returns_team_subdirectory(self):
        """Should return seasons/YEAR/TEAM path."""
        result = get_team_path(2026, "Ironclads")
        assert result.name == "Ironclads"
        assert result.parent.name == "2026"
