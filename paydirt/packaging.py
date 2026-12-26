"""Data path resolution for Paydirt source and browser runs."""

from __future__ import annotations

from pathlib import Path


def get_builtin_seasons_path() -> Path:
    """Get the path to the repository's built-in seasons directory.

    Returns:
        Path to the repository's built-in seasons directory.
    """
    return Path(__file__).parent.parent / "seasons"


def get_seasons_path() -> Path:
    """Get the built-in seasons directory path.

    Returns:
        Path to the built-in seasons directory.
    """
    return get_builtin_seasons_path()


def get_all_season_paths() -> list[Path]:
    """Get all season roots searched by the application.

    Returns:
        A list containing the built-in seasons directory.
    """
    return [get_builtin_seasons_path()]


def get_season_path(year: int) -> Path:
    """Get the path to a specific season directory.

    Args:
        year: Season year (e.g., 2026).

    Returns:
        Path to season directory (e.g., seasons/2026).
    """
    return get_seasons_path() / str(year)


def get_team_path(year: int, team_name: str) -> Path:
    """Get the path to a specific team's directory.

    Args:
        year: Season year.
        team_name: Team name (e.g., 'Ironclads').

    Returns:
        Path to team directory (e.g., seasons/2026/Ironclads).
    """
    return get_season_path(year) / team_name
